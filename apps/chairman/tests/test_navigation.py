from urllib.parse import urlsplit
from unittest.mock import patch

from django.test import SimpleTestCase
from django.urls import resolve

from apps.chairman.navigation import get_chairman_navigation


REQUIRED_NAVIGATION = {
    "Command Overview": ["Command Overview"],
    "Command Approval Centre": [
        "All Pending Approvals", "Membership Applications",
        "Membership Status Decisions", "Profile Corrections",
        "Membership Transfers", "Rank Changes and Promotions",
        "Leadership Appointments", "Organization Approvals",
        "Finance and Dues Approvals", "Complaints and Disciplinary Decisions",
        "Card Revocation Requests", "Events and Programme Approvals",
        "Decision History",
    ],
    "Membership Management": [
        "Membership Directory", "Member Registration Records", "Member Details",
        "Membership Identity", "Membership Categories", "Membership Status",
        "Membership Verification History", "Suspended Membership Records",
        "Reinstated Membership Records", "Transferred Membership Records",
        "Membership History", "Manage Ranks",
    ],
    "Organization Management": [
        "Diocese Structure", "Deanery Management", "Parish Management",
        "Station Management", "Organizational Directory", "Create Deanery",
        "Create Parish", "Create Station", "Organizational Changes", "Organizational History",
        "Organization Statistics",
    ],
    "Leadership Management": [
        "Office Directory", "Diocesan Office Holders", "Deanery Office Holders",
        "Parish Office Holders", "Current Appointments", "Vacant Positions",
        "Appoint an Officer", "Pending Appointment Invitations",
        "Accepted Appointments", "Parish Commander Establishment",
        "Deanery Commander Establishment", "Leadership Succession",
        "Appointment Commencement", "Former Office Holders", "Appointment History",
        "Parish Chaplains",
    ],
    "Card Management": [
        "Card Issuance", "Card Printing", "Card Reprinting", "Card Verification",
        "Card Revocation Requests", "Revoked Cards", "Card Replacement", "Card History",
    ],
    "Finance and Dues": [
        "Finance Overview", "Member Dues", "Dues Posting", "Payment Records",
        "Outstanding Dues", "Dues Adjustments", "Dues Waivers",
        "Expenditure Requests", "Expenditure Approvals", "Financial Transactions",
        "Financial Statements", "Financial Reports",
    ],
    "Events and Programmes": [
        "Programme Management", "Programme Proposals", "Event Creation",
        "Event Authorization", "Event Calendar", "Attendance Management",
        "Participation Records", "Event Reports", "Event History",
        "Create Attendance Record",
    ],
    "Complaints and Discipline": [
        "Complaints Received", "Member Reports", "Disciplinary Cases",
        "Investigation Records", "Evidence and Supporting Documents",
        "Disciplinary Recommendations", "Disciplinary Decisions", "Case History",
    ],
    "Reports and Analytics": [
        "Membership Reports", "Membership Growth", "Parish Membership Statistics",
        "Deanery Membership Statistics", "Direct Diocese Membership Reports",
        "Verification Reports", "Membership Status Reports", "Transfer Reports",
        "Rank and Promotion Reports", "Leadership Reports", "Appointment Reports",
        "Card Reports", "Financial and Dues Reports", "Expenditure Reports",
        "Events and Attendance Reports", "Complaints and Disciplinary Reports",
        "Downloads and Forms",
    ],
    "Notifications and Communication": [
        "Notifications", "Pending Approval Notifications", "Appointment Notifications",
        "Official Announcements", "Member Communications", "Office Invitations",
        "Notification History",
    ],
    "Audit and Accountability": [
        "Audit Logs", "Approval History", "Membership Decision History",
        "Appointment Audit", "Organizational Change Audit", "Financial Audit",
        "Disciplinary Decision Audit", "Card Revocation Audit", "Account Activity",
        "System Action History",
    ],
    "Settings and Support": [
        "Office Account Profile", "Office Account Security", "Password and Recovery",
        "Notification Preferences", "Help and Support",
    ],
}


class CommanderNavigationTests(SimpleTestCase):
    def navigation(self, **overrides):
        options = {
            "can_manage_cards": True,
            "can_manage_events": True,
            "has_identity_assignment": True,
        }
        options.update(overrides)
        return get_chairman_navigation(**options)

    def test_all_required_groups_and_submenus_are_present_in_order(self):
        navigation = self.navigation()
        self.assertEqual(
            [group["label"] for group in navigation],
            list(REQUIRED_NAVIGATION),
        )
        for group in navigation:
            with self.subTest(group=group["label"]):
                self.assertEqual(
                    [item["label"] for item in group["items"]],
                    REQUIRED_NAVIGATION[group["label"]],
                )

    def test_every_enabled_destination_resolves_and_pending_items_are_not_links(self):
        for group in self.navigation():
            for item in group["items"]:
                with self.subTest(group=group["label"], item=item["label"]):
                    if item.get("href"):
                        self.assertTrue(resolve(urlsplit(item["href"]).path))
                    else:
                        self.assertTrue(item.get("pending"))

    def test_active_destination_selects_its_item_and_expands_its_group(self):
        navigation = self.navigation(active_section="members")
        membership = next(
            group for group in navigation if group["label"] == "Membership Management"
        )
        directory = next(
            item for item in membership["items"]
            if item["label"] == "Membership Directory"
        )
        self.assertTrue(membership["active"])
        self.assertTrue(directory["active"])
        self.assertFalse(next(
            group for group in navigation if group["label"] == "Command Overview"
        )["active"])

    def test_explicit_nested_destination_overrides_dashboard_default(self):
        navigation = self.navigation(
            active_section="overview",
            active_path="manage-ranks",
        )
        management = next(
            group for group in navigation if group["label"] == "Membership Management"
        )
        self.assertTrue(management["active"])
        self.assertTrue(next(
            item for item in management["items"] if item["label"] == "Manage Ranks"
        )["active"])
        self.assertFalse(next(
            group for group in navigation if group["label"] == "Command Overview"
        )["active"])

    def test_card_and_event_links_are_hidden_when_commander_lacks_capability(self):
        navigation = self.navigation(
            can_manage_cards=False,
            can_manage_events=False,
            has_identity_assignment=False,
        )
        by_label = {group["label"]: group for group in navigation}
        for label in ("Card Issuance", "Membership Identity", "Programme Management", "Event Creation"):
            item = next(
                item
                for group in navigation
                for item in group["items"]
                if item["label"] == label
            )
            self.assertIsNone(item["href"])
            self.assertTrue(item["pending"])
        self.assertTrue(by_label["Events and Programmes"]["items"])

    def test_disabled_card_destination_is_not_resolved(self):
        from django.urls import reverse as django_reverse

        def guarded_reverse(route, *args, **kwargs):
            if route == "identity_cards_web:dashboard":
                raise AssertionError("Disabled card destination was resolved")
            return django_reverse(route, *args, **kwargs)

        with patch("apps.chairman.navigation.reverse", side_effect=guarded_reverse):
            navigation = self.navigation(can_manage_cards=False)

        card_issuance = next(
            item for group in navigation for item in group["items"]
            if item["label"] == "Card Issuance"
        )
        self.assertTrue(card_issuance["pending"])
        self.assertIsNone(card_issuance["href"])
