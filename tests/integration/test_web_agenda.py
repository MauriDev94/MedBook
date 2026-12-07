"""The doctor's agenda at /panel/ (Paso 44, ADR 0005).

Only doctors get in (DoctorRequiredMixin): anonymous visitors go to the
login, patients and admins get 403, and admins land on the Django admin
instead. Three tabs built on appointments_visible_to: today, upcoming (from
tomorrow) and past (before today), by Chilean date (ADR 0003), grouped by
day and paginated. Each row shows the time, the patient's name (never the
email), the reason and the status. The tabs and pages swap only the list
(HTMX) and announce a summary in #live-status.
"""

import datetime
from zoneinfo import ZoneInfo

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import formats, timezone, translation
from pytest_django.asserts import assertTemplateNotUsed, assertTemplateUsed

from apps.appointments.models import Appointment, TimeSlot
from apps.users.models import Role
from tests.factories import (
    AppointmentFactory,
    DoctorFactory,
    PatientFactory,
    ScheduleFactory,
    TimeSlotFactory,
    UserFactory,
)

PANEL_URL = "/panel/"
AGENDA_TEMPLATE = "web/panel/agenda.html"
AGENDA_PARTIAL = "web/panel/partials/agenda_list.html"
HTMX = {"HX-Request": "true"}
ENGLISH = {"Accept-Language": "en"}
CHILE = ZoneInfo("America/Santiago")
LIVE_UPDATE = 'id="live-status" hx-swap-oob="innerHTML"'


@pytest.fixture
def doctor(db):
    return DoctorFactory(user__first_name="Carla", user__last_name="Soto")


@pytest.fixture
def doctor_client(client, doctor):
    client.force_login(doctor.user)
    return client


@pytest.fixture
def schedule(doctor):
    """The doctor's schedule, without the slots its post_save signal generated."""
    schedule = ScheduleFactory(doctor=doctor)
    TimeSlot.objects.filter(schedule=schedule).delete()
    return schedule


def appointment_on(schedule, days, hour, minute=0, **kwargs):
    """An appointment `days` from today (Chilean date) at hour:minute."""
    day = timezone.localdate() + datetime.timedelta(days=days)
    start = datetime.datetime.combine(day, datetime.time(hour, minute), CHILE)
    slot = TimeSlotFactory(
        schedule=schedule,
        start_datetime=start,
        end_datetime=start + datetime.timedelta(minutes=30),
        status=TimeSlot.Status.RESERVED,
    )
    return AppointmentFactory(slot=slot, doctor=schedule.doctor, **kwargs)


def day_heading(days) -> str:
    """How the agenda names a day in Spanish: "Lunes, 7 de diciembre"."""
    day = timezone.localdate() + datetime.timedelta(days=days)
    with translation.override("es"):
        weekday = formats.date_format(day, "l").capitalize()
        return f"{weekday}, {formats.date_format(day, 'MONTH_DAY_FORMAT')}"


def agenda(client, tab=None, **params):
    query = {"tab": tab, **params} if tab else params
    return client.get(PANEL_URL, query).content.decode()


@pytest.mark.django_db
class TestAccess:
    def test_doctor_gets_the_agenda(self, doctor_client):
        response = doctor_client.get(PANEL_URL)

        assert response.status_code == 200
        assertTemplateUsed(response, AGENDA_TEMPLATE)

    def test_anonymous_is_sent_to_login(self, client):
        response = client.get(PANEL_URL)

        assert response.status_code == 302
        assert response["Location"] == f"/login/?next={PANEL_URL}"

    @pytest.mark.parametrize("role", [Role.PATIENT, Role.ADMIN])
    def test_patients_and_admins_are_forbidden(self, client, role):
        client.force_login(UserFactory(role=role))

        assert client.get(PANEL_URL).status_code == 403

    def test_the_old_notice_is_gone(self, doctor_client):
        html = agenda(doctor_client)

        assert "próximo sprint" not in html


