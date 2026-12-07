"""Business logic for the appointments domain.

All functions here are pure Python — no HTTP, no serializers.
ViewSets call these functions; they never touch the ORM directly.

Atomic transactions: functions that modify multiple models are wrapped
with @transaction.atomic to guarantee consistency (e.g. cancel must
update both the appointment AND the slot in one transaction).
"""

import datetime
import logging

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.db.models.functions import TruncDate
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.appointments.models import (
    ONE_ACTIVE_APPOINTMENT_PER_SLOT,
    Appointment,
    TimeSlot,
)
from apps.core.exceptions import SlotConflict
from apps.core.roles import is_admin, is_doctor, is_patient

audit_logger = logging.getLogger("medbook.audit")

# Lazy: Spanish or English on the web, always English in the API
SLOT_UNAVAILABLE_MESSAGE = _("This time slot is no longer available.")
SLOT_STARTED_MESSAGE = _("This time slot has already started.")
OVERLAPPING_APPOINTMENT_MESSAGE = _("You already have an appointment at this time.")


def _log_transition(action: str, appointment: Appointment, actor) -> None:
    """Log a clinical state transition for audit trail purposes.

    Structured message: action, appointment id, and the actor (id + email)
    who performed it. Timestamp is implicit via the log record's `created`.
    Never log sensitive fields (passwords, tokens, headers).
    """
    audit_logger.info(
        "action=%s appointment_id=%s actor_id=%s actor_email=%s",
        action,
        appointment.id,
        actor.id,
        actor.email,
    )


def _violated_constraint(exc: IntegrityError) -> str | None:
    """Name of the constraint or unique index PostgreSQL reported, if any."""
    diag = getattr(exc.__cause__, "diag", None)
    return getattr(diag, "constraint_name", None)


@transaction.atomic
def create_appointment(patient, slot: TimeSlot, reason: str = "") -> Appointment:
    """Create an appointment and atomically reserve the slot.

    Uses an atomic UPDATE on the slot to prevent race conditions: if two
    requests try to book the same slot simultaneously, only one UPDATE
    will match (status=AVAILABLE), and the other will raise SlotConflict.

    Sends a booking-received email to the patient after persisting.

    Args:
        patient: Patient instance (from request.user.patient_profile).
        slot: TimeSlot to reserve. The doctor is derived from
            slot.schedule.doctor — never passed explicitly, so the
            assigned doctor can never drift from the slot being booked.
        reason: Optional reason for the appointment.

    Returns:
        The created Appointment instance.

    Raises:
        SlotConflict: if the slot was taken between validation and creation,
            or another active appointment still holds it (the
            one-active-appointment-per-slot constraint).
    """
    updated = TimeSlot.objects.filter(
        id=slot.id, status=TimeSlot.Status.AVAILABLE
    ).update(status=TimeSlot.Status.RESERVED, updated_at=timezone.now())

    if not updated:
        raise SlotConflict()

    slot.refresh_from_db()
    try:
        appointment = Appointment.objects.create(
            patient=patient,
            doctor=slot.schedule.doctor,
            slot=slot,
            reason=reason,
        )
    except IntegrityError as exc:
        # The exception leaves this atomic block, so the slot UPDATE rolls back
        if _violated_constraint(exc) != ONE_ACTIVE_APPOINTMENT_PER_SLOT:
            raise
        raise SlotConflict() from exc

    from apps.notifications.services import send_appointment_created

    transaction.on_commit(lambda: send_appointment_created(appointment))
    return appointment


def validate_appointment_booking(patient, slot: TimeSlot) -> None:
    """Validate business rules before creating an appointment.

    Raises:
        ValidationError: if the slot is unavailable or already started, or
                         the patient already has a conflicting active
                         appointment.

    Called by: AppointmentCreateSerializer.validate()
    """
    if slot.status != TimeSlot.Status.AVAILABLE:
        raise ValidationError(SLOT_UNAVAILABLE_MESSAGE)

    if slot.start_datetime <= timezone.now():
        raise ValidationError(SLOT_STARTED_MESSAGE)

    has_conflict = Appointment.objects.filter(
        patient=patient,
        slot__start_datetime__lt=slot.end_datetime,
        slot__end_datetime__gt=slot.start_datetime,
        status__in=[Appointment.Status.PENDING, Appointment.Status.CONFIRMED],
    ).exists()

    if has_conflict:
        raise ValidationError(OVERLAPPING_APPOINTMENT_MESSAGE)


