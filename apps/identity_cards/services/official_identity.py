"""Resolve a member's permanent and currently active official identities."""

from dataclasses import dataclass

from django.contrib.contenttypes.models import ContentType
from django.db import models
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.identity_cards.models import (
    MembershipCard,
    MembershipIdentity,
    OfficeAppointment,
    ReservedOffice,
)
from apps.members.models import Member
from apps.organizations.models import Diocese


LEGACY_RESERVED_IDENTIFIERS = {
    "MODCHAIRMAN/036/00002": "MODCOMMANDER/036/000001",
    "MODCHAPLAIN/036/00001": "MODCHAPLAIN/036/000002",
}
LEGACY_OFFICE_TYPES = {"diocesan_chairman": "diocesan_commander"}


@dataclass(frozen=True)
class OfficialIdentity:
    member: object
    official_membership_id: str
    uniform_id: str
    permanent_membership_id: str
    appointment: object = None

    @property
    def is_office_identity(self):
        return self.appointment is not None

    @property
    def office_title(self):
        if not self.appointment:
            return ""
        office = self.appointment.reserved_office
        if LEGACY_OFFICE_TYPES.get(office.office_type, office.office_type) == "diocesan_commander":
            return "Diocesan Commander"
        return office.name


@dataclass(frozen=True)
class CardIdentityResolution:
    permanent_identity: OfficialIdentity | None
    office: ReservedOffice | None
    appointment: OfficeAppointment | None
    display_official_id: str
    office_title: str
    is_office_credential: bool
    identity_is_current: bool
    card_status: str


def _card_status(card, *, is_office_credential, identity_is_current):
    effective_status = getattr(
        card,
        "effective_status",
        getattr(card, "status", MembershipCard.Status.ACTIVE),
    )
    if effective_status != MembershipCard.Status.ACTIVE:
        return effective_status
    replacements = getattr(card, "replacement_cards", None)
    if replacements is not None and replacements.exists():
        return "superseded"
    if not identity_is_current:
        return "former_office" if is_office_credential else "out_of_date"
    return effective_status


def _member_id(member):
    return getattr(member, "pk", member)


def _member_diocese_id(member_id):
    member_data = Member.objects.filter(pk=member_id).values(
        "parish__deanery__diocese_id", "deanery__diocese_id"
    ).first()
    if member_data is None:
        return None
    return (
        member_data["parish__deanery__diocese_id"]
        or member_data["deanery__diocese_id"]
        or Diocese.objects.filter(code="036").values_list("pk", flat=True).first()
    )


def resolve_permanent_membership_identity(member):
    """Resolve only the person's permanent identity, regardless of office."""
    member_id = _member_id(member)
    if member_id is None:
        return None
    identity = MembershipIdentity.objects.filter(member_id=member_id).first()
    if identity is None:
        return None
    return OfficialIdentity(
        member=member if hasattr(member, "pk") else Member.objects.get(pk=member_id),
        official_membership_id=identity.official_membership_id,
        uniform_id=identity.uniform_id,
        permanent_membership_id=identity.official_membership_id,
    )


def resolve_office_appointment(*, member=None, office=None, office_type=None, diocese_id=None, now=None):
    """Resolve a current appointment only within the member's Diocese and office."""
    now = now or timezone.now()
    filters = {
        "member__status": Member.Status.ACTIVE,
        "reserved_office__is_active": True,
        "appointed_at__lte": now,
        "ended_at__isnull": True,
    }
    if member is not None:
        member_id = _member_id(member)
        actual_diocese_id = _member_diocese_id(member_id)
        if actual_diocese_id is None:
            return None
        if diocese_id is not None and diocese_id != actual_diocese_id:
            return None
        filters["member_id"] = member_id
        filters["reserved_office__diocese_id"] = actual_diocese_id
    if office is not None:
        filters["reserved_office_id"] = office.pk
    if office_type is not None:
        office_types = [office_type]
        office_types.extend(
            old_type for old_type, canonical in LEGACY_OFFICE_TYPES.items()
            if canonical == office_type
        )
        filters["reserved_office__office_type__in"] = office_types
    return (
        OfficeAppointment.objects.filter(**filters)
        .filter(models.Q(expires_at__isnull=True) | models.Q(expires_at__gt=now))
        .select_related("reserved_office__diocese", "member")
        .order_by("-appointed_at", "-pk")
        .first()
    )


def resolve_active_office_identity(member, *, office_type=None, diocese_id=None, now=None):
    """Resolve a member's currently valid reserved-office identity."""
    permanent = resolve_permanent_membership_identity(member)
    if permanent is None:
        return None
    appointment = resolve_office_appointment(
        member=member,
        office_type=office_type,
        diocese_id=diocese_id,
        now=now,
    )
    if appointment is None:
        return None
    return OfficialIdentity(
        member=permanent.member,
        official_membership_id=LEGACY_RESERVED_IDENTIFIERS.get(
            appointment.reserved_office.official_identifier,
            appointment.reserved_office.official_identifier,
        ),
        uniform_id=permanent.uniform_id,
        permanent_membership_id=permanent.permanent_membership_id,
        appointment=appointment,
    )


