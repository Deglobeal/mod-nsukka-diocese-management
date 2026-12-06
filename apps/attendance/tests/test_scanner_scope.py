from types import SimpleNamespace

from django.test import SimpleTestCase

from apps.attendance.services.authorization import member_in_event_organizational_scope
from apps.attendance.views.attendance_views import _parse_credential


class AttendanceScannerParsingTests(SimpleTestCase):
    def test_card_verification_url_extracts_token(self):
        token = "4d5f35d6-82ed-4daf-9d88-c0ed3b123b12"

        self.assertEqual(
            _parse_credential(f"https://example.org/identity-cards/verify/{token}/"),
            {"token": token, "membership_id": ""},
        )

    def test_non_url_credential_is_normalized_as_membership_id(self):
        self.assertEqual(
            _parse_credential("  mod-036-000012  "),
            {"token": "", "membership_id": "MOD-036-000012"},
        )


class AttendanceParticipantScopeTests(SimpleTestCase):
    def setUp(self):
        self.diocese = SimpleNamespace(pk=1)
        self.event = SimpleNamespace(
            diocese_id=1, diocese=self.diocese,
            station_id=None, parish_id=10, deanery_id=20,
            registrations=SimpleNamespace(filter=lambda **kwargs: SimpleNamespace(exists=lambda: False)),
        )

    def test_member_in_event_parish_is_in_scope(self):
        member = SimpleNamespace(
            parish_id=10, station_id=11, deanery_id=20,
            parish=SimpleNamespace(deanery=SimpleNamespace(diocese_id=1, pk=20)),
        )

        self.assertTrue(member_in_event_organizational_scope(event=self.event, member=member))

    def test_member_in_another_parish_is_out_of_scope(self):
        member = SimpleNamespace(
            parish_id=12, station_id=13, deanery_id=20,
            parish=SimpleNamespace(deanery=SimpleNamespace(diocese_id=1, pk=20)),
        )

        self.assertFalse(member_in_event_organizational_scope(event=self.event, member=member))

    def test_unassigned_member_is_not_assumed_to_belong_to_diocese(self):
        member = SimpleNamespace(parish_id=None, station_id=None, deanery_id=None)

        self.assertFalse(member_in_event_organizational_scope(event=self.event, member=member))
