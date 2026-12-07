from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import OfficeAssignment
from apps.identity_cards.models import OfficeAppointment, ReservedOffice
from apps.accounts.services.office_authorization import (
    authorize_diocese_chairman,
    authorize_membership_reviewer,
)
from apps.members.models import Member, MemberAccount
from apps.organizations.models import Diocese, Deanery, Parish
from apps.verification.models import MembershipApplication
from apps.verification.selectors.membership_review_queue import (
    get_membership_review_queue,
)


class OfficeAuthorizationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.diocese = Diocese.objects.get(code="036")

        cls.deanery = Deanery.objects.create(
            diocese=cls.diocese,
            name="Test Deanery",
            code="TD2663FC6",
        )
        cls.other_deanery = Deanery.objects.create(
            diocese=cls.diocese,
            name="Other Deanery",
            code="T2D1B022D",
        )
        cls.parish = Parish.objects.create(
            deanery=cls.deanery,
            name="Test Parish",
        )
        cls.other_parish = Parish.objects.create(
            deanery=cls.other_deanery,
            name="Other Parish",
        )

        cls.member = Member.objects.create(
            first_name="Ada",
            last_name="Okafor",
            parish=cls.parish,
        )
        cls.application = MembershipApplication.objects.create(
            member=cls.member,
        )

        user_model = get_user_model()
        cls.parish_admin = user_model.objects.create_user(
            username="parish_admin",
            password="test-only-password",
        )
        cls.other_parish_admin = user_model.objects.create_user(
            username="other_parish_admin",
            password="test-only-password",
        )
        cls.deanery_admin = user_model.objects.create_user(
            username="deanery_admin",
            password="test-only-password",
        )
        cls.diocese_admin = user_model.objects.create_user(
            username="diocese_admin",
            password="test-only-password",
        )
        cls.commander_member = Member.objects.create(
            first_name="Diocesan",
            last_name="Commander",
            parish=cls.parish,
            status=Member.Status.ACTIVE,
        )
        commander_office = ReservedOffice.objects.get(
            diocese=cls.diocese,
            office_type=ReservedOffice.OfficeType.DIOCESAN_COMMANDER,
        )
        cls.commander_appointment = OfficeAppointment.objects.create(
            reserved_office=commander_office,
            member=cls.commander_member,
        )
        MemberAccount.objects.create(
            user=cls.diocese_admin,
            member=cls.commander_member,
            linked_by=cls.diocese_admin,
        )

        OfficeAssignment.objects.create(
            user=cls.parish_admin,
            role=OfficeAssignment.Role.PARISH_ADMIN,
            diocese=cls.diocese,
            parish=cls.parish,
        )
        OfficeAssignment.objects.create(
            user=cls.other_parish_admin,
            role=OfficeAssignment.Role.PARISH_ADMIN,
            diocese=cls.diocese,
            parish=cls.other_parish,
        )
        OfficeAssignment.objects.create(
            user=cls.deanery_admin,
            role=OfficeAssignment.Role.DEANERY_ADMIN,
            diocese=cls.diocese,
            deanery=cls.deanery,
        )
        OfficeAssignment.objects.create(
            user=cls.diocese_admin,
            role=OfficeAssignment.Role.DIOCESE_ADMIN,
            diocese=cls.diocese,
        )

    def test_parish_admin_can_review_own_parish_application(self):
        self.assertTrue(
            authorize_membership_reviewer(
                user=self.parish_admin,
                application=self.application,
                review_level="parish",
            )
        )

    def test_parish_admin_cannot_review_another_parish(self):
        with self.assertRaises(PermissionDenied):
            authorize_membership_reviewer(
                user=self.other_parish_admin,
                application=self.application,
                review_level="parish",
            )

    def test_parish_admin_cannot_act_as_diocese_admin(self):
        with self.assertRaises(PermissionDenied):
            authorize_membership_reviewer(
                user=self.parish_admin,
                application=self.application,
                review_level="diocese",
            )

    def test_deanery_admin_cannot_skip_parish_stage(self):
        with self.assertRaises(PermissionDenied):
            authorize_membership_reviewer(
                user=self.deanery_admin,
                application=self.application,
                review_level="deanery",
            )

    def test_deanery_admin_cannot_review_another_deanery(self):
        other_deanery_member = Member.objects.create(
            first_name="Chika",
            last_name="Nwosu",
            parish=self.other_parish,
        )
        other_deanery_application = MembershipApplication.objects.create(
            member=other_deanery_member,
        )

        with self.assertRaises(PermissionDenied):
            authorize_membership_reviewer(
                user=self.deanery_admin,
                application=other_deanery_application,
                review_level="deanery",
            )

    def test_diocese_admin_can_review_application_in_another_deanery(self):
        other_deanery_member = Member.objects.create(
            first_name="Ngozi",
            last_name="Eze",
            parish=self.other_parish,
        )
        other_deanery_application = MembershipApplication.objects.create(
            member=other_deanery_member,
            stage=MembershipApplication.Stage.DIOCESE_REVIEW,
        )
        self.assertTrue(
            authorize_membership_reviewer(
                user=self.diocese_admin,
                application=other_deanery_application,
                review_level="diocese",
            )
        )

    def test_active_commander_appointment_is_the_source_of_diocese_scope(self):
        self.assertEqual(
            authorize_diocese_chairman(user=self.diocese_admin),
            (self.diocese.pk,),
        )

        OfficeAssignment.objects.filter(user=self.diocese_admin).update(
            is_active=False,
        )
        self.assertEqual(
            authorize_diocese_chairman(user=self.diocese_admin),
            (self.diocese.pk,),
        )

    def test_legacy_chairman_appointment_maps_to_commander_scope(self):
        ReservedOffice.objects.filter(
            pk=self.commander_appointment.reserved_office_id,
        ).update(office_type="diocesan_chairman")

        self.assertEqual(
            authorize_diocese_chairman(user=self.diocese_admin),
            (self.diocese.pk,),
        )

    def test_diocese_assignment_without_appointment_is_not_authorized(self):
        with self.assertRaises(PermissionDenied):
            authorize_diocese_chairman(user=self.parish_admin)

    def test_inactive_member_account_link_does_not_authorize_diocese_scope(self):
        MemberAccount.objects.filter(user=self.diocese_admin).update(
            is_active=False,
        )

        with self.assertRaises(PermissionDenied):
            authorize_diocese_chairman(user=self.diocese_admin)

    def test_diocesan_review_uses_appointment_scope_without_assignment(self):
        self.application.stage = MembershipApplication.Stage.DIOCESE_REVIEW
        self.application.save(update_fields=("stage",))
        OfficeAssignment.objects.filter(user=self.diocese_admin).update(
            is_active=False,
        )

        self.assertTrue(
            authorize_membership_reviewer(
                user=self.diocese_admin,
                application=self.application,
                review_level="diocese",
            )
        )
        self.assertIn(
            self.application,
            get_membership_review_queue(user=self.diocese_admin),
        )

    def test_ended_commander_appointment_cannot_review_at_diocese_level(self):
        self.commander_appointment.ended_at = timezone.now()
        self.commander_appointment.save(update_fields=("ended_at",))
        application = MembershipApplication.objects.create(
            member=self.member,
            stage=MembershipApplication.Stage.DIOCESE_REVIEW,
        )

        with self.assertRaises(PermissionDenied):
            authorize_membership_reviewer(
                user=self.diocese_admin,
                application=application,
                review_level="diocese",
            )

    def test_expired_commander_appointment_cannot_review_at_diocese_level(self):
        now = timezone.now()
        self.commander_appointment.appointed_at = now - timedelta(days=2)
        self.commander_appointment.expires_at = now - timedelta(days=1)
        self.commander_appointment.save(
            update_fields=("appointed_at", "expires_at")
        )
        application = MembershipApplication.objects.create(
            member=self.member,
            stage=MembershipApplication.Stage.DIOCESE_REVIEW,
        )

        with self.assertRaises(PermissionDenied):
            authorize_membership_reviewer(
                user=self.diocese_admin,
                application=application,
                review_level="diocese",
            )

    def test_inactive_assignment_is_not_authorized(self):
        assignment = OfficeAssignment.objects.get(user=self.parish_admin)
        assignment.is_active = False
        assignment.save(update_fields=["is_active"])

        with self.assertRaises(PermissionDenied):
            authorize_membership_reviewer(
                user=self.parish_admin,
                application=self.application,
                review_level="parish",
            )

    def test_unauthenticated_user_is_denied(self):
        with self.assertRaises(PermissionDenied):
            authorize_membership_reviewer(
                user=None,
                application=self.application,
                review_level="parish",
            )
