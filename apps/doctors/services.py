"""Business logic for the doctors app."""

import datetime
import logging
from dataclasses import dataclass

from django.contrib.auth.hashers import UNUSABLE_PASSWORD_PREFIX
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.appointments.models import TimeSlot
from apps.doctors.demo import DEMO_DOCTORS, DemoDoctor
from apps.doctors.models import Doctor, Schedule, Specialty
from apps.users.models import Role, User

# Weeks of availability a patient can browse on the web, counting the current one
BOOKING_WEEKS_AHEAD = 4

audit_logger = logging.getLogger("medbook.audit")

SCHEDULE_ENDS_BEFORE_START_MESSAGE = _("The schedule must end after it starts.")
SCHEDULE_OVERLAP_MESSAGE = _(
    "It overlaps your schedule from %(start)s to %(end)s on the same day."
)


def get_available_slots(doctor, days_ahead: int = 7):
    """Return available TimeSlots for a doctor over the next N days.

    Slots that already started are left out, even when they are today's.

    Args:
        doctor: Doctor instance.
        days_ahead: Number of days ahead to look (clamped to 1–365).

    Returns:
        QuerySet of available TimeSlot objects ordered by start_datetime.
    """
    days_ahead = min(max(days_ahead, 1), 365)
    today = timezone.localdate()
    end_date = today + datetime.timedelta(days=days_ahead)

    return (
        TimeSlot.objects.filter(
            schedule__doctor=doctor,
            status=TimeSlot.Status.AVAILABLE,
            start_datetime__gt=timezone.now(),
            start_datetime__date__gte=today,
            start_datetime__date__lte=end_date,
        )
        .select_related("schedule__doctor")
        .order_by("start_datetime")
    )


def list_doctors(specialty_slug: str | None = None):
    """Return the doctors whose account is active, ordered by last name.

    Users and specialties are loaded up front, so listing them causes no
    N+1. An empty or missing slug means no specialty filter.
    """
    doctors = (
        Doctor.objects.filter(user__is_active=True)
        .select_related("user")
        .prefetch_related("specialties")
        .order_by("user__last_name", "user__first_name", "pk")
    )
    if specialty_slug:
        doctors = doctors.filter(specialties__slug=specialty_slug)
    return doctors


def list_demo_doctors():
    """The demo doctors a visitor may log in as from the login page (ADR 0005).

    Matched by license number and email against apps.doctors.demo, and only
    while the account is an active doctor without staff rights and without a
    usable password, as seed_demo creates it: the demo login must never open
    a session for a real doctor (even one given a DEMO- license by mistake),
    an admin or a patient. Same order and prefetching as list_doctors().
    """
    return list_doctors().filter(
        license_number__in=[demo.license_number for demo in DEMO_DOCTORS],
        user__email__in=[demo.email for demo in DEMO_DOCTORS],
        user__password__startswith=UNUSABLE_PASSWORD_PREFIX,
        user__role=Role.DOCTOR,
        user__is_staff=False,
        user__is_superuser=False,
    )


def list_specialties():
    """Return every specialty ordered by name."""
    return Specialty.objects.order_by("name")


@dataclass(frozen=True)
class SlotWeek:
    """Seven days of a doctor's available slots, grouped by Chilean date.

    `index` 0 is the week that starts today. `days` holds only the dates
    that have slots, as (date, slots) pairs in chronological order.
    """

    index: int
    start: datetime.date
    days: list[tuple[datetime.date, list[TimeSlot]]]

    @property
    def end(self) -> datetime.date:
        """The last day of the week (inclusive)."""
        return self.start + datetime.timedelta(days=6)

    @property
    def slot_count(self) -> int:
        return sum(len(slots) for _, slots in self.days)

    @property
    def has_previous(self) -> bool:
        return self.index > 0

    @property
    def has_next(self) -> bool:
        return self.index < BOOKING_WEEKS_AHEAD - 1

    @property
    def previous_index(self) -> int:
        return self.index - 1

    @property
    def next_index(self) -> int:
        return self.index + 1


def week_of(day: datetime.date) -> int:
    """Index of the booking week that holds `day` (0 = the week starting today).

    Clamped to 0..BOOKING_WEEKS_AHEAD - 1, like get_available_slots_week.
    """
    weeks = (day - timezone.localdate()).days // 7
    return min(max(weeks, 0), BOOKING_WEEKS_AHEAD - 1)


