from django.http import FileResponse, Http404
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET

from apps.identity_cards.models import MembershipCard, MembershipIdentity
from apps.identity_cards.services.official_identity import (
    resolve_card_identity,
    resolve_permanent_membership_identity,
)
from apps.members.models import Member
from apps.organizations.models import Diocese
from apps.verification.models import MembershipApplication


def build_public_membership_profile_context(
    *, member, card=None, verification_token=None
):
    application = (
        MembershipApplication.objects.filter(member=member)
        .order_by("-submitted_at", "-pk")
        .first()
    )
    permanent_identity = resolve_permanent_membership_identity(member)
    card_identity = resolve_card_identity(card) if card else None
    approved = bool(
        application
        and application.stage == MembershipApplication.Stage.APPROVED
        and application.final_decision_at
    )

    if member.status == Member.Status.REVOKED:
        membership_label, membership_key = "Revoked", "revoked"
    elif member.status == Member.Status.SUSPENDED:
        membership_label, membership_key = "Suspended", "suspended"
    elif application and application.stage == MembershipApplication.Stage.REJECTED:
        membership_label, membership_key = "Not approved", "rejected"
    elif not approved or member.status == Member.Status.PENDING_REVIEW:
        membership_label, membership_key = "Pending approval", "pending"
    elif member.status == Member.Status.ACTIVE:
        membership_label, membership_key = "Active", "active"
    else:
        membership_label, membership_key = member.get_status_display(), "inactive"

    membership_valid = bool(
        member.status == Member.Status.ACTIVE
        and permanent_identity is not None
        and approved
    )
    card_status_key = card_identity.card_status if card_identity else "none"
    card_status_label = dict(MembershipCard.Status.choices).get(
        card_status_key,
        {
            "none": "No card credential",
            "superseded": "Superseded",
            "former_office": "Former office card",
            "out_of_date": "Out of date",
        }.get(card_status_key, card_status_key.title()),
    )

    card_valid = bool(
        card
        and card_status_key == "active"
        and membership_valid
    )
    if card is None:
        status_key, status_symbol = membership_key, {
            "active": "✓", "pending": "◷", "suspended": "×", "revoked": "!",
        }.get(membership_key, "!")
        status_label = {
            "active": "ACTIVE MEMBER",
            "pending": "PENDING APPROVAL",
            "suspended": "SUSPENDED MEMBER",
            "revoked": "REVOKED MEMBERSHIP",
            "rejected": "NOT APPROVED",
        }.get(membership_key, f"MEMBER STATUS: {membership_label.upper()}")
    elif card_status_key == MembershipCard.Status.LOST:
        status_key, status_symbol, status_label = "invalid-card", "!", "LOST CARD — NOT VALID"
    elif card_status_key == MembershipCard.Status.STOLEN:
        status_key, status_symbol, status_label = "invalid-card", "!", "STOLEN CARD — NOT VALID"
    elif card_status_key == MembershipCard.Status.REVOKED:
        status_key, status_symbol, status_label = "invalid-card", "!", "REVOKED CARD — NOT VALID"
    elif card_status_key == MembershipCard.Status.EXPIRED:
        status_key, status_symbol, status_label = "invalid-card", "!", "EXPIRED CARD — NOT VALID"
    elif card_status_key == MembershipCard.Status.SUSPENDED:
        status_key, status_symbol, status_label = "invalid-card", "!", "SUSPENDED CARD — NOT VALID"
    elif card_status_key == "superseded":
        status_key, status_symbol, status_label = "invalid-card", "!", "SUPERSEDED CARD — NOT VALID"
    elif card_status_key == "former_office":
        status_key, status_symbol, status_label = "invalid-card", "!", "FORMER OFFICE CARD — NOT VALID"
    elif card_status_key == "out_of_date":
        status_key, status_symbol, status_label = "invalid-card", "!", "OUT OF DATE CARD — NOT VALID"
    elif not membership_valid:
        status_key, status_symbol = membership_key, "!"
        status_label = {
            "revoked": "REVOKED MEMBERSHIP — CARD NOT VALID",
            "suspended": "SUSPENDED MEMBER — CARD NOT VALID",
        }.get(membership_key, f"{membership_label.upper()} MEMBER — CARD NOT VALID")
    else:
        status_key, status_symbol, status_label = "active", "✓", "VALID CARD — ACTIVE MEMBER"

    if member.parish_id:
        diocese_name = member.parish.deanery.diocese.name
    elif member.deanery_id:
        diocese_name = member.deanery.diocese.name
    else:
        diocese_name = Diocese.objects.filter(code="036").values_list("name", flat=True).first()
    parish_name = member.parish.name if member.parish_id else ""
    deanery_name = (
        member.parish.deanery.name
        if member.parish_id
        else member.deanery.name if member.deanery_id
        else ""
    )
    show_photo = bool(
        card
        and verification_token
        and card_valid
        and application.passport_photo
    )

    is_office_card = bool(card_identity and card_identity.is_office_credential)
    display_official_id = (
        card_identity.display_official_id
        if is_office_card
        else permanent_identity.official_membership_id
        if permanent_identity
        else ""
    )

    return {
        "member_name": member.full_name,
        "parish_name": parish_name,
        "deanery_name": deanery_name,
        "membership_id": (
            "" if is_office_card else permanent_identity.official_membership_id
            if permanent_identity else ""
        ),
        "uniform_id": (
            "" if is_office_card else permanent_identity.uniform_id
            if permanent_identity else ""
        ),
        "effective_membership_id": display_official_id,
        "office_card": is_office_card,
        "office_title": card_identity.office_title if is_office_card else "",
        "membership_status_label": membership_label,
        "membership_category": (
            application.get_category_display()
            if application and application.category
            else ""
        ),
        "rank": application.current_rank if application else "",
        "photo_url": (
            reverse(
                "identity_cards_web:public-membership-photo",
                kwargs={"verification_token": verification_token},
            )
            if show_photo
            else ""
        ),
        "diocese_name": diocese_name or "Nsukka Diocese",
        "status_key": status_key,
        "card_status_label": card_status_label,
        "card_status_key": card_status_key,
        "card_valid": card_valid,
        "card_active": card_valid,
        "status_label": status_label,
        "status_symbol": status_symbol,
        "verified_at": timezone.localtime(),
        "is_approved": approved,
    }


