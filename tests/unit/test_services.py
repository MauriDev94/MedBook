"""Tests for apps/appointments/services.py.

Coverage target: ≥ 90% in services.py.

Pattern: each service function gets tests for:
  - happy path (valid input → expected state change)
  - guard/validation failures (invalid state → raises exception)
  - side effects (slot status, DB persistence)
"""

import datetime
import threading
from zoneinfo import ZoneInfo

import pytest
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection
from django.test import TransactionTestCase
from django.utils import timezone, translation

from apps.appointments import services
from apps.appointments.models import Appointment, InvalidTransition, TimeSlot
from apps.users.models import Role
from tests.factories import (
    AppointmentFactory,
    DoctorFactory,
    PatientFactory,
    ScheduleFactory,
    SpecialtyFactory,
    TimeSlotFactory,
    UserFactory,
)


# ---------------------------------------------------------------------------
# validate_appointment_booking
# ---------------------------------------------------------------------------


class TestValidateAppointmentBooking:
    """Validates business rules before creating an appointment."""

    @pytest.fixture(autouse=True)
    def in_english(self):
        """The messages are translatable (Paso 27); these tests read them in English."""
        with translation.override("en"):
            yield

    @pytest.mark.parametrize(
        ("status", "message"),
        [
            (TimeSlot.Status.RESERVED, "Esta hora ya no está disponible."),
            (TimeSlot.Status.BLOCKED, "Esta hora ya no está disponible."),
        ],
    )
    def test_messages_follow_the_active_language(self, db, status, message):
        """Spanish on the web; the API re-activates English for /api/."""
        slot = TimeSlotFactory(status=status)

        with translation.override("es"):
            with pytest.raises(ValidationError) as exc_info:
                services.validate_appointment_booking(PatientFactory(), slot)
            assert exc_info.value.messages == [message]

    def test_available_slot_with_no_conflicts_passes(self, db):
        """Valid booking: slot is available and patient has no overlap."""
        patient = PatientFactory()
        slot = TimeSlotFactory(status=TimeSlot.Status.AVAILABLE)
        # Should NOT raise — no exception means success
        services.validate_appointment_booking(patient, slot)

    def test_reserved_slot_raises(self, db):
        """Slot already reserved → ValidationError."""
        patient = PatientFactory()
        slot = TimeSlotFactory(status=TimeSlot.Status.RESERVED)
        with pytest.raises(ValidationError, match="no longer available"):
            services.validate_appointment_booking(patient, slot)

    def test_blocked_slot_raises(self, db):
        """Blocked slot → ValidationError."""
        patient = PatientFactory()
        slot = TimeSlotFactory(status=TimeSlot.Status.BLOCKED)
        with pytest.raises(ValidationError, match="no longer available"):
            services.validate_appointment_booking(patient, slot)

    def test_overlapping_pending_appointment_raises(self, db):
        """Patient already has a PENDING appointment at the same time → ValidationError."""
        patient = PatientFactory()
        existing = AppointmentFactory(
            patient=patient,
            status=Appointment.Status.PENDING,
        )
        # New slot overlaps with existing appointment's slot
        overlapping_slot = TimeSlotFactory(
            start_datetime=existing.slot.start_datetime,
            end_datetime=existing.slot.end_datetime,
            status=TimeSlot.Status.AVAILABLE,
        )
        with pytest.raises(ValidationError, match="already have an appointment"):
            services.validate_appointment_booking(patient, overlapping_slot)

    def test_overlapping_confirmed_appointment_raises(self, db):
        """Patient with CONFIRMED appointment at same time → ValidationError."""
        patient = PatientFactory()
        existing = AppointmentFactory(
            patient=patient,
            status=Appointment.Status.CONFIRMED,
        )
        overlapping_slot = TimeSlotFactory(
            start_datetime=existing.slot.start_datetime,
            end_datetime=existing.slot.end_datetime,
            status=TimeSlot.Status.AVAILABLE,
        )
        with pytest.raises(ValidationError, match="already have an appointment"):
            services.validate_appointment_booking(patient, overlapping_slot)

    def test_cancelled_appointment_does_not_block_rebooking(self, db):
        """Cancelled appointment at same time should NOT block new booking."""
        patient = PatientFactory()
        cancelled = AppointmentFactory(
            patient=patient,
            status=Appointment.Status.CANCELLED,
        )
        new_slot = TimeSlotFactory(
            start_datetime=cancelled.slot.start_datetime,
            end_datetime=cancelled.slot.end_datetime,
            status=TimeSlot.Status.AVAILABLE,
        )
        # Should NOT raise — cancelled doesn't block
        services.validate_appointment_booking(patient, new_slot)

    def test_completed_appointment_does_not_block_rebooking(self, db):
        """Completed appointment at same time should NOT block a new booking."""
        patient = PatientFactory()
        completed = AppointmentFactory(
            patient=patient,
            status=Appointment.Status.COMPLETED,
        )
        new_slot = TimeSlotFactory(
            start_datetime=completed.slot.start_datetime,
            end_datetime=completed.slot.end_datetime,
            status=TimeSlot.Status.AVAILABLE,
        )
        # COMPLETED is not PENDING/CONFIRMED → should not block
        services.validate_appointment_booking(patient, new_slot)

    def test_no_show_appointment_does_not_block_rebooking(self, db):
        """NO_SHOW appointment at same time should NOT block a new booking."""
        patient = PatientFactory()
        no_show = AppointmentFactory(
            patient=patient,
            status=Appointment.Status.NO_SHOW,
        )
        new_slot = TimeSlotFactory(
            start_datetime=no_show.slot.start_datetime,
            end_datetime=no_show.slot.end_datetime,
            status=TimeSlot.Status.AVAILABLE,
        )
        # NO_SHOW is not PENDING/CONFIRMED → should not block
        services.validate_appointment_booking(patient, new_slot)

    def test_slot_that_already_started_raises(self, db):
        """An available slot whose start is in the past → ValidationError."""
        patient = PatientFactory()
        slot = TimeSlotFactory(
            start_datetime=timezone.now() - datetime.timedelta(minutes=5),
            status=TimeSlot.Status.AVAILABLE,
        )
        with pytest.raises(ValidationError, match="already started"):
            services.validate_appointment_booking(patient, slot)


