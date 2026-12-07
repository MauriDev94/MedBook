"""Demo doctor access and the public-demo notices (Paso 43, ADR 0005).

With MEDBOOK_DEMO_DATA (settings.DEMO_DATA) the login page offers a
passwordless session as one of the demo doctors of apps/doctors/demo.py,
never as anyone else, and the sign-up form and the booking warn that the
demo is public. With the flag off none of it exists.
"""

import datetime
import uuid

import pytest
from django.contrib.auth import SESSION_KEY
from django.core.cache import cache
from django.test import Client
from django.utils import timezone

from apps.appointments.models import TimeSlot
from apps.doctors.models import Doctor
from apps.doctors.services import seed_demo_doctors
from apps.users.models import Role
from tests.factories import (
    DoctorFactory,
    PatientFactory,
    ScheduleFactory,
    SpecialtyFactory,
    TimeSlotFactory,
    UserFactory,
    random_password,
)

LOGIN_URL = "/login/"
SIGNUP_URL = "/signup/"
PANEL_URL = "/panel/"
HTMX = {"HX-Request": "true"}


def demo_login_url(pk) -> str:
    return f"/demo/doctors/{pk}/login/"


def logged_in_user_id(client):
    return client.session.get(SESSION_KEY)


@pytest.fixture(autouse=True)
def clear_throttle_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def demo_on(settings):
    settings.DEMO_DATA = True


@pytest.fixture
def demo_off(settings):
    settings.DEMO_DATA = False


@pytest.fixture
def demo_doctor(db):
    """Dra. Carla Soto as seed_demo creates her: DEMO-001, no usable password."""
    doctor = DoctorFactory(
        license_number="DEMO-001",
        title=Doctor.Title.DRA,
        user__first_name="Carla",
        user__last_name="Soto",
        user__email="carla.soto@medbook.example",
        specialties=[SpecialtyFactory(slug="cardiology", name="Cardiology")],
    )
    doctor.user.set_unusable_password()
    doctor.user.save(update_fields=["password"])
    return doctor


# ---------------------------------------------------------------------------
# The box on the login page
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestDemoBoxOnLogin:
    def test_shows_one_button_per_demo_doctor(self, client, demo_on):
        seed_demo_doctors()
        demo_doctors = Doctor.objects.filter(license_number__startswith="DEMO-")

        html = client.get(LOGIN_URL).content.decode()

        for doctor in demo_doctors:
            assert f'action="{demo_login_url(doctor.pk)}"' in html
        assert html.count('action="/demo/doctors/') == len(demo_doctors) == 6

    def test_buttons_name_the_doctor_and_the_specialty(
        self, client, demo_on, demo_doctor
    ):
        html = client.get(LOGIN_URL).content.decode()

        assert "Entrar como Dra. Carla Soto" in html
        assert "Cardiología" in html

    def test_leaves_out_doctors_that_are_not_demo(self, client, demo_on, demo_doctor):
        real = DoctorFactory()

        html = client.get(LOGIN_URL).content.decode()

        assert demo_login_url(real.pk) not in html

    def test_in_english(self, client, demo_on, demo_doctor):
        html = client.get(LOGIN_URL, headers={"Accept-Language": "en"}).content.decode()

        assert "Demo: try the doctor" in html
        assert "Log in as Dr. Carla Soto" in html

    def test_no_box_without_the_flag(self, client, demo_off, demo_doctor):
        html = client.get(LOGIN_URL).content.decode()

        assert "/demo/doctors/" not in html
        assert 'id="demo-login"' not in html