@pytest.mark.django_db
class TestTabs:
    def test_today_is_the_default_tab(self, doctor_client, schedule):
        early = appointment_on(schedule, days=0, hour=0, minute=30, reason="Temprano")
        late = appointment_on(schedule, days=0, hour=23, minute=30, reason="Tarde")
        appointment_on(schedule, days=-1, hour=23, minute=30, reason="Ayer")
        appointment_on(schedule, days=1, hour=0, minute=30, reason="Mañana")

        html = agenda(doctor_client)

        assert html.index(early.reason) < html.index(late.reason)
        assert "Ayer" not in html
        assert "Mañana" not in html

    def test_an_unknown_tab_falls_back_to_today(self, doctor_client, schedule):
        appointment_on(schedule, days=0, hour=10, reason="Hoy")

        assert "Hoy" in agenda(doctor_client, tab="tomorrow")

    def test_upcoming_lists_from_tomorrow_soonest_first(self, doctor_client, schedule):
        appointment_on(schedule, days=0, hour=23, minute=30, reason="Hoy tarde")
        later = appointment_on(schedule, days=6, hour=9, reason="Semana")
        sooner = appointment_on(schedule, days=1, hour=0, minute=30, reason="Mañana")

        html = agenda(doctor_client, tab="upcoming")

        assert html.index(sooner.reason) < html.index(later.reason)
        assert "Hoy tarde" not in html

    def test_past_lists_earlier_days_latest_first(self, doctor_client, schedule):
        older = appointment_on(schedule, days=-4, hour=10, reason="Antigua")
        afternoon = appointment_on(schedule, days=-1, hour=15, reason="Tarde de ayer")
        morning = appointment_on(schedule, days=-1, hour=9, reason="Mañana de ayer")
        appointment_on(schedule, days=0, hour=0, minute=30, reason="Hoy temprano")

        html = agenda(doctor_client, tab="past")

        assert (
            html.index(morning.reason)
            < html.index(afternoon.reason)
            < html.index(older.reason)
        )
        assert "Hoy temprano" not in html

    def test_shows_only_the_doctors_appointments(self, doctor_client, schedule):
        other = ScheduleFactory(doctor=DoctorFactory())
        TimeSlot.objects.filter(schedule=other).delete()
        appointment_on(other, days=0, hour=10, reason="Ajena")

        assert "Ajena" not in agenda(doctor_client)

    def test_tabs_name_the_current_one(self, doctor_client):
        html = agenda(doctor_client, tab="past")

        assert 'id="tab-today"' in html
        assert 'id="tab-upcoming"' in html
        assert 'id="tab-past"' in html
        assert f'href="{PANEL_URL}?tab=past" class' in html
        assert html.count('aria-current="page"') == 1
        assert 'aria-current="page">Pasadas</a>' in html


@pytest.mark.django_db
class TestGroupedByDay:
    def test_one_heading_per_day(self, doctor_client, schedule):
        appointment_on(schedule, days=1, hour=9)
        appointment_on(schedule, days=1, hour=11)
        appointment_on(schedule, days=2, hour=9)

        html = agenda(doctor_client, tab="upcoming")

        assert html.count(day_heading(1)) == 1
        assert html.count(day_heading(2)) == 1
        assert html.index(day_heading(1)) < html.index(day_heading(2))


@pytest.mark.django_db
class TestRow:
    def test_time_patient_reason_and_status(self, doctor_client, schedule):
        patient = PatientFactory(
            user__first_name="Ana",
            user__last_name="Pérez",
            user__email="ana.perez@example.com",
        )
        appointment_on(
            schedule, days=0, hour=9, patient=patient, reason="Control anual"
        )

        html = agenda(doctor_client)

        assert "09:00 – 09:30" in html
        assert "Ana Pérez" in html
        assert "Control anual" in html
        assert "Pendiente" in html
        assert "ana.perez@example.com" not in html

    def test_a_patient_without_a_name_is_not_shown_by_email(
        self, doctor_client, schedule
    ):
        patient = PatientFactory(
            user__first_name="",
            user__last_name="",
            user__email="sin.nombre@example.com",
        )
        appointment_on(schedule, days=0, hour=9, patient=patient)

        html = agenda(doctor_client)

        assert "Paciente sin nombre" in html
        assert "sin.nombre@example.com" not in html

    def test_cancelled_appointments_keep_their_badge(self, doctor_client, schedule):
        appointment_on(schedule, days=0, hour=9, status=Appointment.Status.CANCELLED)

        assert "Cancelada" in agenda(doctor_client)

    def test_doctor_gets_no_cancel_link(self, doctor_client, schedule):
        """The patient's cancel link is not for the doctor (Paso 45 adds theirs)."""
        appointment = appointment_on(schedule, days=1, hour=9)

        html = agenda(doctor_client, tab="upcoming")

        assert f"/appointments/{appointment.pk}/cancel/" not in html