def resolve_reserved_office(identifier):
    """Find a reserved office by canonical ID or explicit legacy alias."""
    office = ReservedOffice.objects.filter(
        official_identifier=identifier
    ).select_related("diocese").first()
    if office is not None:
        return office
    canonical = LEGACY_RESERVED_IDENTIFIERS.get(identifier, identifier)
    identifiers = [identifier]
    if canonical != identifier:
        identifiers.append(canonical)
    office = ReservedOffice.objects.filter(
        official_identifier__in=identifiers
    ).select_related("diocese").first()
    if office is not None:
        return office
    # Also support an old office identifier on an appointment before its
    # reserved-office row was normalized by the Commander migration.
    return ReservedOffice.objects.filter(
        office_type__in=("diocesan_commander", "diocesan_chairman"),
        official_identifier=identifier,
    ).select_related("diocese").first()


def reserved_office_identifiers(office):
    """Return canonical and explicitly supported historical identifiers."""
    identifiers = [office.official_identifier]
    identifiers.extend(
        old_identifier
        for old_identifier, canonical in LEGACY_RESERVED_IDENTIFIERS.items()
        if canonical == office.official_identifier
    )
    return identifiers


def resolve_card_identity(card, *, now=None):
    """Resolve the identity and current appointment represented by one card."""
    now = now or timezone.now()
    permanent = resolve_permanent_membership_identity(card.member)
    office = resolve_reserved_office(card.official_membership_id)
    if office is not None:
        appointment = resolve_office_appointment(
            member=card.member,
            office=office,
            now=now,
        )
        canonical = LEGACY_RESERVED_IDENTIFIERS.get(
            office.official_identifier,
            office.official_identifier,
        )
        return CardIdentityResolution(
            permanent_identity=permanent,
            office=office,
            appointment=appointment,
            display_official_id=canonical,
            office_title=(
                "Diocesan Commander"
                if LEGACY_OFFICE_TYPES.get(office.office_type, office.office_type)
                == "diocesan_commander"
                else office.name
            ),
            is_office_credential=True,
            identity_is_current=appointment is not None,
            card_status=_card_status(
                card,
                is_office_credential=True,
                identity_is_current=appointment is not None,
            ),
        )
    matches_permanent = bool(
        permanent
        and card.official_membership_id == permanent.official_membership_id
    )
    current_office = resolve_active_office_identity(card.member, now=now)
    return CardIdentityResolution(
        permanent_identity=permanent,
        office=None,
        appointment=None,
        display_official_id=(
            permanent.official_membership_id if permanent else card.official_membership_id
        ),
        office_title="",
        is_office_credential=False,
        identity_is_current=matches_permanent and current_office is None,
        card_status=_card_status(
            card,
            is_office_credential=False,
            identity_is_current=matches_permanent and current_office is None,
        ),
    )


def resolve_active_official_identity(member, *, now=None):
    """Compatibility resolver: active reserved identity or permanent identity."""
    active_office = resolve_active_office_identity(member, now=now)
    return active_office or resolve_permanent_membership_identity(member)


def resolve_identity_for_card_issuance(member, *, now=None):
    """Resolve the identity a newly issued physical card should carry."""
    return resolve_active_official_identity(member, now=now)


def record_identity_transition(*, appointment, actor, previous, current, reason=""):
    """Persist the identity change alongside the appointment history."""
    office = appointment.reserved_office
    action = (
        AuditEvent.Action.OFFICIAL_IDENTITY_ACTIVATED
        if current and current.is_office_identity
        else AuditEvent.Action.OFFICIAL_IDENTITY_RESTORED
    )
    return AuditEvent.objects.create(
        actor=actor,
        actor_name_snapshot=(
            actor.get_full_name() or actor.get_username() if actor else "System"
        ),
        action=action,
        content_type=ContentType.objects.get_for_model(OfficeAppointment),
        object_id=appointment.pk,
        diocese=office.diocese,
        metadata={
            "member_id": appointment.member_id,
            "permanent_membership_id": (
                current.permanent_membership_id
                if current
                else previous.permanent_membership_id
                if previous
                else ""
            ),
            "previous_active_identity": (
                previous.official_membership_id if previous else ""
            ),
            "new_active_identity": (
                current.official_membership_id if current else ""
            ),
            "office_appointment_id": appointment.pk,
            "reserved_office_id": office.official_identifier,
            "reason": reason.strip()[:2000],
        },
    )


def invalidate_cards_for_identity_change(
    *, member, new_identity, actor, chairman_appointment=None, reason,
):
    """Revoke active cards whose printed identity no longer matches the member."""
    from apps.identity_cards.models import (
        MembershipCard,
        MembershipCardStatusEvent,
    )
    from apps.identity_cards.services.membership_card_issuance import (
        _record_card_status_event,
        _transition_card_status,
    )

    new_id = new_identity.official_membership_id if new_identity else ""
    cards = MembershipCard.objects.select_for_update().filter(
        member=member,
        status=MembershipCard.Status.ACTIVE,
    ).exclude(official_membership_id=new_id)
    for card in cards:
        previous_status = card.status
        _transition_card_status(card, MembershipCard.Status.REVOKED)
        _record_card_status_event(
            card=card,
            action=MembershipCardStatusEvent.Action.REVOKED,
            actor=actor,
            appointment=chairman_appointment,
            reason=reason,
            previous_status=previous_status,
            new_status=MembershipCard.Status.REVOKED,
        )