@require_GET
def public_membership_profile(request, verification_token):
    card = MembershipCard.objects.select_related(
            "member__parish__deanery__diocese",
            "member__deanery__diocese",
            "member__station",
        ).filter(verification_token=verification_token).first()
    if card is None:
        return render(request, "identity_cards/public_membership_unavailable.html", {
            "title": "Member not verified",
            "message": "This membership identity could not be verified. Contact the Diocese if you believe this is an error.",
        }, status=404)
    return render(
        request,
        "identity_cards/public_membership_profile.html",
        build_public_membership_profile_context(
            member=card.member,
            card=card,
            verification_token=verification_token,
        ),
        status=200,
    )


@require_GET
def public_membership_photo(request, verification_token):
    card = MembershipCard.objects.filter(
        verification_token=verification_token,
        status=MembershipCard.Status.ACTIVE,
        member__status=Member.Status.ACTIVE,
    ).first()
    if card is None or not card.is_valid_credential:
        raise Http404
    if not resolve_card_identity(card).identity_is_current:
        raise Http404
    application = MembershipApplication.objects.filter(
        member=card.member,
    ).order_by("-submitted_at", "-pk").first()
    if (
        application is None
        or application.stage != MembershipApplication.Stage.APPROVED
        or application.final_decision_at is None
        or not application.passport_photo
    ):
        raise Http404
    extension = application.passport_photo.name.rsplit(".", 1)[-1].lower()
    content_type = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp"}.get(extension)
    if not content_type:
        raise Http404
    response = FileResponse(application.passport_photo.open("rb"), content_type=content_type)
    response["Cache-Control"] = "public, max-age=300"
    response["X-Content-Type-Options"] = "nosniff"
    return response
