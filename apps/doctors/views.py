"""ViewSets for the doctors app.

Each ViewSet handles HTTP concerns only: auth, permissions, serialization,
and response codes. No ORM calls or business logic lives here.
"""

from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import filters, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.appointments.serializers import TimeSlotSerializer
from apps.core.permissions import IsDoctor
from apps.core.roles import is_admin, is_doctor
from apps.doctors.filters import DoctorFilter, ScheduleFilter
from apps.doctors.models import Schedule, Specialty
from apps.doctors.serializers import (
    DoctorDetailSerializer,
    DoctorListSerializer,
    ScheduleCreateSerializer,
    ScheduleSerializer,
    SpecialtySerializer,
)
from apps.doctors.services import (
    create_schedule,
    deactivate_schedule,
    get_available_slots,
    list_doctors,
)


class DoctorViewSet(viewsets.ReadOnlyModelViewSet):
    """Read-only doctor profiles.

    Doctors are created via admin — not via API.
    Filtering, searching and ordering are supported.
    """

    permission_classes = [IsAuthenticated]
    filter_backends = [
        DjangoFilterBackend,
        filters.SearchFilter,
        filters.OrderingFilter,
    ]
    filterset_class = DoctorFilter
    search_fields = ["user__first_name", "user__last_name", "user__email"]
    ordering_fields = ["user__last_name", "consultation_duration"]

    def get_queryset(self):
        # The web catalog's selector (Paso 50): only doctors whose account is
        # active, so a deactivated one is a 404 here too and offers no slots.
        # Its order (last name, first name) is the default; ?ordering= wins.
        return list_doctors()

    def get_serializer_class(self):
        if self.action == "list":
            return DoctorListSerializer
        return DoctorDetailSerializer

    @extend_schema(
        summary="List available time slots for a doctor",
        parameters=[
            OpenApiParameter(
                "days", int, description="Days ahead to look (1–365, default 7)"
            )
        ],
        responses=TimeSlotSerializer(many=True),
        tags=["doctors"],
    )
    @action(detail=True, methods=["get"], url_path="available-slots")
    def available_slots(self, request, pk=None):
        """Return available time slots for this doctor.

        Query params:
            days (int): days ahead to look (1–365, default 7)
        """
        doctor = self.get_object()
        days_ahead = self._parse_days(request.query_params.get("days", 7))
        slots = get_available_slots(doctor, days_ahead=days_ahead)
        return Response(TimeSlotSerializer(slots, many=True).data)

    @staticmethod
    def _parse_days(raw) -> int:
        """Parse the ?days= query param, returning 400 on non-integer input.

        Range clamping (1–365) is handled by the service; this only guards
        the int() conversion so bad input returns 400 instead of crashing 500.
        """
        try:
            return int(raw)
        except (TypeError, ValueError):
            raise ValidationError({"days": "Must be an integer."})


class ScheduleViewSet(viewsets.ModelViewSet):
    """CRUD for doctor schedules.

    Doctors manage their own schedules only. Admins can manage all.
    Patients see an empty queryset (404 on any access attempt).

    DELETE deactivates the schedule: it is never physically removed, so
    slot history is preserved, and its free future slots are blocked.
    `is_active` is read-only: a schedule is created active and only DELETE
    deactivates it. Schedules are never edited (no PUT or PATCH): to change
    the hours, deactivate the schedule and create another one. A new
    schedule must not overlap another active one on the same day.
    """

    # Paso 42, ADR 0005: a PATCH of the hours left the old slots bookable.
    http_method_names = ["get", "post", "delete", "head", "options"]
    permission_classes = [IsAuthenticated]
    filterset_class = ScheduleFilter

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Schedule.objects.none()
        user = self.request.user
        qs = Schedule.objects.select_related("doctor__user").order_by(
            "doctor", "day_of_week", "start_time"
        )
        if is_admin(user):
            return qs
        if is_doctor(user):
            return qs.filter(doctor__user=user)
        return qs.none()

    def get_permissions(self):
        if self.action == "create":
            return [IsAuthenticated(), IsDoctor()]
        return [IsAuthenticated()]

    def get_serializer_class(self):
        if self.action == "create":
            return ScheduleCreateSerializer
        return ScheduleSerializer

    def get_serializer_context(self):
        context = super().get_serializer_context()
        # IsDoctor already guards create; the check keeps schema generation,
        # which has no doctor, from failing.
        if self.action == "create" and is_doctor(self.request.user):
            context["doctor"] = self.request.user.doctor_profile
        return context

    def perform_create(self, serializer):
        serializer.instance = create_schedule(
            self.request.user.doctor_profile, **serializer.validated_data
        )

    def perform_destroy(self, instance):
        # Paso 41, ADR 0005: deactivating also blocks the free future slots.
        deactivate_schedule(instance, deactivated_by=self.request.user)


class SpecialtyViewSet(viewsets.ReadOnlyModelViewSet):
    """Read-only specialties — created via data migration, not API."""

    queryset = Specialty.objects.all()
    serializer_class = SpecialtySerializer
    permission_classes = [IsAuthenticated]
