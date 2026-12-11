import secrets
import string
import re

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from apps.account_system.models import (
    IdentifierReservation,
    MembershipIdentity,
    MembershipSequence,
    OrganizationalUnit,
    PersonIdentity,
)
from apps.account_system.services.identifier_reservations import (
    reserve_membership_identity_identifiers,
)


_UNIFORM_ID_ALPHABET = (
    string.ascii_uppercase.replace("I", "").replace("O", "") + "23456789"
)
_UNIFORM_ID_LENGTH = 8
_MAX_UNIFORM_ID_ATTEMPTS = 20
_MAX_SEQUENCE_NUMBER = 999999
_DIOCESE_CODE = "036"


def _generate_uniform_id():
    return "".join(
        secrets.choice(_UNIFORM_ID_ALPHABET)
        for _ in range(_UNIFORM_ID_LENGTH)
    )


def _validate_numeric_code(unit, label):
    code = unit.code or ""
    if len(code) != 3 or not code.isdigit():
        raise ValidationError(
            {label: "The official membership ID requires a three-digit code."}
        )
    return code


def _resolve_membership_scope(person):
    if person.membership_type == PersonIdentity.MembershipType.PARISH:
        parish = person.registered_parish
        if parish is None or parish.unit_type != OrganizationalUnit.UnitType.PARISH:
            raise ValidationError("A valid registered Parish is required.")

        deanery = parish.parent
        if deanery is None or deanery.unit_type != OrganizationalUnit.UnitType.DEANERY:
            raise ValidationError("The registered Parish must belong to a Deanery.")

        diocese = deanery.parent
        if diocese is None or diocese.unit_type != OrganizationalUnit.UnitType.DIOCESE:
            raise ValidationError("The registered Deanery must belong to a Diocese.")

        if not all(unit.is_active for unit in (parish, deanery, diocese)):
            raise ValidationError(
                "Membership identifiers cannot be allocated under an inactive "
                "Parish, Deanery, or Diocese."
            )

        diocese_code = _validate_numeric_code(diocese, "diocese")
        deanery_code = _validate_numeric_code(deanery, "deanery")
        parish_code = _validate_numeric_code(parish, "parish")

        if diocese_code != _DIOCESE_CODE:
            raise ValidationError(
                "Membership identifiers can only be allocated under Nsukka "
                "Diocese (code 036)."
            )

        return {
            "scope": parish,
            "scope_field": "parish",
            "prefix": (
                f"MOD{diocese_code}/{deanery_code}/{parish_code}/"
            ),
            "sequence_name": "Parish",
            "locked_units": (diocese, deanery, parish),
        }

    if person.membership_type == PersonIdentity.MembershipType.DIRECT_DIOCESE:
        diocese = person.registered_diocese
        if diocese is None or diocese.unit_type != OrganizationalUnit.UnitType.DIOCESE:
            raise ValidationError("A valid registered Diocese is required.")

        if not diocese.is_active:
            raise ValidationError(
                "Membership identifiers cannot be allocated under an inactive Diocese."
            )

        diocese_code = _validate_numeric_code(diocese, "diocese")
        if diocese_code != _DIOCESE_CODE:
            raise ValidationError(
                "Membership identifiers can only be allocated under Nsukka "
                "Diocese (code 036)."
            )

        return {
            "scope": diocese,
            "scope_field": "diocese",
            "prefix": f"MOD{diocese_code}/DIR/",
            "sequence_name": "Direct Diocese",
            "locked_units": (diocese,),
        }

    raise ValidationError({"membership_type": "Select a valid membership type."})


def _highest_reserved_number(prefix):
    values = IdentifierReservation.objects.filter(
        identifier_type=IdentifierReservation.IdentifierType.OFFICIAL,
        value__startswith=prefix,
    ).values_list("value", flat=True)

    numbers = []
    for value in values:
        suffix = value[len(prefix):]
        if re.fullmatch(r"\d{6}", suffix):
            numbers.append(int(suffix))

    return max(numbers, default=0)


