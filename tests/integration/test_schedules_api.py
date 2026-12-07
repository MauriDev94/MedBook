"""Integration tests for ScheduleViewSet.

Covers:
- GET  /api/schedules/          → list (doctor = own; admin = all; patient = empty)
- POST /api/schedules/          → create (doctor only; doctor auto-assigned)
- GET  /api/schedules/{id}/     → retrieve
- PATCH/PUT /api/schedules/{id}/ → 405: schedules are never edited
- DELETE /api/schedules/{id}/   → soft delete (is_active=False)
"""

import datetime

import pytest
from django.utils import timezone
from rest_framework import status

from apps.appointments.models import Appointment, TimeSlot
from apps.doctors.models import Schedule
from tests.factories import (
    AppointmentFactory,
    DoctorFactory,
    PatientFactory,
    ScheduleFactory,
    UserFactory,
)


def tomorrow() -> datetime.date:
    """A schedule on tomorrow's weekday only gets slots that have not started."""
    return timezone.localdate() + datetime.timedelta(days=1)


@pytest.mark.django_db
class TestScheduleList:
    """GET /api/schedules/ — list schedules."""

    def test_doctor_sees_only_own_schedules(self, api_client):
        doctor_a = DoctorFactory()
        doctor_b = DoctorFactory()
        ScheduleFactory(doctor=doctor_a)
        ScheduleFactory(doctor=doctor_b)

        api_client.force_authenticate(user=doctor_a.user)
        response = api_client.get("/api/v1/schedules/")

        assert response.status_code == status.HTTP_200_OK
        ids = [s["id"] for s in response.data["results"]]
        assert all(Schedule.objects.get(id=sid).doctor == doctor_a for sid in ids)
        assert len(ids) == 1

    def test_admin_sees_all_schedules(self, api_client):
        admin = UserFactory(role="admin")
        ScheduleFactory()
        ScheduleFactory()

        api_client.force_authenticate(user=admin)
        response = api_client.get("/api/v1/schedules/")

        assert response.status_code == status.HTTP_200_OK
        assert response.data["count"] == 2

    def test_patient_sees_empty_list(self, api_client):
        patient = PatientFactory()
        ScheduleFactory()

        api_client.force_authenticate(user=patient.user)
        response = api_client.get("/api/v1/schedules/")

        assert response.status_code == status.HTTP_200_OK
        assert response.data["count"] == 0

    def test_unauthenticated_returns_401(self, api_client):
        response = api_client.get("/api/v1/schedules/")

        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_response_has_expected_fields(self, api_client):
        doctor = DoctorFactory()
        ScheduleFactory(doctor=doctor)

        api_client.force_authenticate(user=doctor.user)
        response = api_client.get("/api/v1/schedules/")

        assert response.status_code == status.HTTP_200_OK
        schedule = response.data["results"][0]
        for field in [
            "id",
            "day_of_week",
            "day_of_week_display",
            "start_time",
            "end_time",
            "is_active",
        ]:
            assert field in schedule, f"Missing field: {field}"


