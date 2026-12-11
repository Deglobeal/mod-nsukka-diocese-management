from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied
from django.template import engines
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import OfficeAssignment
from apps.announcements.models import Announcement
from apps.announcements.selectors import get_visible_announcements
from apps.identity_cards.models import OfficeAppointment, ReservedOffice
from apps.members.models import Member, MemberAccount
from apps.organizations.models import Deanery, Diocese, Parish


class AnnouncementSelectorTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.diocese = Diocese.objects.get(code="036")
        cls.deanery = Deanery.objects.create(
            diocese=cls.diocese, name="Announcement Deanery", code="AND001"
        )
        cls.parish = Parish.objects.create(
            deanery=cls.deanery, name="Announcement Parish", code="ANP001"
        )
        cls.user_model = get_user_model()
        cls.diocese_commander = cls.user_model.objects.create_user("announce_diocese")
        cls.deanery_commander = cls.user_model.objects.create_user("announce_deanery")
        cls.parish_commander = cls.user_model.objects.create_user("announce_parish")
        cls.member_user = cls.user_model.objects.create_user("announce_member")
        OfficeAssignment.objects.create(
            user=cls.diocese_commander,
            role=OfficeAssignment.Role.DIOCESE_ADMIN,
            diocese=cls.diocese,
        )
        OfficeAssignment.objects.create(
            user=cls.deanery_commander,
            role=OfficeAssignment.Role.DEANERY_ADMIN,
            diocese=cls.diocese,
            deanery=cls.deanery,
        )
        OfficeAssignment.objects.create(
            user=cls.parish_commander,
            role=OfficeAssignment.Role.PARISH_ADMIN,
            diocese=cls.diocese,
            deanery=cls.deanery,
            parish=cls.parish,
        )
        member = Member.objects.create(
            first_name="Ticker",
            last_name="Member",
            parish=cls.parish,
            status=Member.Status.ACTIVE,
        )
        MemberAccount.objects.create(
            user=cls.member_user,
            member=member,
            linked_by=cls.member_user,
        )

    def setUp(self):
        self.factory = RequestFactory()

    def request_for(self, user):
        request = self.factory.get("/")
        request.user = user
        request.session = {}
        return request

    def announcement(self, title, **kwargs):
        now = timezone.now()
        values = {
            "title": title,
            "message": f"Message for {title}",
            "author": self.diocese_commander,
            "status": Announcement.Status.PUBLISHED,
            "published_by": self.diocese_commander,
            "published_at": now,
            "publication_start": now - timedelta(minutes=1),
        }
        values.update(kwargs)
        return Announcement.objects.create(**values)

    def titles_for(self, user):
        return [item.title for item in get_visible_announcements(self.request_for(user))]

    def test_global_announcement_reaches_all_legacy_dashboard_scopes(self):
        self.announcement("Global")

        for user in (
            self.diocese_commander,
            self.deanery_commander,
            self.parish_commander,
            self.member_user,
        ):
            with self.subTest(user=user.username):
                self.assertEqual(self.titles_for(user), ["Global"])

    def test_organizational_target_matches_full_scope_and_does_not_leak(self):
        other_deanery = Deanery.objects.create(
            diocese=self.diocese, name="Other Announcement Deanery", code="AND002"
        )
        other_parish = Parish.objects.create(
            deanery=other_deanery, name="Other Announcement Parish", code="ANP001"
        )
        other_user = get_user_model().objects.create_user("announce_other_parish")
        OfficeAssignment.objects.create(
            user=other_user,
            role=OfficeAssignment.Role.PARISH_ADMIN,
            diocese=self.diocese,
            deanery=other_deanery,
            parish=other_parish,
        )
        target = Announcement(
            title="Parish specific",
            message="Only for the selected Parish.",
            author=self.diocese_commander,
            audience=Announcement.Audience.PARISH,
            target_parish=self.parish,
            status=Announcement.Status.PUBLISHED,
            published_by=self.diocese_commander,
            published_at=timezone.now(),
            publication_start=timezone.now() - timedelta(minutes=1),
        )
        target.full_clean()
        target.save()

        self.assertEqual(self.titles_for(self.parish_commander), ["Parish specific"])
        self.assertEqual(self.titles_for(other_user), [])
        self.assertEqual(self.titles_for(self.diocese_commander), [])

    def test_diocese_deanery_and_parish_targets_cascade_only_down_their_scope(self):
        records = (
            Announcement(
                title="Diocese audience", message="Diocese", author=self.diocese_commander,
                audience=Announcement.Audience.DIOCESE, target_diocese=self.diocese,
            ),
            Announcement(
                title="Deanery audience", message="Deanery", author=self.diocese_commander,
                audience=Announcement.Audience.DEANERY, target_deanery=self.deanery,
            ),
            Announcement(
                title="Parish audience", message="Parish", author=self.diocese_commander,
                audience=Announcement.Audience.PARISH, target_parish=self.parish,
            ),
        )
        for record in records:
            record.status = Announcement.Status.PUBLISHED
            record.published_by = self.diocese_commander
            record.published_at = timezone.now()
            record.publication_start = timezone.now() - timedelta(minutes=1)
            record.full_clean()
            record.save()

        self.assertEqual(self.titles_for(self.diocese_commander), ["Diocese audience"])
        self.assertEqual(
            set(self.titles_for(self.deanery_commander)),
            {"Diocese audience", "Deanery audience"},
        )
        self.assertEqual(
            set(self.titles_for(self.parish_commander)),
            {"Diocese audience", "Deanery audience", "Parish audience"},
        )
        self.assertEqual(
            set(self.titles_for(self.member_user)),
            {"Diocese audience", "Deanery audience", "Parish audience"},
        )

    def test_draft_archived_future_and_expired_announcements_are_hidden(self):
        now = timezone.now()
        self.announcement("Current")
        self.announcement("Draft", status=Announcement.Status.DRAFT)
        self.announcement("Archived", status=Announcement.Status.ARCHIVED)
        self.announcement("Future", publication_start=now + timedelta(hours=1))
        self.announcement("Expired", expires_at=now - timedelta(seconds=1))

        self.assertEqual(self.titles_for(self.member_user), ["Current"])

    def test_priority_precedes_publication_order_and_each_priority_is_stable(self):
        now = timezone.now()
        self.announcement("Normal first", priority=Announcement.Priority.NORMAL,
                          published_at=now - timedelta(minutes=4))
        self.announcement("Urgent", priority=Announcement.Priority.URGENT,
                          published_at=now - timedelta(minutes=3))
        self.announcement("Normal second", priority=Announcement.Priority.NORMAL,
                          published_at=now - timedelta(minutes=1))
        self.announcement("Important", priority=Announcement.Priority.IMPORTANT,
                          published_at=now - timedelta(minutes=2))

        self.assertEqual(
            self.titles_for(self.member_user),
            ["Urgent", "Important", "Normal first", "Normal second"],
        )

    def test_account_system_personal_session_receives_matching_unit_target(self):
        from apps.account_system.authentication.personal_accounts import PERSONAL_ACCOUNT_SESSION_KEY
        from apps.account_system.models import OrganizationalUnit
        from apps.account_system.services.organizational_units import create_organizational_unit

        account_diocese = OrganizationalUnit.objects.filter(
            unit_type=OrganizationalUnit.UnitType.DIOCESE
        ).first()
        if account_diocese is None:
            account_diocese = create_organizational_unit(
                name="Nsukka Diocese", code="036",
                unit_type=OrganizationalUnit.UnitType.DIOCESE,
            )
        account_deanery = create_organizational_unit(
            name="Announcement Account Deanery", code="AND001",
            unit_type=OrganizationalUnit.UnitType.DEANERY, parent=account_diocese,
        )
        account_parish = create_organizational_unit(
            name="Announcement Account Parish", code="ANP001",
            unit_type=OrganizationalUnit.UnitType.PARISH, parent=account_deanery,
        )
        target = Announcement(
            title="Account Parish specific",
            message="For the matching independent member scope.",
            author=self.diocese_commander,
            audience=Announcement.Audience.PARISH,
            target_account_unit=account_parish,
            status=Announcement.Status.PUBLISHED,
            published_by=self.diocese_commander,
            published_at=timezone.now(),
            publication_start=timezone.now() - timedelta(minutes=1),
        )
        target.full_clean()
        target.save()
        self.announcement("Account global")
        request = self.factory.get("/")
        request.user = AnonymousUser()
        request.session = {PERSONAL_ACCOUNT_SESSION_KEY: "test-session"}
        personal = SimpleNamespace(person=SimpleNamespace(
            registered_diocese=None,
            registered_parish=account_parish,
        ))
        with patch(
            "apps.announcements.selectors.get_authenticated_personal_account",
            return_value=personal,
        ):
            self.assertEqual(
                {item.title for item in get_visible_announcements(request)},
                {"Account Parish specific", "Account global"},
            )


class AnnouncementManagementTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.diocese = Diocese.objects.get(code="036")
        cls.deanery = Deanery.objects.create(
            diocese=cls.diocese, name="Publisher Deanery", code="PUB001"
        )
        cls.parish = Parish.objects.create(
            deanery=cls.deanery, name="Publisher Parish", code="PUP001"
        )
        cls.user_model = get_user_model()
        cls.commander = cls.user_model.objects.create_user("announcement_publisher")
        cls.member = Member.objects.create(
            first_name="Commander", last_name="Member", parish=cls.parish,
            status=Member.Status.ACTIVE,
        )
        MemberAccount.objects.create(
            user=cls.commander, member=cls.member, linked_by=cls.commander
        )
        OfficeAssignment.objects.create(
            user=cls.commander,
            role=OfficeAssignment.Role.DIOCESE_ADMIN,
            diocese=cls.diocese,
        )
        reserved_office, _ = ReservedOffice.objects.get_or_create(
            diocese=cls.diocese,
            office_type=ReservedOffice.OfficeType.DIOCESAN_COMMANDER,
            defaults={
                "name": "Diocesan Commander",
                "official_identifier": "ANNOUNCEMENT-COMMANDER-036",
            },
        )
        OfficeAppointment.objects.create(
            reserved_office=reserved_office,
            member=cls.member,
            appointed_by=cls.commander,
        )
        cls.other_user = cls.user_model.objects.create_user("announcement_unauthorized")

    def announcement_form_data(self, **overrides):
        start = timezone.localtime().strftime("%Y-%m-%dT%H:%M")
        data = {
            "title": "Sunday Mass Schedule",
            "message": "The Diocesan Mass begins at 9:00 AM.",
            "details": "Please arrive early.",
            "priority": Announcement.Priority.IMPORTANT,
            "audience": Announcement.Audience.EVERYONE,
            "scope_target": "",
            "publication_start": start,
            "expires_at": "",
        }
        data.update(overrides)
        return data

    def test_only_authorized_diocesan_commander_can_manage_announcements(self):
        url = reverse("chairman:announcements")
        self.client.force_login(self.other_user)
        self.assertEqual(self.client.get(url).status_code, 403)

        self.client.force_login(self.commander)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(
            self.client.get(reverse("chairman:announcement-new")).status_code,
            200,
        )

    def test_unauthorized_user_cannot_create_edit_publish_unpublish_or_archive(self):
        announcement = Announcement.objects.create(
            title="Protected",
            message="Only the authorized Commander may change this.",
            author=self.commander,
        )
        self.client.force_login(self.other_user)
        requests = (
            ("post", reverse("chairman:announcement-new"), self.announcement_form_data()),
            ("get", reverse("chairman:announcement-edit", args=[announcement.pk]), None),
            ("post", reverse("chairman:announcement-publish", args=[announcement.pk]), None),
            ("post", reverse("chairman:announcement-unpublish", args=[announcement.pk]), None),
            ("post", reverse("chairman:announcement-archive", args=[announcement.pk]), None),
        )
        for method, url, data in requests:
            with self.subTest(method=method, url=url):
                response = getattr(self.client, method)(url, data or {})
                self.assertEqual(response.status_code, 403)

    def test_commander_can_preview_save_publish_unpublish_and_archive(self):
        self.client.force_login(self.commander)
        new_url = reverse("chairman:announcement-new")
        preview_response = self.client.post(
            new_url,
            self.announcement_form_data(action="preview"),
        )
        self.assertEqual(preview_response.status_code, 200)
        self.assertContains(preview_response, "The Diocesan Mass begins at 9:00 AM.")
        self.assertEqual(Announcement.objects.count(), 0)

        save_response = self.client.post(
            new_url,
            self.announcement_form_data(action="save"),
        )
        self.assertRedirects(save_response, reverse("chairman:announcements"))
        announcement = Announcement.objects.get(title="Sunday Mass Schedule")
        self.assertEqual(announcement.status, Announcement.Status.DRAFT)
        self.assertEqual(announcement.author, self.commander)

        publish_response = self.client.post(
            reverse("chairman:announcement-publish", args=[announcement.pk])
        )
        self.assertRedirects(publish_response, reverse("chairman:announcements"))
        announcement.refresh_from_db()
        self.assertEqual(announcement.status, Announcement.Status.PUBLISHED)
        self.assertEqual(announcement.published_by, self.commander)
        self.assertIsNotNone(announcement.published_at)

        unpublish_response = self.client.post(
            reverse("chairman:announcement-unpublish", args=[announcement.pk])
        )
        self.assertRedirects(unpublish_response, reverse("chairman:announcements"))
        announcement.refresh_from_db()
        self.assertEqual(announcement.status, Announcement.Status.DRAFT)

        self.client.post(reverse("chairman:announcement-publish", args=[announcement.pk]))
        self.client.post(reverse("chairman:announcement-archive", args=[announcement.pk]))
        announcement.refresh_from_db()
        self.assertEqual(announcement.status, Announcement.Status.ARCHIVED)
        self.assertIsNotNone(announcement.archived_at)

    def test_ticker_is_rendered_once_by_the_shared_authenticated_dashboard_shell(self):
        now = timezone.now()
        Announcement.objects.create(
            title="Shared announcement",
            message="Appears in the common dashboard shell.",
            author=self.commander,
            status=Announcement.Status.PUBLISHED,
            published_by=self.commander,
            published_at=now,
            publication_start=now - timedelta(minutes=1),
        )
        request = RequestFactory().get("/")
        request.user = self.commander
        request.session = {}
        template = engines["django"].from_string(
            '{% extends "layouts/base_dashboard.html" %}'
            '{% block page_title %}Test dashboard{% endblock %}'
            '{% block dashboard_content %}<p>Dashboard content</p>{% endblock %}'
        )
        rendered = template.render({}, request=request)
        self.assertEqual(rendered.count('data-announcement-ticker'), 1)
        self.assertIn("Shared announcement", rendered)
        self.assertIn("Dashboard content", rendered)


