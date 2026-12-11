"""Navigation links for the Diocesan Commander workspace."""

from django.urls import reverse


def get_chairman_navigation(
    *, can_manage_cards, can_manage_events=False, has_identity_assignment,
    active_section=None, active_path=None,
):
    """Keep category ordering and route definitions shared by workspace views."""
    def link(label, route, *, section=None, active_path=None, fragment=None):
        href = reverse(route)
        if fragment:
            href = f"{href}#{fragment}"
        return {
            "label": label,
            "href": href,
            "route_name": route.rsplit(":", 1)[-1],
            "active_section": section,
            "active_path": active_path,
            "fragment": fragment,
        }

    def pending(label):
        return {"label": label, "href": None, "pending": True}

    def items(labels, implemented=None):
        implemented = implemented or {}
        return [implemented.get(label) or pending(label) for label in labels]

    dashboard = link("Command Overview", "chairman:dashboard", section="overview")
    member_directory = link("Membership Directory", "chairman:members", section="members")
    status_summary = link(
        "Membership Status Reports", "chairman:dashboard", section="overview",
        fragment="membership-status-heading",
    )
    downloads = link(
        "Downloads and Forms", "chairman:dashboard", section="overview",
        fragment="download-centre",
    )
    cards_link = (
        link(
            "Card Issuance", "identity_cards_web:dashboard",
            active_path="membership-cards",
        )
        if can_manage_cards else None
    )

    categories = [
        {"label": "Command Overview", "icon": "⌂", "items": [dashboard]},
        {"label": "Command Approval Centre", "icon": "✓", "prominent": True,
         "items": items([
             "All Pending Approvals", "All Pending Applications", "Membership Applications",
             "Membership Status Decisions", "Profile Corrections",
             "Membership Transfers", "Rank Changes and Promotions",
             "Leadership Appointments", "Organization Approvals",
             "Finance and Dues Approvals", "Complaints and Disciplinary Decisions",
             "Card Revocation Requests", "Events and Programme Approvals",
             "Decision History",
         ], {
             "Membership Applications": link(
                 "Membership Applications", "chairman:dashboard", section="overview",
                 fragment="membership-applications",
             ),
             "All Pending Applications": link(
                 "All Pending Applications", "chairman:dashboard", section="overview",
                 fragment="applications-in-progress",
             ),
         })},
        {"label": "Membership Management", "icon": "♧", "items": items([
            "Membership Directory", "Member Registration Records", "Member Details",
            "Membership Identity", "Membership Categories", "Membership Status",
            "Membership Verification History", "Suspended Membership Records",
            "Reinstated Membership Records", "Transferred Membership Records",
            "Membership History", "Manage Ranks",
        ], {
            "Membership Directory": member_directory,
            "Membership Identity": (
                link("Membership Identity", "identity_cards_web:membership-identities",
                     active_path="membership-identities") if has_identity_assignment else None
            ),
            "Manage Ranks": link("Manage Ranks", "chairman:manage-ranks"),
        })},
        {"label": "Organization Management", "icon": "⌘", "items": items([
            "Diocese Structure", "Deanery Management", "Parish Management",
            "Station Management", "Organizational Directory", "Create Deanery",
            "Create Parish", "Create Station", "Organizational Changes", "Organizational History",
            "Organization Statistics",
        ], {
            "Diocese Structure": link("Diocese Structure", "chairman:deaneries", section="deaneries"),
            "Deanery Management": pending("Deanery Management"),
            "Parish Management": link("Parish Management", "chairman:parishes", section="parishes"),
            "Station Management": link("Station Management", "chairman:stations", section="stations"),
            "Organizational Directory": pending("Organizational Directory"),
            "Create Deanery": link("Create Deanery", "chairman:deanery-create"),
            "Create Parish": link("Create Parish", "chairman:parish-create"),
            "Create Station": link("Create Station", "chairman:station-create"),
        })},
        {"label": "Leadership Management", "icon": "♙", "items": items([
            "Office Directory", "Diocesan Office Holders", "Deanery Office Holders",
            "Parish Office Holders", "Current Appointments", "Vacant Positions",
            "Appoint an Officer", "Pending Appointment Invitations",
            "Accepted Appointments", "Parish Commander Establishment",
            "Deanery Commander Establishment", "Leadership Succession",
            "Appointment Commencement", "Former Office Holders", "Appointment History",
            "Parish Chaplains",
        ], {
            "Deanery Office Holders": link("Deanery Office Holders", "chairman:deanery-leadership", section="leadership"),
            "Parish Office Holders": pending("Parish Office Holders"),
            "Parish Commander Establishment": link("Parish Commander Establishment", "chairman:parish-leadership", section="leadership", active_path="parish-chairmen"),
            "Deanery Commander Establishment": link("Deanery Commander Establishment", "chairman:deanery-leadership", section="leadership"),
            "Parish Chaplains": link("Parish Chaplains", "chairman:parish-chaplains", section="leadership", active_path="parish-chaplains"),
        })},
        {"label": "Card Management", "icon": "▣", "items": items([
            "Card Issuance", "Card Printing", "Card Reprinting", "Card Verification",
            "Card Revocation Requests", "Revoked Cards", "Card Replacement", "Card History",
        ], {"Card Issuance": cards_link} if can_manage_cards else {})},
        {"label": "Finance and Dues", "icon": "$", "items": items([
            "Finance Overview", "Member Dues", "Dues Posting", "Payment Records",
            "Outstanding Dues", "Dues Adjustments", "Dues Waivers",
            "Expenditure Requests", "Expenditure Approvals", "Financial Transactions",
            "Financial Statements", "Financial Reports",
        ])},
        {"label": "Events and Programmes", "icon": "◷", "items": items([
            "Programme Management", "Programme Proposals", "Event Creation",
            "Event Authorization", "Event Calendar", "Attendance Management",
            "Participation Records", "Event Reports", "Event History",
            "Create Attendance Record",
        ], {
            "Programme Management": link("Programme Management", "chairman:event-dashboard", section="events"),
            "Event Creation": link("Event Creation", "chairman:event-create", section="events"),
            "Event Calendar": link("Event Calendar", "chairman:event-list", section="events"),
            "Attendance Management": link("Attendance Management", "attendance:dashboard", section="attendance"),
            "Create Attendance Record": link("Create Attendance Record", "attendance:event-create", section="attendance"),
        } if can_manage_events else {
            "Attendance Management": link("Attendance Management", "attendance:dashboard", section="attendance"),
            "Create Attendance Record": link("Create Attendance Record", "attendance:event-create", section="attendance"),
        })},
        {"label": "Complaints and Discipline", "icon": "!", "items": items([
            "Complaints Received", "Member Reports", "Disciplinary Cases",
            "Investigation Records", "Evidence and Supporting Documents",
            "Disciplinary Recommendations", "Disciplinary Decisions", "Case History",
        ])},
        {"label": "Reports and Analytics", "icon": "▥", "items": items([
            "Membership Reports", "Membership Growth", "Parish Membership Statistics",
            "Deanery Membership Statistics", "Direct Diocese Membership Reports",
            "Verification Reports", "Membership Status Reports", "Transfer Reports",
            "Rank and Promotion Reports", "Leadership Reports", "Appointment Reports",
            "Card Reports", "Financial and Dues Reports", "Expenditure Reports",
            "Events and Attendance Reports", "Complaints and Disciplinary Reports",
            "Downloads and Forms",
        ], {"Membership Status Reports": status_summary,
            "Downloads and Forms": downloads})},
        {"label": "Notifications and Communication", "icon": "♧", "items": items([
            "Notifications", "Pending Approval Notifications", "Appointment Notifications",
            "Official Announcements", "Member Communications", "Office Invitations",
            "Notification History",
        ], {
            "Notifications": link("Notifications", "chairman:notifications", section="notifications"),
            "Official Announcements": link(
                "Official Announcements", "chairman:announcements",
                section="announcements", active_path="announcements",
            ),
        })},
        {"label": "Audit and Accountability", "icon": "☷", "items": items([
            "Audit Logs", "Approval History", "Membership Decision History",
            "Appointment Audit", "Organizational Change Audit", "Financial Audit",
            "Disciplinary Decision Audit", "Card Revocation Audit", "Account Activity",
            "System Action History",
        ], {"Audit Logs": link("Audit Logs", "chairman:audit-history", section="audit")})},
        {"label": "Settings and Support", "icon": "⚙", "items": items([
            "Office Account Profile", "Office Account Security", "Password and Recovery",
            "Notification Preferences", "Help and Support",
        ], {
            "Office Account Security": link("Office Account Security", "accounts:username-change", section="settings"),
            "Password and Recovery": link("Password and Recovery", "accounts:account-email-recovery", section="settings"),
        })},
    ]
    has_explicit_match = any(
        item.get("href") and active_path and (
            (item.get("active_path") and item.get("active_path") == active_path)
            or (item.get("route_name") == active_path and not item.get("fragment"))
        )
        for category in categories
        for item in category["items"]
    )
    for index, category in enumerate(categories):
        section_matches = [
            item for item in category["items"]
            if item.get("href") and item.get("active_section") == active_section
        ]
        if has_explicit_match or (active_section == "overview" and index != 0):
            section_matches = []
        explicit_match = next(
            (
                item for item in category["items"]
                if active_path and item.get("href") and (
                    (item.get("active_path") and item.get("active_path") == active_path)
                    or (item.get("route_name") == active_path and not item.get("fragment"))
                )
            ),
            None,
        )
        selected = explicit_match or (section_matches[0] if section_matches else None)
        for item in category["items"]:
            item["active"] = item is selected
        category["active"] = (
            (index == 0 and active_section == "overview" and not has_explicit_match)
            or bool(selected)
        )
    return categories


