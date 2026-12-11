from datetime import timedelta

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from apps.account_system.models import (
    Account,
    DiocesanLeadershipAppointmentAuthorization,
    OfficeAccount,
    OfficeAppointment,
    OfficeDefinition,
    OrganizationalUnit,
    PersonIdentity,
    PersonVerificationReview,
)
from apps.account_system.services.diocesan_leadership_appointments import (
    LEADERSHIP_AUTHORIZATION_CAPABILITY,
    commence_diocesan_leadership_appointment,
    create_diocesan_leadership_appointment,
)
from apps.account_system.services.organizational_units import (
    create_organizational_unit,
)


class DiocesanLeadershipAppointmentTests(TestCase):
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

        self.candidate = PersonIdentity.objects.create(
            first_name="Candidate",
            last_name="Member",
            registered_parish=self.parish,
            email="candidate@example.test",
        )
        self.authority_person = PersonIdentity.objects.create(
            first_name="Diocesan",
            last_name="Authority",
            registered_parish=self.parish,
        )

        self.authority_review = self._approved_review(
            self.authority_person
        )
        self.authority_office = OfficeDefinition.objects.create(
            code="diocesan-commander",
            title="Diocesan Commander",
            organizational_level=OfficeDefinition.OrganizationalLevel.DIOCESAN,
            dashboard_key="diocesan-commander",
            permission_config={
                "capabilities": [LEADERSHIP_AUTHORIZATION_CAPABILITY],
            },
        )
        self.authority_appointment = OfficeAppointment.objects.create(
            person=self.authority_person,
            office=self.authority_office,
            organizational_unit=self.diocese,
            verification_review=self.authority_review,
            starts_at=timezone.now() - timedelta(days=10),
            status=OfficeAppointment.Status.ACTIVE,
        )
        self.authority_account = Account.objects.create(
            username="diocesan-authority",
            account_type=Account.AccountType.OFFICE,
            status=Account.Status.ACTIVE,
        )
        self.authority_office_account = OfficeAccount.objects.create(
            appointment=self.authority_appointment,
            account=self.authority_account,
        )

        self.commander_office = OfficeDefinition.objects.create(
            code="parish-commander",
            title="Parish Commander",
            organizational_level=OfficeDefinition.OrganizationalLevel.PARISH,
            dashboard_key="parish-commander",
        )
        self.starts_at = timezone.now() + timedelta(days=1)

    def _approved_review(self, person):
        return PersonVerificationReview.objects.create(
            person=person,
            level=PersonVerificationReview.Level.DIOCESE,
            organizational_unit=self.diocese,
            status=PersonVerificationReview.Status.APPROVED,
            reviewer_type=PersonVerificationReview.ReviewerType.SYSTEM_SUPERUSER,
            bootstrap_actor_identifier="test-superuser",
            bootstrap_actor_label="Test System Superuser",
            remarks="Approved test verification",
            decided_at=timezone.now(),
        )

    def _create_history(self, status, person=None):
        person = person or self.candidate
        return OfficeAppointment.objects.create(
            person=person,
            office=self.commander_office,
            organizational_unit=self.parish,
            verification_review=self._approved_review(person),
            starts_at=timezone.now() - timedelta(days=30),
            status=status,
        )

    def _create_leadership_appointment(self, **overrides):
        arguments = {
            "person": self.candidate,
            "office": self.commander_office,
            "organizational_unit": self.parish,
            "authorizing_office_account": self.authority_office_account,
            "reason": (
                DiocesanLeadershipAppointmentAuthorization.Reason
                .INITIAL_ESTABLISHMENT
            ),
            "starts_at": self.starts_at,
        }
        arguments.update(overrides)

        if (
            arguments["reason"]
            == DiocesanLeadershipAppointmentAuthorization.Reason.REPLACEMENT
        ):
            arguments.setdefault(
                "incumbent_unavailability_reason",
                DiocesanLeadershipAppointmentAuthorization
                .IncumbentUnavailabilityReason.RESIGNATION,
            )
            arguments.setdefault(
                "incumbent_unavailability_details",
                "The incumbent submitted a signed resignation.",
            )

        return create_diocesan_leadership_appointment(**arguments)

    def test_authority_office_cannot_authorize_leadership_appointments(self):
        authority_office = OfficeDefinition.objects.create(
            code="diocesan-commander-authority",
            title="Diocesan Commander Authority",
            organizational_level=OfficeDefinition.OrganizationalLevel.DIOCESAN,
            dashboard_key="diocesan-commander-authority",
            permission_config={
                "capabilities": [LEADERSHIP_AUTHORIZATION_CAPABILITY],
            },
        )
        self.authority_appointment.office = authority_office
        self.authority_appointment.save(update_fields=["office"])

        with self.assertRaisesMessage(
            ValidationError,
            "Only the active Diocesan Commander Office Account may",
        ):
            self._create_leadership_appointment()

    def test_initial_establishment_creates_authorized_pending_appointment(self):
        appointment = self._create_leadership_appointment()

        self.assertEqual(
            appointment.status,
            OfficeAppointment.Status.PENDING,
        )
        self.assertIsNone(appointment.verification_review)
        self.assertIsNotNone(appointment.leadership_authorization)
        self.assertEqual(
            appointment.leadership_authorization.reason,
            DiocesanLeadershipAppointmentAuthorization.Reason.INITIAL_ESTABLISHMENT,
        )
        self.assertEqual(
            appointment.office_account.account.status,
            Account.Status.INVITED,
        )
        self.assertIsNone(appointment.office_account.account.username)
        self.assertEqual(
            appointment.office_account.invitation.email_notifications.count(),
            1,
        )

    def test_initial_establishment_rejects_existing_history(self):
        self._create_history(OfficeAppointment.Status.REVOKED)

        with self.assertRaises(ValidationError):
            self._create_leadership_appointment()

        self.assertEqual(
            DiocesanLeadershipAppointmentAuthorization.objects.count(),
            0,
        )

    def test_vacancy_appointment_requires_existing_vacant_post(self):
        self._create_history(OfficeAppointment.Status.REVOKED)

        appointment = self._create_leadership_appointment(
            reason=DiocesanLeadershipAppointmentAuthorization.Reason.VACANCY,
        )

        self.assertEqual(
            appointment.status,
            OfficeAppointment.Status.PENDING,
        )
        self.assertEqual(
            appointment.leadership_authorization.reason,
            DiocesanLeadershipAppointmentAuthorization.Reason.VACANCY,
        )

    def test_vacancy_rejects_post_that_never_had_an_appointment(self):
        with self.assertRaises(ValidationError):
            self._create_leadership_appointment(
                reason=DiocesanLeadershipAppointmentAuthorization.Reason.VACANCY,
            )

        self.assertEqual(
            DiocesanLeadershipAppointmentAuthorization.objects.count(),
            0,
        )

    def test_vacancy_rejects_active_incumbent(self):
        self._create_history(OfficeAppointment.Status.ACTIVE)

        with self.assertRaises(ValidationError):
            self._create_leadership_appointment(
                reason=DiocesanLeadershipAppointmentAuthorization.Reason.VACANCY,
            )

    def test_replacement_keeps_incumbent_active_until_successor_commences(self):
        incumbent = self._create_history(OfficeAppointment.Status.ACTIVE)

        successor = self._create_leadership_appointment(
            reason=DiocesanLeadershipAppointmentAuthorization.Reason.REPLACEMENT,
            replaced_appointment=incumbent,
        )

        incumbent.refresh_from_db()
        self.assertEqual(incumbent.status, OfficeAppointment.Status.ACTIVE)
        self.assertIsNone(incumbent.ends_at)
        self.assertEqual(successor.status, OfficeAppointment.Status.PENDING)
        self.assertEqual(
            successor.leadership_authorization.replaced_appointment_id,
            incumbent.pk,
        )
        self.assertEqual(
            successor.leadership_authorization.incumbent_unavailability_reason,
            DiocesanLeadershipAppointmentAuthorization
            .IncumbentUnavailabilityReason.RESIGNATION,
        )
        self.assertEqual(
            successor.leadership_authorization.incumbent_unavailability_details,
            "The incumbent submitted a signed resignation.",
        )

    def test_replacement_cannot_commence_before_effective_start(self):
        incumbent = self._create_history(OfficeAppointment.Status.ACTIVE)
        successor = self._create_leadership_appointment(
            reason=DiocesanLeadershipAppointmentAuthorization.Reason.REPLACEMENT,
            replaced_appointment=incumbent,
        )

        with self.assertRaises(ValidationError):
            commence_diocesan_leadership_appointment(
                appointment=successor,
                now=timezone.now(),
            )

        incumbent.refresh_from_db()
        successor.refresh_from_db()
        self.assertEqual(incumbent.status, OfficeAppointment.Status.ACTIVE)
        self.assertIsNone(incumbent.ends_at)
        self.assertEqual(successor.status, OfficeAppointment.Status.PENDING)
        self.assertIsNone(successor.appointed_at)

    def test_replacement_commencement_atomically_transitions_incumbent_and_successor(self):
        incumbent = self._create_history(OfficeAppointment.Status.ACTIVE)
        successor = self._create_leadership_appointment(
            reason=DiocesanLeadershipAppointmentAuthorization.Reason.REPLACEMENT,
            replaced_appointment=incumbent,
        )

        commencement_time = successor.starts_at + timedelta(seconds=1)
        commenced = commence_diocesan_leadership_appointment(
            appointment=successor,
            now=commencement_time,
        )

        incumbent.refresh_from_db()
        successor.refresh_from_db()

        self.assertEqual(commenced.pk, successor.pk)
        self.assertEqual(incumbent.status, OfficeAppointment.Status.ENDED)
        self.assertEqual(incumbent.ends_at, successor.starts_at)
        self.assertEqual(successor.status, OfficeAppointment.Status.ACTIVE)
        self.assertEqual(successor.appointed_at, commencement_time)

    def test_replacement_rejects_missing_unavailability_reason(self):
        incumbent = self._create_history(OfficeAppointment.Status.ACTIVE)

        with self.assertRaises(ValidationError):
            self._create_leadership_appointment(
                reason=DiocesanLeadershipAppointmentAuthorization.Reason.REPLACEMENT,
                replaced_appointment=incumbent,
                incumbent_unavailability_reason="",
            )

        incumbent.refresh_from_db()
        self.assertEqual(incumbent.status, OfficeAppointment.Status.ACTIVE)
        self.assertEqual(
            DiocesanLeadershipAppointmentAuthorization.objects.count(),
            0,
        )

    def test_replacement_rejects_missing_unavailability_details(self):
        incumbent = self._create_history(OfficeAppointment.Status.ACTIVE)

        with self.assertRaises(ValidationError):
            self._create_leadership_appointment(
                reason=DiocesanLeadershipAppointmentAuthorization.Reason.REPLACEMENT,
                replaced_appointment=incumbent,
                incumbent_unavailability_details="   ",
            )

        incumbent.refresh_from_db()
        self.assertEqual(incumbent.status, OfficeAppointment.Status.ACTIVE)
        self.assertEqual(
            DiocesanLeadershipAppointmentAuthorization.objects.count(),
            0,
        )

    def test_replacement_requires_the_active_incumbent(self):
        incumbent = self._create_history(OfficeAppointment.Status.REVOKED)

        with self.assertRaises(ValidationError):
            self._create_leadership_appointment(
                reason=DiocesanLeadershipAppointmentAuthorization.Reason.REPLACEMENT,
                replaced_appointment=incumbent,
            )

    def test_replacement_failure_rolls_back_incumbent_and_authorization(self):
        incumbent = self._create_history(OfficeAppointment.Status.ACTIVE)

        with self.assertRaises(ValidationError):
            self._create_leadership_appointment(
                reason=DiocesanLeadershipAppointmentAuthorization.Reason.REPLACEMENT,
                replaced_appointment=incumbent,
                ends_at=self.starts_at - timedelta(hours=1),
            )

        incumbent.refresh_from_db()
        self.assertEqual(incumbent.status, OfficeAppointment.Status.ACTIVE)
        self.assertIsNone(incumbent.ends_at)
        self.assertEqual(
            DiocesanLeadershipAppointmentAuthorization.objects.count(),
            0,
        )
        self.assertEqual(
            OfficeAppointment.objects.filter(
                office=self.commander_office,
                organizational_unit=self.parish,
            ).count(),
            1,
        )

    def test_rejects_authority_without_leadership_capability(self):
        self.authority_office.permission_config = {"capabilities": []}
        self.authority_office.save(update_fields=["permission_config"])

        with self.assertRaises(ValidationError):
            self._create_leadership_appointment()

        self.assertEqual(
            DiocesanLeadershipAppointmentAuthorization.objects.count(),
            0,
        )

    def test_rejects_non_commander_office(self):
        other_office = OfficeDefinition.objects.create(
            code="parish-secretary",
            title="Parish Secretary",
            organizational_level=OfficeDefinition.OrganizationalLevel.PARISH,
            dashboard_key="parish-secretary",
        )

        with self.assertRaises(ValidationError):
            self._create_leadership_appointment(office=other_office)

    def test_direct_diocese_member_can_receive_parish_commander_appointment(self):
        direct_member = PersonIdentity.objects.create(
            first_name="Direct",
            last_name="Diocese Member",
            membership_type=PersonIdentity.MembershipType.DIRECT_DIOCESE,
            registered_diocese=self.diocese,
            email="direct.member@example.test",
        )

        appointment = self._create_leadership_appointment(
            person=direct_member,
        )

        self.assertEqual(appointment.person, direct_member)
        self.assertEqual(appointment.organizational_unit, self.parish)
        self.assertIsNone(appointment.verification_review)
        self.assertIsNotNone(appointment.leadership_authorization)
