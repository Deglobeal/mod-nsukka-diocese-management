from django.core.exceptions import ValidationError
from django.db import transaction

from apps.account_system.models import (
    OfficeAppointment,
    OfficeDefinition,
    OrganizationalUnit,
    PersonIdentity,
)
from apps.account_system.services.organizational_units import (
    validate_office_assignment,
)


@transaction.atomic
def create_office_appointment(
    *,
    person,
    office,
    organizational_unit,
    starts_at,
    ends_at=None,
):
    try:
        person = PersonIdentity.objects.select_for_update().get(
            pk=person.pk
        )
    except PersonIdentity.DoesNotExist:
        raise ValidationError({"person": "The selected person does not exist."})

    try:
        office = OfficeDefinition.objects.select_for_update().get(
            pk=office.pk
        )
    except OfficeDefinition.DoesNotExist:
        raise ValidationError({"office": "The selected office does not exist."})

    try:
        organizational_unit = (
            OrganizationalUnit.objects.select_for_update().get(
                pk=organizational_unit.pk
            )
        )
    except OrganizationalUnit.DoesNotExist:
        raise ValidationError({
            "organizational_unit": (
                "The selected organizational unit does not exist."
            )
        })

    validate_office_assignment(office, organizational_unit)

    appointment = OfficeAppointment(
        person=person,
        office=office,
        organizational_unit=organizational_unit,
        starts_at=starts_at,
        ends_at=ends_at,
        status=OfficeAppointment.Status.PENDING,
    )

    appointment.full_clean()
    appointment.save()

    return appointment
