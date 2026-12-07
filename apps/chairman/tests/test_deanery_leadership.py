from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.core.exceptions import ValidationError

from apps.identity_cards.models import MembershipIdentity, OfficeAppointment, ReservedOffice
from apps.accounts.models import OfficeAssignment
from apps.identity_cards.services.official_identity import resolve_active_official_identity
from apps.members.models import Member, MemberAccount
from apps.organizations.models import Deanery, Diocese, Parish
from apps.verification.models import MembershipApplication
from apps.chairman.services.deanery_chairman_appointment import appoint_deanery_chairman
from apps.accounts.models import ParishChairmanAccountSetup
from apps.notifications.models import EmailNotification


User = get_user_model()


class ChairmanLeadershipDashboardTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.diocese = Diocese.objects.get(code="036")
        cls.deanery = Deanery.objects.create(
            diocese=cls.diocese,
            name="Leadership Dashboard Deanery",
            code="LD01",
        )
        cls.parish = Parish.objects.create(
            deanery=cls.deanery,
            name="Leadership Dashboard Parish",
            code="LD01",
        )
        cls.chairman = Member.objects.create(
            first_name="Active",
            last_name="Chairman",
            parish=cls.parish,
            status=Member.Status.ACTIVE,
        )
        cls.office_candidate = Member.objects.create(
            first_name="Office",
            last_name="Candidate",
            parish=cls.parish,
            status=Member.Status.ACTIVE,
        )
        cls.deanery_candidate = Member.objects.create(
            first_name="Deanery",
            last_name="Candidate",
            parish=cls.parish,
            status=Member.Status.ACTIVE,
        )
        for index, member in enumerate(
            (cls.chairman, cls.office_candidate, cls.deanery_candidate),
            start=1,
        ):
            MembershipIdentity.objects.create(
                member=member,
                official_membership_id=f"MOD036/LD01/LD01/{index:06d}",
                uniform_id=f"LD{index:06d}",
            )
        cls.chairman_user = User.objects.create_user(
            username="leadership-chairman",
            password="test-password",
        )
        cls.office_user = User.objects.create_user(
            username="leadership-officeholder",
            password="test-password",
        )
        cls.deanery_user = User.objects.create_user(
            username="leadership-deanery-chairman",
            password="test-password",
        )
        MemberAccount.objects.create(
            user=cls.chairman_user,
            member=cls.chairman,
            linked_by=cls.chairman_user,
        )
        MemberAccount.objects.create(
            user=cls.office_user,
            member=cls.office_candidate,
            linked_by=cls.chairman_user,
        )
        MemberAccount.objects.create(
            user=cls.deanery_user,
            member=cls.deanery_candidate,
            linked_by=cls.chairman_user,
        )
        cls.chairman_office = ReservedOffice.objects.get(
            diocese=cls.diocese,
            office_type=ReservedOffice.OfficeType.DIOCESAN_COMMANDER,
        )
        OfficeAppointment.objects.create(
            reserved_office=cls.chairman_office,
            member=cls.chairman,
            appointed_by=cls.chairman_user,
        )
        cls.chairman_account = MemberAccount.objects.get(member=cls.chairman)

    def setUp(self):
        self.client.force_login(self.chairman_user)
        self.url = reverse("chairman:deanery-leadership")

    def test_dashboard_appoints_and_ends_reserved_office_identity(self):
        office = ReservedOffice.objects.get(
            diocese=self.diocese,
            office_type=ReservedOffice.OfficeType.CHIEF_CHAPLAIN,
        )
        response = self.client.post(self.url, {
            "action": "appoint_diocesan_office",
            "reserved_office": office.pk,
            "office_member": self.office_candidate.pk,
            "office_reason": "Appointment approved",
        })
        self.assertRedirects(response, self.url)

        appointment = OfficeAppointment.objects.get(
            reserved_office=office,
            ended_at__isnull=True,
        )
        self.assertEqual(
            resolve_active_official_identity(self.office_candidate).official_membership_id,
            office.official_identifier,
        )

        response = self.client.post(self.url, {
            "action": "end_diocesan_appointment",
            "appointment_id": appointment.pk,
            "reason": "Appointment completed",
        })
        self.assertRedirects(response, self.url)
        appointment.refresh_from_db()
        self.assertIsNotNone(appointment.ended_at)
        self.assertIn("Appointment completed", appointment.notes)

    def test_dashboard_appoints_deanery_chairman_for_existing_deanery_access(self):
        response = self.client.post(self.url, {
            "deanery": self.deanery.pk,
            "member": self.deanery_candidate.pk,
            "reason": "Deanery leadership appointment",
        })
        self.assertRedirects(
            response,
            f"{self.url}?deanery={self.deanery.pk}",
        )
        self.assertTrue(
            self.deanery_user.office_assignments.filter(
                role="deanery_admin",
                deanery=self.deanery,
                is_active=True,
                assigned_by=self.chairman_user,
            ).exists()
        )

    def test_deanery_appointment_provisions_inactive_account_with_setup_link(self):
        member = Member.objects.create(
            first_name="New", last_name="Deanery Commander", parish=self.parish,
            status=Member.Status.ACTIVE,
        )
        MembershipApplication.objects.create(
            member=member, stage=MembershipApplication.Stage.APPROVED,
            email="new-chairman@example.test",
        )
        assignment = appoint_deanery_chairman(
            actor=self.chairman_user, deanery_id=self.deanery.pk, member_id=member.pk,
            reason="Approved appointment",
        )
        user = assignment.user
        self.assertFalse(user.is_active)
        self.assertFalse(user.has_usable_password())
        self.assertFalse(user.is_staff or user.is_superuser)
        setup = ParishChairmanAccountSetup.objects.get(user=user)
        self.assertTrue(setup.is_pending)
        notification = EmailNotification.objects.get(parish_chairman_assignment=assignment)
        self.assertEqual(notification.recipient_email, "new-chairman@example.test")

    def test_deanery_setup_cannot_activate_after_assignment_is_superseded(self):
        member = Member.objects.create(
            first_name="New", last_name="Deanery Commander", parish=self.parish,
            status=Member.Status.ACTIVE,
        )
        MembershipApplication.objects.create(
            member=member, stage=MembershipApplication.Stage.APPROVED,
            email="new-chairman@example.test",
        )
        assignment = appoint_deanery_chairman(
            actor=self.chairman_user, deanery_id=self.deanery.pk, member_id=member.pk,
        )
        setup = ParishChairmanAccountSetup.objects.get(user=assignment.user)
        assignment.is_active = False
        assignment.save(update_fields=("is_active",))
        self.assertFalse(setup.is_pending)

    def test_deanery_chairman_sets_own_credentials_and_setup_is_single_use(self):
        member = Member.objects.create(
            first_name="New", last_name="Deanery Commander", parish=self.parish,
            status=Member.Status.ACTIVE,
        )
        MembershipApplication.objects.create(
            member=member, stage=MembershipApplication.Stage.APPROVED,
            email="new-chairman@example.test",
        )
        assignment = appoint_deanery_chairman(
            actor=self.chairman_user, deanery_id=self.deanery.pk, member_id=member.pk,
        )
        from apps.chairman.services.parish_chairman_appointment import (
            accept_parish_chairman_account_setup, parish_chairman_setup_token,
        )
        setup = ParishChairmanAccountSetup.objects.get(user=assignment.user)
        token = parish_chairman_setup_token(setup)
        accept_parish_chairman_account_setup(
            raw_token=token, username="deanery-chairman-choice",
            password="Chairman-own-Strong-Pass-901!",
        )
        assignment.user.refresh_from_db()
        self.assertTrue(assignment.user.is_active)
        self.assertTrue(assignment.user.check_password("Chairman-own-Strong-Pass-901!"))
        self.assertEqual(
            list(assignment.user.office_assignments.filter(is_active=True).values_list("role", flat=True)),
            [OfficeAssignment.Role.DEANERY_ADMIN],
        )
        with self.assertRaises(ValidationError):
            accept_parish_chairman_account_setup(
                raw_token=token, username="deanery-chairman-choice",
                password="Chairman-own-Strong-Pass-901!",
            )

    def test_deanery_account_setup_page_and_confirmation_use_correct_office(self):
        member = Member.objects.create(
            first_name="New", last_name="Deanery Setup", parish=self.parish,
            status=Member.Status.ACTIVE,
        )
        MembershipApplication.objects.create(
            member=member, stage=MembershipApplication.Stage.APPROVED,
            email="deanery-setup@example.test",
        )
        assignment = appoint_deanery_chairman(
            actor=self.chairman_user, deanery_id=self.deanery.pk,
            member_id=member.pk, reason="Approved Deanery appointment",
        )
        setup = ParishChairmanAccountSetup.objects.get(user=assignment.user)
        from apps.chairman.services.parish_chairman_appointment import (
            parish_chairman_setup_token,
        )

        setup_url = reverse(
            "accounts:parish-chairman-account-setup",
            args=(parish_chairman_setup_token(setup),),
        )
        self.client.logout()
        response = self.client.get(setup_url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Set up your Deanery Commander account")
        self.assertContains(response, "I accept the Deanery Commander appointment.")

        response = self.client.post(setup_url, {
            "username": "deanery-setup-choice",
            "password1": "Deanery-Commander-Setup-Password-901!",
            "password2": "Deanery-Commander-Setup-Password-901!",
            "accept_appointment": "on",
        })
        self.assertRedirects(
            response, reverse("accounts:login"), fetch_redirect_response=False
        )
        self.assertTrue(any(
            "Your Deanery Commander appointment is accepted" in str(message)
            for message in get_messages(response.wsgi_request)
        ))
        assignment.user.refresh_from_db()
        self.assertTrue(assignment.user.is_active)
        self.assertTrue(assignment.user.member_account.is_active)

    def test_non_chairman_cannot_open_leadership_dashboard(self):
        other_user = User.objects.create_user(
            username="not-the-chairman",
            password="test-password",
        )
        self.client.force_login(other_user)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        account_count = User.objects.count()
        response = self.client.post(self.url, {
            "deanery": self.deanery.pk,
            "member": self.deanery_candidate.pk,
            "reason": "Unauthorized account and appointment attempt",
        })
        self.assertEqual(response.status_code, 403)
        self.assertEqual(User.objects.count(), account_count)
