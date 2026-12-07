from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.exceptions import PermissionDenied
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.accounts.models import AccountSecurityToken, OfficeAssignment
from apps.accounts.services.account_security import (
    _eligible_email, recover_registered_email, request_account_recovery,
    reset_password,
)
from apps.members.models import Member, MemberAccount
from apps.organizations.models import Diocese, Deanery, Parish
from apps.verification.models import MembershipApplication
from apps.notifications.models import EmailNotification
from apps.identity_cards.models import MembershipIdentity, OfficeAppointment, ReservedOffice


@override_settings(PUBLIC_BASE_URL="https://modnsukkadiocese.vercel.app")
class AccountSecurityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.diocese = Diocese.objects.get(code="036")
        cls.deanery = Deanery.objects.create(diocese=cls.diocese, name="Security Deanery", code="SEC001")
        cls.parish = Parish.objects.create(deanery=cls.deanery, name="Security Parish")

    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username="chairman", email="chair@example.test", password="Old-valid-password-901!")
        member = Member.objects.create(first_name="A", last_name="Chairman", parish=self.parish, status=Member.Status.ACTIVE)
        MemberAccount.objects.create(member=member, user=self.user, linked_by=self.user, is_active=True)
        MembershipIdentity.objects.create(member=member, official_membership_id="MOD036/SEC/SEC/990002", uniform_id="SEC90002")
        MembershipApplication.objects.create(member=member, stage=MembershipApplication.Stage.APPROVED, email="chair@example.test")
        OfficeAssignment.objects.create(user=self.user, role=OfficeAssignment.Role.PARISH_ADMIN, diocese=self.diocese, deanery=self.deanery, parish=self.parish)

    def test_recovery_queues_username_and_password_notices_for_approved_email(self):
        request_account_recovery("CHAIR@example.test")
        rows = list(AccountSecurityToken.objects.order_by("purpose"))
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(row.token_hash for row in rows))
        self.assertFalse(any(row.token_hash == "" for row in rows))
        self.assertEqual(self.user.email, _eligible_email(self.user))
        self.assertEqual(EmailNotification.objects.filter(kind=EmailNotification.Kind.ACCOUNT_SECURITY).count(), 2)

    def test_unknown_email_has_no_recovery_records(self):
        request_account_recovery("unknown@example.test")
        self.assertFalse(AccountSecurityToken.objects.exists())

    def test_known_and_unknown_emails_receive_identical_recovery_response(self):
        from django.urls import reverse
        unknown = self.client.post(reverse("accounts:account-recovery"), {"email": "unknown@example.test"})
        known = self.client.post(reverse("accounts:account-recovery"), {"email": self.user.email})
        self.assertEqual(unknown.status_code, known.status_code)
        self.assertEqual(unknown.content, known.content)

    def test_password_reset_is_single_use_and_password_is_hashed(self):
        request_account_recovery(self.user.email)
        row = AccountSecurityToken.objects.get(purpose=AccountSecurityToken.Purpose.PASSWORD_RESET)
        from apps.accounts.services.account_security import _raw_token
        raw = _raw_token(row)
        reset_password(token_id=row.pk, raw_token=raw, password="New-valid-password-901!")
        self.user.refresh_from_db()
        row.refresh_from_db()
        self.assertTrue(self.user.check_password("New-valid-password-901!"))
        self.assertIsNotNone(row.consumed_at)
        with self.assertRaises(ValidationError):
            reset_password(token_id=row.pk, raw_token=raw, password="Another-valid-password-901!")

    def test_getting_link_does_not_consume_token_and_csrf_rejection_does_not_either(self):
        request_account_recovery(self.user.email)
        row = AccountSecurityToken.objects.get(purpose=AccountSecurityToken.Purpose.PASSWORD_RESET)
        from apps.accounts.services.account_security import _raw_token
        from django.urls import reverse
        raw = _raw_token(row)
        client = self.client_class(enforce_csrf_checks=True)
        url = reverse("accounts:password-reset", args=(row.pk, raw))
        self.assertEqual(client.get(url).status_code, 200)
        row.refresh_from_db()
        self.assertIsNone(row.consumed_at)
        response = client.post(url, {"password1": "New-valid-password-901!", "password2": "New-valid-password-901!"})
        self.assertEqual(response.status_code, 403)
        row.refresh_from_db()
        self.assertIsNone(row.consumed_at)

    def test_valid_csrf_post_resets_password_and_consumes_token(self):
        request_account_recovery(self.user.email)
        row = AccountSecurityToken.objects.get(purpose=AccountSecurityToken.Purpose.PASSWORD_RESET)
        from apps.accounts.services.account_security import _raw_token
        from django.urls import reverse
        raw = _raw_token(row)
        client = self.client_class(enforce_csrf_checks=True)
        url = reverse("accounts:password-reset", args=(row.pk, raw))
        client.get(url)
        csrf = client.cookies["csrftoken"].value
        response = client.post(url, {
            "password1": "New-valid-password-901!",
            "password2": "New-valid-password-901!",
            "csrfmiddlewaretoken": csrf,
        })
        self.assertEqual(response.status_code, 200)
        row.refresh_from_db()
        self.assertIsNotNone(row.consumed_at)

    def test_username_matching_is_case_insensitive(self):
        from apps.accounts.services.account_security import change_username
        other = get_user_model().objects.create_user(username="chairman-other", password="Other-valid-password-901!")
        from apps.members.models import Member
        other_member = Member.objects.create(first_name="Other", last_name="Member", parish=self.parish, status=Member.Status.ACTIVE)
        MemberAccount.objects.create(member=other_member, user=other, linked_by=self.user)
        MembershipApplication.objects.create(member=other_member, stage=MembershipApplication.Stage.APPROVED, email="other@example.test")
        OfficeAssignment.objects.create(user=other, role=OfficeAssignment.Role.PARISH_ADMIN, diocese=self.diocese, deanery=self.deanery, parish=self.parish)
        with self.assertRaises(ValidationError):
            change_username(user=self.user, new_username="CHAIRMAN-OTHER",
                            current_password="Old-valid-password-901!")

    def test_lost_email_recovery_requires_current_diocesan_chairman(self):
        from apps.accounts.services.account_security import recover_registered_email
        actor = get_user_model().objects.create_user(username="diocesan-chair", password="Chair-valid-password-901!")
        chair_member = Member.objects.create(first_name="Diocesan", last_name="Chair", parish=self.parish, status=Member.Status.ACTIVE)
        MemberAccount.objects.create(member=chair_member, user=actor, linked_by=actor, is_active=True)
        MembershipIdentity.objects.create(member=chair_member, official_membership_id="MOD036/TEST/TEST/990001", uniform_id="SEC90001")
        office = ReservedOffice.objects.get(diocese=self.diocese, office_type=ReservedOffice.OfficeType.DIOCESAN_COMMANDER)
        OfficeAppointment.objects.create(reserved_office=office, member=chair_member, appointed_by=actor)

        with self.assertRaises(PermissionDenied):
            recover_registered_email(actor=self.user, membership_id=self.user.member_account.member.membership_identity.official_membership_id,
                                     new_email="new@example.test", reason="Verified identity in person")

        membership_id = self.user.member_account.member.membership_identity.official_membership_id
        recover_registered_email(actor=actor, membership_id=membership_id,
                                 new_email="new@example.test", reason="Verified identity in person")
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "new@example.test")
        self.assertFalse(self.user.has_usable_password())
        self.assertEqual(AccountSecurityToken.objects.filter(user=self.user).count(), 2)
        notices = EmailNotification.objects.filter(account_security_token__user=self.user)
        self.assertEqual(notices.count(), 3)
        self.assertSetEqual(set(notices.values_list("recipient_email", flat=True)),
                            {"chair@example.test", "new@example.test"})

    def test_expired_password_reset_is_rejected(self):
        request_account_recovery(self.user.email)
        row = AccountSecurityToken.objects.get(purpose=AccountSecurityToken.Purpose.PASSWORD_RESET)
        row.expires_at = timezone.now() - timedelta(seconds=1)
        row.save(update_fields=("expires_at",))
        from apps.accounts.services.account_security import _raw_token
        with self.assertRaises(ValidationError):
            reset_password(token_id=row.pk, raw_token=_raw_token(row), password="New-valid-password-901!")
