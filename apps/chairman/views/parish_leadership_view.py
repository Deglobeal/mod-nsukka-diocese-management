from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Exists, OuterRef, Q
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from apps.accounts.models import OfficeAssignment
from apps.chairman.services.parish_chairman_appointment import (
    appoint_parish_chairman,
)
from apps.chairman.services.parish_leadership_establishment import (
    appoint_established_parish_chairman,
    establish_first_parish_chairman,
)
from apps.chairman.selectors.command_dashboard import get_chairman_shell_data
from apps.chairman.navigation import chairman_navigation_context
from apps.identity_cards.models import OfficeAppointment, ReservedOffice
from apps.members.models import Member
from apps.notifications.models import EmailNotification, SponsorVerification
from apps.organizations.models import Parish
from apps.verification.models import (
    MembershipApplication,
    MembershipApplicationCorrectionRequest,
    ParishLeadershipEstablishment,
)


@login_required
@require_http_methods(["GET", "POST"])
def manage_parish_chairmen(request):
    current_chairman = OfficeAppointment.objects.filter(
        reserved_office__office_type=ReservedOffice.OfficeType.DIOCESAN_CHAIRMAN,
        reserved_office__is_active=True,
        ended_at__isnull=True,
        member__status=Member.Status.ACTIVE,
        member__account_link__user=request.user,
        member__account_link__is_active=True,
    ).filter(
        Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now())
    ).select_related("reserved_office")
    if not current_chairman.exists():
        raise PermissionDenied(
            "Only the currently appointed Diocesan Chairman can manage Parish Chairmen."
        )

    diocese_ids = tuple(
        current_chairman.values_list("reserved_office__diocese_id", flat=True)
    )
    parishes = Parish.objects.filter(
        deanery__diocese_id__in=diocese_ids,
        deanery__is_active=True,
        is_active=True,
    ).select_related("deanery").order_by("deanery__name", "name")
    selected_raw = (
        request.POST.get("parish")
        if request.method == "POST"
        else request.GET.get("parish")
    )
    try:
        selected_id = int(selected_raw) if selected_raw else None
    except (TypeError, ValueError):
        selected_id = None
    selected_parish = parishes.filter(pk=selected_id).first() if selected_id else None
    error_message = ""

    if request.method == "POST":
        try:
            if selected_parish is None:
                raise ValidationError("Select a Parish in your authorized Diocese.")
            action = request.POST.get("action", "appoint_parish_chairman")
            if action == "establish_first_parish_chairman":
                establish_first_parish_chairman(
                    actor=request.user,
                    application_id=int(request.POST.get("application_id", "")),
                    reason=request.POST.get("reason", ""),
                    confirmed=request.POST.get("confirmed") == "yes",
                )
                messages.success(
                    request,
                    "The application was advanced to Diocese final review. "
                    "Parish and Deanery review were bypassed only for this "
                    "first-Chairman consideration.",
                )
                return redirect(
                    f"{reverse('chairman:parish-leadership')}?parish={selected_parish.pk}"
                )
            if action == "appoint_established_parish_chairman":
                assignment, account_created = appoint_established_parish_chairman(
                    actor=request.user,
                    establishment_id=int(request.POST.get("establishment_id", "")),
                    confirmed=request.POST.get("confirmed") == "yes",
                )
            else:
                member_id = int(request.POST.get("member", ""))
                assignment, account_created = appoint_parish_chairman(
                    actor=request.user,
                    parish_id=selected_parish.pk,
                    member_id=member_id,
                )
        except (TypeError, ValueError):
            error_message = "Choose a valid application or active member."
        except ValidationError as error:
            error_message = "; ".join(error.messages)
        else:
            notification = EmailNotification.objects.filter(
                parish_chairman_assignment=assignment
            ).first()
            appointee = assignment.user.member_account.member.full_name
            if notification and notification.status == EmailNotification.Status.FAILED:
                messages.warning(
                    request,
                    f"{appointee} was appointed Parish Chairman for "
                    f"{selected_parish.name}, but the appointment email failed: "
                    f"{notification.last_error}",
                )
            elif notification:
                messages.success(
                    request,
                    f"{appointee} was appointed Parish Chairman for "
                    f"{selected_parish.name}. The appointment email is "
                    f"{notification.get_status_display().lower()}.",
                )
            elif account_created:
                messages.success(
                    request,
                    f"The Parish Chairman account for {selected_parish.name} is ready.",
                )
            else:
                messages.success(
                    request,
                    f"{appointee} was appointed Parish Chairman for "
                    f"{selected_parish.name}.",
                )
            return redirect(
                f"{reverse('chairman:parish-leadership')}?parish={selected_parish.pk}"
            )

    active_parish_chairman = (
        OfficeAssignment.objects.filter(
            role=OfficeAssignment.Role.PARISH_ADMIN,
            is_active=True,
            parish=selected_parish,
        )
        .select_related("user__member_account__member")
        .first()
        if selected_parish
        else None
    )
    existing_establishments = (
        ParishLeadershipEstablishment.objects.filter(parish=selected_parish)
        .select_related("application", "application__member", "appointment__user")
        .order_by("-created_at")
        if selected_parish
        else ParishLeadershipEstablishment.objects.none()
    )
    pending_establishment = existing_establishments.filter(
        status__in=(
            ParishLeadershipEstablishment.Status.AWAITING_DIOCESE,
            ParishLeadershipEstablishment.Status.READY_FOR_APPOINTMENT,
        )
    ).first()
    open_corrections = MembershipApplicationCorrectionRequest.objects.filter(
        application_id=OuterRef("pk"),
        submitted_at__isnull=True,
        revoked_at__isnull=True,
        expires_at__gt=timezone.now(),
    )
    eligible_pending_applications = (
        MembershipApplication.objects.filter(
            parish=selected_parish,
            stage__in=(
                MembershipApplication.Stage.PARISH_REVIEW,
                MembershipApplication.Stage.DEANERY_REVIEW,
            ),
        )
        .annotate(has_open_correction=Exists(open_corrections))
        .filter(has_open_correction=False)
        .exclude(
            sponsor_verification__status=SponsorVerification.Status.DISPUTED
        )
        .select_related("parish", "deanery")
        .order_by("submitted_at", "pk")
        if (
            selected_parish
            and active_parish_chairman is None
            and pending_establishment is None
        )
        else MembershipApplication.objects.none()
    )

    members = Member.objects.filter(
        parish=selected_parish,
        status=Member.Status.ACTIVE,
        membership_identity__isnull=False,
    ).select_related("membership_identity", "account_link__user").order_by(
        "last_name", "first_name", "pk"
    ) if selected_parish else Member.objects.none()

    assignments = OfficeAssignment.objects.filter(
        role=OfficeAssignment.Role.PARISH_ADMIN,
        diocese_id__in=diocese_ids,
        parish__isnull=False,
    ).select_related("parish", "parish__deanery", "user", "assigned_by").order_by(
        "parish__deanery__name", "parish__name", "-is_active", "-assigned_at"
    )

    shell_data = get_chairman_shell_data(diocese_ids=diocese_ids, user=request.user)
    context = {
        **shell_data,
        **chairman_navigation_context(
            shell_data,
            active_section="leadership",
            active_path="parish-chairmen",
        ),
        "active_section": "leadership",
        "active_path": "parish-chairmen",
        "page_title": "Parish Chairman Appointments",
        "page_description": "Appoint an active member to lead a Parish and use the Gmail email outbox for secure account setup and appointment notices.",
        "parishes": parishes,
        "selected_parish": selected_parish,
        "eligible_members": members,
        "assignments": assignments,
        "active_parish_chairman": active_parish_chairman,
        "eligible_pending_applications": eligible_pending_applications,
        "parish_leadership_establishments": existing_establishments,
        "pending_establishment": pending_establishment,
        "form_error": error_message,
    }
    return render(request, "chairman/parish_leadership.html", context)
