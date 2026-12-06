from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import close_old_connections, connection
from django.test import TransactionTestCase
from django.utils import timezone
from unittest import skipUnless

from apps.accounts.models import OfficeAssignment
from apps.audit.models import AuditEvent
from apps.attendance.models import AttendanceEvent, AttendanceEventType, AttendanceRecord
from apps.attendance.services.attendance import check_out
from apps.attendance.services.windows import change_window
from apps.members.models import Member
from apps.organizations.models import Deanery, Diocese, Parish


@skipUnless(connection.vendor == "postgresql", "This regression test requires PostgreSQL row-locking behavior.")
class AttendanceCheckoutPostgreSQLTests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        User = get_user_model()
        self.officer = User.objects.create_user(username="checkout-officer", password="test-password")
        self.diocese = Diocese.objects.filter(code="036").first()
        if self.diocese is None:
            self.diocese = Diocese.objects.bulk_create([
                Diocese(name="Nsukka Diocese", code="036"),
            ])[0]
        self.deanery = Deanery.objects.create(diocese=self.diocese, name="Checkout Deanery", code="CHK")
        self.parish = Parish.objects.create(deanery=self.deanery, name="Checkout Parish", code="CHP")
        OfficeAssignment.objects.create(
            user=self.officer, role=OfficeAssignment.Role.PARISH_ADMIN,
            diocese=self.diocese, deanery=self.deanery, parish=self.parish,
        )
        self.member = Member.objects.create(first_name="Casey", last_name="Checkout", parish=self.parish)
        event_type, _ = AttendanceEventType.objects.get_or_create(
            slug="meeting", diocese=None,
            defaults={"name": "Meeting", "is_system": True},
        )
        starts_at = timezone.now() - timedelta(hours=1)
        self.event = AttendanceEvent.objects.create(
            name="Checkout concurrency event", event_type=event_type,
            diocese=self.diocese, deanery=self.deanery, parish=self.parish,
            starts_at=starts_at, ends_at=starts_at + timedelta(hours=3),
            created_by=self.officer,
        )
        change_window(
            event=self.event, actor=self.officer, window="check-out",
            action="open", reason="Checkout desk opened",
        )

    def make_checked_in_record(self):
        return AttendanceRecord.objects.create(
            event=self.event,
            member=self.member,
            status=AttendanceRecord.Status.PRESENT,
            checked_in_at=timezone.now() - timedelta(minutes=30),
            checked_in_by=self.officer,
        )

    def test_checkout_with_null_session_does_not_lock_outer_join_side(self):
        record = self.make_checked_in_record()

        checked_out = check_out(record=record, officer=self.officer)

        self.assertIsNone(checked_out.session_id)
        self.assertIsNotNone(checked_out.checked_out_at)
        self.assertEqual(checked_out.status, AttendanceRecord.Status.CHECKED_OUT)
        self.assertTrue(AuditEvent.objects.filter(
            action=AuditEvent.Action.ATTENDANCE_CHECKED_OUT,
            object_id=str(record.pk),
        ).exists())

    def test_checkout_requires_an_authorized_event_or_session_operator(self):
        unauthorized = get_user_model().objects.create_user(
            username="checkout-unauthorized", password="test-password",
        )
        record = self.make_checked_in_record()

        with self.assertRaises(PermissionDenied):
            check_out(record=record, officer=unauthorized)

        record.refresh_from_db()
        self.assertIsNone(record.checked_out_at)

    def test_duplicate_checkout_is_rejected_and_does_not_write_another_checkout(self):
        record = self.make_checked_in_record()
        check_out(record=record, officer=self.officer)

        with self.assertRaisesMessage(ValidationError, "This member has already been checked out."):
            check_out(record=record, officer=self.officer)

    def test_checkout_requires_a_valid_check_in(self):
        record = AttendanceRecord.objects.create(
            event=self.event, member=self.member, status=AttendanceRecord.Status.ABSENT,
        )

        with self.assertRaisesMessage(ValidationError, "A member must be checked in before check-out."):
            check_out(record=record, officer=self.officer)

    def test_concurrent_checkout_records_only_one_successful_checkout(self):
        record = self.make_checked_in_record()

        def attempt_checkout():
            close_old_connections()
            try:
                concurrent_record = AttendanceRecord.objects.get(pk=record.pk)
                check_out(record=concurrent_record, officer=self.officer)
                return "checked_out"
            except ValidationError:
                return "already_checked_out"
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            outcomes = list(executor.map(lambda _index: attempt_checkout(), range(2)))

        self.assertCountEqual(outcomes, ["checked_out", "already_checked_out"])
        final_record = AttendanceRecord.objects.get(pk=record.pk)
        self.assertIsNotNone(final_record.checked_out_at)
