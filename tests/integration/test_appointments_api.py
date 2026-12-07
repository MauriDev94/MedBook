"""Integration tests for the appointments API.

Tests the full HTTP stack: URL → ViewSet → Serializer → Service → DB.
Uses APIClient with force_authenticate — no JWT overhead needed here.

Coverage targets:
  apps/appointments/views.py      ≥ 80%
  apps/appointments/serializers.py ≥ 80%
  apps/appointments/services.py   ≥ 90%
  apps/core/permissions.py        = 100%
"""

import datetime

import pytest
from django.core import mail
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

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


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def patient_user(db):
    return UserFactory(role=Role.PATIENT)


@pytest.fixture
def doctor_user(db):
    return UserFactory(role=Role.DOCTOR)


@pytest.fixture
def admin_user(db):
    return UserFactory(role=Role.ADMIN, is_staff=True)


@pytest.fixture
def patient(db, patient_user):
    return PatientFactory(user=patient_user)


@pytest.fixture
def doctor(db, doctor_user):
    return DoctorFactory(user=doctor_user)


@pytest.fixture
def available_slot(db, doctor):
    """A future available slot linked to the test doctor."""
    schedule = ScheduleFactory(doctor=doctor)
    # Use a slot from the signal-generated ones, or create directly. On a
    # Monday the signal also creates today's slots that already started,
    # which cannot be booked.
    slot = TimeSlot.objects.filter(
        schedule=schedule,
        status=TimeSlot.Status.AVAILABLE,
        start_datetime__gt=timezone.now(),
    ).first()
    if not slot:
        slot = TimeSlotFactory(schedule=schedule, status=TimeSlot.Status.AVAILABLE)
    return slot


@pytest.fixture
def auth_client_patient(patient_user, patient):
    client = APIClient()
    client.force_authenticate(user=patient_user)
    return client


@pytest.fixture
def auth_client_doctor(doctor_user, doctor):
    client = APIClient()
    client.force_authenticate(user=doctor_user)
    return client


@pytest.fixture
def auth_client_admin(admin_user):
    client = APIClient()
    client.force_authenticate(user=admin_user)
    return client


def started_appointment(patient, doctor, **kwargs):
    """An appointment whose slot started five minutes ago (Paso 35)."""
    slot = TimeSlotFactory(
        schedule=ScheduleFactory(doctor=doctor),
        start_datetime=timezone.now() - datetime.timedelta(minutes=5),
        status=TimeSlot.Status.RESERVED,
    )
    return AppointmentFactory(patient=patient, doctor=doctor, slot=slot, **kwargs)


# ---------------------------------------------------------------------------
# TestAppointmentCreate
# ---------------------------------------------------------------------------