def _get_locked_sequence(scope, scope_field, prefix):
    sequence, _created = MembershipSequence.objects.get_or_create(
        **{scope_field: scope},
        defaults={
            "next_number": _highest_reserved_number(prefix) + 1,
        },
    )
    return MembershipSequence.objects.select_for_update().get(pk=sequence.pk)


@transaction.atomic
def allocate_membership_identity(*, person_id):
    """Allocate permanent identifiers for a saved Account System person."""

    try:
        person = (
            PersonIdentity.objects
            .select_for_update(of=("self",))
            .select_related(
                "registered_parish__parent__parent",
                "registered_diocese",
            )
            .get(pk=person_id)
        )
    except PersonIdentity.DoesNotExist:
        raise ValidationError("The selected person does not exist.")

    existing = MembershipIdentity.objects.filter(person=person).first()
    if existing:
        return existing

    person.full_clean()
    membership_scope = _resolve_membership_scope(person)

    locked_units = list(
        OrganizationalUnit.objects.select_for_update()
        .filter(pk__in=[unit.pk for unit in membership_scope["locked_units"]])
        .order_by("pk")
    )
    if len(locked_units) != len(membership_scope["locked_units"]):
        raise ValidationError("The membership organizational scope is incomplete.")

    # Refresh the hierarchy after acquiring its locks.
    person.refresh_from_db()
    person = (
        PersonIdentity.objects
        .select_related(
            "registered_parish__parent__parent",
            "registered_diocese",
        )
        .get(pk=person.pk)
    )
    membership_scope = _resolve_membership_scope(person)

    scope = membership_scope["scope"]
    scope_field = membership_scope["scope_field"]
    prefix = membership_scope["prefix"]

    sequence = _get_locked_sequence(scope, scope_field, prefix)
    highest_reserved = _highest_reserved_number(prefix)
    if sequence.next_number <= highest_reserved:
        sequence.next_number = highest_reserved + 1
        sequence.save(update_fields=["next_number", "updated_at"])

    number = sequence.next_number
    if number > _MAX_SEQUENCE_NUMBER:
        raise ValidationError(
            f"The {membership_scope['sequence_name']} membership ID sequence "
            "has been exhausted."
        )

    official_id = f"{prefix}{number:06d}"

    if IdentifierReservation.objects.filter(
        identifier_type=IdentifierReservation.IdentifierType.OFFICIAL,
        value=official_id,
    ).exists():
        raise ValidationError(
            "The next membership ID is already reserved. Reconcile the "
            "membership sequence before retrying."
        )

    for _attempt in range(_MAX_UNIFORM_ID_ATTEMPTS):
        uniform_id = _generate_uniform_id()

        if IdentifierReservation.objects.filter(
            identifier_type=IdentifierReservation.IdentifierType.UNIFORM,
            value=uniform_id,
        ).exists():
            continue

        try:
            with transaction.atomic():
                identity = MembershipIdentity.objects.create(
                    person=person,
                    official_membership_id=official_id,
                    uniform_id=uniform_id,
                )
                reserve_membership_identity_identifiers(
                    membership_identity=identity,
                    official_membership_id=official_id,
                    uniform_id=uniform_id,
                )
        except ValidationError:
            if IdentifierReservation.objects.filter(
                identifier_type=IdentifierReservation.IdentifierType.UNIFORM,
                value=uniform_id,
            ).exists():
                continue
            raise
        except IntegrityError:
            existing = MembershipIdentity.objects.filter(person=person).first()
            if existing:
                return existing
            raise

        sequence.next_number = number + 1
        sequence.save(update_fields=["next_number", "updated_at"])
        return identity

    raise ValidationError(
        "Could not generate a unique uniform ID after several attempts. "
        "Please retry."
    )
