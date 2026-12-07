from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import OfficeAssignment
from apps.attendance.models import AttendanceEvent, AttendanceEventType, AttendanceRecord, AttendanceSession
from apps.attendance.services.authorization import member_is_event_participant
from apps.attendance.services.attendance import record_attendance_decision
from apps.attendance.services.events import create_event, register_member
from apps.members.models import Member
from apps.organizations.models import Deanery, Diocese, Parish


class AttendanceEventWorkflowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.manager = User.objects.create_user(username="attendance-manager", password="test-password")
        cls.diocese = Diocese.objects.get(code="036")
        cls.deanery = Deanery.objects.create(diocese=cls.diocese, name="Attendance Deanery", code="ATD")
        cls.parish = Parish.objects.create(deanery=cls.deanery, name="Attendance Parish", code="ATP")
        cls.other_parish = Parish.objects.create(deanery=cls.deanery, name="Other Attendance Parish", code="ATP2")
        cls.member = Member.objects.create(first_name="Alex", last_name="Participant", parish=cls.parish)
        cls.out_of_scope_member = Member.objects.create(first_name="Robin", last_name="Outside", parish=cls.other_parish)
        OfficeAssignment.objects.create(
            user=cls.manager, role=OfficeAssignment.Role.PARISH_ADMIN,
            diocese=cls.diocese, deanery=cls.deanery, parish=cls.parish,
        )
        cls.meeting_type, _ = AttendanceEventType.objects.get_or_create(
            slug="meeting",
            diocese=None,
            defaults={
                "name": "Meeting",
                "is_system": True,
                "is_active": True,
            },
        )

    def create_event(self):
        starts_at = timezone.now() + timedelta(days=1)
        return create_event(
            actor=self.manager,
            event_type=self.meeting_type,
            fields={
                "name": "Attendance workflow meeting",
                "diocese": self.diocese,
                "deanery": self.deanery,
                "parish": self.parish,
                "starts_at": starts_at,
                "ends_at": starts_at + timedelta(hours=2),
            },
        )

    def test_scoped_manager_can_create_parish_event(self):
        event = self.create_event()

        self.assertEqual(event.parish, self.parish)
        self.assertEqual(event.status, AttendanceEvent.Status.DRAFT)

    def test_registration_rejects_member_from_another_parish(self):
        event = self.create_event()

        with self.assertRaises(ValidationError):
            register_member(event=event, actor=self.manager, member=self.out_of_scope_member)

    def test_session_roster_is_visible_only_to_its_session_lookup(self):
        event = self.create_event()
        session_start = event.starts_at + timedelta(minutes=15)
        session = AttendanceSession.objects.create(
            event=event, name="Morning session", starts_at=session_start,
            ends_at=session_start + timedelta(minutes=45),
        )
        other_session = AttendanceSession.objects.create(
            event=event, name="Afternoon session", starts_at=session_start + timedelta(hours=1),
            ends_at=session_start + timedelta(hours=1, minutes=45),
        )
        register_member(event=event, actor=self.manager, member=self.member, session=session)

        self.assertTrue(member_is_event_participant(event=event, member=self.member, session=session))
        self.assertFalse(member_is_event_participant(event=event, member=self.member, session=other_session))

    def test_manager_can_record_audited_absent_or_excused_decision(self):
        event = self.create_event()
        register_member(event=event, actor=self.manager, member=self.member)

        record = record_attendance_decision(
            event=event, session=None, member=self.member, actor=self.manager,
            status=AttendanceRecord.Status.EXCUSED, reason="Approved absence",
        )

        self.assertEqual(record.status, AttendanceRecord.Status.EXCUSED)
        self.assertEqual(record.correction_reason, "Approved absence")
        self.assertEqual(record.corrected_by, self.manager)

    def test_attendance_decision_rejects_status_other_than_absent_or_excused(self):
        event = self.create_event()

        with self.assertRaises(ValidationError):
            record_attendance_decision(
                event=event, session=None, member=self.member, actor=self.manager,
                status=AttendanceRecord.Status.PRESENT, reason="Invalid decision",
            )
