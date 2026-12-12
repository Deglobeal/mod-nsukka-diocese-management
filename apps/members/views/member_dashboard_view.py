"""Authenticated member portal and the retained public identity lookup."""

import mimetypes
from datetime import timedelta
from types import SimpleNamespace

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache

from apps.attendance.models import AttendanceEvent, AttendanceRecord, AttendanceRegistration
from apps.chairman.models import DiocesanEvent
from apps.identity_cards.models import MembershipCard, MembershipIdentity
from apps.identity_cards.services.official_identity import (
    resolve_active_office_identity,
    resolve_card_identity,
)
from apps.members.models import Member, MemberAccount
from apps.notifications.models import InAppNotification
from apps.organizations.models import Diocese
from apps.verification.models import MembershipApplication


PORTAL_SECTIONS = {
    "dashboard", "events", "profile", "identity", "card", "verification",
    "organization", "corrections", "registrations", "dues", "payment",
    "payment-history", "receipts", "notifications", "announcements",
    "support", "account",
}


def _member_account(user):
    link = (
        MemberAccount.objects.select_related(
            "member__parish__deanery__diocese",
            "member__deanery__diocese",
            "member__station",
        )
        .filter(user=user, is_active=True)
        .first()
    )
    if link is None:
        raise PermissionDenied(
            "An active member account linked to your official record is required."
        )
    return link


def _member_event_scope(member):
    """Build the member's exact organizational event visibility scope."""
    parish = member.parish
    deanery = parish.deanery if parish else member.deanery
    diocese = deanery.diocese if deanery else Diocese.objects.filter(code="036").first()
    if diocese is None:
        return AttendanceEvent.objects.none(), None

    scope = Q(
        diocese_id=diocese.pk,
        deanery__isnull=True,
        parish__isnull=True,
        station__isnull=True,
    )
    if deanery:
        scope |= Q(
            diocese_id=diocese.pk,
            deanery_id=deanery.pk,
            parish__isnull=True,
            station__isnull=True,
        )
    if parish:
        scope |= Q(
            diocese_id=diocese.pk,
            parish_id=parish.pk,
            station__isnull=True,
        )
    if member.station_id:
        scope |= Q(
            diocese_id=diocese.pk,
            station_id=member.station_id,
        )
    return AttendanceEvent.objects.filter(scope), diocese


def _portal_urls(*, preview=False):
    route_name = (
        "members:portal-preview-section"
        if preview
        else "members:section"
    )

    def section_url(section):
        if section == "dashboard":
            return (
                reverse("members:portal-preview")
                if preview
                else reverse("members:portal")
            )
        return reverse(route_name, kwargs={"section": section})

    return {
        "dashboard": section_url("dashboard"),
        "events": section_url("events"),
        "profile": section_url("profile"),
        "identity": section_url("identity"),
        "dues": section_url("dues"),
        "notifications": section_url("notifications"),
        "announcements": section_url("announcements"),
        "registrations": section_url("registrations"),
        "account": section_url("account"),
    }


