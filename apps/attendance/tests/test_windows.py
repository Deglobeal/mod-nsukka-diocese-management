from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from unittest import skipUnless

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import close_old_connections, connection
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import OfficeAssignment
from apps.audit.models import AuditEvent
from apps.attendance.models import (
    AttendanceEvent, AttendanceEventType, AttendanceRecord, AttendanceSession,
    SpecialAttendanceAuthorization,
)
from apps.attendance.services.attendance import check_in
from apps.attendance.services.events import register_member
from apps.attendance.services.windows import change_window, record_programme_transition
from apps.members.models import Member
from apps.organizations.models import Deanery, Diocese, Parish


class WindowWorkflowTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.manager = User.objects.create_user(username="window-manager", password="test-password")
        self.diocese = Diocese.objects.filter(code="036").first()
        if self.diocese is None:
            self.diocese = Diocese.objects.bulk_create([Diocese(name="Nsukka Diocese", code="036")])[0]
        self.deanery = Deanery.objects.create(diocese=self.diocese, name="Window Deanery", code="WIN")
        self.parish = Parish.objects.create(deanery=self.deanery, name="Window Parish", code="WNP")
        OfficeAssignment.objects.create(
            user=self.manager, role=OfficeAssignment.Role.PARISH_ADMIN,
            diocese=self.diocese, deanery=self.deanery, parish=self.parish,
        )
        self.event_type, _ = AttendanceEventType.objects.get_or_create(
            slug="meeting", diocese=None,
            defaults={"name": "Meeting", "is_system": True},
        )
        now = timezone.now()
        self.starts_at = now - timedelta(hours=1)
        self.ends_at = now + timedelta(hours=2)
        self.event = AttendanceEvent.objects.create(
            name="Flexible window programme", event_type=self.event_type,
            diocese=self.diocese, deanery=self.deanery, parish=self.parish,
            starts_at=self.starts_at, ends_at=self.ends_at,
            created_by=self.manager,
        )

    def window(self, *, window, action, reason="Schedule adjustment", session=None, now=None):
        changed = change_window(
            event=self.event, actor=self.manager, window=window, action=action,
            reason=reason, session=session, now=now,
        )
        self.event.refresh_from_db()
        return changed

    def test_checkin_can_open_after_scheduled_start(self):
        opened_at = self.starts_at + timedelta(minutes=47)

        event = self.window(window="check-in", action="open", now=opened_at)

        self.assertEqual(event.starts_at, self.starts_at)
        self.assertEqual(event.check_in_window_status, AttendanceEvent.WindowStatus.OPEN)
        self.assertEqual(event.check_in_opened_at, opened_at)
        self.assertEqual(event.check_in_opened_by, self.manager)
        self.assertIsNone(event.actual_programme_started_at)
        self.assertEqual(event.status, AttendanceEvent.Status.DRAFT)

    def test_checkin_can_close_before_scheduled_end(self):
        self.window(window="check-in", action="open")
        closed_at = self.ends_at - timedelta(hours=1)

        event = self.window(window="check-in", action="close", now=closed_at)

        self.assertEqual(event.check_in_window_status, AttendanceEvent.WindowStatus.CLOSED)
        self.assertEqual(event.check_in_closed_at, closed_at)
        self.assertEqual(event.status, AttendanceEvent.Status.DRAFT)
        self.assertEqual(event.check_out_window_status, AttendanceEvent.WindowStatus.NOT_OPENED)

    def test_checkin_can_remain_open_past_scheduled_end(self):
        self.window(window="check-in", action="open")
        late_close = self.ends_at + timedelta(hours=3)

        event = self.window(window="check-in", action="close", now=late_close)

        self.assertEqual(event.check_in_closed_at, late_close)
        self.assertEqual(event.ends_at, self.ends_at)

    def test_closed_checkin_can_be_reopened_and_each_transition_is_audited(self):
        opened_at = self.starts_at - timedelta(minutes=10)
        closed_at = self.starts_at + timedelta(minutes=30)
        reopened_at = self.ends_at + timedelta(minutes=5)
        self.window(window="check-in", action="open", reason="Doors opened", now=opened_at)
        self.window(window="check-in", action="close", reason="Initial list complete", now=closed_at)

        event = self.window(window="check-in", action="reopen", reason="Late delegation arrived", now=reopened_at)

        self.assertEqual(event.check_in_window_status, AttendanceEvent.WindowStatus.OPEN)
        self.assertEqual(event.check_in_opened_at, reopened_at)
        self.assertEqual(event.check_in_closed_at, closed_at)
        audits = AuditEvent.objects.filter(action=AuditEvent.Action.ATTENDANCE_WINDOW_CHANGED)
        self.assertEqual(audits.count(), 3)
        latest = audits.order_by("-pk").first()
        self.assertEqual(latest.actor, self.manager)
        self.assertEqual(latest.metadata["previous_state"], AttendanceEvent.WindowStatus.CLOSED)
        self.assertEqual(latest.metadata["new_state"], AttendanceEvent.WindowStatus.OPEN)
        self.assertEqual(latest.metadata["reason"], "Late delegation arrived")

    def test_checkout_can_open_after_scheduled_end_and_remain_open(self):
        opened_at = self.ends_at + timedelta(hours=1)

        event = self.window(window="check-out", action="open", now=opened_at)

        self.assertEqual(event.check_out_window_status, AttendanceEvent.WindowStatus.OPEN)
        self.assertEqual(event.check_out_opened_at, opened_at)
        self.assertEqual(event.ends_at, self.ends_at)

    def test_checkout_does_not_auto_close_after_scheduled_end(self):
        self.event.ends_at = self.starts_at + timedelta(minutes=30)
        self.event.save(update_fields=("ends_at",))
        opened_at = self.starts_at + timedelta(minutes=20)
        self.window(window="check-out", action="open", now=opened_at)

        self.event.refresh_from_db()
        self.assertGreater(timezone.now(), self.event.ends_at)
        self.assertEqual(self.event.check_out_window_status, AttendanceEvent.WindowStatus.OPEN)

    def test_checkout_can_be_reopened(self):
        self.window(window="check-out", action="open")
        closed_at = self.ends_at + timedelta(minutes=5)
        self.window(window="check-out", action="close", now=closed_at)

        event = self.window(window="check-out", action="reopen", now=closed_at + timedelta(minutes=20))

        self.assertEqual(event.check_out_window_status, AttendanceEvent.WindowStatus.OPEN)
        self.assertEqual(event.check_out_closed_at, closed_at)

    def test_sessions_have_independent_checkin_and_checkout_windows(self):
        session_one = AttendanceSession.objects.create(
            event=self.event, name="Morning", starts_at=self.starts_at,
            ends_at=self.starts_at + timedelta(minutes=45),
        )
        session_two = AttendanceSession.objects.create(
            event=self.event, name="Afternoon", starts_at=self.starts_at + timedelta(hours=1),
            ends_at=self.starts_at + timedelta(hours=2),
        )

        first = self.window(window="check-in", action="open", session=session_one)
        self.window(window="check-out", action="open", session=session_one)
        first.refresh_from_db()
        second = AttendanceSession.objects.get(pk=session_two.pk)

        self.assertEqual(first.check_in_window_status, AttendanceSession.WindowStatus.OPEN)
        self.assertEqual(first.check_out_window_status, AttendanceSession.WindowStatus.OPEN)
        self.assertEqual(second.check_in_window_status, AttendanceSession.WindowStatus.NOT_OPENED)
        self.assertEqual(second.check_out_window_status, AttendanceSession.WindowStatus.NOT_OPENED)
        self.assertEqual(self.event.check_in_window_status, AttendanceEvent.WindowStatus.NOT_OPENED)
        self.assertEqual(self.event.check_out_window_status, AttendanceEvent.WindowStatus.NOT_OPENED)

    def test_unauthorized_user_cannot_change_window(self):
        outsider = get_user_model().objects.create_user(username="window-outsider", password="test-password")

        with self.assertRaises(PermissionDenied):
            change_window(event=self.event, actor=outsider, window="check-in", action="open", reason="Unauthorized")

        self.event.refresh_from_db()
        self.assertEqual(self.event.check_in_window_status, AttendanceEvent.WindowStatus.NOT_OPENED)
        self.assertFalse(AuditEvent.objects.filter(action=AuditEvent.Action.ATTENDANCE_WINDOW_CHANGED).exists())

    def test_window_changes_require_a_reason(self):
        with self.assertRaisesMessage(ValidationError, "A reason is required"):
            self.window(window="check-in", action="open", reason="  ")

        self.event.refresh_from_db()
        self.assertEqual(self.event.check_in_window_status, AttendanceEvent.WindowStatus.NOT_OPENED)

    def test_event_dashboard_renders_window_and_programme_controls(self):
        AttendanceSession.objects.create(
            event=self.event, name="Morning session", starts_at=self.starts_at,
            ends_at=self.starts_at + timedelta(minutes=30),
        )
        self.client.force_login(self.manager)

        response = self.client.get(reverse("attendance:event-detail", args=(self.event.pk,)))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "layouts/base_office_dashboard.html")
        self.assertContains(response, "Parish Commander Dashboard")
        self.assertContains(response, "Scheduled programme")
        self.assertContains(response, "Actual programme")
        self.assertContains(response, "Open Check-in")
        self.assertContains(response, "Open Check-out")
        self.assertContains(response, "Start Programme")
        self.assertContains(response, "Morning session")

    def test_programme_can_start_late_and_conclude_early_without_changing_schedule(self):
        actual_start = self.starts_at + timedelta(minutes=50)
        actual_end = self.ends_at - timedelta(minutes=50)
        record_programme_transition(event=self.event, actor=self.manager, action="start", reason="Delayed opening prayer", now=actual_start)

        event = record_programme_transition(event=self.event, actor=self.manager, action="end", reason="Agenda concluded early", now=actual_end)

        self.assertEqual(event.starts_at, self.starts_at)
        self.assertEqual(event.ends_at, self.ends_at)
        self.assertEqual(event.actual_programme_started_at, actual_start)
        self.assertEqual(event.actual_programme_ended_at, actual_end)
        self.assertEqual(event.status, AttendanceEvent.Status.DRAFT)
        self.assertEqual(AuditEvent.objects.filter(action=AuditEvent.Action.ATTENDANCE_PROGRAMME_STARTED).count(), 1)
        self.assertEqual(AuditEvent.objects.filter(action=AuditEvent.Action.ATTENDANCE_PROGRAMME_ENDED).count(), 1)

    def test_programme_can_conclude_after_scheduled_end(self):
        actual_start = self.starts_at + timedelta(minutes=10)
        actual_end = self.ends_at + timedelta(hours=2)
        record_programme_transition(event=self.event, actor=self.manager, action="start", reason="Programme began", now=actual_start)

        event = record_programme_transition(event=self.event, actor=self.manager, action="end", reason="Extended programme", now=actual_end)

        self.assertGreater(event.actual_programme_ended_at, event.ends_at)
        self.assertEqual(event.ends_at, self.ends_at)

    def test_closing_window_does_not_mark_registered_members_absent(self):
        member = Member.objects.create(first_name="Jordan", last_name="Expected", parish=self.parish)
        register_member(event=self.event, actor=self.manager, member=member)
        self.window(window="check-in", action="open")

        self.window(window="check-in", action="close")

        self.assertFalse(AttendanceRecord.objects.filter(event=self.event, member=member).exists())

    def test_late_checkin_is_recorded_when_window_is_open_after_programme_start(self):
        member = Member.objects.create(
            first_name="Taylor", last_name="Late", parish=self.parish,
            status=Member.Status.PENDING_REVIEW,
        )
        self.window(window="check-in", action="open")
        start_at = self.starts_at + timedelta(minutes=20)
        record_programme_transition(event=self.event, actor=self.manager, action="start", reason="Programme commenced", now=start_at)
        authorization = SpecialAttendanceAuthorization.objects.create(
            event=self.event, member=member, membership_status_at_approval="pending",
            reason_category=SpecialAttendanceAuthorization.Reason.OFFICIAL_INVITATION,
            reason="Invited participant", authorized_by=self.manager,
        )
        checked_in_at = start_at + timedelta(minutes=25)

        record = check_in(
            event=self.event, session=None, officer=self.manager,
            membership_id=f"member:{member.pk}", verification_note="Photo and roster verified",
            special_authorization=authorization, now=checked_in_at,
        )

        self.assertEqual(record.status, AttendanceRecord.Status.LATE)
        self.assertEqual(record.checked_in_at, checked_in_at)


