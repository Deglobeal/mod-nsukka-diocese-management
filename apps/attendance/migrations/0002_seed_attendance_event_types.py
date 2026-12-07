from django.db import migrations


DEFAULT_TYPES = (
    ("Meeting", "meeting", False),
    ("Camping", "camping", True),
    ("Burial Ceremony", "burial-ceremony", False),
    ("Wake Keeping", "wake-keeping", False),
    ("Conference", "conference", False),
    ("Training", "training", False),
    ("Ceremony", "ceremony", False),
    ("Parade and Drill", "parade-and-drill", False),
    ("Outreach Programme", "outreach-programme", False),
    ("Fundraising Programme", "fundraising-programme", False),
    ("Other Activity", "other-activity", False),
)


def seed_event_types(apps, schema_editor):
    EventType = apps.get_model("attendance", "AttendanceEventType")
    manager = EventType.objects.using(schema_editor.connection.alias)
    for name, slug, supports_camping in DEFAULT_TYPES:
        manager.get_or_create(
            diocese_id=None,
            slug=slug,
            defaults={
                "name": name,
                "description": "Built-in attendance activity type.",
                "supports_camping": supports_camping,
                "is_system": True,
                "is_active": True,
            },
        )


def remove_event_types(apps, schema_editor):
    EventType = apps.get_model("attendance", "AttendanceEventType")
    EventType.objects.using(schema_editor.connection.alias).filter(
        diocese_id__isnull=True, is_system=True, slug__in=[slug for _, slug, _ in DEFAULT_TYPES],
    ).delete()


class Migration(migrations.Migration):
    dependencies = [("attendance", "0001_initial")]
    operations = [migrations.RunPython(seed_event_types, remove_event_types)]