def _portal_navigation(active_section, *, preview=False):
    def section_item(label, icon, section):
        return {
            "label": label,
            "icon": icon,
            "url": (
                reverse(
                    "members:portal-preview-section",
                    kwargs={"section": section},
                )
                if preview
                else reverse("members:section", kwargs={"section": section})
            ),
            "active": active_section == section,
        }

    def route_item(label, icon, route_name, *, active=False):
        return {
            "label": label,
            "icon": icon,
            "url": (
                reverse(
                    "members:portal-preview-section",
                    kwargs={
                        "section": (
                            "registrations"
                            if route_name == "attendance:member-history"
                            else "account"
                        )
                    },
                )
                if preview
                else reverse(route_name)
            ),
            "active": active,
        }

    return [
        {"label": "Overview", "items": [section_item("Dashboard", "▦", "dashboard")]},
        {"label": "Membership Services", "items": [
            section_item("My Profile", "●", "profile"),
            section_item("Membership Identity", "▣", "identity"),
            section_item("Digital Membership Card", "▤", "card"),
            section_item("Membership Verification", "✓", "verification"),
            section_item("My Organization", "⌂", "organization"),
            section_item("Profile Correction Requests", "☷", "corrections"),
        ]},
        {"label": "Activities & Participation", "items": [
            section_item("Events & Programmes", "▦", "events"),
            section_item("My Event Registrations", "◷", "registrations"),
            route_item("Attendance History", "◉", "attendance:member-history"),
            route_item("Participation Records", "♧", "attendance:member-history"),
        ]},
        {"label": "Financial Services", "items": [
            section_item("My Dues", "₦", "dues"),
            section_item("Make Payment", "▰", "payment"),
            section_item("Payment History", "↻", "payment-history"),
            section_item("Receipts", "▤", "receipts"),
        ]},
        {"label": "Communication", "items": [
            section_item("Notifications", "♧", "notifications"),
            section_item("Announcements", "⚑", "announcements"),
            route_item("Communication Settings", "⚙", "members:communication_settings"),
            section_item("Help & Support", "?", "support"),
        ]},
        {"label": "Account Management", "items": [
            route_item("Account Security", "▣", "accounts:username-change"),
            route_item("Change Password", "⌑", "accounts:password-change"),
            section_item("Settings", "⚙", "account"),
        ]},
    ]


