from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import OfficeAssignment
from apps.audit.models import AuditEvent
from apps.attendance.models import AttendanceEvent, AttendanceEventType, AttendanceRecord, EventOfficerAssignment
from apps.attendance.services.attendance import process_attendance_scan
from apps.attendance.services.windows import change_window
from apps.identity_cards.models import MembershipCard, MembershipIdentity
from apps.members.models import Member
from apps.organizations.models import Deanery, Diocese, Parish


class AutomaticAttendanceScannerTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.manager = User.objects.create_user(username="scan-manager", password="test-password")
        self.officer = User.objects.create_user(username="scan-officer", password="test-password")
        self.diocese = Diocese.objects.filter(code="036").first()
        if self.diocese is None:
            self.diocese = Diocese.objects.bulk_create([Diocese(name="Nsukka Diocese", code="036")])[0]
        self.deanery = Deanery.objects.create(diocese=self.diocese, name="Scanner Deanery", code="SCN")
        self.parish = Parish.objects.create(deanery=self.deanery, name="Scanner Parish", code="SCP")
        OfficeAssignment.objects.create(
            user=self.manager, role=OfficeAssignment.Role.PARISH_ADMIN,
            diocese=self.diocese, deanery=self.deanery, parish=self.parish,
        )
        OfficeAssignment.objects.create(
            user=self.officer, role=OfficeAssignment.Role.PARISH_ADMIN,
            diocese=self.diocese, deanery=self.deanery, parish=self.parish,
        )
        self.event = self._new_event()
        EventOfficerAssignment.objects.create(
            event=self.event, user=self.officer, role=EventOfficerAssignment.Role.OFFICER,
            assigned_by=self.manager,
        )
        self.member = Member.objects.create(
            first_name="Morgan", last_name="Scanner", parish=self.parish,
            status=Member.Status.ACTIVE,
        )
        identity = MembershipIdentity.objects.create(
            member=self.member, official_membership_id="MOD-036-000999", uniform_id="SCN00001",
        )
        self.card = MembershipCard.objects.create(
            member=self.member, official_membership_id=identity.official_membership_id,
            uniform_id=identity.uniform_id, issued_by=self.manager,
        )

    def _new_event(self):
        event_type, _ = AttendanceEventType.objects.get_or_create(
            slug="meeting", diocese=None,
            defaults={"name": "Meeting", "is_system": True},
        )
        starts = timezone.now() - timedelta(hours=1)
        return AttendanceEvent.objects.create(
            name="Automatic scanner event", event_type=event_type,
            diocese=self.diocese, deanery=self.deanery, parish=self.parish,
            starts_at=starts, ends_at=starts + timedelta(hours=3),
            created_by=self.manager,
        )

    def scan(self, *, token=None, membership_id=None):
        return process_attendance_scan(
            event=self.event, session=None, officer=self.officer,
            token=str(token or ""), membership_id=membership_id or "",
            method=AttendanceRecord.VerificationMethod.MEMBERSHIP_QR if token else AttendanceRecord.VerificationMethod.MOD_ID,
        )

    def test_qr_checkin_then_manual_id_checkout_are_automatic_and_audited(self):
        change_window(event=self.event, actor=self.manager, window="check-in", action="open", reason="Doors opened")
        first = self.scan(token=self.card.verification_token)
        self.assertEqual(first["operation"], "checked_in")
        self.assertEqual(first["record"].verification_method, AttendanceRecord.VerificationMethod.MEMBERSHIP_QR)

        closed = self.scan(membership_id="MOD-036-000999")
        self.assertEqual(closed["operation"], "checkout_closed")
        self.assertEqual(closed["message"], "This member is already checked in. Checkout has not opened yet.")

        change_window(event=self.event, actor=self.manager, window="check-out", action="open", reason="Programme ended")
        second = self.scan(membership_id="MOD-036-000999")
        self.assertEqual(second["operation"], "checked_out")
        self.assertEqual(second["record"].check_out_method, AttendanceRecord.VerificationMethod.MOD_ID)
        duplicate = self.scan(token=self.card.verification_token)
        self.assertEqual(duplicate["operation"], "already_checked_out")
        self.assertEqual(duplicate["message"], "This member has already checked out.")
        self.assertTrue(AuditEvent.objects.filter(
            action=AuditEvent.Action.ATTENDANCE_CHECKED_OUT,
            metadata__permanent_membership_id="MOD-036-000999",
        ).exists())

    def test_closed_checkin_does_not_turn_scan_into_checkout(self):
        result = self.scan(membership_id="MOD-036-000999")
        self.assertEqual(result["operation"], "checkin_closed")
        self.assertIsNone(result["record"])
        self.assertFalse(AttendanceRecord.objects.exists())

    def test_scanner_endpoint_uses_the_shared_automatic_service(self):
        change_window(event=self.event, actor=self.manager, window="check-in", action="open", reason="Doors opened")
        self.client.force_login(self.officer)
        response = self.client.post(
            reverse("attendance:event-scanner", args=(self.event.pk,)),
            {"credential": f"https://example.test/identity-cards/verify/{self.card.verification_token}/", "method": "qr"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["operation"], "checked_in")
        self.assertEqual(response.json()["mod_id"], "MOD-036-000999")

    def test_completed_event_rejects_scan(self):
        self.event.status = AttendanceEvent.Status.COMPLETED
        self.event.save(update_fields=("status",))
        with self.assertRaisesMessage(ValidationError, "This event is completed. Attendance operations are read-only."):
            self.scan(membership_id="MOD-036-000999")
