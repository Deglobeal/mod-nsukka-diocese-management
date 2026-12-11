from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from apps.account_system.models import (
    Account,
    OfficeAccount,
    OfficeAppointment,
    OfficeDefinition,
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
from apps.account_system.services.verification import (
    decide_bootstrap_person_verification_review,
    decide_person_verification_review,
    submit_person_verification_review,
)


class VerificationServiceTests(TestCase):
    def setUp(self):
        self.diocese = create_organizational_unit(
            name="Nsukka Diocese", code="036",
            unit_type=OrganizationalUnit.UnitType.DIOCESE,
        )
        self.deanery = create_organizational_unit(
            name="Nsukka Deanery", code="001",
            unit_type=OrganizationalUnit.UnitType.DEANERY,
            parent=self.diocese,
        )
        self.parish = create_organizational_unit(
            name="St Teresa Parish", code="001",
            unit_type=OrganizationalUnit.UnitType.PARISH,
            parent=self.deanery,
        )
        self.parish_registration = register_person(
            first_name="Parish", last_name="Member",
            membership_type=PersonIdentity.MembershipType.PARISH,
            registered_parish_id=self.parish.pk,
        )
        self.direct_registration = register_person(
            first_name="Direct", last_name="Member",
            membership_type=PersonIdentity.MembershipType.DIRECT_DIOCESE,
            registered_diocese_id=self.diocese.pk,
        )
        User = get_user_model()
        self.superuser = User.objects.create_superuser(
            username="verification-admin", email="admin@example.test",
            password="test-password",
        )
        _, token = issue_initial_registration_authorization(actor=self.superuser)
        self.bootstrap_registration = register_initial_person(
            token=token, first_name="Bootstrap", last_name="Member",
            registered_parish_id=self.parish.pk,
        )

    def _review(self, registration, level, unit=None):
        return PersonVerificationReview.objects.create(
            person=registration["person"], application=registration["application"],
            level=level, organizational_unit=unit or {
                PersonVerificationReview.Level.PARISH: self.parish,
                PersonVerificationReview.Level.DEANERY: self.deanery,
                PersonVerificationReview.Level.DIOCESE: self.diocese,
            }[level],
        )

    def _approve(self, review, unit):
        office = OfficeDefinition.objects.create(
            code=f"verification-{review.level}-{OfficeDefinition.objects.count()}",
            title=f"{review.level.title()} Verifier",
            organizational_level={
                PersonVerificationReview.Level.PARISH: OfficeDefinition.OrganizationalLevel.PARISH,
                PersonVerificationReview.Level.DEANERY: OfficeDefinition.OrganizationalLevel.DEANERY,
                PersonVerificationReview.Level.DIOCESE: OfficeDefinition.OrganizationalLevel.DIOCESAN,
            }[review.level],
            dashboard_key="verification-reviewer",
            permission_config={"capabilities": ["account_system.verification.review"]},
        )
        authority_review = PersonVerificationReview.objects.create(
            person=review.person, level=PersonVerificationReview.Level.DIOCESE,
            organizational_unit=self.diocese,
            status=PersonVerificationReview.Status.APPROVED,
            reviewer_type=PersonVerificationReview.ReviewerType.SYSTEM_SUPERUSER,
            bootstrap_actor_identifier="test:authority",
            bootstrap_actor_label="Test Authority", decided_at=timezone.now(),
        )
        appointment = OfficeAppointment.objects.create(
            person=review.person, office=office, organizational_unit=unit,
            verification_review=authority_review,
            starts_at=timezone.now() - timedelta(days=1),
            status=OfficeAppointment.Status.ACTIVE,
        )
        account = Account.objects.create(
            username=f"reviewer-{OfficeAccount.objects.count()}",
            account_type=Account.AccountType.OFFICE,
            status=Account.Status.ACTIVE,
        )
        office_account = OfficeAccount.objects.create(
            appointment=appointment, account=account,
        )
        return decide_person_verification_review(
            review=review, reviewing_office_account=office_account,
            approved=True, remarks="  reviewed  ",
        )

    def test_submits_first_reviews_for_parish_diocese_only_and_bootstrap(self):
        for registration, expected_level, unit in (
            (self.parish_registration, PersonVerificationReview.Level.PARISH, self.parish),
            (self.direct_registration, PersonVerificationReview.Level.DIOCESE, self.diocese),
            (self.bootstrap_registration, PersonVerificationReview.Level.PARISH, self.parish),
        ):
            review = registration["first_review"]
            self.assertEqual(review.person, registration["person"])
            self.assertEqual(review.application, registration["application"])
            self.assertEqual(review.level, expected_level)
            self.assertEqual(review.organizational_unit, unit)

    def test_submission_rejects_invalid_route_owner_duplicate_and_inactive_unit(self):
        person, app = self.parish_registration["person"], self.parish_registration["application"]
        with self.assertRaises(ValidationError):
            submit_person_verification_review(person=person, application=app, level="invalid")
        with self.assertRaises(ValidationError):
            submit_person_verification_review(person=person, application=app, level=PersonVerificationReview.Level.DIOCESE)
        with self.assertRaises(ValidationError):
            submit_person_verification_review(person=self.direct_registration["person"], application=app, level=PersonVerificationReview.Level.PARISH)
        with self.assertRaises(ValidationError):
            submit_person_verification_review(person=person, application=app, level=PersonVerificationReview.Level.PARISH)
        self.parish.is_active = False
        self.parish.save(update_fields=["is_active"])
        # Existing pending review is still rejected as a duplicate; new-unit behavior is
        # separately exercised after restoring the route's first review to decided.
        PersonVerificationReview.objects.filter(application=app).update(status=PersonVerificationReview.Status.REJECTED, reviewer_type=PersonVerificationReview.ReviewerType.SYSTEM_SUPERUSER, bootstrap_actor_identifier="test:actor", bootstrap_actor_label="Actor", decided_at=timezone.now())
        with self.assertRaises(ValidationError):
            submit_person_verification_review(person=person, application=app, level=PersonVerificationReview.Level.PARISH)

    def test_direct_diocese_does_not_need_parish_or_deanery(self):
        review = self.direct_registration["first_review"]
        decided = self._approve(review, self.diocese)
        self.assertEqual(decided.status, PersonVerificationReview.Status.APPROVED)

    def test_sequential_ordinary_decisions_and_decision_snapshot(self):
        registration = self.parish_registration
        parish = self._approve(registration["first_review"], self.parish)
        self.assertEqual(parish.reviewer_type, PersonVerificationReview.ReviewerType.OFFICE_ACCOUNT)
        self.assertIsNotNone(parish.reviewing_office_account)
        self.assertEqual(parish.remarks, "reviewed")
        self.assertIsNotNone(parish.decided_at)
        deanery = self._review(registration, PersonVerificationReview.Level.DEANERY)
        with self.assertRaises(ValidationError):
            self._approve(deanery, self.deanery) if False else decide_person_verification_review(
                review=deanery, reviewing_office_account=parish.reviewing_office_account,
                approved=True,
            )
        approved_deanery = self._approve(deanery, self.deanery)
        diocese = self._review(registration, PersonVerificationReview.Level.DIOCESE)
        self._approve(diocese, self.diocese)
        self.assertEqual(approved_deanery.status, PersonVerificationReview.Status.APPROVED)

    def test_wrong_scope_capability_inactive_account_and_decided_twice_rejected(self):
        review = self.parish_registration["first_review"]
        office = OfficeDefinition.objects.create(
            code="no-verification-capability", title="No Capability",
            organizational_level=OfficeDefinition.OrganizationalLevel.PARISH,
            dashboard_key="none", permission_config={"capabilities": []},
        )
        authority = self._review(self.parish_registration, PersonVerificationReview.Level.DIOCESE)
        appointment = OfficeAppointment.objects.create(
            person=review.person, office=office, organizational_unit=self.parish,
            verification_review=authority, starts_at=timezone.now()-timedelta(days=1),
            status=OfficeAppointment.Status.ACTIVE,
        )
        account = Account.objects.create(username="no-capability", account_type=Account.AccountType.OFFICE, status=Account.Status.ACTIVE)
        office_account = OfficeAccount.objects.create(appointment=appointment, account=account)
        with self.assertRaises(ValidationError):
            decide_person_verification_review(review=review, reviewing_office_account=office_account, approved=True)
        office.permission_config = {"capabilities": ["account_system.verification.review"]}
        office.save(update_fields=["permission_config"])
        account.status = Account.Status.SUSPENDED
        account.save(update_fields=["status"])
        with self.assertRaises(ValidationError):
            decide_person_verification_review(review=review, reviewing_office_account=office_account, approved=True)
        account.status = Account.Status.ACTIVE
        account.save(update_fields=["status"])
        appointment.organizational_unit = self.deanery
        appointment.save(update_fields=["organizational_unit"])
        with self.assertRaises(ValidationError):
            decide_person_verification_review(review=review, reviewing_office_account=office_account, approved=True)
        appointment.organizational_unit = self.parish
        appointment.save(update_fields=["organizational_unit"])
        decided = decide_person_verification_review(
            review=review, reviewing_office_account=office_account, approved=True,
        )
        self.assertEqual(decided.status, PersonVerificationReview.Status.APPROVED)
        with self.assertRaises(ValidationError):
            decide_person_verification_review(review=review, reviewing_office_account=office_account, approved=True)

    def test_decision_rejects_bootstrap_in_ordinary_function_and_records_bootstrap_actor(self):
        review = self.bootstrap_registration["first_review"]
        office_account = self._ordinary_office_account(review, self.parish)
        with self.assertRaises(ValidationError):
            decide_person_verification_review(review=review, reviewing_office_account=office_account, approved=True)
        decided = decide_bootstrap_person_verification_review(
            review=review, actor=self.superuser, approved=False, remarks="Not yet",
        )
        self.assertEqual(decided.status, PersonVerificationReview.Status.REJECTED)
        self.assertEqual(decided.reviewer_type, PersonVerificationReview.ReviewerType.SYSTEM_SUPERUSER)
        self.assertEqual(decided.bootstrap_actor_identifier, f"{self.superuser._meta.label_lower}:{self.superuser.pk}")
        self.assertEqual(decided.bootstrap_actor_label, self.superuser.get_full_name() or self.superuser.username)
        self.assertEqual(decided.remarks, "Not yet")
        self.assertIsNotNone(decided.decided_at)

    def test_bootstrap_superuser_approves_each_level_in_order(self):
        registration = self.bootstrap_registration
        first = decide_bootstrap_person_verification_review(
            review=registration["first_review"], actor=self.superuser,
            approved=True,
        )
        self.assertEqual(first.status, PersonVerificationReview.Status.APPROVED)
        deanery = self._review(registration, PersonVerificationReview.Level.DEANERY)
        approved_deanery = decide_bootstrap_person_verification_review(
            review=deanery, actor=self.superuser, approved=True,
        )
        diocese = self._review(registration, PersonVerificationReview.Level.DIOCESE)
        approved_diocese = decide_bootstrap_person_verification_review(
            review=diocese, actor=self.superuser, approved=True,
        )
        self.assertEqual(approved_deanery.status, PersonVerificationReview.Status.APPROVED)
        self.assertEqual(approved_diocese.status, PersonVerificationReview.Status.APPROVED)
        for decision in (first, approved_deanery, approved_diocese):
            self.assertEqual(decision.reviewer_type, PersonVerificationReview.ReviewerType.SYSTEM_SUPERUSER)
            self.assertEqual(decision.bootstrap_actor_identifier, f"{self.superuser._meta.label_lower}:{self.superuser.pk}")
            self.assertEqual(decision.bootstrap_actor_label, self.superuser.get_full_name() or self.superuser.username)
            self.assertIsNotNone(decision.decided_at)

    def test_decision_rejects_inactive_appointment_and_invalid_date_range(self):
        review = self.parish_registration["first_review"]
        office_account = self._ordinary_office_account(review, self.parish)
        appointment = office_account.appointment
        appointment.status = OfficeAppointment.Status.ENDED
        appointment.save(update_fields=["status"])
        with self.assertRaises(ValidationError):
            decide_person_verification_review(
                review=review, reviewing_office_account=office_account, approved=True,
            )
        appointment.status = OfficeAppointment.Status.ACTIVE
        appointment.starts_at = timezone.now() + timedelta(days=1)
        appointment.save(update_fields=["status", "starts_at"])
        with self.assertRaises(ValidationError):
            decide_person_verification_review(
                review=review, reviewing_office_account=office_account, approved=True,
            )
        appointment.starts_at = timezone.now() - timedelta(days=2)
        appointment.ends_at = timezone.now() - timedelta(days=1)
        appointment.save(update_fields=["starts_at", "ends_at"])
        with self.assertRaises(ValidationError):
            decide_person_verification_review(
                review=review, reviewing_office_account=office_account, approved=True,
            )

    def _ordinary_office_account(self, review, unit):
        office = OfficeDefinition.objects.create(
            code=f"ordinary-{OfficeDefinition.objects.count()}", title="Verifier",
            organizational_level=OfficeDefinition.OrganizationalLevel.PARISH,
            dashboard_key="verifier",
            permission_config={"capabilities": ["account_system.verification.review"]},
        )
        authority = PersonVerificationReview.objects.create(
            person=review.person, level=PersonVerificationReview.Level.DIOCESE,
            organizational_unit=self.diocese, status=PersonVerificationReview.Status.APPROVED,
            reviewer_type=PersonVerificationReview.ReviewerType.SYSTEM_SUPERUSER,
            bootstrap_actor_identifier="test:authority", bootstrap_actor_label="Authority",
            decided_at=timezone.now(),
        )
        appointment = OfficeAppointment.objects.create(
            person=review.person, office=office, organizational_unit=unit,
            verification_review=authority, starts_at=timezone.now()-timedelta(days=1),
            status=OfficeAppointment.Status.ACTIVE,
        )
        account = Account.objects.create(
            username=f"ordinary-{OfficeAccount.objects.count()}",
            account_type=Account.AccountType.OFFICE, status=Account.Status.ACTIVE,
        )
        return OfficeAccount.objects.create(appointment=appointment, account=account)

    def test_bootstrap_rejects_non_superuser_inactive_superuser_and_ordinary_route(self):
        User = get_user_model()
        user = User.objects.create_user(username="ordinary-user", password="test")
        review = self.bootstrap_registration["first_review"]
        for actor in (None, user):
            with self.assertRaises(ValidationError):
                decide_bootstrap_person_verification_review(review=review, actor=actor, approved=True)
        self.superuser.is_active = False
        self.superuser.save(update_fields=["is_active"])
        with self.assertRaises(ValidationError):
            decide_bootstrap_person_verification_review(review=review, actor=self.superuser, approved=True)
        with self.assertRaises(ValidationError):
            decide_bootstrap_person_verification_review(review=self.parish_registration["first_review"], actor=user, approved=True)

    def test_approval_is_application_isolated_for_same_person(self):
        person = self.parish_registration["person"]
        other = RegistrationApplication.objects.create(
            person=person,
            applicant_category=RegistrationApplication.ApplicantCategory.GENERAL,
            verification_route=RegistrationApplication.VerificationRoute.PARISH_DEANERY_DIOCESE,
        )
        original_parish = self.parish_registration["first_review"]
        self._approve(original_parish, self.parish)
        other_deanery = PersonVerificationReview.objects.create(
            person=person, application=other, level=PersonVerificationReview.Level.DEANERY,
            organizational_unit=self.deanery,
        )
        office_account = self._ordinary_office_account(other_deanery, self.deanery)
        with self.assertRaises(ValidationError):
            decide_person_verification_review(review=other_deanery, reviewing_office_account=office_account, approved=True)

    def test_reject_decision_records_equivalent_decision_fields(self):
        review = self.parish_registration["first_review"]
        office_account = self._ordinary_office_account(review, self.parish)
        rejected = decide_person_verification_review(
            review=review, reviewing_office_account=office_account,
            approved=False, remarks="Incomplete documents",
        )
        self.assertEqual(rejected.status, PersonVerificationReview.Status.REJECTED)
        self.assertEqual(rejected.reviewer_type, PersonVerificationReview.ReviewerType.OFFICE_ACCOUNT)
        self.assertEqual(rejected.reviewing_office_account, office_account)
        self.assertEqual(rejected.remarks, "Incomplete documents")
        self.assertIsNotNone(rejected.decided_at)

    def test_submission_rejects_malformed_parish_hierarchy(self):
        person = self.parish_registration["person"]
        application = self.parish_registration["application"]

        # Simulate corrupted hierarchy data without model validation.
        OrganizationalUnit.objects.filter(pk=self.parish.pk).update(
            parent_id=self.diocese.pk,
        )

        with self.assertRaises(ValidationError):
            submit_person_verification_review(
                person=person,
                application=application,
                level=PersonVerificationReview.Level.PARISH,
            )

    def test_decision_rejects_review_without_registration_application(self):
        person = self.parish_registration["person"]
        review = PersonVerificationReview.objects.create(
            person=person,
            application=None,
            level=PersonVerificationReview.Level.PARISH,
            organizational_unit=self.parish,
        )
        office_account = self._ordinary_office_account(review, self.parish)

        with self.assertRaises(ValidationError):
            decide_person_verification_review(
                review=review,
                reviewing_office_account=office_account,
                approved=True,
            )

    def test_inactive_office_definition_cannot_authorize_review(self):
        review = self.parish_registration["first_review"]
        office_account = self._ordinary_office_account(review, self.parish)
        office = office_account.appointment.office
        office.is_active = False
        office.save(update_fields=["is_active"])

        with self.assertRaises(ValidationError):
            decide_person_verification_review(
                review=review,
                reviewing_office_account=office_account,
                approved=True,
            )