@pytest.mark.django_db
class TestScheduleCreate:
    """POST /api/schedules/ — create schedule (doctor only)."""

    def test_doctor_creates_schedule(self, api_client):
        doctor = DoctorFactory()
        api_client.force_authenticate(user=doctor.user)

        response = api_client.post(
            "/api/v1/schedules/",
            {"day_of_week": 1, "start_time": "09:00", "end_time": "17:00"},
            format="json",
        )

        assert response.status_code == status.HTTP_201_CREATED
        assert Schedule.objects.filter(doctor=doctor, day_of_week=1).exists()

    def test_doctor_auto_assigned_from_request_user(self, api_client):
        doctor = DoctorFactory()
        other_doctor = DoctorFactory()
        api_client.force_authenticate(user=doctor.user)

        response = api_client.post(
            "/api/v1/schedules/",
            {
                "day_of_week": 2,
                "start_time": "08:00",
                "end_time": "14:00",
                "doctor": str(other_doctor.id),  # should be ignored
            },
            format="json",
        )

        assert response.status_code == status.HTTP_201_CREATED
        schedule = Schedule.objects.get(id=response.data["id"])
        assert schedule.doctor == doctor

    def test_patient_cannot_create_schedule(self, api_client):
        patient = PatientFactory()
        api_client.force_authenticate(user=patient.user)

        response = api_client.post(
            "/api/v1/schedules/",
            {"day_of_week": 0, "start_time": "09:00", "end_time": "17:00"},
            format="json",
        )

        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_invalid_time_range_returns_400(self, api_client):
        doctor = DoctorFactory()
        api_client.force_authenticate(user=doctor.user)

        response = api_client.post(
            "/api/v1/schedules/",
            {"day_of_week": 0, "start_time": "17:00", "end_time": "09:00"},
            format="json",
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_equal_times_returns_400(self, api_client):
        doctor = DoctorFactory()
        api_client.force_authenticate(user=doctor.user)

        response = api_client.post(
            "/api/v1/schedules/",
            {"day_of_week": 0, "start_time": "09:00", "end_time": "09:00"},
            format="json",
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_is_active_is_ignored_on_create(self, api_client):
        """A schedule is created active and deactivated with DELETE (Paso 41).

        A schedule created inactive used to open bookable slots anyway.
        """
        doctor = DoctorFactory()
        api_client.force_authenticate(user=doctor.user)

        response = api_client.post(
            "/api/v1/schedules/",
            {
                "day_of_week": tomorrow().weekday(),
                "start_time": "09:00",
                "end_time": "11:00",
                "is_active": False,
            },
            format="json",
        )

        assert response.status_code == status.HTTP_201_CREATED
        assert response.data["is_active"] is True
        schedule = Schedule.objects.get(id=response.data["id"])
        assert schedule.is_active is True
        assert TimeSlot.objects.filter(schedule=schedule).exists()

    def test_end_before_start_is_an_end_time_error(self, api_client):
        doctor = DoctorFactory()
        api_client.force_authenticate(user=doctor.user)

        response = api_client.post(
            "/api/v1/schedules/",
            {"day_of_week": 0, "start_time": "17:00", "end_time": "09:00"},
            format="json",
        )

        assert "end_time" in response.data["field_errors"]

    def test_overlapping_schedule_returns_400(self, api_client):
        """Paso 42: 10:00–12:00 inside 09:00–13:00 on the same day."""
        schedule = ScheduleFactory(
            day_of_week=0, start_time=datetime.time(9, 0), end_time=datetime.time(13, 0)
        )
        api_client.force_authenticate(user=schedule.doctor.user)

        response = api_client.post(
            "/api/v1/schedules/",
            {"day_of_week": 0, "start_time": "10:00", "end_time": "12:00"},
            format="json",
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "start_time" in response.data["field_errors"]
        assert Schedule.objects.filter(doctor=schedule.doctor).count() == 1

    def test_contiguous_schedule_is_accepted(self, api_client):
        schedule = ScheduleFactory(
            day_of_week=0, start_time=datetime.time(9, 0), end_time=datetime.time(13, 0)
        )
        api_client.force_authenticate(user=schedule.doctor.user)

        response = api_client.post(
            "/api/v1/schedules/",
            {"day_of_week": 0, "start_time": "13:00", "end_time": "15:00"},
            format="json",
        )

        assert response.status_code == status.HTTP_201_CREATED

    def test_deactivate_and_recreate_with_the_same_start(self, api_client):
        """Paso 42: the unique start time only binds active schedules."""
        schedule = ScheduleFactory(
            day_of_week=0, start_time=datetime.time(9, 0), end_time=datetime.time(13, 0)
        )
        api_client.force_authenticate(user=schedule.doctor.user)

        api_client.delete(f"/api/v1/schedules/{schedule.id}/")
        response = api_client.post(
            "/api/v1/schedules/",
            {"day_of_week": 0, "start_time": "09:00", "end_time": "12:00"},
            format="json",
        )

        assert response.status_code == status.HTTP_201_CREATED

    def test_unauthenticated_returns_401(self, api_client):
        response = api_client.post(
            "/api/v1/schedules/",
            {"day_of_week": 0, "start_time": "09:00", "end_time": "17:00"},
            format="json",
        )

        assert response.status_code == status.HTTP_401_UNAUTHORIZED


@pytest.mark.django_db
class TestScheduleRetrieve:
    """GET /api/schedules/{id}/ — retrieve single schedule."""

    def test_doctor_retrieves_own_schedule(self, api_client):
        doctor = DoctorFactory()
        schedule = ScheduleFactory(doctor=doctor)

        api_client.force_authenticate(user=doctor.user)
        response = api_client.get(f"/api/v1/schedules/{schedule.id}/")

        assert response.status_code == status.HTTP_200_OK
        assert str(response.data["id"]) == str(schedule.id)

    def test_doctor_cannot_retrieve_other_doctors_schedule(self, api_client):
        doctor_a = DoctorFactory()
        doctor_b = DoctorFactory()
        schedule_b = ScheduleFactory(doctor=doctor_b)

        api_client.force_authenticate(user=doctor_a.user)
        response = api_client.get(f"/api/v1/schedules/{schedule_b.id}/")

        assert response.status_code == status.HTTP_404_NOT_FOUND

    def test_admin_retrieves_any_schedule(self, api_client):
        admin = UserFactory(role="admin")
        schedule = ScheduleFactory()

        api_client.force_authenticate(user=admin)
        response = api_client.get(f"/api/v1/schedules/{schedule.id}/")

        assert response.status_code == status.HTTP_200_OK


@pytest.mark.django_db
class TestScheduleUpdate:
    """Schedules are created or deactivated, never edited (Paso 42, ADR 0005).

    A PATCH of the hours left the old slots bookable and the new hours
    without slots; changing hours means DELETE and a new POST.
    """

    @pytest.mark.parametrize("method", ["patch", "put"])
    @pytest.mark.parametrize("role", ["doctor", "admin"])
    def test_editing_is_not_allowed(self, api_client, method, role):
        schedule = ScheduleFactory(start_time=datetime.time(9, 0))
        user = schedule.doctor.user if role == "doctor" else UserFactory(role="admin")

        api_client.force_authenticate(user=user)
        response = getattr(api_client, method)(
            f"/api/v1/schedules/{schedule.id}/",
            {"start_time": "10:00", "is_active": False},
            format="json",
        )

        assert response.status_code == status.HTTP_405_METHOD_NOT_ALLOWED
        schedule.refresh_from_db()
        assert schedule.start_time == datetime.time(9, 0)
        assert schedule.is_active is True


@pytest.mark.django_db
class TestScheduleDelete:
    """DELETE /api/schedules/{id}/ — soft delete."""

    def test_delete_soft_deletes_schedule(self, api_client):
        doctor = DoctorFactory()
        schedule = ScheduleFactory(doctor=doctor)

        api_client.force_authenticate(user=doctor.user)
        response = api_client.delete(f"/api/v1/schedules/{schedule.id}/")

        assert response.status_code == status.HTTP_204_NO_CONTENT
        schedule.refresh_from_db()
        assert schedule.is_active is False

    def test_delete_does_not_remove_from_db(self, api_client):
        doctor = DoctorFactory()
        schedule = ScheduleFactory(doctor=doctor)
        schedule_id = schedule.id

        api_client.force_authenticate(user=doctor.user)
        api_client.delete(f"/api/v1/schedules/{schedule.id}/")

        assert Schedule.objects.filter(id=schedule_id).exists()

    def test_doctor_cannot_delete_other_doctors_schedule(self, api_client):
        doctor_a = DoctorFactory()
        doctor_b = DoctorFactory()
        schedule_b = ScheduleFactory(doctor=doctor_b)

        api_client.force_authenticate(user=doctor_a.user)
        response = api_client.delete(f"/api/v1/schedules/{schedule_b.id}/")

        assert response.status_code == status.HTTP_404_NOT_FOUND

    def test_admin_can_delete_any_schedule(self, api_client):
        admin = UserFactory(role="admin")
        schedule = ScheduleFactory()

        api_client.force_authenticate(user=admin)
        response = api_client.delete(f"/api/v1/schedules/{schedule.id}/")

        assert response.status_code == status.HTTP_204_NO_CONTENT
        schedule.refresh_from_db()
        assert schedule.is_active is False

    def test_patient_cannot_delete_schedule(self, api_client):
        patient = PatientFactory()
        schedule = ScheduleFactory()

        api_client.force_authenticate(user=patient.user)
        response = api_client.delete(f"/api/v1/schedules/{schedule.id}/")

        assert response.status_code == status.HTTP_404_NOT_FOUND

    def test_delete_takes_the_free_slots_off_the_api(self, api_client):
        """Its free slots are no longer listed nor bookable (Paso 41)."""
        doctor = DoctorFactory()
        schedule = ScheduleFactory(doctor=doctor, day_of_week=tomorrow().weekday())
        free = TimeSlot.objects.filter(
            schedule=schedule, start_datetime__gt=timezone.now()
        ).first()
        patient = PatientFactory()

        api_client.force_authenticate(user=doctor.user)
        api_client.delete(f"/api/v1/schedules/{schedule.id}/")
        api_client.force_authenticate(user=patient.user)
        listed = api_client.get(f"/api/v1/doctors/{doctor.id}/available-slots/")
        booking = api_client.post(
            "/api/v1/appointments/", {"slot": str(free.id)}, format="json"
        )

        assert listed.data == []
        assert booking.status_code == status.HTTP_400_BAD_REQUEST
        free.refresh_from_db()
        assert free.status == TimeSlot.Status.BLOCKED

    def test_delete_keeps_booked_appointments(self, api_client):
        doctor = DoctorFactory()
        schedule = ScheduleFactory(doctor=doctor, day_of_week=tomorrow().weekday())
        slot = TimeSlot.objects.filter(
            schedule=schedule, start_datetime__gt=timezone.now()
        ).first()
        slot.status = TimeSlot.Status.RESERVED
        slot.save(update_fields=["status", "updated_at"])
        appointment = AppointmentFactory(slot=slot, doctor=doctor)

        api_client.force_authenticate(user=doctor.user)
        api_client.delete(f"/api/v1/schedules/{schedule.id}/")

        slot.refresh_from_db()
        appointment.refresh_from_db()
        assert slot.status == TimeSlot.Status.RESERVED
        assert appointment.status == Appointment.Status.PENDING
