from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import OfficeAssignment
from apps.identity_cards.models import (
    MembershipCard,
    MembershipCardStatusEvent,
    MembershipIdentity,
    OfficeAppointment,
    ReservedOffice,
)
from apps.members.models import Member
from apps.organizations.models import Diocese
from apps.verification.models import MembershipApplication
from apps.identity_cards.services.official_identity import (
    resolve_identity_for_card_issuance,
    resolve_permanent_membership_identity,
)
from apps.medical.models import MemberMedicalProfile
from apps.medical.services.member_medical_profile import rotate_medical_access_code


TERMINAL_CARD_STATUSES = {
    MembershipCard.Status.LOST,
    MembershipCard.Status.STOLEN,
    MembershipCard.Status.REVOKED,
    MembershipCard.Status.SUPERSEDED,
}


def _transition_card_status(card, new_status):
    """Persist a lifecycle transition; callers must authorize and audit it."""
    card.status = new_status
    card._lifecycle_transition_authorized = True
    try:
        card.save(update_fields=("status",))
    finally:
        del card._lifecycle_transition_authorized


def _record_card_status_event(
    *, card, action, actor, appointment, reason,
    previous_status="", new_status="",
):
    return MembershipCardStatusEvent.objects.create(
        card=card,
        action=action,
        actor=actor,
        chairman_appointment=appointment,
        reason=reason,
        previous_status=previous_status,
        new_status=new_status,
    )


def _authorize_issuer(*, issuer, member):
    if issuer is None or not getattr(issuer, "is_authenticated", False):
        raise PermissionDenied("An authenticated issuer is required.")

    if member.parish_id is None:
        has_approved_unassigned_category = MembershipApplication.objects.filter(
            member=member,
            stage=MembershipApplication.Stage.APPROVED,
            category__in=(
                MembershipApplication.CATEGORIES_WITH_OPTIONAL_ORGANIZATION
            ),
        ).exists()
        diocese = (
            member.deanery.diocese
            if member.deanery_id
            else Diocese.objects.filter(code="036").first()
        )
        if not has_approved_unassigned_category or diocese is None:
            raise ValidationError(
                "A Parish assignment is required unless the member has an "
                "approved unassigned Diocesan category."
            )
        diocese_id = diocese.pk
    else:
        diocese_id = member.parish.deanery.diocese_id

    assignment = OfficeAssignment.objects.select_for_update().filter(
        user=issuer,
        role=OfficeAssignment.Role.DIOCESE_ADMIN,
        diocese_id=diocese_id,
        is_active=True,
        deanery__isnull=True,
        parish__isnull=True,
    ).first()

    if assignment is None:
        raise PermissionDenied(
            "An active diocesan office assignment is required to manage cards."
        )

    chairman_appointment = (
        OfficeAppointment.objects.select_for_update().filter(
            reserved_office__diocese_id=diocese_id,
            reserved_office__office_type=ReservedOffice.OfficeType.DIOCESAN_COMMANDER,
            reserved_office__is_active=True,
            appointed_at__lte=timezone.now(),
            ended_at__isnull=True,
            member__status=Member.Status.ACTIVE,
            member__account_link__user=issuer,
            member__account_link__is_active=True,
        ).filter(
            Q(expires_at__isnull=True)
            | Q(expires_at__gt=timezone.now())
        )
        .select_related("member", "reserved_office")
        .order_by("-appointed_at", "-pk")
        .first()
    )
    if issuer.is_superuser or chairman_appointment is None:
        raise PermissionDenied(
            "Only the currently active Diocesan Commander may authorize membership cards."
        )
    return diocese_id, chairman_appointment