def _portal_context(request, section):
    account = _member_account(request.user)
    member = account.member
    profile = getattr(member, "profile", None)
    identity = MembershipIdentity.objects.filter(member=member).first()
    member_card_history = list(
        MembershipCard.objects.filter(member=member)
        .select_related("replaces_card")
        .prefetch_related("status_events")
        .order_by("-issued_at", "-pk")
    )
    for card in member_card_history:
        card.identity_resolution = resolve_card_identity(card)
        card.history_status_label = dict(MembershipCard.Status.choices).get(
            card.identity_resolution.card_status,
            card.identity_resolution.card_status.replace("_", " ").title(),
        )
    active_card = next(
        (
            card
            for card in member_card_history
            if card.identity_resolution.card_status == MembershipCard.Status.ACTIVE
        ),
        None,
    )
    approved_application = MembershipApplication.objects.filter(
        member=member,
        stage=MembershipApplication.Stage.APPROVED,
    ).order_by("-final_decision_at", "-pk").first()
    photo_application = MembershipApplication.objects.filter(
        member=member,
        stage=MembershipApplication.Stage.APPROVED,
        passport_photo__gt="",
    ).order_by("-updated_at", "-pk").first()

    event_scope, diocese = _member_event_scope(member)
    now = timezone.now()
    upcoming_events = list(
        event_scope.filter(
            status=AttendanceEvent.Status.OPEN,
            starts_at__gte=now,
        ).select_related(
            "event_type", "diocese", "deanery", "parish", "station",
            "linked_diocesan_event",
        ).order_by("starts_at", "pk")[:4]
    )
    registered_event_ids = set(
        AttendanceRegistration.objects.filter(
            member=member,
            status=AttendanceRegistration.Status.REGISTERED,
            event_id__in=[event.pk for event in upcoming_events],
        ).values_list("event_id", flat=True)
    )
    for event in upcoming_events:
        event.member_is_registered = event.pk in registered_event_ids

    all_member_events = list(
        event_scope.filter(
            status__in=(
                AttendanceEvent.Status.OPEN,
                AttendanceEvent.Status.IN_PROGRESS,
            ),
            ends_at__gte=now,
        ).select_related(
            "event_type", "diocese", "deanery", "parish", "station",
            "linked_diocesan_event",
        ).order_by("starts_at", "pk")
    )
    all_registered_ids = set(
        AttendanceRegistration.objects.filter(
            member=member,
            status=AttendanceRegistration.Status.REGISTERED,
            event_id__in=[event.pk for event in all_member_events],
        ).values_list("event_id", flat=True)
    )
    for event in all_member_events:
        event.member_is_registered = event.pk in all_registered_ids

    attendance_records = list(
        AttendanceRecord.objects.filter(member=member)
        .select_related("event", "event__event_type")
        .order_by("-checked_in_at", "-created_at", "-pk")[:5]
    )
    registrations = list(
        AttendanceRegistration.objects.filter(
            member=member,
            status=AttendanceRegistration.Status.REGISTERED,
        ).select_related("event", "event__event_type")
        .order_by("-registered_at", "-pk")[:5]
    )
    member_registrations = AttendanceRegistration.objects.filter(
        member=member,
    ).select_related(
        "event", "event__event_type",
    ).order_by("-registered_at", "-pk")[:50]
    recent_activity = [
        {
            "label": "Attendance recorded",
            "detail": row.event.name,
            "when": row.checked_in_at or row.created_at,
            "icon": "✓",
        }
        for row in attendance_records
    ] + [
        {
            "label": "Event registration",
            "detail": row.event.name,
            "when": row.registered_at,
            "icon": "▦",
        }
        for row in registrations
    ]
    recent_activity.sort(key=lambda row: row["when"], reverse=True)

    organizational_updates = DiocesanEvent.objects.none()
    if diocese:
        organizational_updates = DiocesanEvent.objects.filter(
            diocese=diocese,
            visibility=DiocesanEvent.Visibility.PUBLIC,
            status=DiocesanEvent.Status.PUBLISHED,
        ).filter(
            Q(ends_at__gte=now) | Q(ends_at__isnull=True)
        ).order_by("starts_at", "-published_at")[:3]

    notifications = InAppNotification.objects.filter(
        recipient=request.user,
    ).order_by("-created_at", "-pk")[:5]
    unread_count = InAppNotification.objects.filter(
        recipient=request.user,
        read_at__isnull=True,
    ).count()
    parish = member.parish
    deanery = parish.deanery if parish else member.deanery
    profile_photo_url = (
        reverse("members:profile-photo") if photo_application else ""
    )

    return {
        "account_link": account,
        "member": member,
        "profile": profile,
        "identity_record": identity,
        "active_card": active_card,
        "member_card_history": member_card_history,
        "approved_application": approved_application,
        "profile_photo_url": profile_photo_url,
        "avatar_initials": (
            f"{member.first_name[:1]}{member.last_name[:1]}".upper()
        ),
        "parish": parish,
        "deanery": deanery,
        "diocese": diocese,
        "upcoming_events": upcoming_events,
        "all_member_events": all_member_events,
        "upcoming_event_count": event_scope.filter(
            status=AttendanceEvent.Status.OPEN,
            starts_at__gte=now,
        ).count(),
        "attendance_count": AttendanceRecord.objects.filter(
            member=member,
            checked_in_at__isnull=False,
        ).count(),
        "member_registrations": member_registrations,
        "recent_activity": recent_activity[:6],
        "organizational_updates": organizational_updates,
        "notifications": notifications,
        "unread_notification_count": unread_count,
        "active_section": section,
        "navigation_groups": _portal_navigation(section),
        "portal_urls": _portal_urls(),
        "registration_date": (
            profile.admission_date if profile and profile.admission_date
            else approved_application.final_decision_at.date()
            if approved_application and approved_application.final_decision_at
            else member.created_at.date()
        ),
    }



