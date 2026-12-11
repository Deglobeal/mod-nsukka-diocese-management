from django.urls import reverse


def member_dashboard_shell_context(*, request, member, active_page):
    """Return the shared General Membership shell for an authorized member."""
    identity = getattr(member, "membership_identity", None)
    full_name = member.full_name
    initials = "".join(
        part[0].upper() for part in full_name.split() if part
    )[:2] or "M"
    home_url = reverse("members:dashboard")
    communication_url = reverse("members:communication_settings")
    medical_url = reverse("medical:member-profile")
    portal_url = reverse("members:identity_lookup")
    security_url = reverse("accounts:username-change")
    dashboard_item = {
        "label": "Dashboard", "icon": "▦", "href": home_url,
        "active": active_page == "dashboard",
    }
    profile = {
        "name": full_name,
        "identifier": identity.official_membership_id if identity else "",
        "subtitle": "General Membership",
        "initials": initials,
        "menu_items": [
            {"label": "Dashboard", "href": home_url},
            {"label": "Sign out", "href": reverse("accounts:logout"), "post": True},
        ],
    }
    return {
        "shell_variant": "member-dashboard",
        "shell_sidebar_id": "member-nav",
        "shell_home_url": home_url,
        "sidebar_label": "General Membership navigation",
        "shell_heading": "General Membership",
        "page_title": {
            "dashboard": "Member Dashboard",
            "communication": "Communication Settings",
            "medical": "Emergency Medical Profile",
            "attendance": "My Attendance History",
            "settings": "Account Security",
        }.get(active_page, "Member Dashboard"),
        "shell_profile": profile,
        "header_profile": profile,
        "shell_scope_label": "Membership",
        "shell_scope_items": [member.parish.name] if member.parish_id else [],
        "navigation_groups": [
            {"label": "Overview", "items": [dashboard_item]},
            {"label": "Membership Services", "items": [
                {
                    "label": "Membership Identity", "icon": "▣",
                    "href": portal_url, "active": False,
                },
                {
                    "label": "Communication Settings", "icon": "♧",
                    "href": communication_url,
                    "active": active_page == "communication",
                },
                {
                    "label": "Emergency Medical Profile", "icon": "✚",
                    "href": medical_url, "active": active_page == "medical",
                },
                {
                    "label": "Attendance History", "icon": "◉",
                    "href": reverse("attendance:member-history"),
                    "active": active_page == "attendance",
                },
                {
                    "label": "Account Security", "icon": "⚙",
                    "href": security_url, "active": active_page == "settings",
                },
            ]},
        ],
        "bottom_navigation": [
            {"label": "Home", "icon": "⌂", "href": home_url, "active": active_page == "dashboard"},
            {"label": "Communication", "icon": "♧", "href": communication_url, "active": active_page == "communication"},
            {"label": "Medical", "icon": "✚", "href": medical_url, "active": active_page == "medical"},
        ],
        "show_application_footer": True,
    }