@transaction.atomic
def issue_membership_card(*, member_id, issuer, official_membership_id, reason="Initial card issuance", expires_at=None):
    """
    Allocate identifiers only after final diocesan membership approval.

    The official ID is supplied by the authorized issuer; its numbering
    format is deliberately not assumed until national rules are confirmed.
    """
    if not isinstance(official_membership_id, str):
        raise ValidationError("A valid official membership ID is required.")

    official_membership_id = official_membership_id.strip()
    if not official_membership_id:
        raise ValidationError("A valid official membership ID is required.")
    if not isinstance(reason, str) or not reason.strip():
        raise ValidationError("An issuance reason is required.")
    if len(reason) > 1000:
        raise ValidationError("Issuance reasons must be 1,000 characters or fewer.")
    if expires_at and expires_at <= timezone.now():
        raise ValidationError("Membership-card expiry must be in the future.")

    try:
        member = (
            Member.objects.select_for_update(of=("self",))
            .select_related(
                "parish__deanery__diocese",
                "deanery__diocese",
                "membership_identity",
            )
            .get(pk=member_id)
        )
    except Member.DoesNotExist:
        raise ValidationError("The requested member does not exist.")

    diocese_id, chairman_appointment = _authorize_issuer(issuer=issuer, member=member)
    # Share the Diocese lock with automatic sequence allocation to prevent an
    # authorized manual card issue from racing a new official ID allocation.
    Diocese.objects.select_for_update().get(pk=diocese_id)

    if member.status != Member.Status.ACTIVE:
        raise ValidationError(
            "Only an active member may receive membership identifiers."
        )

    latest_application = (
        MembershipApplication.objects.filter(member=member)
        .order_by("-submitted_at", "-pk")
        .first()
    )

    if (
        latest_application is None
        or latest_application.stage != MembershipApplication.Stage.APPROVED
        or latest_application.final_decision_at is None
    ):
        raise ValidationError(
            "The member's latest application must have final diocesan "
            "approval before an ID can be issued."
        )

    if MembershipCard.objects.filter(member=member).exists():
        raise ValidationError(
            "This member has card history already. Use the authorized replacement workflow."
        )

    permanent_identity = resolve_permanent_membership_identity(member)
    if permanent_identity is None:
        raise ValidationError(
            "A permanent membership identity must exist before card issuance."
        )
    active_identity = resolve_identity_for_card_issuance(member)
    if active_identity is None:
        raise ValidationError("A permanent or active office identity is required before card issuance.")
    if active_identity.official_membership_id != official_membership_id:
        raise ValidationError(
            "Use the member's currently active official identity for card issuance."
        )

    is_reserved_office_identity = active_identity.is_office_identity
    if (
        not is_reserved_office_identity
        and ReservedOffice.objects.filter(
            official_identifier=official_membership_id
        ).exists()
    ):
        raise ValidationError(
            "Reserved office identifiers can only be used by their active officeholder."
        )

    if not is_reserved_office_identity and MembershipIdentity.objects.filter(
        official_membership_id=official_membership_id
    ).exclude(member=member).exists():
        raise ValidationError("That official membership ID is already assigned to another member.")

    try:
        with transaction.atomic():
            card = MembershipCard.objects.create(
                member=member,
                official_membership_id=active_identity.official_membership_id,
                uniform_id=permanent_identity.uniform_id,
                issued_by=issuer,
                expires_at=expires_at,
            )
            MembershipCardStatusEvent.objects.create(
                card=card,
                action=MembershipCardStatusEvent.Action.ISSUED,
                actor=issuer,
                chairman_appointment=chairman_appointment,
                reason=reason.strip(),
                previous_status="",
                new_status=MembershipCard.Status.ACTIVE,
            )
        return card
    except IntegrityError as error:
        raise ValidationError("A card is already active for this member.") from error


