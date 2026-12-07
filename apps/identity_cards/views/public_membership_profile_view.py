from django.http import FileResponse, Http404
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET

from apps.identity_cards.models import MembershipCard, MembershipIdentity
from apps.identity_cards.services.official_identity import resolve_active_official_identity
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
    identity = MembershipIdentity.objects.filter(member=member).first()
    active_identity = resolve_active_official_identity(member)
    card_matches_current_identity = bool(
        card
        and active_identity
        and card.official_membership_id == active_identity.official_membership_id
    )
    approved = bool(
        application
        and application.stage == MembershipApplication.Stage.APPROVED
        and application.final_decision_at
    )

    if card and card.effective_status == MembershipCard.Status.EXPIRED:
        status_key, status_label, status_symbol = "expired", "EXPIRED MEMBERSHIP CARD", "!"
    elif member.status == Member.Status.SUSPENDED:
        status_key, status_label, status_symbol = "suspended", "SUSPENDED MEMBER", "×"
    elif application and application.stage == MembershipApplication.Stage.REJECTED:
        status_key, status_label, status_symbol = "rejected", "NOT APPROVED", "!"
    elif not approved or member.status == Member.Status.PENDING_REVIEW:
        status_key, status_label, status_symbol = "pending", "PENDING APPROVAL", "◷"
    elif card and card.effective_status == MembershipCard.Status.SUSPENDED:
        status_key, status_label, status_symbol = "suspended", "MEMBERSHIP CARD SUSPENDED", "×"
    elif (
        member.status != Member.Status.ACTIVE
        or identity is None
        or active_identity is None
        or (
            card is not None
            and (
                not card.is_valid_credential
                or not card_matches_current_identity
            )
        )
    ):
        status_key, status_label, status_symbol = "revoked", "REVOKED MEMBERSHIP", "!"
    else:
        status_key, status_label, status_symbol = "active", "ACTIVE MEMBER", "✓"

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
        and card.is_valid_credential
        and member.status == Member.Status.ACTIVE
        and approved
        and application.passport_photo
    )

    return {
        "member_name": member.full_name,
        "parish_name": parish_name,
        "deanery_name": deanery_name,
        "membership_id": identity.official_membership_id if identity else "",
        "uniform_id": identity.uniform_id if identity else "",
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
        "card_status_label": card.get_status_display() if card and card.effective_status == card.status else dict(MembershipCard.Status.choices).get(card.effective_status, card.effective_status.title()) if card else "No card credential",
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
