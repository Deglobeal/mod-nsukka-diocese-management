from django.db import migrations


def ensure_nsukka_diocese(apps, schema_editor):
    Diocese = apps.get_model("organizations", "Diocese")
    dioceses = Diocese.objects.using(schema_editor.connection.alias)

    canonical = dioceses.filter(code="036").first()
    if canonical:
        if canonical.name != "Nsukka Diocese":
            raise RuntimeError(
                "Diocese code '036' is assigned to an unexpected Diocese: "
                f"{canonical.name!r}. Resolve the data conflict before retrying."
            )
        return

    if dioceses.exists():
        raise RuntimeError(
            "Cannot provision Nsukka Diocese because other Diocese records "
            "already exist. Resolve the data conflict before retrying."
        )

    dioceses.create(name="Nsukka Diocese", code="036", is_active=True)


class Migration(migrations.Migration):
    dependencies = [
        ("organizations", "0010_only_nsukka_diocese"),
    ]

    operations = [
        migrations.RunPython(
            ensure_nsukka_diocese,
            reverse_code=migrations.RunPython.noop,
        ),
    ]