def get_available_slots_week(doctor, week: int = 0) -> SlotWeek:
    """Return one week of a doctor's bookable slots.

    Week 0 is today plus the next six days, week 1 the seven days after
    that, and so on; `week` is clamped to 0..BOOKING_WEEKS_AHEAD - 1. Only
    available slots that have not started yet are included. The `__date`
    lookups compare Chilean dates (TIME_ZONE, ADR 0003).
    """
    week = min(max(week, 0), BOOKING_WEEKS_AHEAD - 1)
    start = timezone.localdate() + datetime.timedelta(weeks=week)
    slots = TimeSlot.objects.filter(
        schedule__doctor=doctor,
        status=TimeSlot.Status.AVAILABLE,
        start_datetime__gt=timezone.now(),
        start_datetime__date__gte=start,
        start_datetime__date__lt=start + datetime.timedelta(days=7),
    ).order_by("start_datetime")

    days: dict[datetime.date, list[TimeSlot]] = {}
    for slot in slots:
        days.setdefault(timezone.localdate(slot.start_datetime), []).append(slot)
    return SlotWeek(index=week, start=start, days=list(days.items()))


def validate_schedule(
    doctor: Doctor,
    day_of_week: int,
    start_time: datetime.time,
    end_time: datetime.time,
) -> None:
    """Check a new schedule against the rules of ADR 0005 (Paso 42).

    It must end after it starts and must not overlap another active schedule
    of the same doctor on the same day; touching one (13:00–15:00 after
    09:00–13:00) is fine. Raises a ValidationError keyed by field.
    """
    if start_time >= end_time:
        raise ValidationError(
            {
                "end_time": ValidationError(
                    SCHEDULE_ENDS_BEFORE_START_MESSAGE, code="invalid"
                )
            }
        )
    overlap = (
        Schedule.objects.filter(doctor=doctor, day_of_week=day_of_week, is_active=True)
        .filter(Q(start_time__lt=end_time) & Q(end_time__gt=start_time))
        .order_by("start_time")
        .first()
    )
    if overlap is not None:
        raise ValidationError(
            {
                "start_time": ValidationError(
                    SCHEDULE_OVERLAP_MESSAGE,
                    code="overlap",
                    params={
                        "start": f"{overlap.start_time:%H:%M}",
                        "end": f"{overlap.end_time:%H:%M}",
                    },
                )
            }
        )


@transaction.atomic
def create_schedule(
    doctor: Doctor,
    day_of_week: int,
    start_time: datetime.time,
    end_time: datetime.time,
) -> Schedule:
    """Validate and create an active schedule; its signal generates the slots.

    The API calls it, and the doctor panel will (Paso 47).
    """
    validate_schedule(doctor, day_of_week, start_time, end_time)
    return Schedule.objects.create(
        doctor=doctor,
        day_of_week=day_of_week,
        start_time=start_time,
        end_time=end_time,
    )


@transaction.atomic
def deactivate_schedule(schedule: Schedule, deactivated_by) -> int:
    """Deactivate a schedule and block its free future slots (ADR 0005).

    One UPDATE turns the schedule's available slots that have not started
    into blocked ones, so they leave every listing and cannot be booked.
    Reserved slots are left alone and their appointments go ahead; if one is
    cancelled later, cancel_appointment blocks its slot too. Returns how many
    slots were blocked.
    """
    now = timezone.now()
    schedule.is_active = False
    schedule.save(update_fields=["is_active", "updated_at"])
    blocked = TimeSlot.objects.filter(
        schedule=schedule,
        status=TimeSlot.Status.AVAILABLE,
        start_datetime__gt=now,
    ).update(status=TimeSlot.Status.BLOCKED, updated_at=now)
    audit_logger.info(
        "action=deactivate_schedule schedule_id=%s blocked_slots=%s "
        "actor_id=%s actor_email=%s",
        schedule.id,
        blocked,
        deactivated_by.id,
        deactivated_by.email,
    )
    return blocked


@transaction.atomic
def seed_demo_doctors() -> list[Doctor]:
    """Create the demo doctors (apps.doctors.demo) that do not exist yet.

    A demo doctor already exists when its email (in any case) or its
    license number is taken. Existing rows are never changed, so every run
    leaves the same state and edits made in the admin stay. Returns only
    the doctors this call created.
    """
    created = []
    for demo in DEMO_DOCTORS:
        taken = (
            User.objects.filter(email__iexact=demo.email).exists()
            or Doctor.objects.filter(license_number=demo.license_number).exists()
        )
        if not taken:
            created.append(create_demo_doctor(demo))
    return created


def create_demo_doctor(demo: DemoDoctor) -> Doctor:
    """One demo doctor with its specialties and weekly schedules.

    No password: create_user() stores an unusable one, so demo doctors
    cannot log in. Each new Schedule fires the signal that generates its
    first week of slots.
    """
    user = User.objects.create_user(
        email=demo.email,
        first_name=demo.first_name,
        last_name=demo.last_name,
        role=Role.DOCTOR,
    )
    doctor = Doctor.objects.create(
        user=user,
        license_number=demo.license_number,
        title=demo.title,
        bio=demo.bio,
        consultation_duration=demo.consultation_duration,
    )
    doctor.specialties.set(Specialty.objects.filter(slug__in=demo.specialty_slugs))
    for day, start, end in demo.hours:
        Schedule.objects.create(
            doctor=doctor, day_of_week=day, start_time=start, end_time=end
        )
    return doctor