@never_cache
@login_required
def member_portal_preview(request, section='dashboard'):
    """Development-only visual preview using in-memory sample data."""
    if not settings.DEBUG or not request.user.is_superuser:
        raise Http404
    if section not in PORTAL_SECTIONS:
        raise Http404

    now = timezone.now()

    member = SimpleNamespace(
        full_name="Demo Ordinary Member",
        first_name="Demo",
        last_name="Member",
        status="active",
        get_status_display=lambda: "Active",
    )

    identity = SimpleNamespace(
        official_membership_id="DEMO-MOD036/001/000123",
    )

    parish = SimpleNamespace(name="Saint Theresa's Cathedral Parish")
    deanery = SimpleNamespace(name="Nsukka")
    diocese = SimpleNamespace(name="Nsukka Diocese")

    upcoming_events = [
        SimpleNamespace(
            name="Diocesan Formation Programme",
            starts_at=now + timedelta(days=12),
            venue="Nsukka Diocese",
            get_scope_label=lambda: "Nsukka Diocese",
            public_linked_event=None,
            member_is_registered=False,
        ),
        SimpleNamespace(
            name="Parish Members' General Meeting",
            starts_at=now + timedelta(days=25),
            venue="Saint Theresa's Cathedral Parish",
            get_scope_label=lambda: "Parish",
            public_linked_event=None,
            member_is_registered=True,
        ),
    ]

    recent_activity = [
        SimpleNamespace(
            icon="✓",
            label="Event attendance recorded",
            detail="Diocesan programme",
            when=now - timedelta(days=3),
        ),
        SimpleNamespace(
            icon="▦",
            label="Event registration completed",
            detail="Parish members' meeting",
            when=now - timedelta(days=6),
        ),
    ]

    context = {
        "member": member,
        "profile": None,
        "identity_record": identity,
        "active_card": None,
        "approved_application": None,
        "profile_photo_url": None,
        "avatar_initials": "DM",
        "parish": parish,
        "deanery": deanery,
        "diocese": diocese,
        "upcoming_events": upcoming_events,
        "all_member_events": upcoming_events,
        "upcoming_event_count": len(upcoming_events),
        "attendance_count": 8,
        "member_registrations": [],
        "recent_activity": recent_activity,
        "organizational_updates": [],
        "notifications": [],
        "unread_notification_count": 0,
        "active_section": section,
        "navigation_groups": _portal_navigation(section, preview=True),
        "registration_date": now.date() - timedelta(days=180),
        "preview_mode": True,
        "portal_urls": _portal_urls(preview=True),
    }

    return render(request, "members/member_dashboard.html", context)

@never_cache
@login_required
def member_dashboard(request, section="dashboard"):
    if section not in PORTAL_SECTIONS:
        raise Http404
    context = _portal_context(request, section)
    return render(request, "members/member_dashboard.html", context)


@never_cache
@login_required
def member_profile_photo(request):
    """Serve only the logged-in member's own private registration photo."""
    account = _member_account(request.user)
    application = MembershipApplication.objects.filter(
        member=account.member,
        stage=MembershipApplication.Stage.APPROVED,
        passport_photo__gt="",
    ).order_by("-updated_at", "-pk").first()
    if application is None or not application.passport_photo:
        raise Http404
    try:
        application.passport_photo.open("rb")
    except (OSError, FileNotFoundError):
        raise Http404
    response = FileResponse(
        application.passport_photo,
        content_type=(
            mimetypes.guess_type(application.passport_photo.name)[0]
            or "application/octet-stream"
        ),
    )
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@never_cache
def public_identity_lookup(request):
    """Retain the existing non-sensitive ID + uniform-ID lookup separately."""
    error_message = ""
    identity = None

    if request.method == "POST":
        official_id = request.POST.get("official_membership_id", "").strip()
        uniform_id = request.POST.get("uniform_id", "").strip().upper()
        if not official_id or not uniform_id:
            error_message = "Enter both your official membership ID and uniform ID."
        else:
            identity = MembershipIdentity.objects.select_related(
                "member__parish__deanery__diocese",
                "member__deanery__diocese",
                "member__station",
            ).filter(
                official_membership_id=official_id,
                uniform_id=uniform_id,
            ).first()
            if identity is None:
                error_message = (
                    "The Membership ID and Uniform ID could not be verified together."
                )

    context = {"error_message": error_message, "identity": identity}
    if identity:
        member = identity.member
        parish = member.parish
        deanery = getattr(parish, "deanery", None) or member.deanery
        diocese = getattr(deanery, "diocese", None)
        if diocese is None:
            diocese = Diocese.objects.filter(code="036").first()
        context.update({
            "member": member,
            "identity_record": identity,
            "parish_name": str(parish) if parish else "Not assigned",
            "station_name": str(member.station) if member.station_id else "Not assigned",
            "deanery_name": str(deanery) if deanery else "Direct Diocese",
            "diocese_name": str(diocese) if diocese else "Not available",
            "active_office_identity": resolve_active_office_identity(member),
            "permanent_membership_id": identity.official_membership_id,
        })
    return render(request, "members/identity_lookup.html", context)