@pytest.mark.django_db
class TestEmptyTabs:
    @pytest.mark.parametrize(
        ("tab", "message"),
        [
            (None, "No tienes citas hoy."),
            ("upcoming", "No tienes citas desde mañana."),
            ("past", "No tienes citas pasadas."),
        ],
    )
    def test_says_so(self, doctor_client, tab, message):
        assert message in agenda(doctor_client, tab=tab)


@pytest.mark.django_db
class TestPagination:
    def test_twenty_per_page_and_links_keep_the_tab(self, doctor_client, schedule):
        for days in range(1, 22):
            appointment_on(schedule, days=days, hour=10)

        first = agenda(doctor_client, tab="upcoming")
        second = agenda(doctor_client, tab="upcoming", page=2)

        assert first.count("10:00 – 10:30") == 20
        assert '<a id="agenda-next" href="?tab=upcoming&amp;page=2"' in first
        assert second.count("10:00 – 10:30") == 1
        assert '<a id="agenda-previous" href="?tab=upcoming&amp;page=1"' in second

    def test_today_links_need_no_tab(self, doctor_client, schedule):
        for minute in range(0, 60, 5):
            appointment_on(schedule, days=0, hour=8, minute=minute)
            appointment_on(schedule, days=0, hour=9, minute=minute)

        html = agenda(doctor_client)

        assert '<a id="agenda-next" href="?page=2"' in html


@pytest.mark.django_db
class TestHtmx:
    def test_tab_swaps_only_the_list(self, doctor_client):
        response = doctor_client.get(PANEL_URL, {"tab": "past"}, headers=HTMX)

        assertTemplateUsed(response, AGENDA_PARTIAL)
        assertTemplateNotUsed(response, AGENDA_TEMPLATE)
        assert "HX-Request" in response["Vary"]

    @pytest.mark.parametrize(
        ("tab", "summary"),
        [
            (None, "2 citas hoy."),
            ("upcoming", "1 cita próxima."),
            ("past", "0 citas pasadas."),
        ],
    )
    def test_announces_how_many(self, doctor_client, schedule, tab, summary):
        appointment_on(schedule, days=0, hour=9)
        appointment_on(schedule, days=0, hour=10)
        appointment_on(schedule, days=3, hour=9)
        query = {"tab": tab} if tab else {}

        html = doctor_client.get(PANEL_URL, query, headers=HTMX).content.decode()

        assert LIVE_UPDATE in html
        assert summary in html

    def test_full_page_leaves_the_region_empty(self, doctor_client):
        assert LIVE_UPDATE not in agenda(doctor_client)


@pytest.mark.django_db
class TestQueries:
    def test_the_list_costs_the_same_with_more_appointments(
        self, doctor_client, schedule
    ):
        appointment_on(schedule, days=0, hour=8)
        with CaptureQueriesContext(connection) as one:
            doctor_client.get(PANEL_URL)

        for hour in range(9, 15):
            appointment_on(schedule, days=0, hour=hour, patient=PatientFactory())
        with CaptureQueriesContext(connection) as seven:
            doctor_client.get(PANEL_URL)

        assert len(seven) == len(one)


@pytest.mark.django_db
class TestEnglish:
    def test_tabs_and_empty_state(self, doctor_client):
        html = doctor_client.get(PANEL_URL, headers=ENGLISH).content.decode()

        assert ">Today</a>" in html
        assert ">Upcoming</a>" in html
        assert ">Past</a>" in html
        assert "You have no appointments today." in html


@pytest.mark.django_db
class TestNavigation:
    def test_doctor_sees_the_agenda(self, doctor_client):
        html = doctor_client.get("/").content.decode()

        assert f'<a href="{PANEL_URL}"' in html
        assert ">Agenda</a>" in html
        assert 'href="/appointments/"' not in html

    def test_admin_sees_the_django_admin(self, client):
        client.force_login(UserFactory(role=Role.ADMIN, is_staff=True))

        html = client.get("/").content.decode()

        assert f'href="{reverse("admin:index")}"' in html
        assert f'href="{PANEL_URL}"' not in html

    def test_patient_sees_neither(self, client):
        client.force_login(PatientFactory().user)

        html = client.get("/").content.decode()

        assert f'href="{PANEL_URL}"' not in html
        assert f'href="{reverse("admin:index")}"' not in html