@transaction.atomic
def replace_membership_card(*, card_id, issuer, reason="", expires_at=None):
    """Issue a fresh physical card while preserving the previous record."""
    card_member_id = MembershipCard.objects.filter(pk=card_id).values_list(
        "member_id", flat=True
    ).first()
    if card_member_id is None:
        raise ValidationError("The membership card does not exist.")
    member = Member.objects.select_for_update(of=("self",)).select_related(
        "parish__deanery__diocese", "deanery__diocese", "membership_identity"
    ).get(pk=card_member_id)
    card = (
        MembershipCard.objects.select_for_update(of=("self",))
        .select_related("member__parish__deanery__diocese", "member__deanery__diocese")
        .get(pk=card_id, member_id=member.pk)
    )
    # The member row serializes initial issuance, replacement and reactivation.
    card.member = member
    diocese_id, chairman_appointment = _authorize_issuer(issuer=issuer, member=card.member)
    if card.member.status != Member.Status.ACTIVE:
        raise ValidationError("Only an active member may receive a replacement card.")
    if not isinstance(reason, str) or not reason.strip():
        raise ValidationError("A reason is required for card replacement or reprint.")
    if len(reason) > 2000:
        raise ValidationError("The reason must be 2,000 characters or fewer.")
    now = timezone.now()
    if expires_at is not None and expires_at <= now:
        raise ValidationError("Replacement-card expiry must be in the future.")
    if card.status == MembershipCard.Status.SUPERSEDED or card.replacement_cards.exists():
        raise ValidationError("This card has been superseded and cannot be replaced again.")
    identity = resolve_permanent_membership_identity(card.member)
    active_identity = resolve_identity_for_card_issuance(card.member)
    if identity is None or active_identity is None:
        raise ValidationError(
            "A permanent membership identity and current official identity are required for replacement."
        )
    active_official_id = active_identity.official_membership_id
    effective_status = card.effective_status
    if card.status not in {
        MembershipCard.Status.ACTIVE,
        MembershipCard.Status.SUSPENDED,
        MembershipCard.Status.LOST,
        MembershipCard.Status.STOLEN,
        MembershipCard.Status.EXPIRED,
        MembershipCard.Status.REVOKED,
    }:
        raise ValidationError("This card cannot be replaced through the lifecycle workflow.")
    if effective_status == MembershipCard.Status.EXPIRED or card.expiry_date_passed:
        if expires_at is None:
            raise ValidationError(
                "The expired card needs a new future expiry date for its replacement."
            )
    elif expires_at is None:
        expires_at = card.expires_at
    if MembershipCard.objects.filter(
        member=card.member,
        status=MembershipCard.Status.ACTIVE,
    ).exclude(pk=card.pk).exists():
        raise ValidationError("A newer active card already exists for this member.")

    try:
        # Keep the status change, replacement, and audit events atomic. The
        # partial unique constraint remains the final guard against races.
        with transaction.atomic():
            previous_status = card.status
            if effective_status == MembershipCard.Status.EXPIRED and card.status != MembershipCard.Status.EXPIRED:
                _transition_card_status(card, MembershipCard.Status.EXPIRED)
                _record_card_status_event(
                    card=card,
                    action=MembershipCardStatusEvent.Action.MARKED_EXPIRED,
                    actor=issuer,
                    appointment=chairman_appointment,
                    reason="Configured card expiry date reached.",
                    previous_status=previous_status,
                    new_status=MembershipCard.Status.EXPIRED,
                )
                previous_status = MembershipCard.Status.EXPIRED
            elif card.status in {MembershipCard.Status.ACTIVE, MembershipCard.Status.SUSPENDED}:
                _transition_card_status(card, MembershipCard.Status.SUPERSEDED)
            replacement = MembershipCard.objects.create(
                member=card.member,
                official_membership_id=active_official_id,
                uniform_id=identity.uniform_id,
                issued_by=issuer,
                expires_at=expires_at,
                replaces_card=card,
            )
            _record_card_status_event(
                card=replacement,
                action=MembershipCardStatusEvent.Action.REPLACED,
                actor=issuer,
                appointment=chairman_appointment,
                reason=reason.strip(),
                new_status=MembershipCard.Status.ACTIVE,
            )
            if card.status == MembershipCard.Status.SUPERSEDED:
                old_action = MembershipCardStatusEvent.Action.SUPERSEDED
                old_new_status = MembershipCard.Status.SUPERSEDED
            else:
                old_action = MembershipCardStatusEvent.Action.REPLACED
                old_new_status = previous_status
            _record_card_status_event(
                card=card,
                action=old_action,
                actor=issuer,
                appointment=chairman_appointment,
                reason=f"Replaced by card {replacement.pk}: {reason.strip()}",
                previous_status=previous_status,
                new_status=old_new_status,
            )
            medical_profile = MemberMedicalProfile.objects.filter(member=card.member).first()
            if medical_profile:
                rotate_medical_access_code(profile=medical_profile, actor=issuer)
    except IntegrityError as error:
        raise ValidationError(
            "A newer active card already exists for this member; refresh the card list."
        ) from error
    return replacement