# ---------------------------------------------------------------------------
# confirm_appointment
# ---------------------------------------------------------------------------


@pytest.mark.django_db
class TestListTimeSlots:
    """The slots a booking page can look up by id (Paso 27)."""

    def test_skips_slots_of_doctors_whose_account_is_inactive(self):
        active = TimeSlotFactory()
        inactive_doctor = DoctorFactory(
            user=UserFactory(role=Role.DOCTOR, is_active=False)
        )
        TimeSlotFactory(schedule=ScheduleFactory(doctor=inactive_doctor))

        assert active in services.list_time_slots()
        assert not services.list_time_slots().filter(schedule__doctor=inactive_doctor)

    def test_loads_doctor_user_and_specialties_in_two_queries(
        self, django_assert_num_queries
    ):
        slot = TimeSlotFactory()
        slot.schedule.doctor.specialties.add(SpecialtyFactory(slug="cardiology"))

        with django_assert_num_queries(2):
            loaded = services.list_time_slots().get(pk=slot.pk)
            assert loaded.schedule.doctor.user.email
            assert len(loaded.schedule.doctor.specialties.all()) == 1


# ---------------------------------------------------------------------------
# appointments_visible_to, list_upcoming_appointments, list_past_appointments
# ---------------------------------------------------------------------------


def appointment_starting_in(patient=None, **delta):
    """An appointment whose slot starts `delta` from now (negative: started).

    timezone.now() keeps its microseconds, so the slot never lands on one the
    schedule's post_save signal generated.
    """
    slot = TimeSlotFactory(start_datetime=timezone.now() + datetime.timedelta(**delta))
    extra = {"patient": patient} if patient else {}
    return AppointmentFactory(slot=slot, doctor=slot.schedule.doctor, **extra)


@pytest.mark.django_db
class TestAppointmentsVisibleTo:
    """The visibility rule the API and the web share (Paso 28)."""

    def test_patient_sees_only_their_appointments(self):
        own = AppointmentFactory()
        AppointmentFactory()

        assert list(services.appointments_visible_to(own.patient.user)) == [own]

    def test_doctor_sees_only_their_appointments(self):
        own = AppointmentFactory()
        AppointmentFactory()

        assert list(services.appointments_visible_to(own.doctor.user)) == [own]

    def test_admin_sees_every_appointment(self):
        appointments = AppointmentFactory.create_batch(2)
        admin = UserFactory(role=Role.ADMIN)

        assert set(services.appointments_visible_to(admin)) == set(appointments)

    def test_anonymous_user_sees_nothing(self):
        AppointmentFactory()

        assert not services.appointments_visible_to(AnonymousUser()).exists()

    def test_loads_patient_doctor_and_slot_in_one_query(
        self, django_assert_num_queries
    ):
        appointment = AppointmentFactory()

        with django_assert_num_queries(1):
            loaded = services.appointments_visible_to(appointment.patient.user).get()
            assert loaded.patient.user.email
            assert loaded.doctor.user.email
            assert loaded.slot.schedule.day_of_week is not None


@pytest.mark.django_db
class TestListUpcomingAppointments:
    """Upcoming tab of "My appointments": not started yet, any status."""

    def test_lists_appointments_that_have_not_started_soonest_first(self):
        patient = PatientFactory()
        later = appointment_starting_in(patient, days=3)
        sooner = appointment_starting_in(patient, days=1)
        appointment_starting_in(patient, minutes=-1)

        upcoming = services.list_upcoming_appointments(patient.user)

        assert list(upcoming) == [sooner, later]

    def test_keeps_cancelled_appointments(self):
        """A cancelled appointment stays visible with its status."""
        patient = PatientFactory()
        cancelled = appointment_starting_in(patient, days=1)
        services.cancel_appointment(cancelled, cancelled_by=cancelled.doctor.user)

        upcoming = services.list_upcoming_appointments(patient.user)

        assert list(upcoming) == [cancelled]

    def test_lists_only_the_users_appointments(self):
        patient = PatientFactory()
        appointment_starting_in(days=1)

        assert not services.list_upcoming_appointments(patient.user).exists()

    def test_loads_doctor_specialties_up_front(self, django_assert_num_queries):
        patient = PatientFactory()
        for _ in range(3):
            appointment = appointment_starting_in(patient, days=1)
            appointment.doctor.specialties.add(SpecialtyFactory())

        with django_assert_num_queries(2):
            for appointment in services.list_upcoming_appointments(patient.user):
                assert len(appointment.doctor.specialties.all()) == 1


@pytest.mark.django_db
class TestListPastAppointments:
    """Past tab of "My appointments": already started, latest first."""

    def test_lists_appointments_that_already_started_latest_first(self):
        patient = PatientFactory()
        older = appointment_starting_in(patient, days=-3)
        recent = appointment_starting_in(patient, minutes=-1)
        appointment_starting_in(patient, days=1)

        past = services.list_past_appointments(patient.user)

        assert list(past) == [recent, older]

    def test_lists_only_the_users_appointments(self):
        patient = PatientFactory()
        appointment_starting_in(days=-1)

        assert not services.list_past_appointments(patient.user).exists()

    def test_loads_doctor_specialties_up_front(self, django_assert_num_queries):
        patient = PatientFactory()
        for _ in range(3):
            appointment = appointment_starting_in(patient, days=-1)
            appointment.doctor.specialties.add(SpecialtyFactory())

        with django_assert_num_queries(2):
            for appointment in services.list_past_appointments(patient.user):
                assert len(appointment.doctor.specialties.all()) == 1


