from django.db import migrations, models


OLD_COMMANDER_ID = "MODCHAIRMAN/036/00002"
NEW_COMMANDER_ID = "MODCOMMANDER/036/000001"
OLD_CHAPLAIN_ID = "MODCHAPLAIN/036/00001"
NEW_CHAPLAIN_ID = "MODCHAPLAIN/036/000002"


def _change_reserved_offices(apps, schema_editor, *, reverse=False):
    ReservedOffice = apps.get_model("identity_cards", "ReservedOffice")
    db = schema_editor.connection.alias
    diocese = apps.get_model("organizations", "Diocese").objects.using(db).get(
        code="036"
    )
    commander_from, commander_to = (
        (NEW_COMMANDER_ID, OLD_COMMANDER_ID)
        if reverse
        else (OLD_COMMANDER_ID, NEW_COMMANDER_ID)
    )
    chaplain_from, chaplain_to = (
        (NEW_CHAPLAIN_ID, OLD_CHAPLAIN_ID)
        if reverse
        else (OLD_CHAPLAIN_ID, NEW_CHAPLAIN_ID)
    )
    commander_type_from, commander_type_to = (
        ("diocesan_commander", "diocesan_chairman")
        if reverse
        else ("diocesan_chairman", "diocesan_commander")
    )
    commander_name_from, commander_name_to = (
        ("Diocesan Commander", "Diocesan Chairman")
        if reverse
        else ("Diocesan Chairman", "Diocesan Commander")
    )

    commander = ReservedOffice.objects.using(db).filter(
        diocese_id=diocese.pk,
        office_type=commander_type_from,
        official_identifier=commander_from,
    ).first()
    chaplain = ReservedOffice.objects.using(db).filter(
        diocese_id=diocese.pk,
        office_type="chief_chaplain",
        official_identifier=chaplain_from,
    ).first()

    for identifier, office in ((commander_to, commander), (chaplain_to, chaplain)):
        collisions = ReservedOffice.objects.using(db).filter(
            official_identifier=identifier
        )
        if office:
            collisions = collisions.exclude(pk=office.pk)
        if collisions.exists():
            raise RuntimeError(
                f"Reserved office migration collision for {identifier}. "
                "Resolve the conflicting reserved identity before migrating."
            )

    if commander:
        type_collisions = ReservedOffice.objects.using(db).filter(
            diocese_id=diocese.pk,
            office_type=commander_type_to,
        ).exclude(pk=commander.pk)
        if type_collisions.exists():
            raise RuntimeError(
                "A Commander reserved office already exists for Nsukka Diocese. "
                "Resolve the duplicate before migrating."
            )
        commander.office_type = commander_type_to
        commander.name = commander_name_to
        commander.official_identifier = commander_to
        commander.save(update_fields=("office_type", "name", "official_identifier"))

    if chaplain:
        chaplain.official_identifier = chaplain_to
        chaplain.save(update_fields=("official_identifier",))


def forwards(apps, schema_editor):
    _change_reserved_offices(apps, schema_editor)


def backwards(apps, schema_editor):
    _change_reserved_offices(apps, schema_editor, reverse=True)


class Migration(migrations.Migration):
    dependencies = [("identity_cards", "0016_membershipcard_expires_at_and_more")]

    operations = [
        migrations.RunPython(forwards, backwards),
        migrations.AlterField(
            model_name="reservedoffice",
            name="office_type",
            field=models.CharField(
                choices=[
                    ("chief_chaplain", "Diocesan Chief Chaplain"),
                    ("diocesan_commander", "Diocesan Commander"),
                    ("chief_patron", "Chief Patron"),
                ],
                max_length=30,
            ),
        ),
    ]
