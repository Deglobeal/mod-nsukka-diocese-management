from django.core.exceptions import ValidationError
from django.db import transaction

from apps.account_system.models import IdentifierReservation
from apps.account_system.services.identifier_reservations import reserve_identifier


def _reserve_legacy_value(*, identity, identifier_type, value, source_reference):
    """Reserve one legacy identifier, allowing safe repeat calls."""

    by_source = IdentifierReservation.objects.filter(
        source_system=IdentifierReservation.SourceSystem.LEGACY,
        source_reference=source_reference,
        identifier_type=identifier_type,
    ).first()

    if by_source is not None:
        if by_source.value != value:
            raise ValidationError({
                "value": (
                    "A different value is already reserved for this legacy "
                    "membership identity."
                )
            })
        return by_source

    existing = IdentifierReservation.objects.filter(
        identifier_type=identifier_type,
        value=value,
    ).first()

    if existing is not None:
        if (
            existing.source_system
            == IdentifierReservation.SourceSystem.LEGACY
            and existing.membership_identity_id is None
            and existing.source_reference == source_reference
        ):
            return existing

        raise ValidationError({
            "value": "This identifier is already reserved by another identity."
        })

    try:
        return reserve_identifier(
            identifier_type=identifier_type,
            value=value,
            source_system=IdentifierReservation.SourceSystem.LEGACY,
            source_reference=source_reference,
        )
    except ValidationError:
        # A concurrent call may have inserted the same reservation after our
        # initial lookup. Accept it only when it belongs to this exact record.
        existing = IdentifierReservation.objects.filter(
            identifier_type=identifier_type,
            value=value,
        ).first()

        if (
            existing is not None
            and existing.source_system
            == IdentifierReservation.SourceSystem.LEGACY
            and existing.membership_identity_id is None
            and existing.source_reference == source_reference
        ):
            return existing

        raise


@transaction.atomic
def reserve_legacy_membership_identity(*, identity):
    """Register both permanent identifiers belonging to a legacy identity."""

    if identity is None or identity.pk is None:
        raise ValidationError(
            "A saved legacy MembershipIdentity is required."
        )

    official_id = (identity.official_membership_id or "").strip()
    uniform_id = (identity.uniform_id or "").strip().upper()

    if not official_id:
        raise ValidationError(
            {"official_membership_id": "An official membership ID is required."}
        )

    if len(uniform_id) != 8:
        raise ValidationError(
            {"uniform_id": "A uniform ID must contain exactly 8 characters."}
        )

    source_reference = f"legacy_membership_identity:{identity.pk}"

    official_reservation = _reserve_legacy_value(
        identity=identity,
        identifier_type=IdentifierReservation.IdentifierType.OFFICIAL,
        value=official_id,
        source_reference=source_reference,
    )

    uniform_reservation = _reserve_legacy_value(
        identity=identity,
        identifier_type=IdentifierReservation.IdentifierType.UNIFORM,
        value=uniform_id,
        source_reference=source_reference,
    )

    return official_reservation, uniform_reservation
