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

from apps.account_system.models import (
    Account,
    AccountCredential,
    OfficeAccount,
    OfficeAppointment,
    PersonIdentity,
    PersonVerificationReview,
    RegistrationApplication,
)
from apps.account_system.services.diocesan_appointment_decisions import (
    commence_ordinary_office_appointment,
    decide_ordinary_office_appointment,
)
from apps.notifications.models import EmailNotification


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
            registered_parish=self.parish,
            email="test.member@example.test",
        )
        self.application = RegistrationApplication.objects.create(
            person=self.person,
            applicant_category=RegistrationApplication.ApplicantCategory.GENERAL,
            verification_route=(
                RegistrationApplication.VerificationRoute.PARISH_DEANERY_DIOCESE
            ),
        )

        # A valid ordinary Parish registration must have all three approvals.
        for level, unit in (
            (PersonVerificationReview.Level.PARISH, self.parish),
            (PersonVerificationReview.Level.DEANERY, self.deanery),
        ):
            PersonVerificationReview.objects.create(
                person=self.person,
                application=self.application,
                level=level,
                organizational_unit=unit,
                status=PersonVerificationReview.Status.APPROVED,
                reviewer_type=PersonVerificationReview.ReviewerType.SYSTEM_SUPERUSER,
                bootstrap_actor_identifier="test-superuser",
                bootstrap_actor_label="Test System Superuser",
                decided_at=timezone.now(),
            )

        self.review = PersonVerificationReview.objects.create(
            person=self.person,
            application=self.application,
            level=PersonVerificationReview.Level.DIOCESE,
            organizational_unit=self.diocese,
            status=PersonVerificationReview.Status.APPROVED,
            reviewer_type=PersonVerificationReview.ReviewerType.SYSTEM_SUPERUSER,
            bootstrap_actor_identifier="test-superuser",
            bootstrap_actor_label="Test System Superuser",
            remarks="Approved test verification",
            decided_at=timezone.now(),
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

        self.commander_person = PersonIdentity.objects.create(
            first_name="Diocesan",
            last_name="Commander",
            membership_type=PersonIdentity.MembershipType.DIRECT_DIOCESE,
            registered_diocese=self.diocese,
        )
        self.commander_application = RegistrationApplication.objects.create(
            person=self.commander_person,
            applicant_category=RegistrationApplication.ApplicantCategory.GENERAL,
            verification_route=(
                RegistrationApplication.VerificationRoute.DIOCESE_ONLY
            ),
        )
        self.commander_review = PersonVerificationReview.objects.create(
            person=self.commander_person,
            application=self.commander_application,
            level=PersonVerificationReview.Level.DIOCESE,
            organizational_unit=self.diocese,
            status=PersonVerificationReview.Status.APPROVED,
            reviewer_type=PersonVerificationReview.ReviewerType.SYSTEM_SUPERUSER,
            bootstrap_actor_identifier="test-superuser",
            bootstrap_actor_label="Test System Superuser",
            remarks="Approved Diocesan Commander test verification",
            decided_at=timezone.now(),
        )

        self.authority_office = OfficeDefinition.objects.create(
            code="diocesan-commander",
            title="Diocesan Commander",
            organizational_level=OfficeDefinition.OrganizationalLevel.DIOCESAN,
            dashboard_key="diocesan-commander",
            permission_config={
                "capabilities": ["account_system.appointments.decide"],
            },
        )
        self.authority_appointment = OfficeAppointment.objects.create(
            person=self.commander_person,
            office=self.authority_office,
            organizational_unit=self.diocese,
            verification_review=self.commander_review,
            status=OfficeAppointment.Status.ACTIVE,
            starts_at=timezone.now() - timedelta(days=1),
        )
        self.authority_account = Account.objects.create(
            username="test-diocesan-authority",
            account_type=Account.AccountType.OFFICE,
            status=Account.Status.ACTIVE,
        )
        self.authority_office_account = OfficeAccount.objects.create(
            appointment=self.authority_appointment,
            account=self.authority_account,
        )

    def decide_appointment(self, **kwargs):
        starts_at = kwargs.pop("starts_at", self.starts_at)
        return decide_ordinary_office_appointment(
            person=kwargs.pop("person", self.person),
            office=kwargs.pop("office", self.office),
            organizational_unit=kwargs.pop(
                "organizational_unit", self.parish
            ),
            verification_review=kwargs.pop(
                "verification_review", None
            ),
            deciding_office_account=kwargs.pop(
                "deciding_office_account",
                self.authority_office_account,
            ),
            method="appointment",
            outcome="approved",
            decision_reason="Approved by the Diocese for testing.",
            effective_at=starts_at,
            **kwargs,
        )

    def create_active_outgoing_appointment(self):
        outgoing_person = PersonIdentity.objects.create(
            first_name="Outgoing",
            last_name="Commander",
            registered_parish=self.parish,
        )
        outgoing_application = RegistrationApplication.objects.create(
            person=outgoing_person,
            applicant_category=RegistrationApplication.ApplicantCategory.GENERAL,
            verification_route=(
                RegistrationApplication.VerificationRoute.PARISH_DEANERY_DIOCESE
            ),
        )
        outgoing_review = PersonVerificationReview.objects.create(
            person=outgoing_person,
            application=outgoing_application,
            level=PersonVerificationReview.Level.DIOCESE,
            organizational_unit=self.diocese,
            status=PersonVerificationReview.Status.APPROVED,
            reviewer_type=PersonVerificationReview.ReviewerType.SYSTEM_SUPERUSER,
            bootstrap_actor_identifier="test-superuser",
            bootstrap_actor_label="Test System Superuser",
            decided_at=timezone.now(),
        )
        return OfficeAppointment.objects.create(
            person=outgoing_person,
            office=self.office,
            organizational_unit=self.parish,
            verification_review=outgoing_review,
            status=OfficeAppointment.Status.ACTIVE,
            starts_at=timezone.now() - timedelta(days=30),
        )

    def test_replacement_decision_keeps_incumbent_active_until_commencement(self):
        outgoing = self.create_active_outgoing_appointment()

        decision = self.decide_appointment(
            person=self.person,
            verification_review=self.review,
            replaced_appointment=outgoing,
            starts_at=self.starts_at,
        )

        outgoing.refresh_from_db()
        successor = decision.appointment

        self.assertEqual(
            successor.status,
            OfficeAppointment.Status.PENDING,
        )
        self.assertEqual(
            successor.person,
            self.person,
        )
        self.assertEqual(
            decision.replaced_appointment,
            outgoing,
        )
        self.assertEqual(
            outgoing.status,
            OfficeAppointment.Status.ACTIVE,
        )
        self.assertIsNone(outgoing.ends_at)

    def test_rejected_decision_cannot_reference_replaced_appointment(self):
        outgoing = self.create_active_outgoing_appointment()

        with self.assertRaises(ValidationError):
            decide_ordinary_office_appointment(
                person=self.person,
                office=self.office,
                organizational_unit=self.parish,
                deciding_office_account=self.authority_office_account,
                method="appointment",
                outcome="rejected",
                decision_reason="The proposed appointment was not approved.",
                replaced_appointment=outgoing,
            )

    def test_rejects_replacement_of_non_active_appointment(self):
        outgoing = self.create_active_outgoing_appointment()
        outgoing.status = OfficeAppointment.Status.ENDED
        outgoing.save(update_fields=["status"])

        with self.assertRaises(ValidationError):
            self.decide_appointment(
                person=self.person,
                verification_review=self.review,
                replaced_appointment=outgoing,
                starts_at=self.starts_at,
            )

    def test_rejects_replacing_ones_own_appointment(self):
        outgoing = OfficeAppointment.objects.create(
            person=self.person,
            office=self.office,
            organizational_unit=self.parish,
            verification_review=self.review,
            status=OfficeAppointment.Status.ACTIVE,
            starts_at=timezone.now() - timedelta(days=30),
        )

        with self.assertRaises(ValidationError):
            self.decide_appointment(
                person=self.person,
                verification_review=self.review,
                replaced_appointment=outgoing,
                starts_at=self.starts_at,
            )

    def test_rejects_second_pending_successor_for_same_incumbent(self):
        outgoing = self.create_active_outgoing_appointment()

        self.decide_appointment(
            person=self.person,
            verification_review=self.review,
            replaced_appointment=outgoing,
            starts_at=self.starts_at,
        )

        another_person = PersonIdentity.objects.create(
            first_name="Second",
            last_name="Successor",
            registered_parish=self.parish,
        )
        another_application = RegistrationApplication.objects.create(
            person=another_person,
            applicant_category=RegistrationApplication.ApplicantCategory.GENERAL,
            verification_route=(
                RegistrationApplication.VerificationRoute.PARISH_DEANERY_DIOCESE
            ),
        )
        another_review = PersonVerificationReview.objects.create(
            person=another_person,
            application=another_application,
            level=PersonVerificationReview.Level.DIOCESE,
            organizational_unit=self.diocese,
            status=PersonVerificationReview.Status.APPROVED,
            reviewer_type=PersonVerificationReview.ReviewerType.SYSTEM_SUPERUSER,
            bootstrap_actor_identifier="test-superuser",
            bootstrap_actor_label="Test System Superuser",
            decided_at=timezone.now(),
        )

        with self.assertRaises(ValidationError):
            self.decide_appointment(
                person=another_person,
                verification_review=another_review,
                replaced_appointment=outgoing,
                starts_at=self.starts_at,
            )

    def test_diocesan_commander_cannot_appoint_themselves(self):
        with self.assertRaisesMessage(
            ValidationError,
            "The Diocesan Commander cannot appoint themselves.",
        ):
            self.decide_appointment(
                person=self.commander_person,
                verification_review=self.commander_review,
                office=self.office,
                organizational_unit=self.parish,
                starts_at=self.starts_at,
            )

    def test_other_diocesan_office_cannot_approve_appointments(self):
        other_office = OfficeDefinition.objects.create(
            code="diocesan-secretary",
            title="Diocesan Secretary",
            organizational_level=OfficeDefinition.OrganizationalLevel.DIOCESAN,
            dashboard_key="diocesan-secretary",
            permission_config={
                "capabilities": ["account_system.appointments.decide"],
            },
        )
        other_appointment = OfficeAppointment.objects.create(
            person=self.commander_person,
            office=other_office,
            organizational_unit=self.diocese,
            verification_review=self.commander_review,
            status=OfficeAppointment.Status.ACTIVE,
            starts_at=timezone.now() - timedelta(days=1),
        )
        other_account = Account.objects.create(
            username="test-diocesan-secretary",
            account_type=Account.AccountType.OFFICE,
            status=Account.Status.ACTIVE,
        )
        other_office_account = OfficeAccount.objects.create(
            appointment=other_appointment,
            account=other_account,
        )

        with self.assertRaisesMessage(
            ValidationError,
            "Only the active Diocesan Commander Office Account may",
        ):
            self.decide_appointment(
                verification_review=self.review,
                deciding_office_account=other_office_account,
            )

    def test_rejects_appointment_without_verification_review_argument(self):
        with self.assertRaises(ValidationError):
            self.decide_appointment(
                person=self.person,
                office=self.office,
                organizational_unit=self.parish,
                starts_at=self.starts_at,
            )

    def test_rejects_pending_diocese_review(self):
        review = PersonVerificationReview.objects.create(
            person=self.person,
            level=PersonVerificationReview.Level.DIOCESE,
            organizational_unit=self.diocese,
        )

        with self.assertRaises(ValidationError):
            self.decide_appointment(
                person=self.person,
                verification_review=review,
                office=self.office,
                organizational_unit=self.parish,
                starts_at=self.starts_at,
            )

    def test_rejects_rejected_diocese_review(self):
        review = PersonVerificationReview.objects.create(
            person=self.person,
            level=PersonVerificationReview.Level.DIOCESE,
            organizational_unit=self.diocese,
            status=PersonVerificationReview.Status.REJECTED,
            reviewer_type=PersonVerificationReview.ReviewerType.SYSTEM_SUPERUSER,
            bootstrap_actor_identifier="test-superuser",
            bootstrap_actor_label="Test System Superuser",
            decided_at=timezone.now(),
        )

        with self.assertRaises(ValidationError):
            self.decide_appointment(
                person=self.person,
                verification_review=review,
                office=self.office,
                organizational_unit=self.parish,
                starts_at=self.starts_at,
            )

    def test_rejects_review_belonging_to_another_person(self):
        another_person = PersonIdentity.objects.create(
            first_name="Another",
            last_name="Member",
            registered_parish=self.parish,
        )
        another_application = RegistrationApplication.objects.create(
            person=another_person,
            applicant_category=RegistrationApplication.ApplicantCategory.GENERAL,
            verification_route=(
                RegistrationApplication.VerificationRoute.PARISH_DEANERY_DIOCESE
            ),
        )
        review = PersonVerificationReview.objects.create(
            person=another_person,
            application=another_application,
            level=PersonVerificationReview.Level.DIOCESE,
            organizational_unit=self.diocese,
            status=PersonVerificationReview.Status.APPROVED,
            reviewer_type=PersonVerificationReview.ReviewerType.SYSTEM_SUPERUSER,
            bootstrap_actor_identifier="test-superuser",
            bootstrap_actor_label="Test System Superuser",
            decided_at=timezone.now(),
        )

        with self.assertRaises(ValidationError):
            self.decide_appointment(
                person=self.person,
                verification_review=review,
                office=self.office,
                organizational_unit=self.parish,
                starts_at=self.starts_at,
            )

    def test_rejects_non_diocese_review(self):
        review = PersonVerificationReview.objects.create(
            person=self.person,
            level=PersonVerificationReview.Level.PARISH,
            organizational_unit=self.parish,
            status=PersonVerificationReview.Status.APPROVED,
            reviewer_type=PersonVerificationReview.ReviewerType.SYSTEM_SUPERUSER,
            bootstrap_actor_identifier="test-superuser",
            bootstrap_actor_label="Test System Superuser",
            decided_at=timezone.now(),
        )

        with self.assertRaises(ValidationError):
            self.decide_appointment(
                person=self.person,
                verification_review=review,
                office=self.office,
                organizational_unit=self.parish,
                starts_at=self.starts_at,
            )

    def test_rejects_diocese_review_without_registration_application(self):
        self.review.application = None
        self.review.save(update_fields=["application"])

        with self.assertRaises(ValidationError):
            self.decide_appointment(
                person=self.person,
                verification_review=self.review,
                office=self.office,
                organizational_unit=self.parish,
                starts_at=self.starts_at,
            )

    def test_rejects_review_linked_to_another_persons_application(self):
        another_person = PersonIdentity.objects.create(
            first_name="Another",
            last_name="Applicant",
            registered_parish=self.parish,
        )
        another_application = RegistrationApplication.objects.create(
            person=another_person,
            applicant_category=RegistrationApplication.ApplicantCategory.GENERAL,
            verification_route=(
                RegistrationApplication.VerificationRoute.PARISH_DEANERY_DIOCESE
            ),
        )

        self.review.application = another_application
        self.review.save(update_fields=["application"])

        with self.assertRaises(ValidationError):
            self.decide_appointment(
                person=self.person,
                verification_review=self.review,
                office=self.office,
                organizational_unit=self.parish,
                starts_at=self.starts_at,
            )

    def test_rejects_incomplete_parish_verification_route(self):
        PersonVerificationReview.objects.filter(
            person=self.person,
            application=self.application,
            level=PersonVerificationReview.Level.DEANERY,
        ).delete()

        with self.assertRaises(ValidationError):
            self.decide_appointment(
                person=self.person,
                verification_review=self.review,
                office=self.office,
                organizational_unit=self.parish,
                starts_at=self.starts_at,
            )

    def test_accepts_completed_direct_diocese_verification_route(self):
        direct_person = PersonIdentity(
            first_name="Direct",
            last_name="Member",
            membership_type=PersonIdentity.MembershipType.DIRECT_DIOCESE,
            registered_diocese=self.diocese,
            email="direct.member@example.test",
        )
        direct_person.full_clean()
        direct_person.save()

        direct_application = RegistrationApplication(
            person=direct_person,
            applicant_category=RegistrationApplication.ApplicantCategory.GENERAL,
            verification_route=RegistrationApplication.VerificationRoute.DIOCESE_ONLY,
        )
        direct_application.full_clean()
        direct_application.save()

        direct_review = PersonVerificationReview.objects.create(
            person=direct_person,
            application=direct_application,
            level=PersonVerificationReview.Level.DIOCESE,
            organizational_unit=self.diocese,
            status=PersonVerificationReview.Status.APPROVED,
            reviewer_type=PersonVerificationReview.ReviewerType.SYSTEM_SUPERUSER,
            bootstrap_actor_identifier="test-superuser",
            bootstrap_actor_label="Test System Superuser",
            decided_at=timezone.now(),
        )

        diocesan_office = OfficeDefinition.objects.create(
            code="test-diocesan-office",
            title="Test Diocesan Office",
            organizational_level=OfficeDefinition.OrganizationalLevel.DIOCESAN,
            dashboard_key="test-diocesan-office",
        )

        decision = self.decide_appointment(
            person=direct_person,
            verification_review=direct_review,
            office=diocesan_office,
            organizational_unit=self.diocese,
            starts_at=self.starts_at,
        )
        appointment = decision.appointment

        self.assertIsNotNone(appointment)
        self.assertEqual(appointment.person, direct_person)
        self.assertEqual(appointment.verification_review, direct_review)
        self.assertEqual(
            appointment.status,
            OfficeAppointment.Status.PENDING,
        )
        self.assertEqual(decision.outcome, "approved")

    def test_creates_pending_appointment(self):
        decision = self.decide_appointment(
            person=self.person,
            verification_review=self.review,
            office=self.office,
            organizational_unit=self.parish,
            starts_at=self.starts_at,
        )
        appointment = decision.appointment

        self.assertIsNotNone(appointment)
        self.assertEqual(
            appointment.status,
            OfficeAppointment.Status.PENDING,
        )
        self.assertEqual(appointment.person, self.person)
        self.assertEqual(appointment.office, self.office)
        self.assertEqual(appointment.organizational_unit, self.parish)
        self.assertEqual(decision.appointment, appointment)
        self.assertEqual(decision.verification_review if hasattr(decision, "verification_review") else decision.appointment.verification_review, self.review)

    def test_rejects_mismatched_organizational_unit(self):
        with self.assertRaises(ValidationError):
            self.decide_appointment(
                person=self.person,
            verification_review=self.review,
                office=self.office,
                organizational_unit=self.diocese,
                starts_at=self.starts_at,
            )

    def test_rejects_inactive_office(self):
        self.office.is_active = False
        self.office.save(update_fields=["is_active"])

        with self.assertRaises(ValidationError):
            self.decide_appointment(
                person=self.person,
            verification_review=self.review,
                office=self.office,
                organizational_unit=self.parish,
                starts_at=self.starts_at,
            )

    def test_rejects_inactive_organizational_unit(self):
        self.parish.is_active = False
        self.parish.save(update_fields=["is_active"])

        with self.assertRaises(ValidationError):
            self.decide_appointment(
                person=self.person,
            verification_review=self.review,
                office=self.office,
                organizational_unit=self.parish,
                starts_at=self.starts_at,
            )

    def test_rejects_end_date_before_start_date(self):
        with self.assertRaises(ValidationError):
            self.decide_appointment(
                person=self.person,
            verification_review=self.review,
                office=self.office,
                organizational_unit=self.parish,
                starts_at=self.starts_at,
                ends_at=self.starts_at - timedelta(days=1),
            )

    def test_allows_separate_reappointments(self):
        first_decision = self.decide_appointment(
            person=self.person,
            verification_review=self.review,
            office=self.office,
            organizational_unit=self.parish,
            starts_at=self.starts_at,
        )

        second_decision = self.decide_appointment(
            person=self.person,
            verification_review=self.review,
            office=self.office,
            organizational_unit=self.parish,
            starts_at=self.starts_at + timedelta(days=365),
        )

        self.assertNotEqual(
            first_decision.appointment.pk,
            second_decision.appointment.pk,
        )
        self.assertEqual(
            OfficeAppointment.objects.filter(
                person=self.person,
                office=self.office,
            ).count(),
            2,
        )

    def test_cannot_commence_appointment_before_effective_date(self):
        decision = self.decide_appointment(
            verification_review=self.review,
            starts_at=self.starts_at,
        )
        appointment = decision.appointment

        with self.assertRaises(ValidationError):
            commence_ordinary_office_appointment(
                appointment=appointment,
                now=self.starts_at - timedelta(seconds=1),
            )

        appointment.refresh_from_db()
        self.assertEqual(
            appointment.status,
            OfficeAppointment.Status.PENDING,
        )

    def test_approved_appointment_decision_queues_invitation_without_activation(self):
        decision = self.decide_appointment(
            verification_review=self.review,
            starts_at=timezone.now() - timedelta(minutes=1),
        )
        appointment = decision.appointment
        office_account = appointment.office_account

        self.assertEqual(decision.outcome, "approved")
        self.assertEqual(appointment.status, OfficeAppointment.Status.PENDING)
        self.assertEqual(office_account.appointment, appointment)
        self.assertEqual(office_account.account.account_type, Account.AccountType.OFFICE)
        self.assertEqual(office_account.account.status, Account.Status.INVITED)
        self.assertIsNone(office_account.account.username)
        self.assertFalse(AccountCredential.objects.filter(
            account=office_account.account
        ).exists())
        self.assertEqual(
            office_account.invitation.email_notifications.get().status,
            EmailNotification.Status.QUEUED,
        )

    def test_commences_ordinary_appointment_without_ending_other_holder(self):
        existing = self.create_active_outgoing_appointment()

        decision = self.decide_appointment(
            verification_review=self.review,
            starts_at=self.starts_at,
        )
        appointment = commence_ordinary_office_appointment(
            appointment=decision.appointment,
            now=self.starts_at,
        )

        existing.refresh_from_db()
        self.assertEqual(
            appointment.status,
            OfficeAppointment.Status.ACTIVE,
        )
        self.assertEqual(appointment.appointed_at, self.starts_at)
        self.assertEqual(
            existing.status,
            OfficeAppointment.Status.ACTIVE,
        )
        self.assertIsNone(existing.ends_at)

    def test_replacement_commencement_ends_incumbent_and_activates_successor(self):
        outgoing = self.create_active_outgoing_appointment()

        decision = self.decide_appointment(
            verification_review=self.review,
            replaced_appointment=outgoing,
            starts_at=self.starts_at,
        )

        successor = commence_ordinary_office_appointment(
            appointment=decision.appointment,
            now=self.starts_at,
        )

        outgoing.refresh_from_db()
        self.assertEqual(
            outgoing.status,
            OfficeAppointment.Status.ENDED,
        )
        self.assertEqual(outgoing.ends_at, self.starts_at)
        self.assertEqual(
            successor.status,
            OfficeAppointment.Status.ACTIVE,
        )
        self.assertEqual(successor.appointed_at, self.starts_at)

    def test_replacement_commencement_fails_if_incumbent_is_no_longer_active(self):
        outgoing = self.create_active_outgoing_appointment()

        decision = self.decide_appointment(
            verification_review=self.review,
            replaced_appointment=outgoing,
            starts_at=self.starts_at,
        )

        outgoing.status = OfficeAppointment.Status.ENDED
        outgoing.save(update_fields=["status"])

        with self.assertRaises(ValidationError):
            commence_ordinary_office_appointment(
                appointment=decision.appointment,
                now=self.starts_at,
            )

        successor = decision.appointment
        successor.refresh_from_db()
        self.assertEqual(
            successor.status,
            OfficeAppointment.Status.PENDING,
        )
