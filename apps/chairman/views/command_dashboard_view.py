from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils import timezone
from django.views.decorators.http import (
    require_GET,
    require_http_methods,
    require_POST,
)

from apps.notifications.models import InAppNotification
from apps.accounts.services.office_authorization import (
    authorize_diocese_chairman,
    get_active_diocesan_commander_appointments,
)
from apps.organizations.management_forms import (
    DeaneryForm,
    ParishForm,
    StationForm,
)
from apps.organizations.models import Deanery, Diocese, Parish
from apps.chairman.selectors.activity import (
    get_chairman_audit_history,
    get_chairman_inbox,
)
from apps.chairman.selectors.command_dashboard import (
    get_chairman_shell_data,
    get_deanery_detail,
    get_deanery_directory,
    get_member_directory,
    get_overview_data,
    get_parish_detail,
    get_parish_directory,
    get_station_detail,
    get_station_directory,
)
from apps.chairman.navigation import (
    chairman_application_shell_context,
    chairman_navigation_context,
)
from apps.verification.models import MembershipApplication, MembershipReview
from apps.verification.selectors.membership_review_queue import (
    get_diocese_applications_in_review,
)
from apps.identity_cards.models import ParishChaplainAppointment
from apps.identity_cards.services.parish_chaplain import appoint_parish_chaplain
from apps.identity_cards.services.chairman_activation import (
    start_transition_on_dashboard_login,
)
from apps.members.models import Member, Rank
from apps.verification.selectors.membership_review_queue import (
    get_membership_review_queue,
)
from apps.verification.views.membership_review_dashboard_view import (
    membership_review_dashboard,
)


SECTION_DETAILS = {
    "overview": (
        "Overview",
        "Diocese-wide operational statistics and membership status.",
    ),
    "members": (
        "Membership Directory",
        "Search and review member records in your authorized Diocese.",
    ),
    "deaneries": (
        "Deaneries",
        "Review deaneries and their parish and member coverage.",
    ),
    "parishes": (
        "Parishes",
        "Review parish codes, deanery, stations, members, and status.",
    ),
    "stations": (
        "Stations",
        "Review stations and their associated membership records.",
    ),
    "notifications": (
        "Notifications",
        "Membership workflow notifications addressed to you.",
    ),
    "audit": (
        "Audit History",
        "Immutable history of governance and membership activity in your authorized Diocese.",
    ),
    "events": (
        "Diocesan Events",
        "Create, schedule, publish, and review official public events.",
    ),
}

ORGANIZATION_CREATE_DETAILS = {
    "deanery": {
        "title": "Create Deanery",
        "description": "Add a Deanery to an authorized Diocese.",
        "section": "deaneries",
        "parent_field": "diocese",
        "destination": "chairman:deanery-detail",
        "success_label": "Deanery",
    },
    "parish": {
        "title": "Create Parish",
        "description": "Add a Parish to an authorized Deanery.",
        "section": "parishes",
        "parent_field": "deanery",
        "destination": "chairman:parish-detail",
        "success_label": "Parish",
    },
    "station": {
        "title": "Create Station",
        "description": "Add a Station to an authorized Parish.",
        "section": "stations",
        "parent_field": "parish",
        "destination": "chairman:station-detail",
        "success_label": "Station",
    },
}


def _render_chairman_page(
    request,
    *,
    diocese_ids,
    section,
    template,
    data=None,
):
    shell_data = get_chairman_shell_data(diocese_ids=diocese_ids, user=request.user)
    context = {
        **shell_data,
        **chairman_navigation_context(
            shell_data,
            active_section=section,
            active_path=request.resolver_match.url_name,
        ),
        **chairman_application_shell_context(
            shell_data, user=request.user, active_section=section
        ),
        "active_section": section,
        "page_title": SECTION_DETAILS[section][0],
        "page_description": SECTION_DETAILS[section][1],
        "current_path": request.path,
        "unread_notification_count": InAppNotification.objects.filter(
            recipient=request.user,
            diocese_id__in=diocese_ids,
            read_at__isnull=True,
        ).count(),
        **(data or {}),
    }
    return render(request, template, context)