@transaction.atomic
def update_membership_card_status(*, card_id, issuer, status, reason=""):
    """Suspend, mark lost, reactivate, or revoke a card and audit the change."""
    if status not in {
        MembershipCard.Status.ACTIVE,
        MembershipCard.Status.SUSPENDED,
        MembershipCard.Status.LOST,
        MembershipCard.Status.STOLEN,
        MembershipCard.Status.EXPIRED,
        MembershipCard.Status.REVOKED,
    }:
        raise ValidationError("Choose a valid membership-card status.")
    card_member_id = MembershipCard.objects.filter(pk=card_id).values_list(
        "member_id", flat=True
    ).first()
    if card_member_id is None:
        raise ValidationError("The membership card does not exist.")
    member = Member.objects.select_for_update().get(pk=card_member_id)
    card = (
        MembershipCard.objects.select_for_update(of=("self",))
        .select_related("member__parish__deanery__diocese", "member__deanery__diocese")
        .filter(pk=card_id, member_id=member.pk)
        .first()
    )
    if card is None:
        raise ValidationError("The membership card does not exist.")
    card.member = member
    _diocese_id, chairman_appointment = _authorize_issuer(issuer=issuer, member=card.member)
    if card.status in TERMINAL_CARD_STATUSES and status != card.status:
        raise ValidationError(
            "A lost, stolen, revoked, or superseded card is terminal; issue a replacement."
        )
    if (
        card.effective_status == MembershipCard.Status.EXPIRED
        and status != MembershipCard.Status.EXPIRED
    ):
        raise ValidationError("An expired card cannot be reactivated or edited; issue a replacement.")
    if status == MembershipCard.Status.SUPERSEDED:
        raise ValidationError("A card can only be superseded by the replacement workflow.")
    if status == card.status:
        raise ValidationError("The card already has that status.")
    if status == MembershipCard.Status.EXPIRED and (
        not card.expires_at or card.expires_at > timezone.now()
    ):
        raise ValidationError("A card can only be marked expired after its configured expiry date.")
    if status == MembershipCard.Status.ACTIVE:
        if card.member.status != Member.Status.ACTIVE:
            raise ValidationError(
                "Only an active member may have an active membership card."
            )
        latest_application = (
            MembershipApplication.objects.filter(member=card.member)
            .order_by("-submitted_at", "-pk")
            .first()
        )
        if (
            latest_application is None
            or latest_application.stage != MembershipApplication.Stage.APPROVED
            or latest_application.final_decision_at is None
        ):
            raise ValidationError(
                "A final approved membership application is required to reactivate a card."
            )
        identity = resolve_permanent_membership_identity(card.member)
        active_identity = resolve_identity_for_card_issuance(card.member)
        if identity is None or active_identity is None:
            raise ValidationError(
                "A permanent and current official identity are required to reactivate a card."
            )
        if card.expires_at and card.expires_at <= timezone.now():
            raise ValidationError(
                "An expired card cannot be reactivated; issue a replacement."
            )
        if card.official_membership_id != active_identity.official_membership_id:
            raise ValidationError(
                "A card with an outdated official identity cannot be reactivated. Issue an authorized replacement."
            )
    if not isinstance(reason, str):
        raise ValidationError("Enter a valid reason.")
    if len(reason) > 2000:
        raise ValidationError("The reason must be 2,000 characters or fewer.")
    if not reason.strip():
        raise ValidationError("A reason is required for every card status transition.")
    previous_status = card.status
    try:
        _transition_card_status(card, status)
    except IntegrityError as error:
        raise ValidationError("Another active card already exists for this member.") from error
    event_action = {
        MembershipCard.Status.ACTIVE: MembershipCardStatusEvent.Action.REACTIVATED,
        MembershipCard.Status.SUSPENDED: MembershipCardStatusEvent.Action.SUSPENDED,
        MembershipCard.Status.LOST: MembershipCardStatusEvent.Action.MARKED_LOST,
        MembershipCard.Status.STOLEN: MembershipCardStatusEvent.Action.MARKED_STOLEN,
        MembershipCard.Status.EXPIRED: MembershipCardStatusEvent.Action.MARKED_EXPIRED,
        MembershipCard.Status.REVOKED: MembershipCardStatusEvent.Action.REVOKED,
    }[status]
    _record_card_status_event(
        card=card,
        action=event_action,
        actor=issuer,
        appointment=chairman_appointment,
        reason=reason.strip() or f"Status changed from {previous_status} to {status}.",
        previous_status=previous_status,
        new_status=status,
    )
    if status in {
        MembershipCard.Status.REVOKED,
        MembershipCard.Status.LOST,
        MembershipCard.Status.STOLEN,
    } and status != previous_status:
        medical_profile = MemberMedicalProfile.objects.filter(member=card.member).first()
        if medical_profile:
            rotate_medical_access_code(profile=medical_profile, actor=issuer)
    return card
