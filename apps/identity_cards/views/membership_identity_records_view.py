from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import render

from apps.identity_cards.models import MembershipCard, MembershipIdentity
from apps.audit.models import AuditEvent
from apps.verification.models import MembershipApplication
from apps.identity_cards.views.membership_card_dashboard_view import (
    _get_diocese_assignment,
)
from apps.chairman.navigation import diocesan_dashboard_shell_context


@login_required
def membership_identity_records(request):
    assignment = _get_diocese_assignment(request.user)
    diocese = assignment.diocese

    identity_scope = Q(member__parish__deanery__diocese=diocese) | Q(
        member__deanery__diocese=diocese
    )
    if diocese.code == "036":
        direct_members = MembershipApplication.objects.filter(
            stage=MembershipApplication.Stage.APPROVED,
            final_decision_at__isnull=False,
            category__in=MembershipApplication.CATEGORIES_WITH_OPTIONAL_ORGANIZATION,
            parish__isnull=True,
            deanery__isnull=True,
            member__parish__isnull=True,
            member__deanery__isnull=True,
            member_id__isnull=False,
        ).values("member_id")
        identity_scope |= Q(member_id__in=direct_members)

    identities = list(
        MembershipIdentity.objects.filter(identity_scope)
        .select_related(
            "member",
            "member__parish",
            "member__parish__deanery",
            "member__deanery",
        )
        .order_by("official_membership_id")
    )
    active_cards = (
        MembershipCard.objects.filter(
            member_id__in=[identity.member_id for identity in identities],
            status=MembershipCard.Status.ACTIVE,
            member__status="active",
        )
        .select_related("member")
        .order_by("-issued_at", "-pk")
    )
    active_cards_by_member = {}
    for card in active_cards:
        active_cards_by_member.setdefault(card.member_id, card)
    for identity in identities:
        identity.active_card = active_cards_by_member.get(identity.member_id)

    return render(
        request,
        "identity_cards/membership_identity_records.html",
        {
            **diocesan_dashboard_shell_context(
                request, active_section="members", active_path="membership-identities"
            ),
            "diocese": diocese,
            "identities": identities,
            "identity_count": len(identities),
            "identity_history": AuditEvent.objects.filter(
                diocese=diocese,
                action__in=(
                    AuditEvent.Action.OFFICIAL_IDENTITY_ACTIVATED,
                    AuditEvent.Action.OFFICIAL_IDENTITY_RESTORED,
                ),
            ).select_related("actor")[:250],
        },
    )