class TestConfirmAppointment:
    """Transitions an appointment from PENDING → CONFIRMED."""

    def test_confirm_pending_changes_status_to_confirmed(self, db):
        """Happy path: pending appointment becomes confirmed."""
        appt = AppointmentFactory(status=Appointment.Status.PENDING)
        services.confirm_appointment(appt, confirmed_by=appt.doctor.user)
        appt.refresh_from_db()
        assert appt.status == Appointment.Status.CONFIRMED

    def test_confirm_logs_audit_trail_with_actor(self, db, caplog):
        """Confirming an appointment logs action, appointment id and actor."""
        appt = AppointmentFactory(status=Appointment.Status.PENDING)
        actor = appt.doctor.user
        with caplog.at_level("INFO", logger="medbook.audit"):
            services.confirm_appointment(appt, confirmed_by=actor)

        records = [r for r in caplog.records if r.name == "medbook.audit"]
        assert len(records) == 1
        message = records[0].getMessage()
        assert "confirm_appointment" in message
        assert str(appt.id) in message
        assert str(actor.id) in message
        assert actor.email in message

    def test_confirm_persists_to_db(self, db):
        """Status change is saved — not just in-memory."""
        appt = AppointmentFactory(status=Appointment.Status.PENDING)
        services.confirm_appointment(appt, confirmed_by=appt.doctor.user)
        fresh = Appointment.objects.get(pk=appt.pk)
        assert fresh.status == Appointment.Status.CONFIRMED

    def test_confirm_already_confirmed_raises(self, db):
        """Confirming an already-confirmed appointment raises ValueError."""
        appt = AppointmentFactory(status=Appointment.Status.CONFIRMED)
        with pytest.raises(ValueError):
            services.confirm_appointment(appt, confirmed_by=appt.doctor.user)

    def test_confirm_cancelled_raises(self, db):
        """Confirming a cancelled appointment raises ValueError."""
        appt = AppointmentFactory(status=Appointment.Status.CANCELLED)
        with pytest.raises(ValueError):
            services.confirm_appointment(appt, confirmed_by=appt.doctor.user)

    def test_confirm_returns_appointment(self, db):
        """Service returns the updated appointment object."""
        appt = AppointmentFactory(status=Appointment.Status.PENDING)
        result = services.confirm_appointment(appt, confirmed_by=appt.doctor.user)
        assert result == appt


# ---------------------------------------------------------------------------
# The doctor's agenda: list_appointments_today / _after_today / _before_today
# ---------------------------------------------------------------------------

CHILE = ZoneInfo("America/Santiago")


def agenda_appointment(schedule, days, hour, minute=0, **kwargs):
    """An appointment on `schedule`'s doctor, `days` from today in Chile, at hour:minute.

    Chilean dates (ADR 0003): 23:30 today in Santiago is already tomorrow in
    UTC, so a UTC date would put it in the wrong tab.
    """
    day = timezone.localdate() + datetime.timedelta(days=days)
    start = datetime.datetime.combine(day, datetime.time(hour, minute), CHILE)
    slot = TimeSlotFactory(
        schedule=schedule,
        start_datetime=start,
        end_datetime=start + datetime.timedelta(minutes=30),
        status=TimeSlot.Status.RESERVED,
    )
    return AppointmentFactory(slot=slot, doctor=schedule.doctor, **kwargs)


@pytest.fixture
def agenda_schedule(db):
    """A schedule without the slots its post_save signal generated."""
    schedule = ScheduleFactory()
    TimeSlot.objects.filter(schedule=schedule).delete()
    return schedule


@pytest.mark.django_db
class TestListAppointmentsToday:
    """The agenda's today tab (Paso 44, ADR 0005): today's Chilean date, any status."""

    def test_lists_todays_appointments_soonest_first(self, agenda_schedule):
        late = agenda_appointment(agenda_schedule, days=0, hour=23, minute=30)
        early = agenda_appointment(agenda_schedule, days=0, hour=0, minute=30)
        agenda_appointment(agenda_schedule, days=-1, hour=23, minute=30)
        agenda_appointment(agenda_schedule, days=1, hour=0, minute=30)

        today = services.list_appointments_today(agenda_schedule.doctor.user)

        assert list(today) == [early, late]

    def test_keeps_cancelled_appointments(self, agenda_schedule):
        cancelled = agenda_appointment(
            agenda_schedule, days=0, hour=10, status=Appointment.Status.CANCELLED
        )

        today = services.list_appointments_today(agenda_schedule.doctor.user)

        assert list(today) == [cancelled]

    def test_lists_only_the_doctors_appointments(self, agenda_schedule):
        agenda_appointment(agenda_schedule, days=0, hour=10)

        assert not services.list_appointments_today(DoctorFactory().user).exists()

    def test_appointments_on_one_slot_come_oldest_booking_first(self, agenda_schedule):
        """A slot keeps its cancelled appointments (ADR 0004): the start time ties,
        so the order needs a tiebreaker or pagination could repeat or skip one."""
        rebooked = agenda_appointment(agenda_schedule, days=0, hour=10)
        cancelled = AppointmentFactory(
            slot=rebooked.slot,
            doctor=agenda_schedule.doctor,
            status=Appointment.Status.CANCELLED,
        )
        Appointment.objects.filter(pk=cancelled.pk).update(
            created_at=rebooked.created_at - datetime.timedelta(days=1)
        )

        today = services.list_appointments_today(agenda_schedule.doctor.user)

        assert list(today) == [cancelled, rebooked]

    def test_each_appointment_carries_its_chilean_day(self, agenda_schedule):
        agenda_appointment(agenda_schedule, days=0, hour=23, minute=30)

        (appointment,) = services.list_appointments_today(agenda_schedule.doctor.user)

        assert appointment.day == timezone.localdate()

    def test_loads_the_patient_in_the_same_query(
        self, agenda_schedule, django_assert_num_queries
    ):
        for hour in (9, 10, 11):
            agenda_appointment(agenda_schedule, days=0, hour=hour)

        with django_assert_num_queries(1):
            for appointment in services.list_appointments_today(
                agenda_schedule.doctor.user
            ):
                assert appointment.patient.user.full_name