# ---------------------------------------------------------------------------
# POST /demo/doctors/<id>/login/
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestDemoDoctorLogin:
    def test_opens_the_doctors_session_and_goes_to_the_panel(
        self, client, demo_on, demo_doctor
    ):
        response = client.post(demo_login_url(demo_doctor.pk))

        assert response.status_code == 302
        assert response["Location"] == PANEL_URL
        assert logged_in_user_id(client) == str(demo_doctor.user.pk)

    def test_the_panel_says_who_you_are(self, client, demo_on, demo_doctor):
        response = client.post(demo_login_url(demo_doctor.pk), follow=True)

        assert "Dra. Carla Soto" in response.content.decode()

    def test_writes_an_audit_line(self, client, demo_on, demo_doctor, caplog):
        with caplog.at_level("INFO", logger="medbook.audit"):
            client.post(demo_login_url(demo_doctor.pk))

        records = [r for r in caplog.records if r.name == "medbook.audit"]
        assert len(records) == 1
        message = records[0].getMessage()
        assert "demo_doctor_login" in message
        assert str(demo_doctor.pk) in message
        assert str(demo_doctor.user.pk) in message

    def test_a_logged_in_visitor_is_sent_to_their_page(
        self, client, demo_on, demo_doctor, caplog
    ):
        """The login throttle skips signed-in users, so they get no new session:
        repeating the POST must not churn sessions or flood the audit log."""
        patient = PatientFactory().user
        client.force_login(patient)

        with caplog.at_level("INFO", logger="medbook.audit"):
            response = client.post(demo_login_url(demo_doctor.pk))

        assert response.status_code == 302
        assert response["Location"] == "/"
        assert logged_in_user_id(client) == str(patient.pk)
        assert not [r for r in caplog.records if r.name == "medbook.audit"]

    def test_not_found_without_the_flag(self, client, demo_off, demo_doctor):
        response = client.post(demo_login_url(demo_doctor.pk))

        assert response.status_code == 404
        assert logged_in_user_id(client) is None

    def test_a_doctor_that_is_not_demo_is_not_found(self, client, demo_on):
        real = DoctorFactory()

        response = client.post(demo_login_url(real.pk))

        assert response.status_code == 404
        assert logged_in_user_id(client) is None

    @pytest.mark.parametrize("role", [Role.ADMIN, Role.PATIENT])
    def test_admins_and_patients_are_not_found(self, client, demo_on, role):
        """Their ids are users, not doctors: nothing to log in as."""
        user = UserFactory(role=role, is_staff=role == Role.ADMIN)

        response = client.post(demo_login_url(user.pk))

        assert response.status_code == 404
        assert logged_in_user_id(client) is None

    def test_an_unknown_id_is_not_found(self, client, demo_on):
        response = client.post(demo_login_url(uuid.uuid4()))

        assert response.status_code == 404

    def test_a_demo_license_on_a_staff_account_is_not_found(
        self, client, demo_on, demo_doctor
    ):
        """Defence in depth: the demo never opens a session with admin rights."""
        demo_doctor.user.is_staff = True
        demo_doctor.user.save(update_fields=["is_staff"])

        response = client.post(demo_login_url(demo_doctor.pk))

        assert response.status_code == 404
        assert logged_in_user_id(client) is None

    def test_a_deactivated_demo_doctor_is_not_found(self, client, demo_on, demo_doctor):
        demo_doctor.user.is_active = False
        demo_doctor.user.save(update_fields=["is_active"])

        response = client.post(demo_login_url(demo_doctor.pk))

        assert response.status_code == 404

    def test_get_is_not_allowed(self, client, demo_on, demo_doctor):
        response = client.get(demo_login_url(demo_doctor.pk))

        assert response.status_code == 405
        assert logged_in_user_id(client) is None

    def test_needs_the_csrf_token(self, demo_on, demo_doctor):
        csrf_client = Client(enforce_csrf_checks=True)

        response = csrf_client.post(demo_login_url(demo_doctor.pk))

        assert response.status_code == 403
        assert csrf_client.session.get(SESSION_KEY) is None


@pytest.mark.django_db
class TestDemoLoginThrottling:
    """Same "login" scope and cache key as the web login and the API."""

    def test_api_attempts_count_against_the_demo_login(
        self, client, api_client, demo_on, demo_doctor
    ):
        for _ in range(5):
            api_client.post(
                "/api/v1/token/",
                {"email": "x@example.com", "password": random_password()},
                format="json",
            )

        response = client.post(demo_login_url(demo_doctor.pk))

        assert response.status_code == 429
        assert logged_in_user_id(client) is None

    def test_web_login_attempts_count_against_the_demo_login(
        self, client, demo_on, demo_doctor
    ):
        for _ in range(5):
            client.post(
                LOGIN_URL, {"username": "x@example.com", "password": random_password()}
            )

        response = client.post(demo_login_url(demo_doctor.pk))

        assert response.status_code == 429


# ---------------------------------------------------------------------------
# The public-demo notice
# ---------------------------------------------------------------------------
@pytest.fixture
def patient_client(client):
    client.force_login(PatientFactory().user)
    return client


@pytest.fixture
def slot(db):
    schedule = ScheduleFactory()
    TimeSlot.objects.filter(schedule=schedule).delete()
    tomorrow = timezone.localdate() + datetime.timedelta(days=1)
    start = timezone.make_aware(datetime.datetime.combine(tomorrow, datetime.time(9)))
    return TimeSlotFactory(schedule=schedule, start_datetime=start)


def book_url(slot) -> str:
    return f"/slots/{slot.pk}/book/"


@pytest.mark.django_db
class TestPublicDemoNotice:
    def test_on_the_sign_up_form(self, client, demo_on):
        html = client.get(SIGNUP_URL).content.decode()

        assert 'id="demo-notice"' in html
        assert "No uses datos reales" in html

    def test_on_the_booking_page(self, patient_client, demo_on, slot):
        html = patient_client.get(book_url(slot)).content.decode()

        assert 'id="demo-notice"' in html

    def test_in_the_booking_dialog(self, patient_client, demo_on, slot):
        html = patient_client.get(book_url(slot), headers=HTMX).content.decode()

        assert 'id="demo-notice"' in html

    def test_in_english(self, client, demo_on):
        html = client.get(
            SIGNUP_URL, headers={"Accept-Language": "en"}
        ).content.decode()

        assert "Do not use real data" in html

    def test_not_without_the_flag(self, patient_client, demo_off, slot):
        pages = [
            Client().get(SIGNUP_URL),
            patient_client.get(book_url(slot)),
            patient_client.get(book_url(slot), headers=HTMX),
        ]

        for response in pages:
            assert 'id="demo-notice"' not in response.content.decode()