def list_time_slots():
    """Return the slots of doctors whose account is active, any status.

    For pages that look one slot up by id, like the web booking page:
    doctor, user and specialties are loaded up front.
    """
    return (
        TimeSlot.objects.filter(schedule__doctor__user__is_active=True)
        .select_related("schedule__doctor__user")
        .prefetch_related("schedule__doctor__specialties")
    )


def appointments_visible_to(user):
    """Return the appointments `user` may see: the one rule for API and web.

    Patients see theirs, doctors the ones assigned to them, admins all of
    them, anyone else none. Patient, doctor and slot come in the same query.
    """
    appointments = Appointment.objects.select_related(
        "patient__user",
        "doctor__user",
        "slot__schedule",
    )
    if is_patient(user):
        return appointments.filter(patient__user=user)
    if is_doctor(user):
        return appointments.filter(doctor__user=user)
    if is_admin(user):
        return appointments
    return appointments.none()


def list_upcoming_appointments(user):
    """Visible appointments that have not started yet, soonest first.

    Any status: a cancelled appointment stays in the list with its badge.
    """
    return (
        appointments_visible_to(user)
        .filter(slot__start_datetime__gt=timezone.now())
        .prefetch_related("doctor__specialties")
        .order_by("slot__start_datetime")
    )


def list_past_appointments(user):
    """Visible appointments that already started, latest first."""
    return (
        appointments_visible_to(user)
        .filter(slot__start_datetime__lte=timezone.now())
        .prefetch_related("doctor__specialties")
        .order_by("-slot__start_datetime")
    )


AGENDA_TIEBREAK = ("created_at", "pk")


def _agenda(user):
    """Visible appointments, each with `day`: its Chilean date (ADR 0003).

    TruncDate converts to the current time zone, America/Santiago, so the
    agenda's tabs and day groups follow the clinic's calendar, not UTC's.
    A slot keeps its cancelled appointments (ADR 0004), so the start time can
    tie: AGENDA_TIEBREAK puts the oldest booking first and keeps pages stable.
    """
    return appointments_visible_to(user).annotate(day=TruncDate("slot__start_datetime"))


def list_appointments_today(user):
    """The agenda's today tab: today's Chilean date, any status, soonest first."""
    return (
        _agenda(user)
        .filter(day=timezone.localdate())
        .order_by("slot__start_datetime", *AGENDA_TIEBREAK)
    )


def list_appointments_after_today(user):
    """The agenda's upcoming tab: from tomorrow on, soonest first."""
    return (
        _agenda(user)
        .filter(day__gt=timezone.localdate())
        .order_by("slot__start_datetime", *AGENDA_TIEBREAK)
    )


def list_appointments_before_today(user):
    """The agenda's past tab: latest day first, each day in the order it ran."""
    return (
        _agenda(user)
        .filter(day__lt=timezone.localdate())
        .order_by("-day", "slot__start_datetime", *AGENDA_TIEBREAK)
    )


@transaction.atomic
def confirm_appointment(appointment: Appointment, confirmed_by) -> Appointment:
    """Transition a PENDING appointment to CONFIRMED.

    Sends a confirmation email to the patient after persisting.

    Args:
        appointment: The Appointment instance to confirm.
        confirmed_by: User performing the action (for audit trail).

    Returns:
        The updated Appointment instance.

    Raises:
        ValueError: if the appointment is not in PENDING status.
    """
    appointment.confirm()  # raises ValueError if invalid transition
    _log_transition("confirm_appointment", appointment, confirmed_by)

    from apps.notifications.services import send_appointment_confirmed

    transaction.on_commit(lambda: send_appointment_confirmed(appointment))
    return appointment


@transaction.atomic
def cancel_appointment(appointment: Appointment, cancelled_by) -> Appointment:
    """Cancel an appointment and free the associated time slot.

    Cancellation is allowed from PENDING or CONFIRMED status.
    The slot is returned to AVAILABLE so it can be booked again, unless its
    schedule was deactivated: then it is BLOCKED, like the free slots
    deactivate_schedule blocked (Paso 41, ADR 0005).
    Sends a cancellation email to the patient after persisting.

    Args:
        appointment: The Appointment instance to cancel.
        cancelled_by: User performing the action (patient, doctor, or admin).

    Returns:
        The updated Appointment instance.

    Raises:
        ValueError: if the appointment cannot be cancelled (e.g. COMPLETED).
    """
    appointment.cancel()  # raises ValueError if invalid transition
    _log_transition("cancel_appointment", appointment, cancelled_by)

    slot = appointment.slot
    slot.status = (
        TimeSlot.Status.AVAILABLE
        if slot.schedule.is_active
        else TimeSlot.Status.BLOCKED
    )
    slot.save(update_fields=["status", "updated_at"])

    from apps.notifications.services import send_appointment_cancelled

    transaction.on_commit(lambda: send_appointment_cancelled(appointment))
    return appointment


