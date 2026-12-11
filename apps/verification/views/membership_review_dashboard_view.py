from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import OuterRef, Q, Subquery
from django.http import Http404, HttpResponseRedirect
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from apps.accounts.models import OfficeAssignment
from apps.accounts.services.office_authorization import (
    authorize_diocese_chairman,
)
from apps.organizations.models import Diocese
from apps.verification.models import MembershipApplication, MembershipReview
from apps.verification.selectors.membership_review_queue import (
    get_membership_review_queue,
)
from apps.verification.services.membership_approval import (
    record_membership_review,
)
from apps.notifications.services.application_correction_notifications import (
    queue_application_correction_notification,
)


DASHBOARD_CONFIG = {
    "parish": {
        "role": OfficeAssignment.Role.PARISH_ADMIN,
        "stage": MembershipApplication.Stage.PARISH_REVIEW,
        "review_level": MembershipReview.ReviewLevel.PARISH,
        "title": "Parish Commander Dashboard",
        "description": "Review membership applications submitted to your parish.",
    },
    "deanery": {
        "role": OfficeAssignment.Role.DEANERY_ADMIN,
        "stage": MembershipApplication.Stage.DEANERY_REVIEW,
        "review_level": MembershipReview.ReviewLevel.DEANERY,
        "title": "Deanery Commander Dashboard",
        "description": "Review applications forwarded from parishes in your deanery.",
    },
    "diocese": {
        "role": OfficeAssignment.Role.DIOCESE_ADMIN,
        "stage": MembershipApplication.Stage.DIOCESE_REVIEW,
        "review_level": MembershipReview.ReviewLevel.DIOCESE,
        "title": "Diocesan Commander Dashboard",
        "description": "Conduct the final diocesan review of membership applications.",
    },
}


def _assignment_scope_label(assignment, level):
    if level == "parish":
        return assignment.parish.name
    if level == "deanery":
        return assignment.deanery.name
    return assignment.diocese.name


def _dashboard_shell_context(
    request, *, dashboard_level, config, scope_labels, active_page="dashboard",
    hide_header_brand=False,
):
    dashboard_name = reverse(
        f"membership_review_dashboard:{dashboard_level}"
    )
    display_name = request.user.get_full_name() or request.user.get_username()
    initials = "".join(part[0].upper() for part in display_name.split() if part)[:2]
    logout = {"label": "Sign out", "href": reverse("accounts:logout"), "post": True}
    if dashboard_level == "deanery":
        nav_groups = [
            {"label": "Overview", "items": [
                {"label": "Dashboard", "icon": "▦", "href": dashboard_name, "active": active_page == "dashboard"},
            ]},
            {"label": "Organization Management", "items": [
                {"label": "Create and Manage Parishes", "icon": "⌂", "href": reverse("organizations:manage"), "active": active_page == "organization"},
            ]},
            {"label": "Membership Review", "items": [
                {"label": "Review Queue", "icon": "☷", "href": f"{dashboard_name}#membership-review-queue", "active": active_page in {"review", "application"}},
            ]},
        ]
        bottom = [
            {"label": "Home", "icon": "⌂", "href": dashboard_name, "active": active_page == "dashboard"},
            {"label": "Review", "icon": "☷", "href": f"{dashboard_name}#membership-review-queue"},
            {"label": "Parishes", "icon": "⌂", "href": reverse("organizations:manage"), "active": active_page == "organization"},
        ]
    else:
        members_url = reverse("membership_review_dashboard:parish_members")
        nav_groups = [
            {"label": "Overview", "items": [
                {"label": "Dashboard", "icon": "▦", "href": dashboard_name, "active": active_page == "dashboard"},
            ]},
            {"label": "Membership Services", "items": [
                {"label": "Membership Decisions", "icon": "✓", "href": f"{dashboard_name}#parish-decisions"},
                {"label": "Manage Parish Members — Search, View and Edit Records", "icon": "☷", "href": members_url, "active": active_page == "members"},
            ]},
            {"label": "Membership Review", "items": [
                {"label": "Review Queue", "icon": "☷", "href": f"{dashboard_name}#membership-review-queue", "active": active_page in {"review", "application"}},
            ]},
        ]
        bottom = [
            {"label": "Home", "icon": "⌂", "href": dashboard_name, "active": active_page == "dashboard"},
            {"label": "Decisions", "icon": "✓", "href": f"{dashboard_name}#parish-decisions"},
            {"label": "Members", "icon": "☷", "href": members_url, "active": active_page == "members"},
        ]
    profile = {
        "name": display_name,
        "subtitle": config["title"].replace(" Dashboard", ""),
        "initials": initials,
        "menu_items": [logout],
    }
    return {
        "shell_variant": "office",
        "shell_heading": None,
        "shell_description": None,
        "shell_eyebrow": None,
        "page_title": None,
        "page_description": None,
        "show_dashboard_hero": False,
        "hero_background_image": "",
        "hero_identity": "",
        "hero_status": None,
        "notification_url": None,
        "top_navigation_items": [],
        "footer_navigation": [],
        "shell_home_url": dashboard_name,
        "shell_hide_header_brand": hide_header_brand,
        "shell_header_area_class": (
            "office-review-topbar__brand-area" if hide_header_brand else ""
        ),
        "shell_menu_class": "office-review-menu-toggle" if hide_header_brand else "",
        "sidebar_label": config["title"],
        "shell_profile": profile,
        "header_profile": profile,
        "shell_scope_label": "Authorized scope",
        "shell_scope_items": scope_labels,
        "navigation_groups": nav_groups,
        "bottom_navigation": bottom,
        "show_application_footer": True,
        "hero_heading": config["title"],
        "hero_eyebrow": "M.O.D. NSUKKA DIOCESE",
        "hero_subtitle": config["description"],
        "hero_scope_items": scope_labels,
        "hero_scope_label": "Authorized scope",
        "hero_actions": ([{
            "label": "Create and Manage Parishes",
            "href": reverse("organizations:manage"),
        }] if dashboard_level == "deanery" else []),
    }


