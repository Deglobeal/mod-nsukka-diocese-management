from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Exists, OuterRef, Q
from django.shortcuts import redirect, render
from django.utils import timezone

from apps.accounts.models import OfficeAssignment
from apps.accounts.services.office_authorization import (
    authorize_diocese_chairman,
)
from apps.identity_cards.services.official_identity import (
    resolve_active_office_identity,
    resolve_card_identity,
    resolve_permanent_membership_identity,
)
from apps.identity_cards.forms.membership_card_issuance_form import (
    MembershipCardIssuanceForm,
)
from apps.identity_cards.models import (
    MembershipCard,
    MembershipCardStatusEvent,
    OfficeAppointment,
    ReservedOffice,
)
from apps.members.models import Member
from apps.verification.models import MembershipApplication
from apps.identity_cards.selectors.membership_card_dashboard import (
    eligible_members_for_card_issuance,
)
from apps.identity_cards.services.membership_card_issuance import (
    issue_membership_card,
)
from apps.chairman.navigation import diocesan_dashboard_shell_context


def _get_active_chairman_assignment(user):
    if user.is_superuser:
        raise PermissionDenied(
            "Card issuance is reserved to the active Diocesan Commander account."
        )
    appointments = list(
        OfficeAppointment.objects.filter(
            reserved_office__office_type=ReservedOffice.OfficeType.DIOCESAN_COMMANDER,
            reserved_office__is_active=True,
            appointed_at__lte=timezone.now(),
            ended_at__isnull=True,
            member__status=Member.Status.ACTIVE,
            member__account_link__user=user,
            member__account_link__is_active=True,
        ).filter(
            Q(expires_at__isnull=True)
            | Q(expires_at__gt=timezone.now())
        )
        .select_related("reserved_office__diocese", "member")
        .order_by("-appointed_at", "-pk")[:2]
    )
    if len(appointments) != 1:
        raise PermissionDenied(
            "Only the currently active Diocesan Commander can manage membership cards."
        )
    appointment = appointments[0]
    assignments = list(
        OfficeAssignment.objects.filter(
            user=user,
            role=OfficeAssignment.Role.DIOCESE_ADMIN,
            is_active=True,
            diocese=appointment.reserved_office.diocese,
            deanery__isnull=True,
            parish__isnull=True,
        )
            .select_related("diocese")
        .order_by("diocese__name", "diocese_id")[:2]
    )

    if not assignments:
        raise PermissionDenied(
            "An active Diocese Administrator assignment is required."
        )

    if len(assignments) > 1:
        raise PermissionDenied(
            "This account has active Diocese Administrator assignments "
            "in multiple dioceses. Select a single Diocese before using "
            "the membership-card dashboard."
        )

    return assignments[0]


def _get_diocese_assignment(user):
    """Return an assigned Diocese scope covered by a current Commander appointment."""
    authorized_dioceses = authorize_diocese_chairman(user=user)
    assignments = list(
        OfficeAssignment.objects.filter(
            user=user,
            role=OfficeAssignment.Role.DIOCESE_ADMIN,
            is_active=True,
            deanery__isnull=True,
            parish__isnull=True,
            diocese_id__in=authorized_dioceses,
        ).select_related("diocese").order_by("diocese__name", "diocese_id")[:2]
    )
    if len(assignments) != 1:
        raise PermissionDenied(
            "A single active Diocese assignment covered by the Commander "
            "appointment is required."
        )
    return assignments[0]


