from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.account_system.models import (
    IdentifierReservation,
    MembershipIdentity,
    OrganizationalUnit,
    PersonIdentity,
)
from apps.account_system.services.organizational_units import (
    create_organizational_unit,
)
from apps.account_system.services.identifier_reservations import (
    reserve_identifier,
    reserve_membership_identity_identifiers,
)


class IdentifierReservationServiceTests(TestCase):
    def setUp(self):
        self.diocese = create_organizational_unit(
            name="Nsukka Diocese",
            code="036",
            unit_type=OrganizationalUnit.UnitType.DIOCESE,
        )
        self.deanery = create_organizational_unit(
            name="Nsukka Deanery",
            code="001",
            unit_type=OrganizationalUnit.UnitType.DEANERY,
            parent=self.diocese,
        )
        self.parish = create_organizational_unit(
            name="St Teresa Cathedral Parish",
            code="001",
            unit_type=OrganizationalUnit.UnitType.PARISH,
            parent=self.deanery,
        )
        self.person = PersonIdentity.objects.create(
            first_name="Test",
            last_name="Member",
            registered_parish=self.parish,
        )
        self.identity = MembershipIdentity.objects.create(
            person=self.person,
            official_membership_id="MOD036/001/001/000001",
            uniform_id="ABCDEFG2",
        )

    def test_reserves_legacy_identifier_without_membership_identity(self):
        reservation = reserve_identifier(
            identifier_type=IdentifierReservation.IdentifierType.OFFICIAL,
            value="MOD036/001/001/000099",
            source_system=IdentifierReservation.SourceSystem.LEGACY,
            source_reference="legacy-identity-99",
        )

        self.assertEqual(reservation.source_system, "legacy")
        self.assertIsNone(reservation.membership_identity)

    def test_reserves_both_account_system_identifiers(self):
        official, uniform = reserve_membership_identity_identifiers(
            membership_identity=self.identity,
            official_membership_id=self.identity.official_membership_id,
            uniform_id=self.identity.uniform_id,
        )

        self.assertEqual(official.membership_identity, self.identity)
        self.assertEqual(uniform.membership_identity, self.identity)
        self.assertEqual(
            IdentifierReservation.objects.filter(
                membership_identity=self.identity
            ).count(),
            2,
        )

    def test_rejects_duplicate_identifier_reservation(self):
        reserve_identifier(
            identifier_type=IdentifierReservation.IdentifierType.OFFICIAL,
            value="MOD036/001/001/000099",
            source_system=IdentifierReservation.SourceSystem.LEGACY,
        )

        with self.assertRaises(ValidationError):
            reserve_identifier(
                identifier_type=IdentifierReservation.IdentifierType.OFFICIAL,
                value="MOD036/001/001/000099",
                source_system=IdentifierReservation.SourceSystem.LEGACY,
            )

    def test_allows_same_value_in_different_identifier_namespaces(self):
        value = "ABCDEFG2"

        official = reserve_identifier(
            identifier_type=IdentifierReservation.IdentifierType.OFFICIAL,
            value=value,
            source_system=IdentifierReservation.SourceSystem.LEGACY,
        )
        uniform = reserve_identifier(
            identifier_type=IdentifierReservation.IdentifierType.UNIFORM,
            value=value,
            source_system=IdentifierReservation.SourceSystem.LEGACY,
        )

        self.assertNotEqual(official.identifier_type, uniform.identifier_type)

    def test_rejects_account_system_reservation_without_identity(self):
        with self.assertRaises(ValidationError):
            reserve_identifier(
                identifier_type=IdentifierReservation.IdentifierType.OFFICIAL,
                value="MOD036/001/001/000099",
                source_system=IdentifierReservation.SourceSystem.ACCOUNT_SYSTEM,
            )

    def test_rejects_legacy_reservation_with_account_identity(self):
        with self.assertRaises(ValidationError):
            reserve_identifier(
                identifier_type=IdentifierReservation.IdentifierType.OFFICIAL,
                value=self.identity.official_membership_id,
                source_system=IdentifierReservation.SourceSystem.LEGACY,
                membership_identity=self.identity,
            )

    def test_rejects_value_that_does_not_match_membership_identity(self):
        with self.assertRaises(ValidationError):
            reserve_identifier(
                identifier_type=IdentifierReservation.IdentifierType.OFFICIAL,
                value="MOD036/001/001/000099",
                source_system=IdentifierReservation.SourceSystem.ACCOUNT_SYSTEM,
                membership_identity=self.identity,
            )

    def test_rejects_uniform_identifier_with_wrong_length(self):
        with self.assertRaises(ValidationError):
            reserve_identifier(
                identifier_type=IdentifierReservation.IdentifierType.UNIFORM,
                value="SHORT",
                source_system=IdentifierReservation.SourceSystem.LEGACY,
            )

    def test_pair_reservation_rolls_back_when_uniform_id_is_taken(self):
        reserve_identifier(
            identifier_type=IdentifierReservation.IdentifierType.UNIFORM,
            value=self.identity.uniform_id,
            source_system=IdentifierReservation.SourceSystem.LEGACY,
        )

        with self.assertRaises(ValidationError):
            reserve_membership_identity_identifiers(
                membership_identity=self.identity,
                official_membership_id=self.identity.official_membership_id,
                uniform_id=self.identity.uniform_id,
            )

        self.assertFalse(
            IdentifierReservation.objects.filter(
                identifier_type=IdentifierReservation.IdentifierType.OFFICIAL,
                value=self.identity.official_membership_id,
            ).exists()
        )
