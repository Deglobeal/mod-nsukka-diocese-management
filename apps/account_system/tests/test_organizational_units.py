from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.account_system.models import OfficeDefinition, OrganizationalUnit
from apps.account_system.services.organizational_units import (
    create_organizational_unit,
    validate_office_assignment,
    validate_organizational_unit,
)


class OrganizationalUnitServiceTests(TestCase):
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
            code="001-parish",
            unit_type=OrganizationalUnit.UnitType.PARISH,
            parent=self.deanery,
        )

    def test_valid_diocese_deanery_parish_hierarchy(self):
        self.assertEqual(self.diocese.parent, None)
        self.assertEqual(self.deanery.parent, self.diocese)
        self.assertEqual(self.parish.parent, self.deanery)

    def test_second_diocese_is_rejected(self):
        with self.assertRaises(ValidationError):
            create_organizational_unit(
                name="Another Diocese",
                code="another-diocese",
                unit_type=OrganizationalUnit.UnitType.DIOCESE,
            )

    def test_deanery_cannot_belong_to_another_deanery(self):
        with self.assertRaises(ValidationError):
            create_organizational_unit(
                name="Invalid Deanery",
                code="invalid-deanery",
                unit_type=OrganizationalUnit.UnitType.DEANERY,
                parent=self.deanery,
            )

    def test_parish_cannot_belong_directly_to_diocese(self):
        with self.assertRaises(ValidationError):
            create_organizational_unit(
                name="Invalid Parish",
                code="invalid-parish",
                unit_type=OrganizationalUnit.UnitType.PARISH,
                parent=self.diocese,
            )

    def test_inactive_parent_is_rejected(self):
        self.deanery.is_active = False
        self.deanery.save(update_fields=["is_active"])

        with self.assertRaises(ValidationError):
            create_organizational_unit(
                name="Another Parish",
                code="another-parish",
                unit_type=OrganizationalUnit.UnitType.PARISH,
                parent=self.deanery,
            )

    def test_unit_with_children_cannot_be_changed_to_parish(self):
        with self.assertRaises(ValidationError):
            validate_organizational_unit(
                unit_type=OrganizationalUnit.UnitType.PARISH,
                parent=self.deanery,
                instance=self.diocese,
            )


class OfficeAssignmentValidationTests(TestCase):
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
            code="001-parish",
            unit_type=OrganizationalUnit.UnitType.PARISH,
            parent=self.deanery,
        )

    def make_office(self, level):
        return OfficeDefinition.objects.create(
            code=f"test-{level}",
            title="Test Office",
            organizational_level=level,
            dashboard_key="test-dashboard",
        )

    def test_diocesan_office_requires_diocese_unit(self):
        office = self.make_office(
            OfficeDefinition.OrganizationalLevel.DIOCESAN
        )
        validate_office_assignment(office, self.diocese)

        with self.assertRaises(ValidationError):
            validate_office_assignment(office, self.deanery)

    def test_deanery_office_requires_deanery_unit(self):
        office = self.make_office(
            OfficeDefinition.OrganizationalLevel.DEANERY
        )
        validate_office_assignment(office, self.deanery)

        with self.assertRaises(ValidationError):
            validate_office_assignment(office, self.parish)

    def test_parish_office_requires_parish_unit(self):
        office = self.make_office(
            OfficeDefinition.OrganizationalLevel.PARISH
        )
        validate_office_assignment(office, self.parish)

        with self.assertRaises(ValidationError):
            validate_office_assignment(office, self.diocese)

    def test_inactive_office_is_rejected(self):
        office = self.make_office(
            OfficeDefinition.OrganizationalLevel.PARISH
        )
        office.is_active = False

        with self.assertRaises(ValidationError):
            validate_office_assignment(office, self.parish)


from datetime import timedelta

from django.utils import timezone

from apps.account_system.models import OfficeAppointment, PersonIdentity
from apps.account_system.services.office_appointments import (
    create_office_appointment,
)


class OfficeAppointmentServiceTests(TestCase):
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
            code="001-parish",
            unit_type=OrganizationalUnit.UnitType.PARISH,
            parent=self.deanery,
        )
        self.person = PersonIdentity.objects.create(
            first_name="Test",
            last_name="Member",
        )
        self.office = OfficeDefinition.objects.create(
            code="parish-commander",
            title="Parish Commander",
            organizational_level=(
                OfficeDefinition.OrganizationalLevel.PARISH
            ),
            dashboard_key="parish-commander",
        )
        self.starts_at = timezone.now() + timedelta(days=1)

    def test_creates_pending_appointment(self):
        appointment = create_office_appointment(
            person=self.person,
            office=self.office,
            organizational_unit=self.parish,
            starts_at=self.starts_at,
        )

        self.assertEqual(
            appointment.status,
            OfficeAppointment.Status.PENDING,
        )
        self.assertEqual(appointment.person, self.person)
        self.assertEqual(appointment.office, self.office)
        self.assertEqual(appointment.organizational_unit, self.parish)

    def test_rejects_mismatched_organizational_unit(self):
        with self.assertRaises(ValidationError):
            create_office_appointment(
                person=self.person,
                office=self.office,
                organizational_unit=self.diocese,
                starts_at=self.starts_at,
            )

    def test_rejects_inactive_office(self):
        self.office.is_active = False
        self.office.save(update_fields=["is_active"])

        with self.assertRaises(ValidationError):
            create_office_appointment(
                person=self.person,
                office=self.office,
                organizational_unit=self.parish,
                starts_at=self.starts_at,
            )

    def test_rejects_inactive_organizational_unit(self):
        self.parish.is_active = False
        self.parish.save(update_fields=["is_active"])

        with self.assertRaises(ValidationError):
            create_office_appointment(
                person=self.person,
                office=self.office,
                organizational_unit=self.parish,
                starts_at=self.starts_at,
            )

    def test_rejects_end_date_before_start_date(self):
        with self.assertRaises(ValidationError):
            create_office_appointment(
                person=self.person,
                office=self.office,
                organizational_unit=self.parish,
                starts_at=self.starts_at,
                ends_at=self.starts_at - timedelta(days=1),
            )

    def test_allows_separate_reappointments(self):
        first = create_office_appointment(
            person=self.person,
            office=self.office,
            organizational_unit=self.parish,
            starts_at=self.starts_at,
        )

        second = create_office_appointment(
            person=self.person,
            office=self.office,
            organizational_unit=self.parish,
            starts_at=self.starts_at + timedelta(days=365),
        )

        self.assertNotEqual(first.pk, second.pk)
        self.assertEqual(
            OfficeAppointment.objects.filter(person=self.person).count(),
            2,
        )