@never_cache
def member_portal(request):
    """Verify both issued membership identifiers and show basic identity data."""
    error_message = ""
    identity = None

    if request.method == "POST":
        official_id = request.POST.get(
            "official_membership_id", ""
        ).strip()
        uniform_id = request.POST.get("uniform_id", "").strip().upper()

        if not official_id or not uniform_id:
            error_message = (
                "Enter both your official membership ID and uniform ID."
            )
        else:
            identity = (
                MembershipIdentity.objects.select_related(
                    "member__parish__deanery__diocese",
                    "member__deanery__diocese",
                    "member__station",
                ).filter(
                    official_membership_id=official_id,
                    uniform_id=uniform_id,
                ).first()
            )
            if identity is None:
                error_message = (
                    "The Membership ID and Uniform ID could not be verified together."
                )

    context = {
        "error_message": error_message,
        "card": None,
        "identity": identity,
        "shell_variant": "public-member",
        "shell_heading": None,
        "shell_description": None,
        "shell_eyebrow": None,
        "page_title": None,
        "page_description": None,
        "shell_profile": None,
        "header_profile": None,
        "hero_background_image": "",
        "hero_identity": "",
        "hero_status": None,
        "hero_actions": [],
        "show_dashboard_hero": False,
        "notification_url": None,
        "top_navigation_items": [],
        "footer_navigation": [],
        "shell_home_url": reverse("members:portal"),
        "sidebar_label": "Member services",
        "navigation_groups": [
            {"label": "Overview", "items": [
                {"label": "Membership lookup", "icon": "▦", "href": "#membership-lookup", "active": True},
            ]},
            {"label": "Membership Services", "items": [
                {"label": "Communication settings", "icon": "♧", "href": reverse("members:communication_settings")},
                *([
                    {"label": "Emergency medical profile", "icon": "✚", "href": reverse("medical:member-profile")},
                ] if request.user.is_authenticated else []),
            ]},
        ],
        "bottom_navigation": [
            {"label": "Portal", "icon": "⌂", "href": reverse("members:portal"), "active": True},
            {"label": "Communication", "icon": "♧", "href": reverse("members:communication_settings")},
            *([
                {"label": "Medical", "icon": "✚", "href": reverse("medical:member-profile")},
            ] if request.user.is_authenticated else []),
        ],
        "show_application_footer": True,
    }

    if identity is not None:
        member = identity.member
        parish = member.parish
        deanery = getattr(parish, "deanery", None)
        if deanery is None:
            deanery = member.deanery
        diocese = getattr(deanery, "diocese", None)
        if diocese is None:
            diocese = Diocese.objects.filter(code="036").first()

        context.update({
            "member": member,
            "identity_record": identity,
            "parish_name": str(parish) if parish else "Not assigned",
            "station_name": (
                str(member.station) if member.station_id
                else "Not assigned"
            ),
            "deanery_name": (
                str(deanery) if deanery else "Direct Diocese"
            ),
            "diocese_name": (
                str(diocese) if diocese else "Not available"
            ),
            "active_office_identity": resolve_active_office_identity(member),
            "permanent_membership_id": identity.official_membership_id,
        })

    return render(
        request,
        "members/member_portal.html",
        context,
    )

