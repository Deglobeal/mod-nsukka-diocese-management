from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone
from datetime import timedelta

from apps.members.models import (
    Member,
    MemberAccount,
    MemberAccountSetup,
    MemberProfile,
)
from apps.members.services.member_account_activation import (
    accept_member_account_setup,
    member_account_setup_token_for,
    provision_member_account,
)
from apps.organizations.models import Diocese, Deanery, Parish
from apps.verification.models import MembershipApplication


class MemberAccountProvisioningTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.actor = User.objects.create_user(
            username="member-activation-reviewer",
            password="Reviewer-password-901!",
        )
        diocese = Diocese.objects.get(code="036")
        deanery = Deanery.objects.create(
            name="Activation Test Deanery",
            diocese=diocese,
            code="AT5599F4",
        )
        parish = Parish.objects.create(
            name="Activation Test Parish",
            deanery=deanery,
        )
        cls.member = Member.objects.create(
            first_name="Ada",
            last_name="Okafor",
            parish=parish,
            status=Member.Status.ACTIVE,
        )
        cls.application = MembershipApplication.objects.create(
            member=cls.member,
            first_name="Ada",
            last_name="Okafor",
            email="ada@example.test",
            stage=MembershipApplication.Stage.APPROVED,
            final_decision_at=timezone.now(),
        )

    def test_provisions_inactive_account_and_hashed_setup_token(self):
        MemberProfile.objects.create(
            member=self.member,
            email="profile-ada@example.test",
        )

        result = provision_member_account(
            application=self.application,
            actor=self.actor,
        )

        self.assertTrue(result.account_created)
        self.assertTrue(result.setup_created)
        self.assertFalse(result.attention_required)

        account = result.member_account
        self.assertFalse(account.is_active)
        self.assertFalse(account.user.is_active)
        self.assertFalse(account.user.has_usable_password())
        self.assertEqual(account.user.email, "profile-ada@example.test")
        self.assertEqual(account.linked_by, self.actor)

        setup = result.setup
        self.assertEqual(setup.application, self.application)
        self.assertEqual(setup.created_by, self.actor)
        self.assertEqual(len(setup.token_hash), 64)
        self.assertNotEqual(
            setup.token_hash,
            member_account_setup_token_for(setup),
        )
        self.assertIsNone(setup.notification_sent_at)
        self.assertIsNone(setup.expires_at)

    def test_repeated_provisioning_reuses_account_and_pending_setup(self):
        first = provision_member_account(
            application=self.application,
            actor=self.actor,
        )
        second = provision_member_account(
            application=self.application,
            actor=self.actor,
        )

        self.assertTrue(first.account_created)
        self.assertTrue(first.setup_created)
        self.assertFalse(second.account_created)
        self.assertFalse(second.setup_created)
        self.assertEqual(first.member_account.pk, second.member_account.pk)
        self.assertEqual(first.setup.pk, second.setup.pk)
        self.assertEqual(MemberAccount.objects.count(), 1)
        self.assertEqual(MemberAccountSetup.objects.count(), 1)

    def test_missing_email_does_not_block_account_provisioning(self):
        self.application.email = ""
        self.application.save(update_fields=("email",))

        result = provision_member_account(
            application=self.application,
            actor=self.actor,
        )

        self.assertTrue(result.account_created)
        self.assertTrue(result.setup_created)
        self.assertTrue(result.attention_required)
        self.assertTrue(result.setup.attention_required_at)
        self.assertTrue(result.setup.last_error)
        self.assertFalse(result.member_account.user.is_active)
        self.assertFalse(result.member_account.user.has_usable_password())

    def test_profile_email_takes_precedence_over_application_email(self):
        MemberProfile.objects.create(
            member=self.member,
            email="profile@example.test",
        )

        result = provision_member_account(
            application=self.application,
            actor=self.actor,
        )

        self.assertEqual(result.member_account.user.email, "profile@example.test")

    def test_rejects_application_that_is_not_finally_approved(self):
        self.application.stage = MembershipApplication.Stage.DIOCESE_REVIEW
        self.application.save(update_fields=("stage",))

        with self.assertRaises(ValidationError):
            provision_member_account(
                application=self.application,
                actor=self.actor,
            )

        self.assertEqual(MemberAccount.objects.count(), 0)

    def test_rejects_member_that_is_not_active(self):
        self.member.status = Member.Status.SUSPENDED
        self.member.save(update_fields=("status",))

        with self.assertRaises(ValidationError):
            provision_member_account(
                application=self.application,
                actor=self.actor,
            )

        self.assertEqual(MemberAccount.objects.count(), 0)

    def test_does_not_replace_an_existing_active_account(self):
        User = get_user_model()
        existing_user = User.objects.create_user(
            username="existing-member-login",
            email="existing@example.test",
            password="Existing-password-901!",
        )
        existing_account = MemberAccount.objects.create(
            user=existing_user,
            member=self.member,
            linked_by=self.actor,
            is_active=True,
        )

        result = provision_member_account(
            application=self.application,
            actor=self.actor,
        )

        self.assertEqual(result.member_account.pk, existing_account.pk)
        self.assertFalse(result.account_created)
        self.assertIsNone(result.setup)
        self.assertTrue(existing_user.is_active)
        self.assertTrue(existing_user.check_password("Existing-password-901!"))

    def test_rejects_unauthenticated_actor(self):
        class AnonymousActor:
            is_authenticated = False

        with self.assertRaises(ValidationError):
            provision_member_account(
                application=self.application,
                actor=AnonymousActor(),
            )

        self.assertEqual(MemberAccount.objects.count(), 0)


    def _delivered_setup(self):
        result = provision_member_account(
            application=self.application,
            actor=self.actor,
        )
        now = timezone.now()
        result.setup.notification_sent_at = now
        result.setup.expires_at = now + timedelta(hours=48)
        result.setup.save(
            update_fields=("notification_sent_at", "expires_at")
        )
        return result.member_account, result.setup

    def test_acceptance_activates_member_account_and_consumes_invitation(self):
        account, setup = self._delivered_setup()
        raw_token = member_account_setup_token_for(setup)

        accepted = accept_member_account_setup(
            raw_token=raw_token,
            username="ada-member-login",
            password="MemberSecure-Password-903!",
        )

        account.refresh_from_db()
        account.user.refresh_from_db()
        setup.refresh_from_db()

        self.assertEqual(accepted.pk, setup.pk)
        self.assertTrue(account.is_active)
        self.assertTrue(account.user.is_active)
        self.assertEqual(account.user.username, "ada-member-login")
        self.assertTrue(
            account.user.check_password("MemberSecure-Password-903!")
        )
        self.assertIsNotNone(setup.accepted_at)

    def test_acceptance_rejects_undelivered_invitation(self):
        result = provision_member_account(
            application=self.application,
            actor=self.actor,
        )
        raw_token = member_account_setup_token_for(result.setup)

        with self.assertRaises(ValidationError):
            accept_member_account_setup(
                raw_token=raw_token,
                username="ada-member-login",
                password="MemberSecure-Password-903!",
            )

        result.member_account.refresh_from_db()
        self.assertFalse(result.member_account.is_active)
        self.assertFalse(result.member_account.user.is_active)

    def test_acceptance_rejects_expired_invitation(self):
        account, setup = self._delivered_setup()
        setup.expires_at = timezone.now() - timedelta(seconds=1)
        setup.save(update_fields=("expires_at",))
        raw_token = member_account_setup_token_for(setup)

        with self.assertRaises(ValidationError):
            accept_member_account_setup(
                raw_token=raw_token,
                username="ada-member-login",
                password="MemberSecure-Password-903!",
            )

        account.refresh_from_db()
        self.assertFalse(account.is_active)
        self.assertFalse(account.user.is_active)

    def test_acceptance_rejects_replayed_invitation(self):
        account, setup = self._delivered_setup()
        raw_token = member_account_setup_token_for(setup)

        accept_member_account_setup(
            raw_token=raw_token,
            username="ada-member-login",
            password="MemberSecure-Password-903!",
        )

        with self.assertRaises(ValidationError):
            accept_member_account_setup(
                raw_token=raw_token,
                username="another-ada-login",
                password="AnotherSecure-Password-904!",
            )

    def test_acceptance_rejects_member_no_longer_active(self):
        account, setup = self._delivered_setup()
        self.member.status = Member.Status.SUSPENDED
        self.member.save(update_fields=("status",))
        raw_token = member_account_setup_token_for(setup)

        with self.assertRaises(ValidationError):
            accept_member_account_setup(
                raw_token=raw_token,
                username="ada-member-login",
                password="MemberSecure-Password-903!",
            )

        account.refresh_from_db()
        self.assertFalse(account.is_active)
        self.assertFalse(account.user.is_active)

    def test_acceptance_rejects_duplicate_username(self):
        account, setup = self._delivered_setup()
        get_user_model().objects.create_user(
            username="taken-member-name",
            password="Existing-Secure-Password-905!",
        )
        raw_token = member_account_setup_token_for(setup)

        with self.assertRaises(ValidationError):
            accept_member_account_setup(
                raw_token=raw_token,
                username="taken-member-name",
                password="MemberSecure-Password-903!",
            )

        account.refresh_from_db()
        self.assertFalse(account.is_active)
        self.assertFalse(account.user.is_active)

    def test_member_setup_page_does_not_disclose_identity(self):
        _account, setup = self._delivered_setup()
        raw_token = member_account_setup_token_for(setup)

        response = self.client.get(
            reverse(
                "members:account_setup",
                kwargs={"token": raw_token},
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "private, no-store")
        self.assertEqual(response["Referrer-Policy"], "origin")
        self.assertTemplateUsed(
            response,
            "members/member_account_setup.html",
        )
        self.assertContains(response, "Set up your member account")
        self.assertNotContains(response, "Ada Okafor")
        self.assertNotContains(response, "ada@example.test")

    def test_member_setup_page_activates_account_and_redirects_to_login(self):
        account, setup = self._delivered_setup()
        raw_token = member_account_setup_token_for(setup)

        response = self.client.post(
            reverse(
                "members:account_setup",
                kwargs={"token": raw_token},
            ),
            {
                "username": "ada-member-login",
                "password1": "MemberSecure-Password-903!",
                "password2": "MemberSecure-Password-903!",
            },
        )

        self.assertRedirects(
            response,
            reverse("accounts:login"),
            fetch_redirect_response=False,
        )
        self.assertEqual(response["Cache-Control"], "private, no-store")
        self.assertEqual(response["Referrer-Policy"], "origin")

        account.refresh_from_db()
        account.user.refresh_from_db()
        setup.refresh_from_db()

        self.assertTrue(account.is_active)
        self.assertTrue(account.user.is_active)
        self.assertTrue(account.user.check_password(
            "MemberSecure-Password-903!"
        ))
        self.assertIsNotNone(setup.accepted_at)

    def test_member_setup_page_shows_generic_unavailable_response(self):
        response = self.client.get(
            reverse(
                "members:account_setup",
                kwargs={"token": "invalid-token"},
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "private, no-store")
        self.assertEqual(response["Referrer-Policy"], "origin")
        self.assertContains(response, "Setup link unavailable")
        self.assertNotContains(response, "Ada Okafor")


    def test_member_setup_rejected_method_keeps_security_headers(self):
        response = self.client.put(
            reverse(
                "members:account_setup",
                kwargs={"token": "invalid-token"},
            )
        )

        self.assertEqual(response.status_code, 405)
        self.assertEqual(response["Cache-Control"], "private, no-store")
        self.assertEqual(response["Referrer-Policy"], "origin")
