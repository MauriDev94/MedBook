"""Serializers for the doctors app."""

from rest_framework import serializers

from apps.core.utils import get_display_name
from apps.doctors.models import Doctor, Schedule, Specialty
from apps.doctors.services import validate_schedule


class SpecialtySerializer(serializers.ModelSerializer):
    class Meta:
        model = Specialty
        fields = ["id", "name", "slug"]


class DoctorListSerializer(serializers.ModelSerializer):
    """Lightweight serializer for list views — avoids heavy joins."""

    full_name = serializers.SerializerMethodField()
    specialties_count = serializers.SerializerMethodField()

    class Meta:
        model = Doctor
        fields = ["id", "full_name", "consultation_duration", "specialties_count"]

    def get_full_name(self, obj) -> str:
        return get_display_name(obj.user)

    def get_specialties_count(self, obj) -> int:
        # Uses prefetch_related cache when available — no extra query
        return obj.specialties.count()


class DoctorDetailSerializer(serializers.ModelSerializer):
    """Full representation for retrieve views."""

    full_name = serializers.SerializerMethodField()
    email = serializers.EmailField(source="user.email", read_only=True)
    specialties = SpecialtySerializer(many=True, read_only=True)

    class Meta:
        model = Doctor
        fields = [
            "id",
            "full_name",
            "email",
            "license_number",
            "bio",
            "consultation_duration",
            "specialties",
            "created_at",
        ]

    def get_full_name(self, obj) -> str:
        return get_display_name(obj.user)


class ScheduleSerializer(serializers.ModelSerializer):
    """Full schedule representation — used for list and retrieve."""

    doctor_name = serializers.SerializerMethodField()
    day_of_week_display = serializers.CharField(
        source="get_day_of_week_display", read_only=True
    )

    class Meta:
        model = Schedule
        fields = [
            "id",
            "doctor_name",
            "day_of_week",
            "day_of_week_display",
            "start_time",
            "end_time",
            "is_active",
            "created_at",
        ]
        read_only_fields = ["id", "doctor_name", "day_of_week_display", "created_at"]

    def get_doctor_name(self, obj) -> str:
        return get_display_name(obj.doctor.user)


class ScheduleCreateSerializer(serializers.ModelSerializer):
    """Write serializer — used for create (schedules are never edited).

    Doctor is excluded: it is assigned automatically from request.user
    in perform_create(), so it cannot be overridden via the API body.
    `is_active` is read-only: a schedule is created active and DELETE
    deactivates it.
    """

    class Meta:
        model = Schedule
        fields = ["id", "day_of_week", "start_time", "end_time", "is_active"]
        # Paso 41: only DELETE deactivates, because it also blocks the free
        # slots. A schedule created inactive used to open bookable slots.
        read_only_fields = ["id", "is_active"]

    def validate(self, data):
        # The doctor comes from the view's context, never from request.user.
        # Raises Django's ValidationError, which DRF keys by field.
        validate_schedule(
            self.context["doctor"],
            data["day_of_week"],
            data["start_time"],
            data["end_time"],
        )
        return data