@pytest.mark.django_db
class TestListAppointmentsAfterToday:
    """The agenda's upcoming tab: from tomorrow on, soonest first."""

    def test_lists_appointments_from_tomorrow_soonest_first(self, agenda_schedule):
        later = agenda_appointment(agenda_schedule, days=5, hour=9)
        tomorrow = agenda_appointment(agenda_schedule, days=1, hour=0, minute=30)
        agenda_appointment(agenda_schedule, days=0, hour=23, minute=30)

        upcoming = services.list_appointments_after_today(agenda_schedule.doctor.user)

        assert list(upcoming) == [tomorrow, later]

    def test_lists_only_the_doctors_appointments(self, agenda_schedule):
        agenda_appointment(agenda_schedule, days=1, hour=10)

        assert not services.list_appointments_after_today(DoctorFactory().user).exists()


@pytest.mark.django_db
class TestListAppointmentsBeforeToday:
    """The agenda's past tab: latest day first, each day in the order it ran."""

    def test_lists_earlier_days_latest_first_each_in_time_order(self, agenda_schedule):
        older = agenda_appointment(agenda_schedule, days=-3, hour=10)
        yesterday_afternoon = agenda_appointment(agenda_schedule, days=-1, hour=15)
        yesterday_morning = agenda_appointment(agenda_schedule, days=-1, hour=9)
        agenda_appointment(agenda_schedule, days=0, hour=0, minute=30)

        past = services.list_appointments_before_today(agenda_schedule.doctor.user)

        assert list(past) == [yesterday_morning, yesterday_afternoon, older]

    def test_lists_only_the_doctors_appointments(self, agenda_schedule):
        agenda_appointment(agenda_schedule, days=-1, hour=10)

        assert not services.list_appointments_before_today(
            DoctorFactory().user
        ).exists()


# ---------------------------------------------------------------------------
# cancel_appointment
# ---------------------------------------------------------------------------


class TestCancelAppointment:
    """Cancels an appointment and frees the associated slot."""

    def test_cancel_pending_changes_status(self, db):
        """Pending appointment can be cancelled."""
        appt = AppointmentFactory(status=Appointment.Status.PENDING)
        services.cancel_appointment(appt, cancelled_by=appt.patient.user)
        appt.refresh_from_db()
        assert appt.status == Appointment.Status.CANCELLED

    def test_cancel_confirmed_changes_status(self, db):
        """Confirmed appointment can be cancelled."""
        appt = AppointmentFactory(status=Appointment.Status.CONFIRMED)
        services.cancel_appointment(appt, cancelled_by=appt.doctor.user)
        appt.refresh_from_db()
        assert appt.status == Appointment.Status.CANCELLED

    def test_cancel_frees_the_slot(self, db):
        """Cancellation sets the slot back to AVAILABLE."""
        appt = AppointmentFactory(status=Appointment.Status.CONFIRMED)
        # Mark slot as reserved (simulating a real booking)
        appt.slot.status = TimeSlot.Status.RESERVED
        appt.slot.save(update_fields=["status", "updated_at"])

        services.cancel_appointment(appt, cancelled_by=appt.patient.user)

        appt.slot.refresh_from_db()
        assert appt.slot.status == TimeSlot.Status.AVAILABLE

    def test_cancel_on_an_inactive_schedule_blocks_the_slot(self, db):
        """The schedule was deactivated after the booking: the slot is not
        offered again, like the free ones deactivate_schedule blocked (Paso 41)."""
        appt = AppointmentFactory(status=Appointment.Status.CONFIRMED)
        appt.slot.status = TimeSlot.Status.RESERVED
        appt.slot.save(update_fields=["status", "updated_at"])
        appt.slot.schedule.is_active = False
        appt.slot.schedule.save(update_fields=["is_active", "updated_at"])

        services.cancel_appointment(appt, cancelled_by=appt.patient.user)

        appt.slot.refresh_from_db()
        assert appt.slot.status == TimeSlot.Status.BLOCKED

    def test_cancel_completed_raises(self, db):
        """Completed appointment cannot be cancelled."""
        appt = AppointmentFactory(status=Appointment.Status.COMPLETED)
        with pytest.raises(ValueError):
            services.cancel_appointment(appt, cancelled_by=appt.patient.user)

    @pytest.mark.parametrize("actor", ["patient", "doctor"])
    def test_cancel_after_the_slot_started_raises_and_keeps_the_slot(self, db, actor):
        """Nobody cancels a started appointment, so its slot stays reserved."""
        appt = appointment_starting_in(minutes=-5)
        appt.slot.status = TimeSlot.Status.RESERVED
        appt.slot.save(update_fields=["status", "updated_at"])
        user = getattr(appt, actor).user

        with pytest.raises(InvalidTransition, match="already started"):
            services.cancel_appointment(appt, cancelled_by=user)

        appt.refresh_from_db()
        appt.slot.refresh_from_db()
        assert appt.status == Appointment.Status.PENDING
        assert appt.slot.status == TimeSlot.Status.RESERVED

    def test_cancel_returns_appointment(self, db):
        """Service returns the updated appointment object."""
        appt = AppointmentFactory(status=Appointment.Status.PENDING)
        result = services.cancel_appointment(appt, cancelled_by=appt.patient.user)
        assert result == appt

    def test_cancel_logs_audit_trail_with_actor(self, db, caplog):
        """Cancelling an appointment logs action, appointment id and actor."""
        appt = AppointmentFactory(status=Appointment.Status.PENDING)
        actor = appt.patient.user
        with caplog.at_level("INFO", logger="medbook.audit"):
            services.cancel_appointment(appt, cancelled_by=actor)

        records = [r for r in caplog.records if r.name == "medbook.audit"]
        assert len(records) == 1
        message = records[0].getMessage()
        assert "cancel_appointment" in message
        assert str(appt.id) in message
        assert str(actor.id) in message
        assert actor.email in message