@transaction.atomic
def complete_appointment(appointment: Appointment, completed_by) -> Appointment:
    """Transition a CONFIRMED appointment to COMPLETED.

    Args:
        appointment: The Appointment instance to complete.
        completed_by: User performing the action (for audit trail).

    Returns:
        The updated Appointment instance.

    Raises:
        ValueError: if the appointment is not CONFIRMED.
    """
    appointment.complete()  # raises ValueError if invalid transition
    _log_transition("complete_appointment", appointment, completed_by)
    return appointment


@transaction.atomic
def mark_no_show(appointment: Appointment, marked_by) -> Appointment:
    """Mark a CONFIRMED appointment as NO_SHOW when the patient doesn't attend.

    Args:
        appointment: The Appointment instance to mark.
        marked_by: User performing the action (for audit trail).

    Returns:
        The updated Appointment instance.

    Raises:
        ValueError: if the appointment is not CONFIRMED.
    """
    appointment.mark_no_show()  # raises ValueError if invalid transition
    _log_transition("mark_no_show", appointment, marked_by)
    return appointment


def generate_slots_for_schedule(schedule, days_ahead: int = 7) -> list[TimeSlot]:
    """Generate TimeSlot objects for a schedule over the next N days.

    Only creates slots for the schedule's day_of_week. Slots are created
    at intervals of doctor.consultation_duration minutes between
    schedule.start_time and schedule.end_time.

    Idempotent: slots that already exist are skipped, so running this on
    every deploy/boot (see render.yaml) never duplicates or reports phantom
    slots. A time the doctor already holds with a slot that is not blocked,
    from any of their schedules, is skipped too (Paso 41, ADR 0005), so the
    doctor is never offered twice at once. Costs two queries at most: one
    lookup and one bulk INSERT.

    Args:
        schedule: A Schedule instance with day_of_week, start_time, end_time.
        days_ahead: How many days into the future to generate slots for.

    Returns:
        List of the TimeSlot objects this call inserted (empty on a rerun).
    """
    if days_ahead <= 0:
        return []

    duration = datetime.timedelta(minutes=schedule.doctor.consultation_duration)
    if duration <= datetime.timedelta(0):
        # The walk below would never advance (Paso 42). The database refuses
        # durations under 5 minutes now; this guards an unsaved instance.
        return []
    today = timezone.localdate()
    slots_to_create = []

    for offset in range(days_ahead):
        candidate_date = today + datetime.timedelta(days=offset)
        # Skip days that don't match the schedule's weekday
        if candidate_date.weekday() != schedule.day_of_week:
            continue

        # Walk through the schedule window in consultation_duration steps.
        # Schedule times are local clinic time (TIME_ZONE, ADR 0003).
        current = timezone.make_aware(
            datetime.datetime.combine(candidate_date, schedule.start_time)
        )
        end_of_day = timezone.make_aware(
            datetime.datetime.combine(candidate_date, schedule.end_time)
        )

        while current + duration <= end_of_day:
            slots_to_create.append(
                TimeSlot(
                    schedule=schedule,
                    start_datetime=current,
                    end_datetime=current + duration,
                    status=TimeSlot.Status.AVAILABLE,
                )
            )
            current += duration

    if not slots_to_create:
        return []

    # One lookup finds every slot that already holds a candidate's time:
    # - any slot of this schedule, blocked or not. bulk_create(
    #   ignore_conflicts=True) returns every object it receives, inserted or
    #   not, so existing slots are dropped first: the return value must list
    #   only what this call actually created;
    # - any slot of the doctor that is not blocked, from any schedule.
    #   Replacing 09:00–13:00 (booked at 10:00) with 09:00–12:00 would
    #   otherwise open a second 10:00 slot.
    held = list(
        TimeSlot.objects.filter(
            Q(schedule=schedule) | ~Q(status=TimeSlot.Status.BLOCKED),
            schedule__doctor_id=schedule.doctor_id,
            start_datetime__lt=slots_to_create[-1].end_datetime,
            end_datetime__gt=slots_to_create[0].start_datetime,
        ).values_list("start_datetime", "end_datetime")
    )
    new_slots = [
        slot
        for slot in slots_to_create
        if not any(
            start < slot.end_datetime and end > slot.start_datetime
            for start, end in held
        )
    ]

    # ignore_conflicts still guards the race where a concurrent run inserts
    # the same slot between the lookup above and this INSERT.
    TimeSlot.objects.bulk_create(new_slots, ignore_conflicts=True)
    return new_slots