def office_review_shell_context(request, *, dashboard_level, active_page):
    """Build the correct Parish or Deanery shell after view authorization."""
    config = DASHBOARD_CONFIG[dashboard_level]
    assignments = OfficeAssignment.objects.filter(
        user=request.user,
        role=config["role"],
        is_active=True,
    ).select_related("diocese", "deanery", "parish")
    scope_labels = sorted({
        _assignment_scope_label(assignment, dashboard_level)
        for assignment in assignments
    })
    return _dashboard_shell_context(
        request,
        dashboard_level=dashboard_level,
        config=config,
        scope_labels=scope_labels,
        active_page=active_page,
    )


@login_required
@require_http_methods(["GET", "POST"])
def membership_review_dashboard(request, dashboard_level, return_url=None):
    config = DASHBOARD_CONFIG.get(dashboard_level)
    if config is None:
        raise Http404("Dashboard not found.")

    if dashboard_level == "diocese":
        authorized_dioceses = authorize_diocese_chairman(user=request.user)
        scope_labels = list(
            Diocese.objects.filter(pk__in=authorized_dioceses)
            .order_by("name")
            .values_list("name", flat=True)
        )
    else:
        assignments = list(
            OfficeAssignment.objects.filter(
                user=request.user,
                role=config["role"],
                is_active=True,
            ).select_related("diocese", "deanery", "parish")
        )
        if not assignments:
            raise PermissionDenied(
                "You do not have an active assignment for this dashboard."
            )
        scope_labels = sorted({
            _assignment_scope_label(assignment, dashboard_level)
            for assignment in assignments
        })

    if dashboard_level == "diocese" and request.method == "GET":
        return redirect(reverse("chairman:dashboard"))

    review_return_url = return_url or request.path

    if request.method == "POST":
        application_id = request.POST.get("application_id", "").strip()
        decision = request.POST.get("decision", "").strip()
        comments = request.POST.get("comments", "").strip()

        if not application_id.isdigit():
            messages.error(request, "Select a valid membership application.")
            return redirect(review_return_url)

        allowed_decisions = {
            choice[0] for choice in MembershipReview.Decision.choices
        }
        if decision not in allowed_decisions:
            messages.error(request, "Select a valid review decision.")
            return redirect(review_return_url)

        if len(comments) > 5000:
            messages.error(request, "Comments must not exceed 5,000 characters.")
            return redirect(review_return_url)

        try:
            review = record_membership_review(
                application_id=int(application_id),
                reviewer=request.user,
                review_level=config["review_level"],
                decision=decision,
                comments=comments,
            )
        except MembershipApplication.DoesNotExist:
            raise Http404("Membership application not found.")
        except PermissionDenied:
            raise
        except ValidationError as exc:
            messages.error(
                request,
                "Review could not be recorded: " + " ".join(exc.messages),
            )
            return redirect(review_return_url)

        messages.success(request, f"Review recorded: {review.get_decision_display()}.")
        if decision == MembershipReview.Decision.NEEDS_INFORMATION:
            queued = queue_application_correction_notification(review=review, request=request)
            if not queued:
                messages.warning(request, "The review is saved, but the applicant could not be notified by SMS. Please contact them using the details on file.")
        return redirect(review_return_url)

    applications = (
        get_membership_review_queue(user=request.user)
        .filter(stage=config["stage"])
        .prefetch_related("reviews")
        .order_by("-submitted_at")
    )

    parish_decision_groups = []
    if dashboard_level == "parish":
        parish_ids = [
            assignment.parish_id
            for assignment in assignments
            if assignment.parish_id
        ]

        parish_scope = (
            Q(parish_id__in=parish_ids)
            | Q(parish__isnull=True, member__parish_id__in=parish_ids)
        )

        def scoped_applications():
            return (
                MembershipApplication.objects
                .filter(parish_scope)
                .select_related("member", "parish")
                .prefetch_related("reviews")
                .distinct()
                .order_by("-submitted_at")
            )

        decision_levels = [
            ("parish", "Parish Decision", MembershipReview.ReviewLevel.PARISH),
            ("deanery", "Deanery Decision", MembershipReview.ReviewLevel.DEANERY),
            ("diocese", "Diocese Decision", MembershipReview.ReviewLevel.DIOCESE),
        ]
        decision_types = [
            ("approved", "Approved", MembershipReview.Decision.APPROVED),
            ("declined", "Declined", MembershipReview.Decision.REJECTED),
            (
                "needs-correction",
                "Needs Correction",
                MembershipReview.Decision.NEEDS_INFORMATION,
            ),
        ]

        for level_key, level_title, review_level in decision_levels:
            decision_lists = []
            for decision_key, decision_title, review_decision in decision_types:
                decision_lists.append({
                    "key": f"{level_key}-{decision_key}",
                    "title": decision_title,
                    "applications": scoped_applications()
                    .annotate(
                        latest_level_decision=Subquery(
                            MembershipReview.objects.filter(
                                application_id=OuterRef("pk"),
                                review_level=review_level,
                            )
                            .order_by("-reviewed_at", "-pk")
                            .values("decision")[:1]
                        )
                    )
                    .filter(latest_level_decision=review_decision),
                })

            parish_decision_groups.append({
                "key": level_key,
                "title": level_title,
                "decisions": decision_lists,
                "total_count": sum(
                    decision_list["applications"].count()
                    for decision_list in decision_lists
                ),
            })

    return render(
        request,
        f"verification/dashboards/{dashboard_level}.html",
        {
            "dashboard_level": dashboard_level,
            "dashboard_title": config["title"],
            "dashboard_description": config["description"],
            "scope_labels": scope_labels,
            "applications": applications,
            "pending_count": applications.count(),
            "decision_choices": MembershipReview.Decision.choices,
            "parish_decision_groups": parish_decision_groups,
            **_dashboard_shell_context(
                request,
                dashboard_level=dashboard_level,
                config=config,
                scope_labels=scope_labels,
                hide_header_brand=True,
            ),
        },
    )


def parish_chairman_dashboard(request):
    return membership_review_dashboard(request, "parish")


def deanery_chairman_dashboard(request):
    return membership_review_dashboard(request, "deanery")


@login_required
@require_http_methods(["GET", "POST"])
def diocese_chairman_dashboard(request):
    if request.method == "POST":
        return membership_review_dashboard(
            request,
            "diocese",
            return_url=reverse("chairman:dashboard"),
        )

    authorize_diocese_chairman(user=request.user)
    return HttpResponseRedirect(reverse("chairman:dashboard"))