# ---------------------------------------------------------------------------
# complete_appointment
# ---------------------------------------------------------------------------


class TestCompleteAppointment:
    """Transitions CONFIRMED → COMPLETED."""

    def test_complete_confirmed_changes_status(self, db):
        """Confirmed appointment becomes completed."""
        appt = AppointmentFactory(status=Appointment.Status.CONFIRMED)
        services.complete_appointment(appt, completed_by=appt.doctor.user)
        appt.refresh_from_db()
        assert appt.status == Appointment.Status.COMPLETED

    def test_complete_persists_to_db(self, db):
        """Status change is saved to the DB."""
        appt = AppointmentFactory(status=Appointment.Status.CONFIRMED)
        services.complete_appointment(appt, completed_by=appt.doctor.user)
        fresh = Appointment.objects.get(pk=appt.pk)
        assert fresh.status == Appointment.Status.COMPLETED

    def test_complete_pending_raises(self, db):
        """Cannot complete a pending appointment."""
        appt = AppointmentFactory(status=Appointment.Status.PENDING)
        with pytest.raises(ValueError):
            services.complete_appointment(appt, completed_by=appt.doctor.user)

    def test_complete_returns_appointment(self, db):
        """Service returns the updated appointment."""
        appt = AppointmentFactory(status=Appointment.Status.CONFIRMED)
        result = services.complete_appointment(appt, completed_by=appt.doctor.user)
        assert result == appt

    def test_complete_logs_audit_trail_with_actor(self, db, caplog):
        """Completing an appointment logs action, appointment id and actor."""
        appt = AppointmentFactory(status=Appointment.Status.CONFIRMED)
        actor = appt.doctor.user
        with caplog.at_level("INFO", logger="medbook.audit"):
            services.complete_appointment(appt, completed_by=actor)

        records = [r for r in caplog.records if r.name == "medbook.audit"]
        assert len(records) == 1
        message = records[0].getMessage()
        assert "complete_appointment" in message
        assert str(appt.id) in message
        assert str(actor.id) in message
        assert actor.email in message


# ---------------------------------------------------------------------------
# mark_no_show
# ---------------------------------------------------------------------------


class TestMarkNoShow:
    """Transitions CONFIRMED → NO_SHOW."""

    def test_mark_no_show_confirmed_changes_status(self, db):
        """Confirmed appointment becomes no_show."""
        appt = AppointmentFactory(status=Appointment.Status.CONFIRMED)
        services.mark_no_show(appt, marked_by=appt.doctor.user)
        appt.refresh_from_db()
        assert appt.status == Appointment.Status.NO_SHOW

    def test_mark_no_show_persists_to_db(self, db):
        """Status change is saved to the DB."""
        appt = AppointmentFactory(status=Appointment.Status.CONFIRMED)
        services.mark_no_show(appt, marked_by=appt.doctor.user)
        fresh = Appointment.objects.get(pk=appt.pk)
        assert fresh.status == Appointment.Status.NO_SHOW

    def test_mark_no_show_pending_raises(self, db):
        """Cannot mark pending appointment as no_show."""
        appt = AppointmentFactory(status=Appointment.Status.PENDING)
        with pytest.raises(ValueError):
            services.mark_no_show(appt, marked_by=appt.doctor.user)

    def test_mark_no_show_returns_appointment(self, db):
        """Service returns the updated appointment."""
        appt = AppointmentFactory(status=Appointment.Status.CONFIRMED)
        result = services.mark_no_show(appt, marked_by=appt.doctor.user)
        assert result == appt

    def test_mark_no_show_logs_audit_trail_with_actor(self, db, caplog):
        """Marking no-show logs action, appointment id and actor."""
        appt = AppointmentFactory(status=Appointment.Status.CONFIRMED)
        actor = appt.doctor.user
        with caplog.at_level("INFO", logger="medbook.audit"):
            services.mark_no_show(appt, marked_by=actor)

        records = [r for r in caplog.records if r.name == "medbook.audit"]
        assert len(records) == 1
        message = records[0].getMessage()
        assert "mark_no_show" in message
        assert str(appt.id) in message
        assert str(actor.id) in message
        assert actor.email in message


# ---------------------------------------------------------------------------
# generate_slots_for_schedule
# ---------------------------------------------------------------------------


