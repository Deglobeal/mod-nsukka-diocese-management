from django.core.exceptions import ValidationError
from django.db import transaction

from apps.account_system.models import OfficeDefinition, OrganizationalUnit


OFFICE_LEVEL_TO_UNIT_TYPE = {
    OfficeDefinition.OrganizationalLevel.DIOCESAN:
        OrganizationalUnit.UnitType.DIOCESE,
    OfficeDefinition.OrganizationalLevel.DEANERY:
        OrganizationalUnit.UnitType.DEANERY,
    OfficeDefinition.OrganizationalLevel.PARISH:
        OrganizationalUnit.UnitType.PARISH,
}

REQUIRED_PARENT_TYPE = {
    OrganizationalUnit.UnitType.DEANERY:
        OrganizationalUnit.UnitType.DIOCESE,
    OrganizationalUnit.UnitType.PARISH:
        OrganizationalUnit.UnitType.DEANERY,
}


def validate_organizational_unit(unit_type, parent=None, instance=None):
    if unit_type not in OrganizationalUnit.UnitType.values:
        raise ValidationError({"unit_type": "Invalid organizational unit type."})

    if instance is not None:
        instance = OrganizationalUnit.objects.select_for_update().get(
            pk=instance.pk
        )

    if unit_type == OrganizationalUnit.UnitType.DIOCESE:
        if parent is not None:
            raise ValidationError(
                {"parent": "A Diocese cannot have a parent unit."}
            )

        existing_diocese = OrganizationalUnit.objects.filter(
            unit_type=OrganizationalUnit.UnitType.DIOCESE
        )
        if instance is not None:
            existing_diocese = existing_diocese.exclude(pk=instance.pk)

        if existing_diocese.exists():
            raise ValidationError(
                {"unit_type": "Only one Diocese can exist in this system."}
            )
    else:
        if parent is None:
            raise ValidationError(
                {"parent": "This organizational unit requires a parent."}
            )

        if instance is not None and parent.pk == instance.pk:
            raise ValidationError(
                {"parent": "An organizational unit cannot be its own parent."}
            )

        try:
            parent = OrganizationalUnit.objects.select_for_update().get(
                pk=parent.pk
            )
        except OrganizationalUnit.DoesNotExist:
            raise ValidationError(
                {"parent": "The selected parent does not exist."}
            )

        if not parent.is_active:
            raise ValidationError(
                {"parent": "The selected parent unit is inactive."}
            )

        required_parent_type = REQUIRED_PARENT_TYPE[unit_type]
        if parent.unit_type != required_parent_type:
            raise ValidationError({
                "parent": (
                    f"A {unit_type} unit must belong directly to a "
                    f"{required_parent_type} unit."
                )
            })

    if instance is not None:
        children = instance.children.all()

        if unit_type == OrganizationalUnit.UnitType.PARISH and children.exists():
            raise ValidationError(
                {"unit_type": "A unit with children cannot become a Parish."}
            )

        if unit_type == OrganizationalUnit.UnitType.DEANERY:
            invalid_children = children.exclude(
                unit_type=OrganizationalUnit.UnitType.PARISH
            )
            if invalid_children.exists():
                raise ValidationError(
                    {"unit_type": "A Deanery may only contain Parish units."}
                )

        if unit_type == OrganizationalUnit.UnitType.DIOCESE:
            invalid_children = children.exclude(
                unit_type=OrganizationalUnit.UnitType.DEANERY
            )
            if invalid_children.exists():
                raise ValidationError(
                    {"unit_type": "A Diocese may only contain Deanery units."}
                )

    return True


def validate_office_assignment(office, organizational_unit):
    if not office.is_active:
        raise ValidationError({"office": "This office definition is inactive."})

    if not organizational_unit.is_active:
        raise ValidationError(
            {"organizational_unit": "This organizational unit is inactive."}
        )

    expected_type = OFFICE_LEVEL_TO_UNIT_TYPE.get(
        office.organizational_level
    )

    if expected_type is None:
        raise ValidationError(
            {"office": "The office has an unsupported organizational level."}
        )

    if organizational_unit.unit_type != expected_type:
        raise ValidationError({
            "organizational_unit": (
                f"This office requires a {expected_type} organizational unit."
            )
        })


@transaction.atomic
def create_organizational_unit(*, name, code, unit_type, parent=None):
    validate_organizational_unit(unit_type, parent)

    unit = OrganizationalUnit(
        name=name.strip(),
        code=code.strip().lower(),
        unit_type=unit_type,
        parent=parent,
    )
    unit.full_clean()
    unit.save()
    return unit