@login_required
def membership_card_dashboard(request):
    assignment = _get_active_chairman_assignment(request.user)
    diocese = assignment.diocese

    form = MembershipCardIssuanceForm(diocese=diocese)
    eligible_members = eligible_members_for_card_issuance(diocese=diocese)

    if request.method == "POST":
        form = MembershipCardIssuanceForm(
            request.POST,
            diocese=diocese,
        )

        if form.is_valid():
            try:
                card = issue_membership_card(
                    member_id=form.cleaned_data["member"].pk,
                    issuer=request.user,
                    official_membership_id=(
                        form.cleaned_data["official_membership_id"]
                    ),
                    reason=form.cleaned_data["reason"],
                    expires_at=form.cleaned_data.get("expires_at"),
                )
            except PermissionDenied as exc:
                raise PermissionDenied(str(exc)) from exc
            except ValidationError as exc:
                for error in exc.messages:
                    form.add_error(None, error)
            else:
                messages.success(
                    request,
                    f"Membership identity issued for "
                    f"{card.member.full_name}. "
                    f"Uniform ID: {card.uniform_id}.",
                )
                return redirect("identity_cards_web:dashboard")

    card_scope = Q(member__parish__deanery__diocese=diocese) | Q(
        member__deanery__diocese=diocese
    )
    if diocese.code == "036":
        unassigned_member_ids = MembershipApplication.objects.filter(
            stage=MembershipApplication.Stage.APPROVED,
            category__in=MembershipApplication.CATEGORIES_WITH_OPTIONAL_ORGANIZATION,
            member__parish__isnull=True,
            member__deanery__isnull=True,
            member_id__isnull=False,
        ).values("member_id")
        card_scope |= Q(member_id__in=unassigned_member_ids)

    superseding_cards = MembershipCard.objects.filter(replaces_card_id=OuterRef("pk"))
    other_active_cards = MembershipCard.objects.filter(
        member_id=OuterRef("member_id"),
        status=MembershipCard.Status.ACTIVE,
    ).exclude(pk=OuterRef("pk"))
    cards = (
        MembershipCard.objects.filter(card_scope)
        .distinct()
        .annotate(
            has_replacement=Exists(superseding_cards),
            has_other_active_card=Exists(other_active_cards),
        )
        .select_related(
            "member",
            "member__parish",
            "member__parish__deanery",
            "member__deanery",
            "issued_by",
        )
        .order_by("-issued_at", "official_membership_id")
    )
    card_rows = list(cards)
    for card in card_rows:
        card.identity_resolution = resolve_card_identity(card)

    member_scope = Q(parish__deanery__diocese=diocese) | Q(deanery__diocese=diocese)
    if diocese.code == "036":
        member_scope |= Q(pk__in=unassigned_member_ids)
    registered_members = list(
        Member.objects.filter(member_scope, membership_cards__in=card_rows)
        .distinct()
        .select_related("membership_identity", "parish__deanery", "deanery")
        .order_by("last_name", "first_name", "pk")
    )
    cards_by_member = {}
    for card in card_rows:
        cards_by_member.setdefault(card.member_id, []).append(card)
    for member in registered_members:
        member.permanent_identity = resolve_permanent_membership_identity(member)
        member.current_office_identity = resolve_active_office_identity(member)
        member.card_history = cards_by_member.get(member.pk, [])

    context = {
        **diocesan_dashboard_shell_context(
            request, active_section="members", active_path="membership-cards"
        ),
        "diocese": diocese,
        "form": form,
        "eligible_member_count": eligible_members_for_card_issuance(
            diocese=diocese
        ).count(),
        "eligible_members": eligible_members,
        "cards": card_rows,
        "registered_members": registered_members,
        "member_record_count": len(registered_members),
        "issued_card_count": len(card_rows),
        "card_history": MembershipCardStatusEvent.objects.filter(card__in=cards)
        .select_related("card__member", "actor", "chairman_appointment__member")[:250],
        "chairman_is_available": OfficeAppointment.objects.filter(
            reserved_office__diocese=diocese,
            reserved_office__office_type=ReservedOffice.OfficeType.DIOCESAN_COMMANDER,
            reserved_office__is_active=True,
            appointed_at__lte=timezone.now(),
            ended_at__isnull=True,
            member__status="active",
        ).filter(
            Q(expires_at__isnull=True)
            | Q(expires_at__gt=timezone.now())
        ).exists(),
    }
    return render(
        request,
        "identity_cards/dashboard.html",
        context,
    )
