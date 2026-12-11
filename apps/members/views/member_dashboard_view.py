"""Public identity lookup and authenticated member dashboard."""

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.cache import never_cache

from apps.identity_cards.models import MembershipIdentity
from apps.organizations.models import Diocese
from apps.members.models import Member, MemberAccount
from apps.identity_cards.services.official_identity import resolve_active_office_identity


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
def member_dashboard(request):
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
                {"label": "Membership Identity", "icon": "▣", "href": reverse("members:portal")},
                {"label": "Communication settings", "icon": "♧", "href": reverse("members:communication_settings")},
                {"label": "Emergency medical profile", "icon": "✚", "href": reverse("medical:member-profile")},
            ]},
        ],
        "bottom_navigation": [
            {"label": "Home", "icon": "⌂", "href": reverse("members:dashboard"), "active": True},
            {"label": "Identity", "icon": "▣", "href": reverse("members:portal")},
            {"label": "Communication", "icon": "♧", "href": reverse("members:communication_settings")},
            {"label": "Medical", "icon": "✚", "href": reverse("medical:member-profile")},
        ],
        "show_application_footer": True,
    }
    return render(request, "members/member_dashboard.html", context)