class AnnouncementTickerAccountSessionTests(TestCase):
    def test_independent_office_announcement_targets_the_exact_active_office(self):
        from apps.account_system.authentication.office_accounts import OFFICE_ACCOUNT_SESSION_KEY
        from apps.account_system.models import OfficeDefinition, OrganizationalUnit
        from apps.account_system.services.organizational_units import create_organizational_unit

        root = OrganizationalUnit.objects.filter(
            unit_type=OrganizationalUnit.UnitType.DIOCESE
        ).first()
        if root is None:
            root = create_organizational_unit(
                name="Nsukka Diocese", code="036",
                unit_type=OrganizationalUnit.UnitType.DIOCESE,
            )
        office = OfficeDefinition.objects.create(
            code="announcement-parish-commander",
            title="Announcement Parish Commander",
            organizational_level=OfficeDefinition.OrganizationalLevel.PARISH,
            dashboard_key="announcement-parish-commander",
        )
        target = Announcement.objects.create(
            title="Office-specific",
            message="For one office definition.",
            author=get_user_model().objects.create_user("office_target_author"),
            audience=Announcement.Audience.OFFICE_ROLE,
            target_office=office,
            status=Announcement.Status.PUBLISHED,
            published_by=None,
            published_at=timezone.now(),
            publication_start=timezone.now() - timedelta(minutes=1),
        )
        global_item = Announcement.objects.create(
            title="All offices",
            message="For every active office session.",
            author=get_user_model().objects.create_user("office_global_author"),
            status=Announcement.Status.PUBLISHED,
            published_at=timezone.now(),
            publication_start=timezone.now() - timedelta(minutes=1),
        )
        request = RequestFactory().get("/")
        request.user = AnonymousUser()
        request.session = {OFFICE_ACCOUNT_SESSION_KEY: "test-session"}
        now = timezone.now()
        appointment = SimpleNamespace(
            organizational_unit=root,
            office_id=office.pk,
            office=office,
            Status=SimpleNamespace(ACTIVE="active"),
            status="active",
            starts_at=now - timedelta(days=1),
            ends_at=None,
        )
        office_account = SimpleNamespace(appointment=appointment)
        with patch(
            "apps.announcements.selectors.get_authenticated_office_account",
            return_value=office_account,
        ):
            self.assertEqual(
                {item.pk for item in get_visible_announcements(request)},
                {target.pk, global_item.pk},
            )