def chairman_navigation_context(shell_data, *, active_section=None, active_path=None):
    categories = get_chairman_navigation(
        can_manage_cards=shell_data["can_manage_membership_cards"],
        can_manage_events=shell_data.get("can_manage_diocesan_events", False),
        has_identity_assignment=shell_data["has_single_diocese_assignment"],
        active_section=active_section,
        active_path=active_path,
    )
    category_by_label = {category["label"]: category for category in categories}

    def find_item(category_label, item_label):
        category = category_by_label.get(category_label)
        if category is not None:
            item = next(
                (item for item in category.get("items", ())
                 if item.get("label") == item_label),
                None,
            )
            if item is not None:
                return item
        return {"label": item_label, "href": None, "pending": True}

    membership_item = find_item("Membership Management", "Membership Directory")
    report_item = find_item("Reports and Analytics", "Membership Status Reports")
    downloads_item = find_item("Reports and Analytics", "Downloads and Forms")
    audit_item = find_item("Audit and Accountability", "Audit Logs")
    return {
        "chairman_navigation": categories,
        "chairman_topnav": {
            "membership": [membership_item],
            "reports": [report_item, audit_item],
            "downloads": downloads_item,
        },
        "active_path": active_path,
    }


def chairman_application_shell_context(
    shell_data, *, user, active_section=None, active_path=None
):
    """Presentation-only configuration for the shared application shell."""
    initials = "".join(
        part[0].upper()
        for part in (user.get_full_name() or user.get_username()).split()
        if part
    )[:2]
    bottom_navigation = [
        {"label": "Home", "icon": "⌂", "href": reverse("chairman:dashboard"), "active": active_section == "overview"},
        {
            "label": "Attendance" if active_section == "attendance" else "Activity",
            "icon": "◉" if active_section == "attendance" else "▥",
            "href": reverse("attendance:dashboard") if active_section == "attendance" else reverse("chairman:audit-history"),
            "active": active_section in {"attendance", "audit"},
        },
        {"label": "Alerts", "icon": "♧", "href": reverse("chairman:notifications"), "active": active_section == "notifications"},
    ]
    if shell_data["can_manage_membership_cards"]:
        bottom_navigation.append({
            "label": "Records" if active_path == "membership-identities" else "Cards",
            "icon": "▣",
            "href": (
                reverse("identity_cards_web:membership-identities")
                if active_path == "membership-identities"
                else reverse("identity_cards_web:dashboard")
            ),
            "active": active_path in {"membership-cards", "membership-identities"},
        })
    else:
        bottom_navigation.append({
            "label": "Units",
            "icon": "⌘",
            "href": reverse("chairman:deaneries"),
            "active": active_section in {"deaneries", "parishes", "stations"},
        })
    bottom_navigation.append({
        "label": "Parishes",
        "icon": "⌖",
        "href": reverse("chairman:parishes"),
        "active": active_section == "parishes",
    })
    return {
        "shell_variant": "office",
        "show_dashboard_hero": False,
        "notification_url": None,
        "header_profile": None,
        "top_navigation_items": [],
        "footer_navigation": [],
        "shell_header_area_class": "chairman-topbar__brand-area",
        "shell_menu_class": "chairman-menu-toggle",
        "shell_hide_header_brand": True,
        "shell_sidebar_id": "chairman-nav",
        "shell_home_url": reverse("chairman:dashboard"),
        "shell_heading": None,
        "hero_heading": f"Welcome back, {user.get_full_name() or user.get_username()}.",
        "shell_eyebrow": "DIOCESE OPERATIONS",
        "shell_scope_label": "Authorized Diocese",
        "shell_scope_items": shell_data["dashboard_scopes"],
        "sidebar_label": "Diocesan Commander navigation",
        "shell_profile": {
            "name": user.get_full_name() or user.get_username(),
            "subtitle": "Diocesan Commander",
            "initials": initials,
        },
        "sidebar_label": "Diocesan Commander navigation",
        "bottom_navigation": bottom_navigation,
        "show_application_footer": True,
    }


def diocesan_dashboard_shell_context(
    request, *, active_section="members", active_path=None
):
    """Return the established Diocesan Commander shell after its auth check."""
    from apps.accounts.services.office_authorization import (
        authorize_diocese_chairman,
    )
    from apps.chairman.selectors.command_dashboard import get_chairman_shell_data

    diocese_ids = authorize_diocese_chairman(user=request.user)
    shell_data = get_chairman_shell_data(
        diocese_ids=diocese_ids,
        user=request.user,
    )
    return {
        **shell_data,
        "dashboard_template": "chairman/layout.html",
        **chairman_navigation_context(
            shell_data,
            active_section=active_section,
            active_path=active_path or active_section,
        ),
        **chairman_application_shell_context(
            shell_data,
            user=request.user,
            active_section=active_section,
            active_path=active_path or active_section,
        ),
        "active_section": active_section,
    }