@skipUnless(connection.vendor == "postgresql", "Concurrent window locking requires PostgreSQL.")
class ConcurrentWindowChangeTests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        User = get_user_model()
        self.manager = User.objects.create_user(username="concurrent-window-manager", password="test-password")
        self.diocese = Diocese.objects.filter(code="036").first()
        if self.diocese is None:
            self.diocese = Diocese.objects.bulk_create([Diocese(name="Nsukka Diocese", code="036")])[0]
        self.deanery = Deanery.objects.create(diocese=self.diocese, name="Concurrent Window Deanery", code="CW")
        self.parish = Parish.objects.create(deanery=self.deanery, name="Concurrent Window Parish", code="CWP")
        OfficeAssignment.objects.create(
            user=self.manager, role=OfficeAssignment.Role.PARISH_ADMIN,
            diocese=self.diocese, deanery=self.deanery, parish=self.parish,
        )
        event_type, _ = AttendanceEventType.objects.get_or_create(
            slug="meeting", diocese=None,
            defaults={"name": "Meeting", "is_system": True},
        )
        starts_at = timezone.now()
        self.event = AttendanceEvent.objects.create(
            name="Concurrent window event", event_type=event_type,
            diocese=self.diocese, deanery=self.deanery, parish=self.parish,
            starts_at=starts_at, ends_at=starts_at + timedelta(hours=2),
            created_by=self.manager,
        )

    def test_two_simultaneous_opens_produce_one_transition(self):
        def attempt_open():
            close_old_connections()
            try:
                return change_window(
                    event=AttendanceEvent.objects.get(pk=self.event.pk),
                    actor=self.manager, window="check-in", action="open",
                    reason="Officer opened window",
                )
            except ValidationError:
                return "already_open"
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _index: attempt_open(), range(2)))

        self.assertEqual(sum(result == "already_open" for result in results), 1)
        self.assertEqual(AuditEvent.objects.filter(action=AuditEvent.Action.ATTENDANCE_WINDOW_CHANGED).count(), 1)
        self.event.refresh_from_db()
        self.assertEqual(self.event.check_in_window_status, AttendanceEvent.WindowStatus.OPEN)