class TestAppointmentCreate:
    """POST /api/appointments/ — booking a new appointment."""

    url = "/api/v1/appointments/"

    def test_patient_can_book_available_slot(
        self, auth_client_patient, available_slot, patient
    ):
        """Happy path: patient books an available slot → 201 with full detail."""
        response = auth_client_patient.post(
            self.url,
            {"slot": str(available_slot.id), "reason": "Annual checkup"},
            format="json",
        )
        assert response.status_code == status.HTTP_201_CREATED
        assert Appointment.objects.filter(patient=patient).exists()

        appt = Appointment.objects.get(patient=patient)
        assert response.data["id"] == str(appt.id)
        assert response.data["status"] == Appointment.Status.PENDING
        assert response.data["reason"] == "Annual checkup"
        assert "can_cancel" in response.data
        assert response.data["can_cancel"] is True
        assert isinstance(response.data["slot"], dict)
        assert response.data["slot"]["id"] == str(available_slot.id)
        assert "start_datetime" in response.data["slot"]

    def test_booking_reserves_the_slot(
        self, auth_client_patient, available_slot, patient
    ):
        """Creating an appointment marks the slot as RESERVED."""
        auth_client_patient.post(
            self.url,
            {"slot": str(available_slot.id)},
            format="json",
        )
        available_slot.refresh_from_db()
        assert available_slot.status == TimeSlot.Status.RESERVED

    def test_unauthenticated_request_returns_401(self, db, available_slot):
        """Anonymous requests are rejected with 401."""
        client = APIClient()
        response = client.post(
            self.url,
            {"slot": str(available_slot.id)},
            format="json",
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_slot_of_a_deactivated_doctor_returns_400(
        self, auth_client_patient, available_slot, doctor_user, patient
    ):
        """The API books like the web: only with active doctors (Paso 50).

        The slot field only finds slots of active doctors, so this one is
        answered like an id that does not exist, and the slot stays free.
        """
        doctor_user.is_active = False
        doctor_user.save()

        response = auth_client_patient.post(
            self.url, {"slot": str(available_slot.id)}, format="json"
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "slot" in response.data["field_errors"]
        assert not Appointment.objects.filter(patient=patient).exists()
        available_slot.refresh_from_db()
        assert available_slot.status == TimeSlot.Status.AVAILABLE

    def test_doctor_cannot_book_appointment(self, auth_client_doctor, available_slot):
        """Doctor role cannot create appointments — 403."""
        response = auth_client_doctor.post(
            self.url,
            {"slot": str(available_slot.id)},
            format="json",
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_reserved_slot_returns_400(self, auth_client_patient, available_slot):
        """Trying to book a reserved slot → 400."""
        available_slot.status = TimeSlot.Status.RESERVED
        available_slot.save(update_fields=["status", "updated_at"])

        response = auth_client_patient.post(
            self.url,
            {"slot": str(available_slot.id)},
            format="json",
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_slot_freed_by_cancellation_can_be_booked_again(
        self, auth_client_patient, available_slot
    ):
        """Paso 30: the same slot, not another one at the same time."""
        booking = {"slot": str(available_slot.id)}
        first = auth_client_patient.post(self.url, booking, format="json")
        auth_client_patient.post(f"/api/v1/appointments/{first.data['id']}/cancel/")

        second = auth_client_patient.post(self.url, booking, format="json")

        assert second.status_code == status.HTTP_201_CREATED
        assert Appointment.objects.filter(slot=available_slot).count() == 2

    def test_slot_that_already_started_returns_400(self, auth_client_patient, doctor):
        schedule = ScheduleFactory(doctor=doctor)
        started = TimeSlotFactory(
            schedule=schedule,
            start_datetime=timezone.now() - datetime.timedelta(minutes=5),
        )

        response = auth_client_patient.post(
            self.url, {"slot": str(started.id)}, format="json"
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert not Appointment.objects.filter(slot=started).exists()

    def test_real_slot_race_returns_409(
        self, auth_client_patient, available_slot, monkeypatch
    ):
        """The atomic-UPDATE race losing inside create_appointment() → 409.

        Distinct from test_reserved_slot_returns_400: that case is caught by
        the serializer's pre-check (validate_appointment_booking, still 400).
        This test simulates a slot taken by someone else *after* the
        serializer's pre-check passes but *before* the service's atomic
        UPDATE runs — the real concurrency window — by monkeypatching the
        pre-check to a no-op while the slot is already RESERVED, so the
        request reaches create_appointment()'s atomic UPDATE and loses it
        for real.
        """
        from apps.appointments import services

        available_slot.status = TimeSlot.Status.RESERVED
        available_slot.save(update_fields=["status", "updated_at"])

        monkeypatch.setattr(
            services, "validate_appointment_booking", lambda **kwargs: None
        )

        response = auth_client_patient.post(
            self.url,
            {"slot": str(available_slot.id)},
            format="json",
        )
        assert response.status_code == status.HTTP_409_CONFLICT
        assert response.data["code"] == "slot_conflict"

    def test_overlapping_appointment_returns_400(
        self, auth_client_patient, patient, available_slot
    ):
        """Patient with existing appointment at same time → 400.

        Creates a second slot at the SAME datetime on a DIFFERENT schedule to
        avoid UniqueViolation on (schedule, start_datetime). The overlap check
        is on datetime range, not on schedule.
        """
        # Create a pending appointment occupying available_slot
        AppointmentFactory(
            patient=patient,
            status=Appointment.Status.PENDING,
            slot=available_slot,
        )
        # Build a second slot at the same datetime on a fresh schedule
        other_schedule = ScheduleFactory()
        # Use any signal-generated slot that matches the datetime, or create directly
        overlapping = TimeSlot.objects.filter(
            schedule=other_schedule,
            start_datetime=available_slot.start_datetime,
            status=TimeSlot.Status.AVAILABLE,
        ).first()
        if overlapping is None:
            # Signal didn't generate for this weekday — create directly
            overlapping = TimeSlotFactory(
                schedule=other_schedule,
                start_datetime=available_slot.start_datetime,
                end_datetime=available_slot.end_datetime,
                status=TimeSlot.Status.AVAILABLE,
            )
        response = auth_client_patient.post(
            self.url,
            {"slot": str(overlapping.id)},
            format="json",
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST


# ---------------------------------------------------------------------------
# TestAppointmentList
# ---------------------------------------------------------------------------


class TestAppointmentList:
    """GET /api/appointments/ — listing appointments."""

    url = "/api/v1/appointments/"

    def test_patient_sees_only_own_appointments(
        self, db, auth_client_patient, patient, doctor
    ):
        """Patient only sees their own appointments — not others'."""
        own = AppointmentFactory(patient=patient, doctor=doctor)
        other_patient = PatientFactory()
        AppointmentFactory(patient=other_patient, doctor=doctor)

        response = auth_client_patient.get(self.url)

        assert response.status_code == status.HTTP_200_OK
        # Response is paginated: {"count": N, "results": [...]}
        results = response.data["results"]
        ids = [item["id"] for item in results]
        assert str(own.id) in ids
        assert len(ids) == 1

    def test_doctor_sees_only_own_appointments(
        self, db, auth_client_doctor, patient, doctor
    ):
        """Doctor only sees appointments assigned to them."""
        own = AppointmentFactory(patient=patient, doctor=doctor)
        other_doctor = DoctorFactory()
        AppointmentFactory(patient=patient, doctor=other_doctor)

        response = auth_client_doctor.get(self.url)

        assert response.status_code == status.HTTP_200_OK
        results = response.data["results"]
        ids = [item["id"] for item in results]
        assert str(own.id) in ids
        assert len(ids) == 1

    def test_admin_sees_all_appointments(self, db, auth_client_admin, patient, doctor):
        """Admin sees all appointments across all users."""
        AppointmentFactory(patient=patient, doctor=doctor)
        AppointmentFactory(patient=patient, doctor=doctor)

        response = auth_client_admin.get(self.url)

        assert response.status_code == status.HTTP_200_OK
        assert response.data["count"] == 2

    def test_unauthenticated_returns_401(self, db):
        """Anonymous requests are rejected."""
        client = APIClient()
        response = client.get(self.url)
        assert response.status_code == status.HTTP_401_UNAUTHORIZED


# ---------------------------------------------------------------------------
# TestAppointmentActions (state transitions)
# ---------------------------------------------------------------------------


class TestAppointmentActions:
    """POST /api/appointments/{id}/confirm|cancel|complete|no-show/"""

    def test_doctor_can_confirm_own_appointment(
        self, db, auth_client_doctor, patient, doctor
    ):
        """Doctor confirms a pending appointment → 200, status=confirmed."""
        appt = AppointmentFactory(
            patient=patient,
            doctor=doctor,
            status=Appointment.Status.PENDING,
        )
        response = auth_client_doctor.post(f"/api/v1/appointments/{appt.id}/confirm/")
        assert response.status_code == status.HTTP_200_OK
        appt.refresh_from_db()
        assert appt.status == Appointment.Status.CONFIRMED

    def test_patient_cannot_confirm_appointment(
        self, db, auth_client_patient, patient, doctor
    ):
        """Patient cannot confirm — 403."""
        appt = AppointmentFactory(
            patient=patient,
            doctor=doctor,
            status=Appointment.Status.PENDING,
        )
        response = auth_client_patient.post(f"/api/v1/appointments/{appt.id}/confirm/")
        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_patient_can_cancel_own_appointment(
        self, db, auth_client_patient, patient, doctor
    ):
        """Patient cancels their own pending appointment → 200."""
        appt = AppointmentFactory(
            patient=patient,
            doctor=doctor,
            status=Appointment.Status.PENDING,
        )
        response = auth_client_patient.post(f"/api/v1/appointments/{appt.id}/cancel/")
        assert response.status_code == status.HTTP_200_OK
        appt.refresh_from_db()
        assert appt.status == Appointment.Status.CANCELLED

    def test_cancel_frees_slot(self, db, auth_client_patient, patient, doctor):
        """Cancelling an appointment returns the slot to AVAILABLE."""
        slot = TimeSlotFactory(status=TimeSlot.Status.RESERVED)
        appt = AppointmentFactory(
            patient=patient,
            doctor=doctor,
            slot=slot,
            status=Appointment.Status.PENDING,
        )
        auth_client_patient.post(f"/api/v1/appointments/{appt.id}/cancel/")
        slot.refresh_from_db()
        assert slot.status == TimeSlot.Status.AVAILABLE

    def test_admin_can_cancel_any_appointment(
        self, db, auth_client_admin, patient, doctor, django_capture_on_commit_callbacks
    ):
        """Appointments are never deleted: an admin fixes a mistake by cancelling.

        Same service as the patient and the doctor, so the slot is freed and
        the patient gets the cancellation email (Paso 49).
        """
        slot = TimeSlotFactory(status=TimeSlot.Status.RESERVED)
        appt = AppointmentFactory(
            patient=patient,
            doctor=doctor,
            slot=slot,
            status=Appointment.Status.CONFIRMED,
        )

        with django_capture_on_commit_callbacks(execute=True):
            response = auth_client_admin.post(f"/api/v1/appointments/{appt.id}/cancel/")

        assert response.status_code == status.HTTP_200_OK
        appt.refresh_from_db()
        slot.refresh_from_db()
        assert appt.status == Appointment.Status.CANCELLED
        assert slot.status == TimeSlot.Status.AVAILABLE
        assert len(mail.outbox) == 1

    def test_doctor_can_cancel_own_appointment(
        self, db, auth_client_doctor, patient, doctor
    ):
        """The assigned doctor can also cancel the appointment → 200."""
        appt = AppointmentFactory(
            patient=patient,
            doctor=doctor,
            status=Appointment.Status.CONFIRMED,
        )
        response = auth_client_doctor.post(f"/api/v1/appointments/{appt.id}/cancel/")
        assert response.status_code == status.HTTP_200_OK
        appt.refresh_from_db()
        assert appt.status == Appointment.Status.CANCELLED

    @pytest.mark.parametrize(
        "client", ["auth_client_patient", "auth_client_doctor", "auth_client_admin"]
    )
    def test_nobody_cancels_an_appointment_that_started(
        self, request, client, patient, doctor
    ):
        """A started appointment ends with complete or no-show instead (Paso 35)."""
        appt = started_appointment(patient, doctor, status=Appointment.Status.CONFIRMED)

        response = request.getfixturevalue(client).post(
            f"/api/v1/appointments/{appt.id}/cancel/"
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert response.data == {
            "detail": "Cannot cancel an appointment that has already started.",
            "code": "validation_error",
        }
        appt.refresh_from_db()
        appt.slot.refresh_from_db()
        assert appt.status == Appointment.Status.CONFIRMED
        assert appt.slot.status == TimeSlot.Status.RESERVED

    def test_doctor_closes_a_started_appointment_with_no_show(
        self, db, auth_client_doctor, patient, doctor
    ):
        """What the doctor does instead of cancelling a past appointment."""
        appt = started_appointment(patient, doctor, status=Appointment.Status.CONFIRMED)

        response = auth_client_doctor.post(f"/api/v1/appointments/{appt.id}/no-show/")

        assert response.status_code == status.HTTP_200_OK
        appt.refresh_from_db()
        assert appt.status == Appointment.Status.NO_SHOW

    def test_doctor_can_complete_confirmed_appointment(
        self, db, auth_client_doctor, patient, doctor
    ):
        """Doctor completes a confirmed appointment → 200."""
        appt = AppointmentFactory(
            patient=patient,
            doctor=doctor,
            status=Appointment.Status.CONFIRMED,
        )
        response = auth_client_doctor.post(f"/api/v1/appointments/{appt.id}/complete/")
        assert response.status_code == status.HTTP_200_OK
        appt.refresh_from_db()
        assert appt.status == Appointment.Status.COMPLETED

    def test_complete_pending_returns_400(
        self, db, auth_client_doctor, patient, doctor
    ):
        """Completing a pending appointment → 400 (invalid transition)."""
        appt = AppointmentFactory(
            patient=patient,
            doctor=doctor,
            status=Appointment.Status.PENDING,
        )
        response = auth_client_doctor.post(f"/api/v1/appointments/{appt.id}/complete/")
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_doctor_can_mark_no_show(self, db, auth_client_doctor, patient, doctor):
        """Doctor marks confirmed appointment as no-show → 200."""
        appt = AppointmentFactory(
            patient=patient,
            doctor=doctor,
            status=Appointment.Status.CONFIRMED,
        )
        response = auth_client_doctor.post(f"/api/v1/appointments/{appt.id}/no-show/")
        assert response.status_code == status.HTTP_200_OK
        appt.refresh_from_db()
        assert appt.status == Appointment.Status.NO_SHOW

    def test_other_doctor_cannot_confirm_appointment(
        self, db, doctor_user, patient, doctor
    ):
        """A different doctor cannot confirm another doctor's appointment.

        Returns 404 (not 403) — the queryset filters by doctor__user so the
        appointment is invisible to other doctors. This prevents object
        enumeration: a 403 would reveal the object exists.
        """
        appt = AppointmentFactory(
            patient=patient,
            doctor=doctor,
            status=Appointment.Status.PENDING,
        )
        other_doctor = DoctorFactory()
        client = APIClient()
        client.force_authenticate(user=other_doctor.user)

        response = client.post(f"/api/v1/appointments/{appt.id}/confirm/")
        assert response.status_code == status.HTTP_404_NOT_FOUND


# ---------------------------------------------------------------------------
# TestDoctorAvailableSlots
# ---------------------------------------------------------------------------


def tomorrows_schedule(doctor):
    """A schedule on tomorrow's weekday, so every slot it gets is in the future.

    ScheduleFactory defaults to Monday, and its signal only covers the next
    7 days: on a Monday evening all of those slots have already started,
    and the API leaves started slots out (Paso 30).
    """
    tomorrow = timezone.localdate() + datetime.timedelta(days=1)
    return ScheduleFactory(doctor=doctor, day_of_week=tomorrow.weekday())


class TestDoctorAvailableSlots:
    """GET /api/doctors/{id}/available-slots/"""

    def test_returns_available_slots_for_doctor(self, db, auth_client_patient, doctor):
        """Authenticated user can list available slots for a doctor."""
        schedule = tomorrows_schedule(doctor)
        # The signal generates four weeks (Paso 42); the endpoint shows the
        # next 7 days by default, which hold only tomorrow's slots.
        tomorrow = timezone.localdate() + datetime.timedelta(days=1)
        slots_count = TimeSlot.objects.filter(
            schedule=schedule,
            status=TimeSlot.Status.AVAILABLE,
            start_datetime__date=tomorrow,
        ).count()
        assert slots_count > 0

        response = auth_client_patient.get(
            f"/api/v1/doctors/{doctor.id}/available-slots/"
        )
        assert response.status_code == status.HTTP_200_OK
        assert len(response.data) == slots_count

    def test_reserved_slots_are_excluded(self, db, auth_client_patient, doctor):
        """Reserved slots do not appear in available-slots response."""
        schedule = tomorrows_schedule(doctor)
        slot = TimeSlot.objects.filter(
            schedule=schedule, status=TimeSlot.Status.AVAILABLE
        ).first()
        slot.status = TimeSlot.Status.RESERVED
        slot.save(update_fields=["status", "updated_at"])

        response = auth_client_patient.get(
            f"/api/v1/doctors/{doctor.id}/available-slots/"
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.data
        assert str(slot.id) not in {item["id"] for item in response.data}
        for item in response.data:
            assert item["status"] == TimeSlot.Status.AVAILABLE

    def test_unauthenticated_returns_401(self, db, doctor):
        """Anonymous requests to available-slots → 401."""
        client = APIClient()
        response = client.get(f"/api/v1/doctors/{doctor.id}/available-slots/")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_deactivated_doctor_returns_404(self, db, auth_client_patient, doctor):
        """A doctor whose account is deactivated has no slots to offer (Paso 50)."""
        tomorrows_schedule(doctor)
        doctor.user.is_active = False
        doctor.user.save()

        response = auth_client_patient.get(
            f"/api/v1/doctors/{doctor.id}/available-slots/"
        )

        assert response.status_code == status.HTTP_404_NOT_FOUND

    def test_non_integer_days_returns_400(self, db, auth_client_patient, doctor):
        """A non-integer ?days= value must return 400, not crash with 500."""
        response = auth_client_patient.get(
            f"/api/v1/doctors/{doctor.id}/available-slots/?days=abc"
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert response.data["code"] == "validation_error"


# ---------------------------------------------------------------------------
# TestDoctorList
# ---------------------------------------------------------------------------


class TestDoctorList:
    """GET /api/doctors/ — listing doctors."""

    url = "/api/v1/doctors/"

    def test_authenticated_user_can_list_doctors(self, db, auth_client_patient, doctor):
        """Any authenticated user can list doctors."""
        response = auth_client_patient.get(self.url)
        assert response.status_code == status.HTTP_200_OK
        assert response.data["count"] >= 1

    def test_list_returns_expected_fields(self, db, auth_client_patient, doctor):
        """List response contains full_name, consultation_duration, specialties_count."""
        response = auth_client_patient.get(self.url)
        assert response.status_code == status.HTTP_200_OK
        # Response is paginated: {"count": N, "results": [...]}
        first = response.data["results"][0]
        assert "full_name" in first
        assert "consultation_duration" in first
        assert "specialties_count" in first

    def test_deactivated_doctors_are_left_out(self, db, auth_client_patient, doctor):
        """The same doctors as the web catalog: active accounts only (Paso 50)."""
        inactive = DoctorFactory(user__is_active=False)

        response = auth_client_patient.get(f"{self.url}?page_size=50")

        ids = {item["id"] for item in response.data["results"]}
        assert str(doctor.id) in ids
        assert str(inactive.id) not in ids

    def test_default_order_is_the_web_catalog_order(self, db, auth_client_patient):
        """Last name, then first name: two Sotos come back in a stable order."""
        carla = DoctorFactory(user__first_name="Carla", user__last_name="Soto")
        ana = DoctorFactory(user__first_name="Ana", user__last_name="Soto")
        alvarez = DoctorFactory(user__first_name="Zoe", user__last_name="Alvarez")

        response = auth_client_patient.get(f"{self.url}?page_size=50")

        ids = [item["id"] for item in response.data["results"]]
        assert ids == [str(alvarez.id), str(ana.id), str(carla.id)]

    def test_specialties_count_has_no_n_plus_1(self, db, auth_client_patient):
        """specialties_count must NOT add one query per doctor (N+1 guard).

        Honest measurement: count the real queries when listing 2 doctors,
        then 4 doctors. If specialties_count uses .count() it fires one extra
        COUNT per doctor → query total grows with N → assertion fails.
        With len(prefetch_cache) the total is constant.
        """
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        from tests.factories import DoctorFactory, SpecialtyFactory

        specialties = [SpecialtyFactory() for _ in range(3)]

        DoctorFactory(specialties=specialties)
        DoctorFactory(specialties=specialties)
        with CaptureQueriesContext(connection) as ctx_two:
            auth_client_patient.get(f"{self.url}?page_size=50")

        DoctorFactory(specialties=specialties)
        DoctorFactory(specialties=specialties)
        with CaptureQueriesContext(connection) as ctx_four:
            auth_client_patient.get(f"{self.url}?page_size=50")

        # Query count must be independent of the number of doctors listed.
        assert len(ctx_two.captured_queries) == len(ctx_four.captured_queries), (
            f"N+1 detected: 2 doctors → {len(ctx_two.captured_queries)} queries, "
            f"4 doctors → {len(ctx_four.captured_queries)} queries"
        )


# ---------------------------------------------------------------------------
# TestAppointmentRetrieve (GET /api/appointments/{id}/)
# ---------------------------------------------------------------------------


class TestAppointmentRetrieve:
    """GET /api/appointments/{id}/ — retrieve single appointment."""

    def test_patient_can_retrieve_own_appointment(
        self, db, auth_client_patient, patient, doctor
    ):
        """Patient retrieves their own appointment → 200 with full detail."""
        appt = AppointmentFactory(patient=patient, doctor=doctor)
        response = auth_client_patient.get(f"/api/v1/appointments/{appt.id}/")
        assert response.status_code == status.HTTP_200_OK
        assert response.data["id"] == str(appt.id)
        assert "can_cancel" in response.data
        assert "slot" in response.data

    def test_can_cancel_is_false_once_the_appointment_started(
        self, db, auth_client_patient, patient, doctor
    ):
        """The flag matches what the cancel action accepts (Paso 35)."""
        appt = started_appointment(patient, doctor)

        response = auth_client_patient.get(f"/api/v1/appointments/{appt.id}/")

        assert response.data["status"] == Appointment.Status.PENDING
        assert response.data["can_cancel"] is False

    def test_patient_cannot_retrieve_other_patients_appointment(
        self, db, auth_client_patient, doctor
    ):
        """Patient cannot retrieve another patient's appointment → 404."""
        other_patient = PatientFactory()
        appt = AppointmentFactory(patient=other_patient, doctor=doctor)
        response = auth_client_patient.get(f"/api/v1/appointments/{appt.id}/")
        assert response.status_code == status.HTTP_404_NOT_FOUND

    def test_nonexistent_id_returns_404(self, db, auth_client_patient):
        """Non-existent appointment ID returns 404."""
        import uuid

        response = auth_client_patient.get(f"/api/v1/appointments/{uuid.uuid4()}/")
        assert response.status_code == status.HTTP_404_NOT_FOUND

    def test_unauthenticated_returns_401(self, db, patient, doctor):
        """Unauthenticated request → 401."""
        appt = AppointmentFactory(patient=patient, doctor=doctor)
        client = APIClient()
        response = client.get(f"/api/v1/appointments/{appt.id}/")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED


# ---------------------------------------------------------------------------
# TestAppointmentUpdate (PATCH /api/appointments/{id}/)
# ---------------------------------------------------------------------------


class TestAppointmentUpdate:
    """PATCH /api/appointments/{id}/ — update reason."""

    def test_patient_can_update_reason(self, db, auth_client_patient, patient, doctor):
        """Patient updates the reason of their appointment → 200."""
        appt = AppointmentFactory(patient=patient, doctor=doctor, reason="Old reason")
        response = auth_client_patient.patch(
            f"/api/v1/appointments/{appt.id}/",
            {"reason": "New reason"},
            format="json",
        )
        assert response.status_code == status.HTTP_200_OK
        appt.refresh_from_db()
        assert appt.reason == "New reason"

    def test_unauthenticated_returns_401(self, db, patient, doctor):
        """Unauthenticated PATCH → 401."""
        appt = AppointmentFactory(patient=patient, doctor=doctor)
        client = APIClient()
        response = client.patch(
            f"/api/v1/appointments/{appt.id}/",
            {"reason": "X"},
            format="json",
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED


# ---------------------------------------------------------------------------
# TestAppointmentDelete (DELETE /api/appointments/{id}/)
# ---------------------------------------------------------------------------


class TestAppointmentDelete:
    """DELETE /api/v1/appointments/{id}/ — appointments are never deleted (Paso 49).

    A hard delete left the slot reserved by nobody and took the medical notes
    with it. A mistaken appointment is cancelled instead.
    """

    @pytest.mark.parametrize(
        "client", ["auth_client_patient", "auth_client_doctor", "auth_client_admin"]
    )
    def test_delete_is_not_allowed(self, request, client, patient, doctor):
        """405 for every role, and the appointment stays."""
        appt = AppointmentFactory(patient=patient, doctor=doctor)

        response = request.getfixturevalue(client).delete(
            f"/api/v1/appointments/{appt.id}/"
        )

        assert response.status_code == status.HTTP_405_METHOD_NOT_ALLOWED
        assert Appointment.objects.filter(pk=appt.pk).exists()


# ---------------------------------------------------------------------------
# TestDoctorDetail (GET /api/doctors/{id}/)
# ---------------------------------------------------------------------------


class TestDoctorDetail:
    """GET /api/doctors/{id}/ — retrieve doctor with full detail."""

    def test_returns_doctor_detail_with_specialties(
        self, db, auth_client_patient, doctor
    ):
        """Detail response includes specialties, email, bio fields."""
        response = auth_client_patient.get(f"/api/v1/doctors/{doctor.id}/")
        assert response.status_code == status.HTTP_200_OK
        assert response.data["id"] == str(doctor.id)
        assert "specialties" in response.data
        assert "email" in response.data
        assert "license_number" in response.data

    def test_deactivated_doctor_returns_404(self, db, auth_client_patient):
        """Like the web's doctor page: a deactivated account is not found (Paso 50)."""
        inactive = DoctorFactory(user__is_active=False)

        response = auth_client_patient.get(f"/api/v1/doctors/{inactive.id}/")

        assert response.status_code == status.HTTP_404_NOT_FOUND

    def test_nonexistent_doctor_returns_404(self, db, auth_client_patient):
        """Non-existent doctor ID → 404."""
        import uuid

        response = auth_client_patient.get(f"/api/v1/doctors/{uuid.uuid4()}/")
        assert response.status_code == status.HTTP_404_NOT_FOUND

    def test_unauthenticated_returns_401(self, db, doctor):
        """Unauthenticated request → 401."""
        client = APIClient()
        response = client.get(f"/api/v1/doctors/{doctor.id}/")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
