from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from apps.account_system.models import IdentifierReservation


def reserve_identifier(
    *,
    identifier_type,
    value,
    source_system,
    membership_identity=None,
    source_reference="",
):
    """Reserve one identifier in the shared registry."""

    if identifier_type not in IdentifierReservation.IdentifierType.values:
        raise ValidationError(
            {"identifier_type": "Invalid identifier type."}
        )

    if source_system not in IdentifierReservation.SourceSystem.values:
        raise ValidationError(
            {"source_system": "Invalid identifier source system."}
        )

    value = value.strip() if isinstance(value, str) else ""

    if not value:
        raise ValidationError({"value": "An identifier value is required."})

    if len(value) > 80:
        raise ValidationError(
            {"value": "An identifier cannot exceed 80 characters."}
        )

    if (
        identifier_type == IdentifierReservation.IdentifierType.UNIFORM
        and len(value) != 8
    ):
        raise ValidationError(
            {"value": "A uniform identifier must contain exactly 8 characters."}
        )

    if source_system == IdentifierReservation.SourceSystem.ACCOUNT_SYSTEM:
        if membership_identity is None or membership_identity.pk is None:
            raise ValidationError({
                "membership_identity": (
                    "An Account System reservation must reference a "
                    "saved MembershipIdentity."
                )
            })

        identity_field = (
            "official_membership_id"
            if identifier_type == IdentifierReservation.IdentifierType.OFFICIAL
            else "uniform_id"
        )
        if getattr(membership_identity, identity_field) != value:
            raise ValidationError({
                "value": (
                    "The reserved value must match the corresponding "
                    "identifier stored on the MembershipIdentity."
                )
            })
    elif membership_identity is not None:
        raise ValidationError({
            "membership_identity": (
                "A legacy reservation cannot reference an Account System "
                "MembershipIdentity."
            )
        })

    reservation = IdentifierReservation(
        identifier_type=identifier_type,
        value=value,
        source_system=source_system,
        source_reference=source_reference.strip(),
        membership_identity=membership_identity,
    )

    reservation.full_clean()

    try:
        with transaction.atomic():
            reservation.save()
    except IntegrityError:
        raise ValidationError({
            "value": (
                "This identifier is already reserved. "
                "Choose or reconcile a different identifier."
            )
        })

    return reservation


@transaction.atomic
def reserve_membership_identity_identifiers(
    *,
    membership_identity,
    official_membership_id,
    uniform_id,
):
    """Atomically reserve both permanent identifiers for one identity."""

    if membership_identity is None or membership_identity.pk is None:
        raise ValidationError({
            "membership_identity": (
                "A saved MembershipIdentity is required."
            )
        })

    official_reservation = reserve_identifier(
        identifier_type=IdentifierReservation.IdentifierType.OFFICIAL,
        value=official_membership_id,
        source_system=IdentifierReservation.SourceSystem.ACCOUNT_SYSTEM,
        membership_identity=membership_identity,
        source_reference=str(membership_identity.pk),
    )

    uniform_reservation = reserve_identifier(
        identifier_type=IdentifierReservation.IdentifierType.UNIFORM,
        value=uniform_id,
        source_system=IdentifierReservation.SourceSystem.ACCOUNT_SYSTEM,
        membership_identity=membership_identity,
        source_reference=str(membership_identity.pk),
    )

    return official_reservation, uniform_reservation
