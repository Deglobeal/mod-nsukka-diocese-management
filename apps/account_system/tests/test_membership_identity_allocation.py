from django.core.exceptions import ValidationError
from django.test import TestCase
from unittest.mock import patch

from apps.account_system.models import (
    IdentifierReservation,
    MembershipIdentity,
    MembershipSequence,
    OrganizationalUnit,
    PersonIdentity,
)
from apps.account_system.services.identifier_reservations import (
    reserve_identifier,
)
from apps.account_system.services.membership_identity_allocation import (
    allocate_membership_identity,
)
from apps.account_system.services.organizational_units import (
    create_organizational_unit,
)


class MembershipIdentityAllocationTests(TestCase):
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

    def create_parish_person(self, first_name="Test"):
        return PersonIdentity.objects.create(
            first_name=first_name,
            last_name="Member",
            membership_type=PersonIdentity.MembershipType.PARISH,
            registered_parish=self.parish,
        )

    def create_direct_diocese_person(self, first_name="Direct"):
        return PersonIdentity.objects.create(
            first_name=first_name,
            last_name="Member",
            membership_type=PersonIdentity.MembershipType.DIRECT_DIOCESE,
            registered_diocese=self.diocese,
        )

    def test_allocates_parish_membership_identifiers_and_reservations(self):
        person = self.create_parish_person()

        identity = allocate_membership_identity(person_id=person.pk)

        self.assertEqual(
            identity.official_membership_id,
            "MOD036/001/001/000001",
        )
        self.assertEqual(len(identity.uniform_id), 8)
        self.assertTrue(
            all(
                character in "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
                for character in identity.uniform_id
            )
        )

        reservations = IdentifierReservation.objects.filter(
            membership_identity=identity,
            source_system=IdentifierReservation.SourceSystem.ACCOUNT_SYSTEM,
        )
        self.assertEqual(reservations.count(), 2)

    def test_allocates_direct_diocese_membership_identifier(self):
        person = self.create_direct_diocese_person()

        identity = allocate_membership_identity(person_id=person.pk)

        self.assertEqual(
            identity.official_membership_id,
            "MOD036/DIR/000001",
        )
        self.assertTrue(
            MembershipSequence.objects.filter(
                diocese=self.diocese,
                next_number=2,
            ).exists()
        )
        self.assertFalse(MembershipSequence.objects.filter(
            parish=self.parish
        ).exists())

    def test_parish_sequence_increments_for_each_new_member(self):
        first = self.create_parish_person("First")
        second = self.create_parish_person("Second")

        first_identity = allocate_membership_identity(person_id=first.pk)
        second_identity = allocate_membership_identity(person_id=second.pk)

        self.assertEqual(
            first_identity.official_membership_id,
            "MOD036/001/001/000001",
        )
        self.assertEqual(
            second_identity.official_membership_id,
            "MOD036/001/001/000002",
        )
        sequence = MembershipSequence.objects.get(parish=self.parish)
        self.assertEqual(sequence.next_number, 3)

    def test_reconciles_sequence_against_existing_legacy_reservations(self):
        reserve_identifier(
            identifier_type=IdentifierReservation.IdentifierType.OFFICIAL,
            value="MOD036/001/001/000009",
            source_system=IdentifierReservation.SourceSystem.LEGACY,
            source_reference="historical-member-9",
        )
        MembershipSequence.objects.create(
            parish=self.parish,
            next_number=2,
        )
        person = self.create_parish_person()

        identity = allocate_membership_identity(person_id=person.pk)

        self.assertEqual(
            identity.official_membership_id,
            "MOD036/001/001/000010",
        )
        self.assertEqual(
            MembershipSequence.objects.get(parish=self.parish).next_number,
            11,
        )

    def test_retries_when_generated_uniform_id_is_already_reserved(self):
        reserve_identifier(
            identifier_type=IdentifierReservation.IdentifierType.UNIFORM,
            value="ABCDEFG2",
            source_system=IdentifierReservation.SourceSystem.LEGACY,
            source_reference="historical-uniform-id",
        )
        person = self.create_parish_person()

        with patch(
            "apps.account_system.services.membership_identity_allocation."
            "_generate_uniform_id",
            side_effect=["ABCDEFG2", "BCDEFG23"],
        ):
            identity = allocate_membership_identity(person_id=person.pk)

        self.assertEqual(identity.uniform_id, "BCDEFG23")
        self.assertEqual(
            IdentifierReservation.objects.filter(
                identifier_type=IdentifierReservation.IdentifierType.UNIFORM,
                value="ABCDEFG2",
            ).count(),
            1,
        )

    def test_existing_identity_is_returned_without_reallocation(self):
        person = self.create_parish_person()
        first_identity = allocate_membership_identity(person_id=person.pk)
        sequence_before = MembershipSequence.objects.get(
            parish=self.parish
        ).next_number

        second_identity = allocate_membership_identity(person_id=person.pk)

        self.assertEqual(second_identity.pk, first_identity.pk)
        self.assertEqual(
            MembershipSequence.objects.get(parish=self.parish).next_number,
            sequence_before,
        )
        self.assertEqual(
            MembershipIdentity.objects.filter(person=person).count(),
            1,
        )

    def test_rejects_inactive_parish_hierarchy(self):
        self.deanery.is_active = False
        self.deanery.save(update_fields=["is_active"])
        person = self.create_parish_person()

        with self.assertRaises(ValidationError):
            allocate_membership_identity(person_id=person.pk)

        self.assertFalse(MembershipIdentity.objects.filter(person=person).exists())

    def test_rejects_non_three_digit_organizational_code(self):
        self.parish.code = "001-parish"
        self.parish.save(update_fields=["code"])
        person = self.create_parish_person()

        with self.assertRaises(ValidationError):
            allocate_membership_identity(person_id=person.pk)

        self.assertFalse(MembershipIdentity.objects.filter(person=person).exists())

    def test_failed_uniform_id_attempts_leave_no_partial_allocation(self):
        reserve_identifier(
            identifier_type=IdentifierReservation.IdentifierType.UNIFORM,
            value="ABCDEFG2",
            source_system=IdentifierReservation.SourceSystem.LEGACY,
        )
        person = self.create_parish_person()

        with patch(
            "apps.account_system.services.membership_identity_allocation."
            "_generate_uniform_id",
            return_value="ABCDEFG2",
        ):
            with self.assertRaises(ValidationError):
                allocate_membership_identity(person_id=person.pk)

        self.assertFalse(MembershipIdentity.objects.filter(person=person).exists())
        self.assertFalse(
            IdentifierReservation.objects.filter(
                identifier_type=IdentifierReservation.IdentifierType.OFFICIAL,
                value="MOD036/001/001/000001",
            ).exists()
        )
        self.assertFalse(
            MembershipSequence.objects.filter(parish=self.parish).exists()
        )
