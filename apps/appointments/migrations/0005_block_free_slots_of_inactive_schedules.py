from django.db import migrations
from django.utils import timezone


def block_free_slots_of_inactive_schedules(apps, schema_editor):
    """Block the free future slots of schedules that are already inactive.

    Until Paso 41, DELETE /api/v1/schedules/<id>/ only set is_active=False,
    so the slots the schedule had generated stayed bookable. From now on
    deactivate_schedule blocks them (ADR 0005); this does the same for the
    schedules deactivated before. Reserved and past slots stay as they are.
    """
    TimeSlot = apps.get_model("appointments", "TimeSlot")
    now = timezone.now()
    TimeSlot.objects.filter(
        schedule__is_active=False,
        status="available",
        start_datetime__gt=now,
    ).update(status="blocked", updated_at=now)


class Migration(migrations.Migration):
    dependencies = [
        ("appointments", "0004_medical_note_protect"),
    ]

    operations = [
        # Reverse is a no-op: the slots belong to inactive schedules, which
        # must not offer them again.
        migrations.RunPython(
            block_free_slots_of_inactive_schedules, migrations.RunPython.noop
        ),
    ]
