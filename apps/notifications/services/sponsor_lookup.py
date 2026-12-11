"""Resolve an official sponsor ID to a trusted active member contact."""

from dataclasses import dataclass

from apps.identity_cards.models import MembershipCard, MembershipIdentity
from apps.identity_cards.services.official_identity import (
    LEGACY_RESERVED_IDENTIFIERS,
    resolve_office_appointment,
    resolve_reserved_office,
)
from apps.members.models import Member
from apps.notifications.services.phone_numbers import normalize_nigerian_phone


class SponsorLookupError(Exception):
    """Base exception for sponsor lookup failures."""


class SponsorNotFoundError(SponsorLookupError):
    """No official identity record matches the submitted membership ID."""


class SponsorIdentityConflictError(SponsorLookupError):
    """Identity records associate the same ID with different members."""


class SponsorNotActiveError(SponsorLookupError):
    """The identified sponsor is not an active member."""


class SponsorContactUnavailableError(SponsorLookupError):
    """The sponsor has no usable phone number in their saved profile."""


@dataclass(frozen=True)
class SponsorContact:
    member: Member
    official_membership_id: str
    recipient_phone: str
    recipient_email: str = ""
    office_title: str = ""


COMMANDER_ID = "MODCOMMANDER/036/000001"


def _contact_for_member(member, membership_id, *, office_title=""):
    if member.status != Member.Status.ACTIVE:
        raise SponsorNotActiveError(
            "The identified sponsor is not an active member."
        )

    try:
        saved_phone = member.profile.phone_number
    except Member.profile.RelatedObjectDoesNotExist:
        raise SponsorContactUnavailableError(
            "The sponsor has no saved contact profile."
        ) from None

    try:
        recipient_phone = normalize_nigerian_phone(saved_phone)
    except ValueError:
        raise SponsorContactUnavailableError(
            "The sponsor has no valid saved phone number."
        ) from None

    return SponsorContact(
        member=member,
        official_membership_id=membership_id,
        recipient_phone=recipient_phone,
        recipient_email=(getattr(member.profile, "email", "") or "").strip(),
        office_title=office_title,
    )


def find_active_sponsor(official_membership_id: str) -> SponsorContact:
    """
    Resolve a sponsor using trusted identity records and saved profile data.

    Both identity records are checked. If both exist, they must identify
    the same member. Applicant-submitted contact details are never used.
    """
    if not isinstance(official_membership_id, str):
        raise SponsorNotFoundError("Enter a valid official membership ID.")

    membership_id = official_membership_id.strip()
    if not membership_id:
        raise SponsorNotFoundError("Enter a valid official membership ID.")

    canonical_id = LEGACY_RESERVED_IDENTIFIERS.get(membership_id, membership_id)
    if canonical_id == COMMANDER_ID:
        office = resolve_reserved_office(membership_id)
        if office is None:
            raise SponsorNotFoundError(
                "No member matches the supplied official membership ID."
            )

        # An office credential is a separate identity from a person's permanent
        # membership identity. Never accept a duplicate permanent identity for
        # the reserved Commander number, even when it points to the incumbent.
        identifiers = {membership_id, canonical_id, office.official_identifier}
        if MembershipIdentity.objects.filter(
            official_membership_id__in=identifiers
        ).exists():
            raise SponsorIdentityConflictError(
                "The reserved office ID conflicts with a member identity record."
            )

        appointment = resolve_office_appointment(office=office)
        if appointment is None:
            raise SponsorNotActiveError(
                "The Diocesan Commander does not have an active appointment."
            )

        card_records = list(
            MembershipCard.objects.filter(
                official_membership_id__in=identifiers
            ).select_related("member")
        )
        if any(card.member_id != appointment.member_id for card in card_records):
            raise SponsorIdentityConflictError(
                "The reserved office ID has conflicting identity records."
            )

        return _contact_for_member(
            appointment.member,
            canonical_id,
            office_title="Diocesan Commander",
        )

    identity_records = list(
        MembershipIdentity.objects.filter(
            official_membership_id=membership_id
        ).select_related("member")
    )
    card_records = list(
        MembershipCard.objects.filter(
            official_membership_id=membership_id
        ).select_related("member")
    )

    members_by_id = {
        record.member_id: record.member
        for record in (*identity_records, *card_records)
    }

    if not members_by_id:
        raise SponsorNotFoundError(
            "No member matches the supplied official membership ID."
        )

    if len(members_by_id) != 1:
        raise SponsorIdentityConflictError(
            "The membership ID has conflicting identity records."
        )

    member = next(iter(members_by_id.values()))

    return _contact_for_member(member, membership_id)