class TestGenerateSlotsForSchedule:
    """Generates TimeSlot objects for a given schedule."""

    def test_generates_slots_for_correct_weekday(self, db):
        """Slots are created only for the schedule's day_of_week."""
        from apps.doctors.models import Schedule

        schedule = ScheduleFactory(day_of_week=Schedule.DayOfWeek.MONDAY)
        # The post_save signal already made four weeks (Paso 42).
        TimeSlot.objects.filter(schedule=schedule).delete()
        slots = services.generate_slots_for_schedule(schedule, days_ahead=14)
        assert len(slots) > 0
        for slot in slots:
            assert slot.start_datetime.weekday() == 0  # Monday = 0

    def test_generates_slots_within_schedule_hours(self, db):
        """All generated slots fall within start_time and end_time."""
        import datetime

        schedule = ScheduleFactory(
            start_time=datetime.time(9, 0),
            end_time=datetime.time(11, 0),
        )
        # The post_save signal already made four weeks (Paso 42).
        TimeSlot.objects.filter(schedule=schedule).delete()
        slots = services.generate_slots_for_schedule(schedule, days_ahead=14)
        assert len(slots) > 0
        for slot in slots:
            slot_time = slot.start_datetime.time()
            assert slot_time >= schedule.start_time
            assert slot_time < schedule.end_time

    def test_slot_duration_matches_consultation_duration(self, db):
        """Each slot's duration equals doctor's consultation_duration."""
        from datetime import timedelta

        schedule = ScheduleFactory()
        duration = schedule.doctor.consultation_duration
        # The post_save signal already made four weeks (Paso 42).
        TimeSlot.objects.filter(schedule=schedule).delete()
        slots = services.generate_slots_for_schedule(schedule, days_ahead=14)
        assert len(slots) > 0
        for slot in slots:
            delta = slot.end_datetime - slot.start_datetime
            assert delta == timedelta(minutes=duration)

    def test_no_duplicate_slots_on_rerun(self, db):
        """Running twice creates no duplicates and the rerun reports nothing new."""
        schedule = ScheduleFactory()
        # Drop the slots the post_save signal created to start from zero.
        TimeSlot.objects.filter(schedule=schedule).delete()

        first_run = services.generate_slots_for_schedule(schedule, days_ahead=7)
        second_run = services.generate_slots_for_schedule(schedule, days_ahead=7)

        assert len(first_run) > 0
        assert second_run == []
        total = TimeSlot.objects.filter(schedule=schedule).count()
        assert total == len(first_run)

    def test_rerun_returns_only_missing_slots(self, db):
        """Only slots absent from the DB are inserted and returned.

        bulk_create(ignore_conflicts=True) returns every object it was given,
        inserted or not, so the return value must be filtered beforehand —
        otherwise the command reports phantom slots on every rerun.
        """
        schedule = ScheduleFactory()  # post_save signal creates 7 days of slots
        existing = TimeSlot.objects.filter(schedule=schedule).order_by("start_datetime")
        missing = existing.first()
        missing_start = missing.start_datetime
        missing.delete()

        created = services.generate_slots_for_schedule(schedule, days_ahead=7)

        assert [slot.start_datetime for slot in created] == [missing_start]

    def test_returns_list_of_timeslot_objects(self, db):
        """Return value is a list of TimeSlot instances."""
        schedule = ScheduleFactory()
        slots = services.generate_slots_for_schedule(schedule, days_ahead=14)
        assert isinstance(slots, list)
        assert all(isinstance(s, TimeSlot) for s in slots)

    @pytest.mark.parametrize("minutes", [0, -30])
    def test_a_duration_that_is_not_positive_generates_nothing(self, db, minutes):
        """It used to loop forever and hang the boot (Paso 42). The database
        now refuses these values, so the duration is only set in memory."""
        schedule = ScheduleFactory()
        schedule.doctor.consultation_duration = minutes

        assert services.generate_slots_for_schedule(schedule, days_ahead=14) == []

    def test_zero_days_ahead_returns_empty(self, db):
        """days_ahead=0 generates no slots."""
        schedule = ScheduleFactory()
        slots = services.generate_slots_for_schedule(schedule, days_ahead=0)
        assert slots == []

    def test_days_ahead_1_with_wrong_weekday_returns_empty(self, db):
        """days_ahead=1 when today+1 doesn't match schedule day → empty list."""
        import datetime
        from unittest.mock import patch

        from apps.doctors.models import Schedule

        # Schedule is Monday; patch today so tomorrow is Tuesday (no match)
        # weekday 0=Mon,1=Tue — if today is Monday (0), tomorrow is Tuesday (1)
        # We need today to NOT be Sunday (so tomorrow is Monday)
        # Use a known Monday as "today" → tomorrow is Tuesday → no Monday in 1 day
        monday = datetime.date(2026, 6, 1)  # This is a Monday
        schedule = ScheduleFactory(day_of_week=Schedule.DayOfWeek.MONDAY)

        with patch("apps.appointments.services.timezone") as mock_tz:
            mock_tz.localdate.return_value = monday
            # days_ahead=1 → only checks 2026-06-01 (Monday itself)
            # BUT: range(1) = [0], candidate = monday+0 = Monday → DOES match
            # So use days_ahead=1 starting from Tuesday
            tuesday = datetime.date(2026, 6, 2)
            mock_tz.localdate.return_value = tuesday
            slots = services.generate_slots_for_schedule(schedule, days_ahead=1)

        assert slots == []  # Tuesday doesn't match MONDAY schedule


def tomorrow_at(hour: int, minute: int = 0) -> datetime.datetime:
    tomorrow = timezone.localdate() + datetime.timedelta(days=1)
    return timezone.make_aware(
        datetime.datetime.combine(tomorrow, datetime.time(hour, minute))
    )


def bare_schedule(doctor, start: datetime.time, end: datetime.time, **kwargs):
    """A schedule on tomorrow's weekday without the slots its signal made."""
    tomorrow = timezone.localdate() + datetime.timedelta(days=1)
    schedule = ScheduleFactory(
        doctor=doctor,
        day_of_week=tomorrow.weekday(),
        start_time=start,
        end_time=end,
        **kwargs,
    )
    TimeSlot.objects.filter(schedule=schedule).delete()
    return schedule