def _directory_parameters(request):
    return {
        "search_query": request.GET.get("q", "").strip()[:100],
        "page_number": request.GET.get("page", 1),
    }


def _member_directory_parameters(request):
    return {
        **_directory_parameters(request),
        "deanery_id": request.GET.get("deanery", "").strip()[:20],
        "parish_id": request.GET.get("parish", "").strip()[:20],
        "station_id": request.GET.get("station", "").strip()[:20],
        "category": request.GET.get("category", "").strip()[:40],
        "status": request.GET.get("status", "").strip()[:30],
    }


@login_required
@require_http_methods(["GET", "POST"])
def manage_parish_chaplain_appointments(request):
    """Commander-only appointment page for Parish Chaplains."""
    diocese_ids = authorize_diocese_chairman(user=request.user)
    current = list(
        get_active_diocesan_commander_appointments(
            user=request.user,
        )
        .filter(reserved_office__diocese_id__in=diocese_ids)
        .select_related("reserved_office", "member")
    )
    if not current:
        raise PermissionDenied(
            "Only the currently appointed Diocesan Commander can manage Parish Chaplains."
        )
    diocese_ids = tuple({item.reserved_office.diocese_id for item in current})
    parishes = Parish.objects.filter(
        deanery__diocese_id__in=diocese_ids
    ).select_related("deanery")
    form_error = ""
    selected_parish_value = (
        request.POST.get("parish")
        if request.method == "POST"
        else request.GET.get("parish")
    )
    try:
        selected_parish_id = int(selected_parish_value) if selected_parish_value else None
    except (ValueError, TypeError):
        selected_parish_id = None
    members = Member.objects.none()
    if selected_parish_id and parishes.filter(pk=selected_parish_id).exists():
        members = Member.objects.filter(
            parish_id=selected_parish_id,
            status=Member.Status.ACTIVE,
            membership_identity__isnull=False,
        ).order_by("last_name", "first_name")
    if request.method == "POST":
        try:
            parish_id = int(selected_parish_id)
            member_id = int(request.POST.get("member", ""))
            appointment = appoint_parish_chaplain(
                actor=request.user,
                parish_id=parish_id,
                member_id=member_id,
                notes=request.POST.get("notes", "").strip()[:2000],
            )
        except (
            TypeError, ValueError, Parish.DoesNotExist, Member.DoesNotExist,
            ValidationError,
        ) as error:
            form_error = (
                "; ".join(error.messages)
                if isinstance(error, ValidationError)
                else "Choose a valid Parish and active Member."
            )
        else:
            messages.success(
                request,
                f"{appointment.member.full_name} was appointed Parish Chaplain "
                f"for {appointment.parish.name}.",
            )
            return redirect(
                f"{reverse('chairman:parish-chaplains')}?parish={appointment.parish_id}"
            )
    appointments = ParishChaplainAppointment.objects.filter(
        parish__deanery__diocese_id__in=diocese_ids,
        ended_at__isnull=True,
    ).select_related("parish", "parish__deanery", "member", "member__membership_identity")
    return _render_chairman_page(
        request,
        diocese_ids=diocese_ids,
        section="parishes",
        template="chairman/parish_chaplains.html",
        data={
            "parishes": parishes,
            "members": members,
            "appointments": appointments,
            "selected_parish_id": str(selected_parish_id or ""),
            "form_error": form_error,
            "active_path": "parish-chaplains",
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def create_organization(request, organization_type):
    diocese_ids = authorize_diocese_chairman(user=request.user)
    details = ORGANIZATION_CREATE_DETAILS.get(organization_type)
    if details is None:
        raise Http404("Organization type not found.")

    dioceses = Diocese.objects.filter(pk__in=diocese_ids).order_by("name")
    deaneries = Deanery.objects.filter(
        diocese_id__in=diocese_ids,
    ).select_related("diocese")
    parishes = Parish.objects.filter(
        deanery__diocese_id__in=diocese_ids,
    ).select_related("deanery__diocese")

    form_config = {
        "deanery": (
            DeaneryForm,
            {"dioceses": dioceses},
        ),
        "parish": (
            ParishForm,
            {"deaneries": deaneries, "include_inactive": True},
        ),
        "station": (
            StationForm,
            {"parishes": parishes, "include_inactive": True},
        ),
    }
    form_class, form_kwargs = form_config[organization_type]

    parent_field = details["parent_field"]
    parent_querysets = {
        "diocese": dioceses,
        "deanery": deaneries,
        "parish": parishes,
    }
    initial = {}
    if request.method == "GET":
        parent_id = request.GET.get(parent_field)
        if parent_id and parent_querysets[parent_field].filter(
            pk=parent_id,
        ).exists():
            initial[parent_field] = parent_id

    form = form_class(
        request.POST if request.method == "POST" else None,
        initial=initial,
        **form_kwargs,
    )
    if request.method == "POST" and form.is_valid():
        organization = form.save()
        messages.success(
            request,
            f"{details['success_label']} “{organization.name}” was "
            "created successfully.",
        )
        return redirect(details["destination"], organization.pk)

    for field in form:
        if field.errors:
            field.field.widget.attrs["aria-invalid"] = "true"
            descriptions = []
            if field.help_text:
                descriptions.append(f"{field.auto_id}_help")
            descriptions.append(f"{field.auto_id}_errors")
            field.field.widget.attrs["aria-describedby"] = " ".join(
                descriptions
            )

    return _render_chairman_page(
        request,
        diocese_ids=diocese_ids,
        section=details["section"],
        template="chairman/organization_form.html",
        data={
            "form": form,
            "organization_type": organization_type,
            "organization_label": details["success_label"],
            "page_title": details["title"],
            "page_description": details["description"],
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def command_dashboard(request):
    diocese_ids = authorize_diocese_chairman(user=request.user)
    transition = start_transition_on_dashboard_login(user=request.user)
    if request.method == "POST":
        return membership_review_dashboard(
            request,
            "diocese",
            return_url=reverse("chairman:dashboard"),
        )

    applications = (
        get_membership_review_queue(user=request.user)
        .filter(stage=MembershipApplication.Stage.DIOCESE_REVIEW)
        .prefetch_related("reviews")
        .order_by("-submitted_at")
    )
    applications_in_review = get_diocese_applications_in_review(
        diocese_ids=diocese_ids,
    )
    return _render_chairman_page(
        request,
        diocese_ids=diocese_ids,
        section="overview",
        template="chairman/command_dashboard.html",
        data={
            **get_overview_data(diocese_ids=diocese_ids),
            "show_organization_creation_actions": True,
            "applications": applications,
            "pending_count": applications.count(),
            "applications_in_review": applications_in_review,
            "applications_in_review_count": applications_in_review.count(),
            "chairman_transition": transition,
            "chairman_transition_tasks": (
                transition.transition_tasks.all() if transition else ()
            ),
            "chairman_transition_task_count": (
                transition.transition_tasks.count() if transition else 0
            ),
            "chairman_transition_completed_count": (
                transition.transition_tasks.filter(completed_at__isnull=False).count()
                if transition else 0
            ),
            "decision_choices": MembershipReview.Decision.choices,
            "ranks": Rank.objects.all(),
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def manage_ranks(request):
    diocese_ids = authorize_diocese_chairman(user=request.user)
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "create":
            try:
                rank = Rank(name=request.POST.get("name", ""))
                rank.save()
                messages.success(request, f"Rank ‘{rank.name}’ created.")
            except ValidationError as exc:
                messages.error(request, "; ".join(exc.messages))
        elif action == "delete":
            rank = get_object_or_404(Rank, pk=request.POST.get("rank_id"))
            rank.delete()
            messages.success(request, f"Rank ‘{rank.name}’ deleted.")
        return redirect("chairman:manage-ranks")
    return _render_chairman_page(
        request,
        diocese_ids=diocese_ids,
        section="overview",
        template="chairman/ranks.html",
        data={"page_title": "Manage Ranks", "ranks": Rank.objects.all()},
    )


@login_required
@require_GET
def member_directory(request):
    diocese_ids = authorize_diocese_chairman(user=request.user)
    return _render_chairman_page(
        request,
        diocese_ids=diocese_ids,
        section="members",
        template="chairman/member_directory.html",
        data=get_member_directory(
            diocese_ids=diocese_ids,
            **_member_directory_parameters(request),
        ),
    )


@login_required
@require_GET
def chairman_global_search(request):
    diocese_ids = authorize_diocese_chairman(user=request.user)
    query = request.GET.get("q", "").strip()[:100]
    members = get_member_directory(
        diocese_ids=diocese_ids,
        search_query=query,
        page_number=1,
    )["member_page"].object_list[:10] if query else []
    deaneries = get_deanery_directory(
        diocese_ids=diocese_ids,
        search_query=query,
        page_number=1,
    )["organization_page"].object_list[:10] if query else []
    parishes = get_parish_directory(
        diocese_ids=diocese_ids,
        search_query=query,
        page_number=1,
    )["organization_page"].object_list[:10] if query else []
    stations = get_station_directory(
        diocese_ids=diocese_ids,
        search_query=query,
        page_number=1,
    )["organization_page"].object_list[:10] if query else []
    applications = []
    if query:
        applications = list(
            get_membership_review_queue(user=request.user)
            .filter(
                Q(first_name__icontains=query)
                | Q(middle_name__icontains=query)
                | Q(last_name__icontains=query)
                | Q(member__first_name__icontains=query)
                | Q(member__middle_name__icontains=query)
                | Q(member__last_name__icontains=query)
                | Q(public_reference__icontains=query)
            )
            .order_by("-submitted_at", "-pk")[:10]
        )
    return _render_chairman_page(
        request,
        diocese_ids=diocese_ids,
        section="members",
        template="chairman/global_search.html",
        data={
            "page_title": "Search Results",
            "page_description": "Search authorized membership, application, and organization records.",
            "global_search_query": query,
            "global_search_members": members,
            "global_search_applications": applications,
            "global_search_deaneries": deaneries,
            "global_search_parishes": parishes,
            "global_search_stations": stations,
        },
    )


@login_required
@require_GET
def deanery_directory(request):
    diocese_ids = authorize_diocese_chairman(user=request.user)
    return _render_chairman_page(
        request,
        diocese_ids=diocese_ids,
        section="deaneries",
        template="chairman/organization_directory.html",
        data={
            "organization_type": "deanery",
            **get_deanery_directory(
                diocese_ids=diocese_ids,
                **_directory_parameters(request),
            ),
        },
    )


@login_required
@require_GET
def deanery_detail(request, deanery_id):
    diocese_ids = authorize_diocese_chairman(user=request.user)
    data = get_deanery_detail(
        diocese_ids=diocese_ids,
        deanery_id=deanery_id,
    )
    if data is None:
        raise Http404("Deanery not found.")
    return _render_chairman_page(
        request,
        diocese_ids=diocese_ids,
        section="deaneries",
        template="chairman/organization_detail.html",
        data={
            "organization_type": "deanery",
            "active_deanery_id": data["organization"].pk,
            "page_title": data["organization"].name,
            "page_description": (
                f"Deanery in {data['organization'].diocese.name}."
            ),
            **data,
        },
    )


@login_required
@require_GET
def parish_directory(request):
    diocese_ids = authorize_diocese_chairman(user=request.user)
    return _render_chairman_page(
        request,
        diocese_ids=diocese_ids,
        section="parishes",
        template="chairman/organization_directory.html",
        data={
            "organization_type": "parish",
            **get_parish_directory(
                diocese_ids=diocese_ids,
                **_directory_parameters(request),
            ),
        },
    )


@login_required
@require_GET
def parish_detail(request, parish_id):
    diocese_ids = authorize_diocese_chairman(user=request.user)
    data = get_parish_detail(
        diocese_ids=diocese_ids,
        parish_id=parish_id,
        **_directory_parameters(request),
    )
    if data is None:
        raise Http404("Parish not found.")
    return _render_chairman_page(
        request,
        diocese_ids=diocese_ids,
        section="parishes",
        template="chairman/organization_detail.html",
        data={
            "organization_type": "parish",
            "active_deanery_id": data["organization"].deanery_id,
            "active_parish_id": data["organization"].pk,
            "page_title": data["organization"].name,
            "page_description": (
                f"Parish in {data['organization'].deanery.name} Deanery."
            ),
            **data,
        },
    )


@login_required
@require_GET
def station_directory(request):
    diocese_ids = authorize_diocese_chairman(user=request.user)
    return _render_chairman_page(
        request,
        diocese_ids=diocese_ids,
        section="stations",
        template="chairman/organization_directory.html",
        data={
            "organization_type": "station",
            **get_station_directory(
                diocese_ids=diocese_ids,
                **_directory_parameters(request),
            ),
        },
    )


@login_required
@require_GET
def station_detail(request, station_id):
    diocese_ids = authorize_diocese_chairman(user=request.user)
    data = get_station_detail(
        diocese_ids=diocese_ids,
        station_id=station_id,
        **_directory_parameters(request),
    )
    if data is None:
        raise Http404("Station not found.")
    return _render_chairman_page(
        request,
        diocese_ids=diocese_ids,
        section="stations",
        template="chairman/organization_detail.html",
        data={
            "organization_type": "station",
            "active_deanery_id": data["organization"].parish.deanery_id,
            "active_parish_id": data["organization"].parish_id,
            "active_station_id": data["organization"].pk,
            "page_title": data["organization"].name,
            "page_description": (
                f"Station in {data['organization'].parish.name} Parish."
            ),
            **data,
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def chairman_membership_applications(request):
    if request.method == "POST":
        return membership_review_dashboard(
            request,
            "diocese",
            return_url=reverse("chairman:dashboard"),
        )
    authorize_diocese_chairman(user=request.user)
    return redirect("chairman:dashboard")

@login_required
@require_GET
def chairman_notifications(request):
    diocese_ids = authorize_diocese_chairman(user=request.user)
    return _render_chairman_page(
        request,
        diocese_ids=diocese_ids,
        section="notifications",
        template="chairman/notifications.html",
        data=get_chairman_inbox(
            recipient=request.user,
            diocese_ids=diocese_ids,
        ),
    )


@login_required
@require_POST
def mark_notification_read(request, notification_id):
    diocese_ids = authorize_diocese_chairman(user=request.user)
    notification = get_object_or_404(
        InAppNotification.objects.filter(
            recipient=request.user,
            diocese_id__in=diocese_ids,
        ),
        pk=notification_id,
    )

    if notification.read_at is None:
        notification.read_at = timezone.now()
        notification.save(update_fields=["read_at"])

    return redirect("chairman:notifications")


@login_required
@require_GET
def chairman_audit_history(request):
    diocese_ids = authorize_diocese_chairman(user=request.user)
    return _render_chairman_page(
        request,
        diocese_ids=diocese_ids,
        section="audit",
        template="chairman/audit_history.html",
        data={
            "audit_events": get_chairman_audit_history(
                diocese_ids=diocese_ids,
            ),
        },
    )
