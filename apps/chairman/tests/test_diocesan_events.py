from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import OfficeAssignment
from apps.audit.models import AuditEvent
from apps.chairman.models import DiocesanEvent, DiocesanNewsItem
from apps.chairman.forms import DiocesanEventForm, DiocesanNewsItemForm
from apps.chairman.selectors.diocesan_events import homepage_event_slides
from apps.chairman.services.diocesan_event_authorization import (
    get_active_diocesan_chairman_appointment,
)
from apps.chairman.services.diocesan_events import (
    publish_due_diocesan_events,
)
from apps.chairman.services.diocesan_news import publish_due_diocesan_news
from apps.identity_cards.models import OfficeAppointment, ReservedOffice
from apps.members.models import Member, MemberAccount
from apps.organizations.models import Deanery, Diocese, Parish, Station


class DiocesanEventTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        user_model = get_user_model()
        cls.diocese = Diocese.objects.get(code="036")
        cls.deanery = Deanery.objects.create(
            diocese=cls.diocese,
            name="Events Test Deanery",
            code="EVTD01",
        )
        cls.parish = Parish.objects.create(
            deanery=cls.deanery,
            name="Events Test Parish",
            code="EVTP01",
        )
        cls.station = Station.objects.create(
            parish=cls.parish,
            name="Events Test Station",
            code="EVTS01",
        )
        cls.chairman = user_model.objects.create_user(
            username="events_diocesan_chairman",
            password="test-only-password",
        )
        cls.chairman_member = Member.objects.create(
            first_name="Event",
            last_name="Chairman",
            parish=cls.parish,
            station=cls.station,
            status=Member.Status.ACTIVE,
        )
        MemberAccount.objects.create(
            user=cls.chairman,
            member=cls.chairman_member,
            linked_by=cls.chairman,
            is_active=True,
        )
        cls.assignment = OfficeAssignment.objects.create(
            user=cls.chairman,
            role=OfficeAssignment.Role.DIOCESE_ADMIN,
            diocese=cls.diocese,
        )
        cls.reserved_office = ReservedOffice.objects.get(
            diocese=cls.diocese,
            office_type=ReservedOffice.OfficeType.DIOCESAN_CHAIRMAN,
        )
        cls.appointment = OfficeAppointment.objects.create(
            reserved_office=cls.reserved_office,
            member=cls.chairman_member,
            appointed_by=cls.chairman,
        )

        cls.deanery_admin = user_model.objects.create_user(
            username="events_deanery_admin",
            password="test-only-password",
        )
        OfficeAssignment.objects.create(
            user=cls.deanery_admin,
            role=OfficeAssignment.Role.DEANERY_ADMIN,
            diocese=cls.diocese,
            deanery=cls.deanery,
        )
        cls.parish_admin = user_model.objects.create_user(
            username="events_parish_admin",
            password="test-only-password",
        )
        OfficeAssignment.objects.create(
            user=cls.parish_admin,
            role=OfficeAssignment.Role.PARISH_ADMIN,
            diocese=cls.diocese,
            parish=cls.parish,
        )
        cls.ordinary_user = user_model.objects.create_user(
            username="events_ordinary_member",
            password="test-only-password",
        )

    def _create_event(
        self,
        *,
        title,
        status=DiocesanEvent.Status.PUBLISHED,
        visibility=DiocesanEvent.Visibility.PUBLIC,
        starts_at=None,
        ends_at=None,
        scheduled_publish_at=None,
        **overrides,
    ):
        now = timezone.now()
        starts_at = starts_at or now + timedelta(days=1)
        ends_at = ends_at or starts_at + timedelta(hours=2)
        values = {
            "diocese": self.diocese,
            "title": title,
            "slug": f"{title.lower().replace(' ', '-')}-{DiocesanEvent.objects.count()}",
            "category": DiocesanEvent.Category.FORMATION,
            "short_description": f"Public details for {title}.",
            "description": f"Information about {title}.",
            "visibility": visibility,
            "starts_at": starts_at,
            "ends_at": ends_at,
            "scheduled_publish_at": scheduled_publish_at,
            "status": status,
            "created_by": self.chairman,
        }
        if status in {
            DiocesanEvent.Status.PUBLISHED,
            DiocesanEvent.Status.COMPLETED,
        }:
            values["published_at"] = now
        if status == DiocesanEvent.Status.COMPLETED:
            values["completed_at"] = now
        if status == DiocesanEvent.Status.CANCELLED:
            values["cancelled_at"] = now
        values.update(overrides)
        return DiocesanEvent.objects.create(**values)

    @staticmethod
    def _date_input(value):
        return timezone.localtime(value).strftime("%Y-%m-%dT%H:%M")

    def _event_form_data(self, *, title, starts_at, ends_at, intent, **extra):
        return {
            "title": title,
            "category": DiocesanEvent.Category.FORMATION,
            "short_description": f"Public details for {title}.",
            "description": f"Information about {title}.",
            "visibility": DiocesanEvent.Visibility.PUBLIC,
            "show_in_news_feed": "on",
            "starts_at": self._date_input(starts_at),
            "ends_at": self._date_input(ends_at),
            "venue_name": "Nsukka Diocesan Centre",
            "registration_required": "",
            "intent": intent,
            **extra,
        }

    def test_only_active_diocesan_chairman_appointment_authorizes_management(self):
        self.assertEqual(
            get_active_diocesan_chairman_appointment(self.chairman),
            self.appointment,
        )
        for user in (self.deanery_admin, self.parish_admin, self.ordinary_user):
            with self.subTest(user=user.username):
                self.assertIsNone(get_active_diocesan_chairman_appointment(user))

        self.appointment.__class__.objects.filter(pk=self.appointment.pk).update(
            ended_at=timezone.now(),
        )
        self.assertIsNone(
            get_active_diocesan_chairman_appointment(self.chairman)
        )

    def test_expired_appointment_cannot_manage_events(self):
        OfficeAppointment.objects.filter(pk=self.appointment.pk).update(
            expires_at=timezone.now() - timedelta(seconds=1),
        )
        self.client.force_login(self.chairman)
        response = self.client.get(reverse("chairman:event-dashboard"))
        self.assertEqual(response.status_code, 403)

    def test_active_chairman_can_create_event_as_draft(self):
        self.client.force_login(self.chairman)
        start = timezone.now() + timedelta(days=3)
        response = self.client.post(
            reverse("chairman:event-create"),
            self._event_form_data(
                title="Diocesan Formation Day",
                starts_at=start,
                ends_at=start + timedelta(hours=4),
                intent="draft",
            ),
        )
        self.assertEqual(response.status_code, 302)
        event = DiocesanEvent.objects.get(title="Diocesan Formation Day")
        self.assertEqual(event.status, DiocesanEvent.Status.DRAFT)
        self.assertEqual(event.created_by, self.chairman)
        self.assertFalse(
            AuditEvent.objects.filter(
                object_id=event.pk,
                action=AuditEvent.Action.DIOCESAN_EVENT_PUBLISHED,
            ).exists()
        )
        self.assertNotContains(self.client.get("/"), event.title)

    def test_deanery_parish_and_ordinary_members_cannot_create_or_publish(self):
        event = self._create_event(title="Protected Event")
        for user in (self.deanery_admin, self.parish_admin, self.ordinary_user):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                response = self.client.post(
                    reverse("chairman:event-create"),
                    self._event_form_data(
                        title=f"Unauthorized {user.username}",
                        starts_at=timezone.now() + timedelta(days=3),
                        ends_at=timezone.now() + timedelta(days=3, hours=2),
                        intent="publish",
                    ),
                )
                self.assertEqual(response.status_code, 403)
                response = self.client.post(
                    reverse(
                        "chairman:event-status-action",
                        kwargs={"event_id": event.pk, "action": "unpublish"},
                    ),
                )
                self.assertEqual(response.status_code, 403)
        self.assertFalse(
            DiocesanEvent.objects.filter(title__startswith="Unauthorized").exists()
        )
        event.refresh_from_db()
        self.assertEqual(event.status, DiocesanEvent.Status.PUBLISHED)

    def test_due_scheduled_events_publish_and_are_audited(self):
        now = timezone.now()
        event = self._create_event(
            title="Scheduled Diocesan Meeting",
            status=DiocesanEvent.Status.SCHEDULED,
            scheduled_publish_at=now - timedelta(minutes=1),
            starts_at=now + timedelta(hours=1),
            ends_at=now + timedelta(hours=3),
        )
        result = publish_due_diocesan_events(now=now)
        event.refresh_from_db()
        self.assertEqual(result["published"], 1)
        self.assertEqual(event.status, DiocesanEvent.Status.PUBLISHED)
        self.assertIsNone(event.scheduled_publish_at)
        self.assertTrue(
            AuditEvent.objects.filter(
                object_id=event.pk,
                action=AuditEvent.Action.DIOCESAN_EVENT_PUBLISHED,
                actor__isnull=True,
            ).exists()
        )

    def test_public_views_exclude_draft_scheduled_cancelled_and_internal_events(self):
        now = timezone.now()
        public_event = self._create_event(title="Public Formation")
        draft = self._create_event(
            title="Private Draft",
            status=DiocesanEvent.Status.DRAFT,
            visibility=DiocesanEvent.Visibility.PUBLIC,
        )
        scheduled = self._create_event(
            title="Not Yet Published",
            status=DiocesanEvent.Status.SCHEDULED,
            visibility=DiocesanEvent.Visibility.PUBLIC,
            scheduled_publish_at=now + timedelta(hours=1),
        )
        cancelled = self._create_event(
            title="Cancelled Gathering",
            status=DiocesanEvent.Status.CANCELLED,
            visibility=DiocesanEvent.Visibility.PUBLIC,
            cancellation_reason="Internal reason that must stay private",
        )
        internal = self._create_event(
            title="Internal Planning",
            visibility=DiocesanEvent.Visibility.INTERNAL,
        )

        response = self.client.get(reverse("public_events:event-list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, public_event.title)
        for hidden_event in (draft, scheduled, cancelled, internal):
            with self.subTest(title=hidden_event.title):
                self.assertNotContains(response, hidden_event.title)
        self.assertNotContains(response, "Internal reason that must stay private")
        self.assertEqual(
            self.client.get(
                reverse("public_events:event-detail", kwargs={"slug": draft.slug})
            ).status_code,
            404,
        )

    def test_homepage_event_priority_is_today_then_ongoing_then_upcoming(self):
        now = timezone.now()
        local_now = timezone.localtime(now)
        elapsed_today = local_now - local_now.replace(
            hour=0,
            minute=0,
            second=0,
            microsecond=0,
        )
        today = self._create_event(
            title="Today Event",
            starts_at=now - min(timedelta(minutes=30), elapsed_today / 2),
            ends_at=now + timedelta(hours=1),
        )
        ongoing = self._create_event(
            title="Ongoing Event",
            starts_at=now - timedelta(days=1),
            ends_at=now + timedelta(hours=1),
        )
        upcoming = self._create_event(
            title="Upcoming Event",
            starts_at=now + timedelta(days=2),
            ends_at=now + timedelta(days=2, hours=2),
        )
        self.assertEqual(
            [event.pk for event in homepage_event_slides(now=now)],
            [today.pk, ongoing.pk, upcoming.pk],
        )
        response = self.client.get("/")
        self.assertContains(response, today.title)
        self.assertContains(response, upcoming.title)

    def test_cancelled_and_unpublished_events_are_removed_from_public_pages(self):
        self.client.force_login(self.chairman)
        for action, title in (
            ("cancel", "Event to Cancel"),
            ("unpublish", "Event to Unpublish"),
        ):
            event = self._create_event(title=title)
            response = self.client.post(
                reverse(
                    "chairman:event-status-action",
                    kwargs={"event_id": event.pk, "action": action},
                ),
                {"reason": "Schedule changed"},
            )
            self.assertEqual(response.status_code, 302)
            self.assertNotContains(
                self.client.get(reverse("public_events:event-list")),
                title,
            )
            self.assertEqual(
                self.client.get(
                    reverse(
                        "public_events:event-detail",
                        kwargs={"slug": event.slug},
                    )
                ).status_code,
                404,
            )

    def test_completed_events_appear_in_past_events(self):
        now = timezone.now()
        event = self._create_event(
            title="Past Diocesan Retreat",
            status=DiocesanEvent.Status.COMPLETED,
            starts_at=now - timedelta(days=2),
            ends_at=now - timedelta(days=1),
        )
        response = self.client.get(reverse("public_events:event-list"))
        self.assertContains(response, event.title)

    def test_chairman_can_schedule_publication_through_management_form(self):
        self.client.force_login(self.chairman)
        now = timezone.now()
        starts_at = now + timedelta(days=2)
        scheduled_at = now + timedelta(hours=1)
        response = self.client.post(
            reverse("chairman:event-create"),
            self._event_form_data(
                title="Scheduled Retreat",
                starts_at=starts_at,
                ends_at=starts_at + timedelta(hours=3),
                intent="schedule",
                scheduled_publish_at=self._date_input(scheduled_at),
            ),
        )
        self.assertEqual(response.status_code, 302)
        event = DiocesanEvent.objects.get(title="Scheduled Retreat")
        self.assertEqual(event.status, DiocesanEvent.Status.SCHEDULED)
        self.assertTrue(
            AuditEvent.objects.filter(
                object_id=event.pk,
                action=AuditEvent.Action.DIOCESAN_EVENT_SCHEDULED,
                actor=self.chairman,
            ).exists()
        )

    def test_editing_published_event_updates_its_public_detail(self):
        event = self._create_event(title="Original Event Title")
        self.client.force_login(self.chairman)
        response = self.client.post(
            reverse("chairman:event-edit", kwargs={"event_id": event.pk}),
            self._event_form_data(
                title="Updated Event Title",
                starts_at=event.starts_at,
                ends_at=event.ends_at,
                intent="save",
            ),
        )
        self.assertEqual(response.status_code, 302)
        event.refresh_from_db()
        self.assertEqual(event.title, "Updated Event Title")
        public_response = self.client.get(
            reverse(
                "public_events:event-detail",
                kwargs={"slug": event.slug},
            )
        )
        self.assertContains(public_response, "Updated Event Title")

    def test_invalid_event_poster_file_is_rejected(self):
        starts_at = timezone.now() + timedelta(days=2)
        form = DiocesanEventForm(
            data=self._event_form_data(
                title="Invalid Poster Event",
                starts_at=starts_at,
                ends_at=starts_at + timedelta(hours=2),
                intent="draft",
            ),
            files={
                "poster": SimpleUploadedFile(
                    "poster.png",
                    b"not an image",
                    content_type="image/png",
                )
            },
        )
        self.assertFalse(form.is_valid())
        self.assertIn("poster", form.errors)


    def _create_news_item(
        self,
        *,
        title,
        content_type=DiocesanNewsItem.ContentType.NEWS,
        status=DiocesanNewsItem.Status.PUBLISHED,
        visibility=DiocesanNewsItem.Visibility.PUBLIC,
        linked_event=None,
        scheduled_publish_at=None,
        expires_at=None,
        **overrides,
    ):
        now = timezone.now()
        values = {
            "diocese": self.diocese,
            "title": title,
            "slug": f"{title.lower().replace(' ', '-')}-{DiocesanNewsItem.objects.count()}",
            "content_type": content_type,
            "category": DiocesanNewsItem.Category.ADMINISTRATIVE_NEWS,
            "summary": f"Summary for {title}.",
            "body": f"Details for {title}.",
            "visibility": visibility,
            "status": status,
            "published_at": now if status == DiocesanNewsItem.Status.PUBLISHED else None,
            "published_by": self.chairman if status == DiocesanNewsItem.Status.PUBLISHED else None,
            "scheduled_publish_at": scheduled_publish_at,
            "expires_at": expires_at,
            "linked_event": linked_event,
            "created_by": self.chairman,
        }
        values.update(overrides)
        return DiocesanNewsItem.objects.create(**values)

    def _news_form_data(self, *, title, intent, **extra):
        return {
            "title": title,
            "content_type": DiocesanNewsItem.ContentType.ANNOUNCEMENT,
            "category": DiocesanNewsItem.Category.OFFICIAL_NOTICE,
            "summary": f"Summary for {title}.",
            "body": f"Details for {title}.\n\n## Important",
            "organizing_department": "Diocesan Office",
            "visibility": DiocesanNewsItem.Visibility.PUBLIC,
            "scheduled_publish_at": "",
            "expires_at": "",
            "is_featured": "on",
            "is_urgent": "on",
            "intent": intent,
            **extra,
        }

    def test_only_active_diocesan_chairman_can_manage_news_and_inactive_appointment_revokes_access(self):
        self.client.force_login(self.chairman)
        self.assertEqual(
            self.client.get(reverse("chairman:news-dashboard")).status_code,
            200,
        )
        self.appointment.__class__.objects.filter(pk=self.appointment.pk).update(
            ended_at=timezone.now(),
        )
        self.assertEqual(
            self.client.get(reverse("chairman:news-dashboard")).status_code,
            403,
        )
        self.appointment.__class__.objects.filter(pk=self.appointment.pk).update(
            ended_at=None,
        )
        for user in (self.deanery_admin, self.parish_admin, self.ordinary_user):
            self.client.force_login(user)
            response = self.client.post(
                reverse("chairman:news-create"),
                self._news_form_data(title=f"Unauthorized {user.username}", intent="publish"),
            )
            self.assertEqual(response.status_code, 403)

    def test_chairman_can_create_publish_and_link_announcement_without_duplicate_event(self):
        event = self._create_event(title="Linked Diocesan Event")
        self.client.force_login(self.chairman)
        self.assertEqual(
            self.client.get(reverse("chairman:news-create")).status_code,
            200,
        )
        response = self.client.post(
            reverse("chairman:news-create"),
            self._news_form_data(
                title="Official Notice About the Event",
                intent="publish",
                linked_event=str(event.pk),
            ),
        )
        self.assertEqual(response.status_code, 302)
        item = DiocesanNewsItem.objects.get(title="Official Notice About the Event")
        self.assertEqual(item.status, DiocesanNewsItem.Status.PUBLISHED)
        self.assertEqual(item.linked_event_id, event.pk)
        self.assertEqual(DiocesanEvent.objects.filter(pk=event.pk).count(), 1)
        self.assertTrue(
            AuditEvent.objects.filter(
                content_type__model="diocesannewsitem",
                object_id=item.pk,
                action=AuditEvent.Action.DIOCESAN_NEWS_EVENT_LINKED,
                actor=self.chairman,
            ).exists()
        )
        public_detail = self.client.get(
            reverse("public_news:detail", kwargs={"slug": item.slug})
        )
        self.assertContains(
            public_detail,
            reverse("public_events:event-detail", kwargs={"slug": event.slug}),
        )
        self.assertContains(
            self.client.get(
                reverse("public_events:event-detail", kwargs={"slug": event.slug})
            ),
            "Linked Diocesan Event",
        )
        homepage = self.client.get(reverse("public_home"))
        self.assertContains(homepage, "Official Notice About the Event")
        self.assertContains(homepage, "Linked Diocesan Event")

    def test_news_public_pages_exclude_internal_draft_scheduled_unpublished_archived_and_expired_content(self):
        now = timezone.now()
        public_item = self._create_news_item(title="Visible public bulletin")
        hidden = [
            self._create_news_item(title="Internal notice", visibility=DiocesanNewsItem.Visibility.INTERNAL),
            self._create_news_item(title="Draft notice", status=DiocesanNewsItem.Status.DRAFT),
            self._create_news_item(
                title="Scheduled notice",
                status=DiocesanNewsItem.Status.SCHEDULED,
                scheduled_publish_at=now + timedelta(hours=1),
            ),
            self._create_news_item(title="Unpublished notice", status=DiocesanNewsItem.Status.UNPUBLISHED),
            self._create_news_item(title="Archived notice", status=DiocesanNewsItem.Status.ARCHIVED),
            self._create_news_item(
                title="Expired notice",
                published_at=now - timedelta(hours=1),
                expires_at=now - timedelta(seconds=1),
            ),
        ]
        archive = self.client.get(reverse("public_news:list"))
        self.assertContains(archive, public_item.title)
        for item in hidden:
            with self.subTest(title=item.title):
                self.assertNotContains(archive, item.title)
                self.assertEqual(
                    self.client.get(
                        reverse("public_news:detail", kwargs={"slug": item.slug})
                    ).status_code,
                    404,
                )

    def test_published_events_are_in_both_homepage_sections_by_default_and_can_be_excluded(self):
        event = self._create_event(title="Event in Both Sections")
        response = self.client.get(reverse("public_home"))
        self.assertContains(response, event.title)
        self.assertContains(
            response,
            reverse("public_events:event-detail", kwargs={"slug": event.slug}),
        )
        self.assertIn(event, homepage_event_slides())
        event.show_in_news_feed = False
        event.save(update_fields=("show_in_news_feed",))
        response = self.client.get(reverse("public_home"))
        self.assertContains(response, "Event in Both Sections")
        self.assertNotIn(
            event.pk,
            [entry.source_id for entry in response.context["homepage_news_feed"]],
        )
        self.assertIn(event, homepage_event_slides())

    def test_cancelled_internal_and_non_published_events_never_appear_in_news_feed(self):
        now = timezone.now()
        visible = self._create_event(title="Eligible event")
        hidden_events = [
            self._create_event(title="Cancelled feed event", status=DiocesanEvent.Status.CANCELLED),
            self._create_event(title="Internal feed event", visibility=DiocesanEvent.Visibility.INTERNAL),
            self._create_event(
                title="Scheduled feed event",
                status=DiocesanEvent.Status.SCHEDULED,
                scheduled_publish_at=now + timedelta(hours=1),
            ),
            self._create_event(title="Excluded feed event", show_in_news_feed=False),
        ]
        archive = self.client.get(reverse("public_news:list"))
        self.assertContains(archive, visible.title)
        for event in hidden_events:
            with self.subTest(title=event.title):
                self.assertNotContains(archive, event.title)

    def test_scheduled_news_publication_is_idempotent_and_audited(self):
        now = timezone.now()
        item = self._create_news_item(
            title="Due scheduled notice",
            status=DiocesanNewsItem.Status.SCHEDULED,
            scheduled_publish_at=now - timedelta(minutes=1),
        )
        result = publish_due_diocesan_news(now=now)
        item.refresh_from_db()
        self.assertEqual(result, {"published": 1, "archived": 0})
        self.assertEqual(item.status, DiocesanNewsItem.Status.PUBLISHED)
        self.assertEqual(publish_due_diocesan_news(now=now), {"published": 0, "archived": 0})
        self.assertEqual(
            AuditEvent.objects.filter(
                content_type__model="diocesannewsitem",
                object_id=item.pk,
                action=AuditEvent.Action.DIOCESAN_NEWS_PUBLISHED,
            ).count(),
            1,
        )

    def test_news_archive_filters_type_category_and_search(self):
        visible = self._create_news_item(title="Membership guidance", category=DiocesanNewsItem.Category.MEMBERSHIP_UPDATE)
        self._create_news_item(
            title="Official urgent notice",
            content_type=DiocesanNewsItem.ContentType.ANNOUNCEMENT,
            category=DiocesanNewsItem.Category.URGENT,
            is_urgent=True,
        )
        self._create_event(title="Searchable event")
        response = self.client.get(
            reverse("public_news:list"),
            {"type": "news", "category": DiocesanNewsItem.Category.MEMBERSHIP_UPDATE, "q": "guidance"},
        )
        self.assertContains(response, visible.title)
        self.assertNotContains(response, "Official urgent notice")
        self.assertNotContains(response, "Searchable event")

    def test_chairman_can_unpublish_and_archive_news_with_audit_history(self):
        item = self._create_news_item(title="Lifecycle notice")
        self.client.force_login(self.chairman)
        self.assertEqual(
            self.client.get(
                reverse("chairman:news-detail", kwargs={"item_id": item.pk})
            ).status_code,
            200,
        )
        response = self.client.post(
            reverse("chairman:news-status-action", kwargs={"item_id": item.pk, "action": "unpublish"})
        )
        self.assertEqual(response.status_code, 302)
        item.refresh_from_db()
        self.assertEqual(item.status, DiocesanNewsItem.Status.UNPUBLISHED)
        self.client.post(
            reverse("chairman:news-status-action", kwargs={"item_id": item.pk, "action": "archive"})
        )
        item.refresh_from_db()
        self.assertEqual(item.status, DiocesanNewsItem.Status.ARCHIVED)
        actions = AuditEvent.objects.filter(
            content_type__model="diocesannewsitem",
            object_id=item.pk,
        ).values_list("action", flat=True)
        self.assertIn(AuditEvent.Action.DIOCESAN_NEWS_UNPUBLISHED, actions)
        self.assertIn(AuditEvent.Action.DIOCESAN_NEWS_ARCHIVED, actions)


    def test_scheduled_public_and_internal_news_publish_through_shared_scheduler(self):
        now = timezone.now()
        public_item = self._create_news_item(
            title="Scheduled public notice",
            status=DiocesanNewsItem.Status.SCHEDULED,
            scheduled_publish_at=now + timedelta(minutes=1),
        )
        internal_item = self._create_news_item(
            title="Scheduled internal notice",
            status=DiocesanNewsItem.Status.SCHEDULED,
            visibility=DiocesanNewsItem.Visibility.INTERNAL,
            scheduled_publish_at=now + timedelta(minutes=1),
        )
        before = self.client.get(reverse("public_news:list"))
        self.assertNotContains(before, public_item.title)
        self.assertNotContains(before, internal_item.title)

        result = publish_due_diocesan_news(now=now + timedelta(minutes=2))
        self.assertEqual(result, {"published": 2, "archived": 0})
        public_item.refresh_from_db()
        internal_item.refresh_from_db()
        self.assertEqual(public_item.status, DiocesanNewsItem.Status.PUBLISHED)
        self.assertEqual(internal_item.status, DiocesanNewsItem.Status.PUBLISHED)
        after = self.client.get(reverse("public_news:list"))
        self.assertContains(after, public_item.title)
        self.assertNotContains(after, internal_item.title)

    def test_chairman_can_schedule_and_edit_news_content(self):
        self.client.force_login(self.chairman)
        now = timezone.now()
        scheduled_at = now + timedelta(hours=1)
        response = self.client.post(
            reverse("chairman:news-create"),
            self._news_form_data(
                title="Scheduled edit target",
                intent="schedule",
                scheduled_publish_at=self._date_input(scheduled_at),
            ),
        )
        self.assertEqual(response.status_code, 302)
        item = DiocesanNewsItem.objects.get(title="Scheduled edit target")
        self.assertEqual(item.status, DiocesanNewsItem.Status.SCHEDULED)
        self.assertTrue(
            AuditEvent.objects.filter(
                object_id=item.pk,
                action=AuditEvent.Action.DIOCESAN_NEWS_SCHEDULED,
                actor=self.chairman,
            ).exists()
        )
        original_slug = item.slug
        response = self.client.post(
            reverse("chairman:news-edit", kwargs={"item_id": item.pk}),
            self._news_form_data(
                title="Updated scheduled notice",
                intent="save",
                scheduled_publish_at=self._date_input(scheduled_at),
            ),
        )
        self.assertEqual(response.status_code, 302)
        item.refresh_from_db()
        self.assertEqual(item.title, "Updated scheduled notice")
        self.assertEqual(item.slug, original_slug)
        self.assertEqual(item.status, DiocesanNewsItem.Status.SCHEDULED)

    def test_news_media_form_rejects_invalid_cover_image(self):
        form = DiocesanNewsItemForm(
            data=self._news_form_data(title="Invalid media notice", intent="draft"),
            files={
                "cover_image": SimpleUploadedFile(
                    "poster.png",
                    b"not an image",
                    content_type="image/png",
                )
            },
            diocese_id=self.diocese.pk,
        )
        self.assertFalse(form.is_valid())
        self.assertIn("cover_image", form.errors)

    def test_public_news_archive_paginates_combined_content(self):
        for index in range(13):
            self._create_news_item(title=f"Pagination update {index:02d}")
        response = self.client.get(reverse("public_news:list"), {"page": 2})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["news_page"].number, 2)
        self.assertEqual(response.context["news_page"].paginator.count, 13)

    def test_local_officers_cannot_edit_publish_or_archive_news(self):
        item = self._create_news_item(title="Protected editorial item")
        for user in (self.deanery_admin, self.parish_admin, self.ordinary_user):
            self.client.force_login(user)
            response = self.client.post(
                reverse("chairman:news-edit", kwargs={"item_id": item.pk}),
                self._news_form_data(title=f"Tampered by {user.username}", intent="publish"),
            )
            self.assertEqual(response.status_code, 403)
            for action in ("publish", "unpublish", "archive"):
                response = self.client.post(
                    reverse(
                        "chairman:news-status-action",
                        kwargs={"item_id": item.pk, "action": action},
                    )
                )
                self.assertEqual(response.status_code, 403)
        item.refresh_from_db()
        self.assertEqual(item.title, "Protected editorial item")
        self.assertEqual(item.status, DiocesanNewsItem.Status.PUBLISHED)