@pytest.mark.django_db
class TestGenerateSlotsAroundOtherSchedules:
    """A new schedule never opens a second slot where the doctor already has
    one that is not blocked, from any schedule (Paso 41, ADR 0005).

    The case: 09:00–13:00 with a booking at 10:00 is deactivated and replaced
    by a shorter schedule; the booking must not get a twin at 10:00.
    """

    @pytest.fixture
    def doctor(self):
        return DoctorFactory(consultation_duration=30)

    @pytest.fixture
    def booked_at_ten(self, doctor):
        """The old schedule, deactivated, with its 10:00 slot still booked."""
        old = bare_schedule(doctor, datetime.time(9, 0), datetime.time(13, 0))
        slot = TimeSlotFactory(
            schedule=old,
            start_datetime=tomorrow_at(10, 0),
            status=TimeSlot.Status.RESERVED,
        )
        old.is_active = False
        old.save(update_fields=["is_active", "updated_at"])
        return slot

    @staticmethod
    def starts(slots) -> list[datetime.datetime]:
        return sorted(slot.start_datetime for slot in slots)

    def test_skips_a_time_the_doctor_already_holds(self, doctor, booked_at_ten):
        new = bare_schedule(doctor, datetime.time(8, 30), datetime.time(12, 0))

        created = services.generate_slots_for_schedule(new, days_ahead=2)

        assert self.starts(created) == [
            tomorrow_at(8, 30),
            tomorrow_at(9, 0),
            tomorrow_at(9, 30),
            tomorrow_at(10, 30),
            tomorrow_at(11, 0),
            tomorrow_at(11, 30),
        ]

    def test_skips_times_that_overlap_a_held_slot(self, doctor, booked_at_ten):
        """09:45 and 10:15 would overlap the 10:00–10:30 booking."""
        new = bare_schedule(doctor, datetime.time(9, 15), datetime.time(11, 15))

        created = services.generate_slots_for_schedule(new, days_ahead=2)

        assert self.starts(created) == [tomorrow_at(9, 15), tomorrow_at(10, 45)]

    def test_a_blocked_slot_does_not_hold_its_time(self, doctor, booked_at_ten):
        booked_at_ten.status = TimeSlot.Status.BLOCKED
        booked_at_ten.save(update_fields=["status", "updated_at"])
        new = bare_schedule(doctor, datetime.time(10, 0), datetime.time(11, 0))

        created = services.generate_slots_for_schedule(new, days_ahead=2)

        assert self.starts(created) == [tomorrow_at(10, 0), tomorrow_at(10, 30)]

    def test_another_doctors_slot_does_not_hold_the_time(self, doctor):
        other = bare_schedule(
            DoctorFactory(), datetime.time(9, 0), datetime.time(13, 0)
        )
        TimeSlotFactory(
            schedule=other,
            start_datetime=tomorrow_at(10, 0),
            status=TimeSlot.Status.RESERVED,
        )
        new = bare_schedule(doctor, datetime.time(10, 0), datetime.time(11, 0))

        created = services.generate_slots_for_schedule(new, days_ahead=2)

        assert self.starts(created) == [tomorrow_at(10, 0), tomorrow_at(10, 30)]

    def test_runs_two_queries(self, doctor, booked_at_ten, django_assert_num_queries):
        """One lookup of the doctor's slots and one bulk INSERT."""
        new = bare_schedule(doctor, datetime.time(8, 30), datetime.time(12, 0))

        with django_assert_num_queries(2):
            services.generate_slots_for_schedule(new, days_ahead=2)


@pytest.mark.django_db
class TestSlotGenerationTimeZone:
    """Schedules are interpreted in America/Santiago (ADR 0003).

    Chile is UTC-3 in summer (January) and UTC-4 in winter (June), so a
    09:00 local slot is stored as 12:00 or 13:00 UTC respectively.
    """

    @staticmethod
    def _wednesday_schedule():
        import datetime

        from apps.doctors.models import Schedule

        schedule = ScheduleFactory(
            day_of_week=Schedule.DayOfWeek.WEDNESDAY,
            start_time=datetime.time(9, 0),
            end_time=datetime.time(11, 0),
        )
        # Drop the slots the post_save signal created for the real "today".
        TimeSlot.objects.filter(schedule=schedule).delete()
        return schedule

    @pytest.mark.parametrize(
        ("wednesday", "utc_hour"),
        [
            pytest.param((2026, 1, 14), 12, id="summer-utc-3"),
            pytest.param((2026, 6, 17), 13, id="winter-utc-4"),
        ],
    )
    def test_nine_am_schedule_starts_at_nine_local_time(self, wednesday, utc_hour):
        import datetime
        from unittest.mock import patch

        from django.utils import timezone

        schedule = self._wednesday_schedule()
        local_date = datetime.date(*wednesday)

        with patch.object(timezone, "localdate", return_value=local_date):
            slots = services.generate_slots_for_schedule(schedule, days_ahead=1)

        first = min(slots, key=lambda slot: slot.start_datetime)
        assert first.start_datetime == datetime.datetime(
            *wednesday, utc_hour, 0, tzinfo=datetime.timezone.utc
        )
        assert timezone.localtime(first.start_datetime).time() == datetime.time(9, 0)
        last = max(slots, key=lambda slot: slot.end_datetime)
        assert timezone.localtime(last.end_datetime).time() == datetime.time(11, 0)

    def test_today_is_the_chilean_calendar_date(self):
        """02:00 UTC on Thursday is still Wednesday 23:00 in Chile (UTC-3)."""
        import datetime
        from unittest.mock import patch

        from django.utils import timezone

        schedule = self._wednesday_schedule()
        thursday_2am_utc = datetime.datetime(
            2026, 1, 15, 2, 0, tzinfo=datetime.timezone.utc
        )

        with patch.object(timezone, "now", return_value=thursday_2am_utc):
            slots = services.generate_slots_for_schedule(schedule, days_ahead=1)

        assert slots, "In Chile it is still Wednesday, so Wednesday slots are due"
        local_dates = {timezone.localtime(slot.start_datetime).date() for slot in slots}
        assert local_dates == {datetime.date(2026, 1, 14)}