@login_required
@never_cache
def legacy_member_dashboard(request):
    """Render the signed-in member's own linked membership dashboard."""
    account = (
        MemberAccount.objects.select_related(
            "member__parish__deanery__diocese",
            "member__deanery__diocese",
            "member__station",
        )
        .filter(
            user=request.user,
            is_active=True,
            member__status=Member.Status.ACTIVE,
        )
        .first()
    )
    if account is None:
        raise PermissionDenied(
            "An active account linked to your own official membership is required."
        )

    member = account.member
    parish = member.parish
    deanery = parish.deanery if parish else member.deanery
    diocese = deanery.diocese if deanery else Diocese.objects.filter(code="036").first()
    identity = MembershipIdentity.objects.filter(member=member).first()
    active_office_identity = resolve_active_office_identity(member)
    initials = "".join(
        name[0].upper()
        for name in (member.first_name, member.last_name)
        if name
    )[:2]
    full_name = member.full_name

    context = {
        "shell_variant": "member-dashboard",
        "shell_sidebar_id": "member-nav",
        "shell_home_url": reverse("members:dashboard"),
        "sidebar_label": "Member navigation",
        "shell_heading": None,
        "page_title": None,
        "hero_heading": f"Welcome back, {full_name}",
        "hero_identity": (
            f"M.O.D. Member · {identity.official_membership_id}"
            if identity else "M.O.D. Member"
        ),
        "hero_status": {
            "label": member.get_status_display(),
            "variant": "success",
        },
        "shell_profile": {
            "name": full_name,
            "identifier": identity.official_membership_id if identity else "",
            "subtitle": "M.O.D. Member",
            "initials": initials or "M",
        },
        "header_profile": {
            "name": full_name,
            "subtitle": "M.O.D. Member",
            "initials": initials or "M",
            "menu_items": [
                {"label": "Dashboard", "href": reverse("members:dashboard")},
                {"label": "Communication settings", "href": reverse("members:communication_settings")},
            ],
        },
        "hero_background_image": "images/branding/st_theresa.jpeg",
        "member": member,
        "membership_identity": identity,
        "membership_id_status": "Issued" if identity else "Pending",
        "permanent_membership_id": identity.official_membership_id if identity else "Not available",
        "parish_name": str(parish) if parish else "Not assigned",
        "deanery_name": str(deanery) if deanery else "Direct Diocese",
        "diocese_name": str(diocese) if diocese else "Not available",
        "active_office_identity": active_office_identity,
        "notification_url": None,
        "navigation_groups": [
            {"label": "Overview", "items": [
                {"label": "Dashboard", "icon": "▦", "href": reverse("members:dashboard"), "active": True},
            ]},
            {"label": "Membership Services", "items": [
                {"label": "Membership Identity", "icon": "▣", "href": reverse("members:identity_lookup")},
                {"label": "Communication settings", "icon": "♧", "href": reverse("members:communication_settings")},
                {"label": "Emergency medical profile", "icon": "✚", "href": reverse("medical:member-profile")},
            ]},
        ],
        "bottom_navigation": [
            {"label": "Home", "icon": "⌂", "href": reverse("members:dashboard"), "active": True},
            {"label": "Identity", "icon": "▣", "href": reverse("members:identity_lookup")},
            {"label": "Communication", "icon": "♧", "href": reverse("members:communication_settings")},
            {"label": "Medical", "icon": "✚", "href": reverse("medical:member-profile")},
        ],
        "show_application_footer": True,
    }
    return render(request, "members/member_dashboard_legacy.html", context)

def member_portal_router(request, section="dashboard"):
    """Keep public POST verification while serving the authenticated portal on GET."""
    if request.method == "POST":
        return member_portal(request)
    return member_dashboard(request, section=section)
