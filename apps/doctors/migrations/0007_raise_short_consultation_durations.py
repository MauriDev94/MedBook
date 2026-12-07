from django.db import migrations
from django.utils import timezone

# Copied, not imported: a migration must not change when the model does.
MIN_CONSULTATION_MINUTES = 5


def raise_short_consultation_durations(apps, schema_editor):
    """Raise consultation durations under 5 minutes to 5 (Paso 42).

    The next migration adds a CHECK of at least 5 minutes, and Postgres
    verifies it against the existing rows, so one shorter duration would
    abort the deploy. With 0 or less, slot generation never ended.
    """
    Doctor = apps.get_model("doctors", "Doctor")
    Doctor.objects.filter(consultation_duration__lt=MIN_CONSULTATION_MINUTES).update(
        consultation_duration=MIN_CONSULTATION_MINUTES, updated_at=timezone.now()
    )


class Migration(migrations.Migration):
    dependencies = [
        ("doctors", "0006_demo_doctors_title"),
    ]

    operations = [
        # Reverse is a no-op: the old durations were invalid.
        migrations.RunPython(
            raise_short_consultation_durations, migrations.RunPython.noop
        ),
    ]