# ---------------------------------------------------------------------------
# create_appointment
# ---------------------------------------------------------------------------


class TestCreateAppointment:
    """Atomically creates an appointment and reserves the slot."""

    def test_creates_appointment_and_reserves_slot(self, db):
        """Happy path: appointment created, slot becomes RESERVED."""
        patient = PatientFactory()
        schedule = ScheduleFactory()
        slot = TimeSlotFactory(schedule=schedule, status=TimeSlot.Status.AVAILABLE)

        result = services.create_appointment(patient, slot, reason="Test")
        slot.refresh_from_db()
        assert result.patient == patient
        assert result.doctor == schedule.doctor
        assert slot.status == TimeSlot.Status.RESERVED

    def test_raises_if_slot_already_reserved(self, db):
        """If slot becomes reserved between validation and creation → SlotConflict."""
        patient = PatientFactory()
        slot = TimeSlotFactory(status=TimeSlot.Status.RESERVED)

        from apps.core.exceptions import SlotConflict

        with pytest.raises(SlotConflict):
            services.create_appointment(patient, slot)

    def test_slot_freed_by_cancellation_can_be_booked_again(self, db):
        """Paso 30: the same slot, not another one at the same time."""
        slot = TimeSlotFactory(status=TimeSlot.Status.AVAILABLE)
        first = services.create_appointment(PatientFactory(), slot)
        services.cancel_appointment(first, cancelled_by=first.patient.user)
        slot.refresh_from_db()

        second = services.create_appointment(PatientFactory(), slot)

        slot.refresh_from_db()
        assert slot.status == TimeSlot.Status.RESERVED
        assert set(slot.appointments.all()) == {first, second}

    def test_insert_clash_with_an_active_appointment_raises_slot_conflict(self, db):
        """The partial unique constraint is the last guard against double-booking.

        The slot is `available` while a confirmed appointment still holds it
        (e.g. someone freed it by hand in the admin), so the atomic UPDATE
        passes and the INSERT hits the constraint: 409, never a 500.
        """
        from apps.core.exceptions import SlotConflict

        held = AppointmentFactory(status=Appointment.Status.CONFIRMED)
        slot = held.slot
        assert slot.status == TimeSlot.Status.AVAILABLE

        with pytest.raises(SlotConflict):
            services.create_appointment(PatientFactory(), slot)

        slot.refresh_from_db()
        assert slot.status == TimeSlot.Status.AVAILABLE
        assert list(slot.appointments.all()) == [held]

    def test_other_integrity_errors_are_not_masked(self, db, monkeypatch):
        """Only the one-active-appointment constraint means a slot conflict."""
        slot = TimeSlotFactory(status=TimeSlot.Status.AVAILABLE)

        def fail(**kwargs):
            raise IntegrityError("another constraint")

        monkeypatch.setattr(Appointment.objects, "create", fail)

        with pytest.raises(IntegrityError, match="another constraint"):
            services.create_appointment(PatientFactory(), slot)


# ---------------------------------------------------------------------------
# create_appointment — real concurrency (race condition)
# ---------------------------------------------------------------------------


class TestCreateAppointmentConcurrency(TransactionTestCase):
    """Proves the atomic UPDATE in create_appointment prevents double-booking.

    Requires TransactionTestCase (real commits, no test-wrapping transaction):
    with the default pytest-django `db` fixture, each test runs inside an
    outer atomic block that's rolled back at the end and never committed, so
    a second thread — running in its own DB connection — would never see the
    first thread's changes. Real concurrency can only be observed when both
    threads commit against the same physical database state, which is what
    TransactionTestCase provides.
    """

    def test_two_concurrent_bookings_only_one_succeeds(self):
        """Two threads racing for the same AVAILABLE slot: exactly one wins."""
        from apps.core.exceptions import SlotConflict

        schedule = ScheduleFactory()
        slot = TimeSlotFactory(schedule=schedule, status=TimeSlot.Status.AVAILABLE)
        patient_a = PatientFactory()
        patient_b = PatientFactory()

        barrier = threading.Barrier(2)
        results = []
        results_lock = threading.Lock()

        def attempt_booking(patient):
            try:
                # Block until both threads are ready, maximizing the chance
                # both UPDATE statements race against each other for real.
                barrier.wait(timeout=5)
                appointment = services.create_appointment(
                    patient, slot, reason="Concurrency race test"
                )
                with results_lock:
                    results.append(("success", appointment))
            except SlotConflict as exc:
                with results_lock:
                    results.append(("error", exc))
            finally:
                # Each thread opens its own DB connection (Django connections
                # are thread-local). Close it explicitly or it leaks and can
                # starve the connection pool / block teardown.
                connection.close()

        thread_a = threading.Thread(target=attempt_booking, args=(patient_a,))
        thread_b = threading.Thread(target=attempt_booking, args=(patient_b,))

        thread_a.start()
        thread_b.start()
        thread_a.join(timeout=10)
        thread_b.join(timeout=10)

        assert len(results) == 2

        successes = [r for r in results if r[0] == "success"]
        errors = [r for r in results if r[0] == "error"]

        assert (
            len(successes) == 1
        ), f"Expected exactly 1 successful booking, got {len(successes)}"
        assert len(errors) == 1, f"Expected exactly 1 SlotConflict, got {len(errors)}"
        assert isinstance(errors[0][1], SlotConflict)

        slot.refresh_from_db()
        assert slot.status == TimeSlot.Status.RESERVED

        appointments_for_slot = Appointment.objects.filter(slot=slot)
        assert appointments_for_slot.count() == 1

        winning_appointment = successes[0][1]
        assert appointments_for_slot.first().id == winning_appointment.id
