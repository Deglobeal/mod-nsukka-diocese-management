"""Navigation links for the Diocese Chairman workspace."""

from django.urls import reverse


def get_chairman_navigation(
    *, can_manage_cards, can_manage_events=False, has_identity_assignment,
    active_section=None,
):
    """Keep category ordering and route definitions shared by workspace views."""
    def link(label, route, *, section=None, active_path=None, fragment=None):
        href = reverse(route)
        if fragment:
            href = f"{href}#{fragment}"
        return {
            "label": label,
            "href": href,
            "active_section": section,
            "active_path": active_path,
        }

    categories = [
        {"label": "Dashboard", "icon": "⌂", "items": [link("Overview", "chairman:dashboard", section="overview")]},
        {"label": "Management System", "icon": "♧", "items": [
            link("Global Membership Register", "chairman:members", section="members"),
            link("Membership Registration", "members:register"),
        ]},
        {"label": "Verification & Review", "icon": "✓", "items": [
            link("Membership Applications", "chairman:dashboard", fragment="membership-applications"),
        ]},
        {"label": "Organization Management", "icon": "⌘", "items": [
            link("Deaneries", "chairman:deaneries", section="deaneries"),
            link("Parishes", "chairman:parishes", section="parishes"),
            link("Stations", "chairman:stations", section="stations"),
            link("Parish Chaplains", "chairman:parish-chaplains", active_path="parish-chaplains"),
            link("Deanery Leadership", "chairman:deanery-leadership", section="leadership"),
            link("Parish Chairmen", "chairman:parish-leadership", section="leadership", active_path="parish-chairmen"),
            link("Manage Ranks", "chairman:manage-ranks"),
        ]},
        {"label": "Report Analysis", "icon": "▥", "items": [
            link("Membership Status Summary", "chairman:dashboard", section="overview", fragment="membership-status-heading"),
            link("Downloads and Forms", "chairman:dashboard", section="overview", fragment="download-centre"),
        ]},
        {"label": "Card Management", "icon": "▣", "items": (
            [link("Membership Cards", "identity_cards_web:dashboard", active_path="membership-cards")]
            if can_manage_cards else []
        )},
        {"label": "Notification", "icon": "♧", "items": [
            link("Notification Centre", "chairman:notifications", section="notifications"),
        ]},
        {"label": "Finance & Dues", "icon": "$", "items": []},
        {"label": "Settings", "icon": "⚙", "items": [
            link("Account Security", "accounts:username-change"),
            link("Authorized Email Recovery", "accounts:account-email-recovery"),
        ]},
        {"label": "Audit Logs", "icon": "☷", "items": [
            link("Governance Activity", "chairman:audit-history", section="audit"),
        ]},
        {"label": "Help & Support", "icon": "?", "items": []},
        {"label": "Complaints & Reports", "icon": "!", "items": []},
    ]
    if can_manage_events:
        notification_index = next(
            index
            for index, category in enumerate(categories)
            if category["label"] == "Notification"
        )
        categories.insert(
            notification_index,
            {
                "label": "News & Announcements",
                "icon": "▤",
                "items": [
                    link("News Dashboard", "chairman:news-dashboard", section="news"),
                    link("Create News or Notice", "chairman:news-create"),
                    link("All News & Notices", "chairman:news-list", section="news"),
                ],
            },
        )
        categories.insert(
            notification_index + 1,
            {
                "label": "Events Management",
                "icon": "◷",
                "items": [
                    link("Events Dashboard", "chairman:event-dashboard", section="events"),
                    link("Create New Event", "chairman:event-create"),
                    link("All Events", "chairman:event-list", section="events"),
                ],
            },
        )
    category_by_label = {category["label"]: category for category in categories}
    if has_identity_assignment:
        category_by_label["Card Management"]["items"].append(
            link("Membership Identity Records", "identity_cards_web:membership-identities")
        )
    if active_section == "overview":
        category_by_label["Organization Management"]["items"].extend([
            link("Create Deanery", "chairman:deanery-create"),
            link("Create Parish", "chairman:parish-create"),
            link("Create Station", "chairman:station-create"),
        ])
    return categories


def chairman_navigation_context(shell_data, *, active_section=None, active_path=None):
    categories = get_chairman_navigation(
        can_manage_cards=shell_data["can_manage_membership_cards"],
        can_manage_events=shell_data.get("can_manage_diocesan_events", False),
        has_identity_assignment=shell_data["has_single_diocese_assignment"],
        active_section=active_section,
    )
    category_by_label = {category["label"]: category for category in categories}
    report_items = category_by_label["Report Analysis"]["items"]
    return {
        "chairman_navigation": categories,
        "chairman_topnav": {
            "membership": (
                category_by_label["Management System"]["items"]
                + category_by_label["Verification & Review"]["items"]
            ),
            "reports": report_items + category_by_label["Audit Logs"]["items"],
            "downloads": report_items[1],
            "tools": category_by_label["Organization Management"]["items"],
        },
        "active_path": active_path,
    }
