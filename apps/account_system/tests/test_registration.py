from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from apps.account_system.models import (
    InitialRegistrationAuthorization,
    MembershipIdentity,
    OrganizationalUnit,
    PersonIdentity,
    PersonVerificationReview,
    RegistrationApplication,
)
from apps.account_system.services.initial_registration import (
    issue_initial_registration_authorization,
)
from apps.account_system.services.organizational_units import (
    create_organizational_unit,
)
from apps.account_system.services.registration import (
    register_initial_person,
    register_person,
)


class RegistrationServiceTests(TestCase):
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

    def test_parish_registration_creates_identity_application_and_parish_review(self):
        result = register_person(
            first_name="Parish",
            last_name="Member",
            membership_type=PersonIdentity.MembershipType.PARISH,
            registered_parish_id=self.parish.pk,
        )

        self.assertEqual(result["person"].registered_parish, self.parish)
        self.assertEqual(
            result["application"].verification_route,
            RegistrationApplication.VerificationRoute.PARISH_DEANERY_DIOCESE,
        )
        self.assertEqual(
            result["membership_identity"].official_membership_id,
            "MOD036/001/001/000001",
        )
        self.assertEqual(
            result["first_review"].level,
            PersonVerificationReview.Level.PARISH,
        )
        self.assertEqual(
            result["first_review"].organizational_unit,
            self.parish,
        )
        self.assertEqual(
            result["first_review"].status,
            PersonVerificationReview.Status.PENDING,
        )
        self.assertEqual(result["first_review"].application, result["application"])

    def test_direct_diocese_registration_starts_at_diocese_review(self):
        result = register_person(
            first_name="Direct",
            last_name="Member",
            membership_type=PersonIdentity.MembershipType.DIRECT_DIOCESE,
            registered_diocese_id=self.diocese.pk,
        )

        self.assertEqual(result["person"].registered_diocese, self.diocese)
        self.assertIsNone(result["person"].registered_parish)
        self.assertEqual(
            result["application"].verification_route,
            RegistrationApplication.VerificationRoute.DIOCESE_ONLY,
        )
        self.assertEqual(
            result["membership_identity"].official_membership_id,
            "MOD036/DIR/000001",
        )
        self.assertEqual(
            result["first_review"].level,
            PersonVerificationReview.Level.DIOCESE,
        )
        self.assertEqual(
            result["first_review"].organizational_unit,
            self.diocese,
        )

    def test_special_parish_applicant_routes_directly_to_diocese(self):
        result = register_person(
            first_name="Chaplain",
            last_name="Applicant",
            membership_type=PersonIdentity.MembershipType.PARISH,
            registered_parish_id=self.parish.pk,
            applicant_category=RegistrationApplication.ApplicantCategory.CHAPLAIN,
        )

        self.assertEqual(result["person"].registered_parish, self.parish)
        self.assertEqual(
            result["application"].applicant_category,
            RegistrationApplication.ApplicantCategory.CHAPLAIN,
        )
        self.assertEqual(
            result["application"].verification_route,
            RegistrationApplication.VerificationRoute.DIOCESE_ONLY,
        )
        self.assertEqual(
            result["first_review"].level,
            PersonVerificationReview.Level.DIOCESE,
        )
        self.assertEqual(
            result["first_review"].organizational_unit,
            self.diocese,
        )

    def test_registration_rejects_parish_membership_without_parish(self):
        with self.assertRaises(ValidationError):
            register_person(
                first_name="Missing",
                last_name="Parish",
                membership_type=PersonIdentity.MembershipType.PARISH,
            )

        self.assertFalse(PersonIdentity.objects.exists())
        self.assertFalse(RegistrationApplication.objects.exists())

    def test_failed_membership_allocation_rolls_back_registration(self):
        self.parish.is_active = False
        self.parish.save(update_fields=["is_active"])

        with self.assertRaises(ValidationError):
            register_person(
                first_name="Inactive",
                last_name="Parish",
                membership_type=PersonIdentity.MembershipType.PARISH,
                registered_parish_id=self.parish.pk,
            )

        self.assertFalse(PersonIdentity.objects.exists())
        self.assertFalse(RegistrationApplication.objects.exists())
        self.assertFalse(MembershipIdentity.objects.exists())
        self.assertFalse(PersonVerificationReview.objects.exists())


class InitialPersonRegistrationTests(TestCase):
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

        User = get_user_model()
        self.superuser = User.objects.create_superuser(
            username="bootstrap-admin",
            email="bootstrap@example.test",
            password="test-password",
        )
        self.authorization, self.raw_token = (
            issue_initial_registration_authorization(actor=self.superuser)
        )

    def register_first_person(self, token=None):
        return register_initial_person(
            token=self.raw_token if token is None else token,
            first_name="First",
            last_name="Member",
            registered_parish_id=self.parish.pk,
        )

    def test_initial_registration_consumes_token_and_creates_first_parish_review(self):
        result = self.register_first_person()

        self.assertEqual(
            result["application"].verification_route,
            RegistrationApplication.VerificationRoute.BOOTSTRAP_THREE_LEVEL,
        )
        self.assertEqual(
            result["first_review"].level,
            PersonVerificationReview.Level.PARISH,
        )
        self.assertEqual(
            result["first_review"].organizational_unit,
            self.parish,
        )
        self.assertEqual(
            result["first_review"].status,
            PersonVerificationReview.Status.PENDING,
        )
        self.assertEqual(result["authorization"].pk, self.authorization.pk)

        self.authorization.refresh_from_db()
        self.assertEqual(
            self.authorization.status,
            InitialRegistrationAuthorization.Status.USED,
        )
        self.assertEqual(
            self.authorization.used_by_person,
            result["person"],
        )
        self.assertIsNotNone(self.authorization.used_at)

    def test_initial_registration_token_cannot_be_reused(self):
        self.register_first_person()

        with self.assertRaises(ValidationError):
            self.register_first_person()

        self.assertEqual(PersonIdentity.objects.count(), 1)
        self.assertEqual(RegistrationApplication.objects.count(), 1)
        self.assertEqual(MembershipIdentity.objects.count(), 1)
        self.assertEqual(PersonVerificationReview.objects.count(), 1)

    def test_expired_token_is_marked_expired_without_creating_records(self):
        now = timezone.now()
        InitialRegistrationAuthorization.objects.filter(
            pk=self.authorization.pk
        ).update(
            issued_at=now - timedelta(days=2),
            expires_at=now - timedelta(seconds=1),
        )

        with self.assertRaises(ValidationError):
            self.register_first_person()

        self.authorization.refresh_from_db()
        self.assertEqual(
            self.authorization.status,
            InitialRegistrationAuthorization.Status.EXPIRED,
        )
        self.assertFalse(PersonIdentity.objects.exists())
        self.assertFalse(RegistrationApplication.objects.exists())
        self.assertFalse(MembershipIdentity.objects.exists())
        self.assertFalse(PersonVerificationReview.objects.exists())

    def test_invalid_token_is_rejected_without_creating_records(self):
        with self.assertRaises(ValidationError):
            self.register_first_person(token="invalid-token")

        self.assertFalse(PersonIdentity.objects.exists())
        self.assertFalse(RegistrationApplication.objects.exists())
        self.assertFalse(MembershipIdentity.objects.exists())
        self.assertFalse(PersonVerificationReview.objects.exists())
