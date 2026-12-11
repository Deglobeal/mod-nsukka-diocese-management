import time
from unittest.mock import patch

from django.contrib.auth.hashers import check_password, make_password
from django.core.exceptions import ValidationError
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.account_system.authentication.office_accounts import (
    OFFICE_ACCOUNT_SESSION_KEY,
    require_authenticated_office_capability,
)
from apps.account_system.authentication.personal_accounts import (
    PERSONAL_ACCOUNT_AUTHENTICATED_AT_KEY,
    PERSONAL_ACCOUNT_LAST_ACTIVITY_KEY,
    PERSONAL_ACCOUNT_SESSION_KEY,
    PERSONAL_SESSION_ABSOLUTE_SECONDS,
    PERSONAL_SESSION_IDLE_SECONDS,
    get_authenticated_personal_account,
)
from apps.account_system.models import (
    Account,
    AccountCredential,
    AccountEvent,
    MembershipIdentity,
    OrganizationalUnit,
    PersonIdentity,
    PersonVerificationReview,
    PersonalAccount,
    RegistrationApplication,
)
from apps.account_system.services.personal_accounts import (
    link_verified_personal_account,
)
from apps.account_system.services.organizational_units import (
    create_organizational_unit,
)


class PersonalAccountAuthenticationTests(TestCase):
    password = "member-test-password"

    def setUp(self):
        self.diocese = create_organizational_unit(
            name="Nsukka Diocese",
            code="036",
            unit_type=OrganizationalUnit.UnitType.DIOCESE,
        )
        self.person, self.application = self._create_verified_person("Ada", "Member")
        self.personal_account = self._create_personal_account(
            self.person,
            username="ada-member",
        )
        self.login_url = reverse("account_system:personal_account_login")
        self.home_url = reverse("account_system:personal_account_home")
        self.logout_url = reverse("account_system:personal_account_logout")

    def _create_verified_person(self, first_name, last_name):
        person = PersonIdentity.objects.create(
            first_name=first_name,
            last_name=last_name,
            membership_type=PersonIdentity.MembershipType.DIRECT_DIOCESE,
            registered_diocese=self.diocese,
        )
        MembershipIdentity.objects.create(
            person=person,
            official_membership_id=f"MOD036/DIR/{PersonIdentity.objects.count():06d}",
            uniform_id=f"U{PersonIdentity.objects.count():07d}",
        )
        application = RegistrationApplication.objects.create(
            person=person,
            verification_route=RegistrationApplication.VerificationRoute.DIOCESE_ONLY,
        )
        PersonVerificationReview.objects.create(
            person=person,
            application=application,
            level=PersonVerificationReview.Level.DIOCESE,
            organizational_unit=self.diocese,
            status=PersonVerificationReview.Status.APPROVED,
            reviewer_type=PersonVerificationReview.ReviewerType.SYSTEM_SUPERUSER,
            bootstrap_actor_identifier="test:approved-reviewer",
            bootstrap_actor_label="Test approved reviewer",
            decided_at=timezone.now(),
        )
        return person, application

    def _create_personal_account(self, person, *, username):
        account = Account.objects.create(
            username=username,
            account_type=Account.AccountType.PERSONAL,
            status=Account.Status.ACTIVE,
        )
        AccountCredential.objects.create(
            account=account,
            password_hash=make_password(self.password),
            password_set_at=timezone.now(),
        )
        return link_verified_personal_account(person=person, account=account)

    def _login(self, client=None, *, username="ada-member", password=None):
        return (client or self.client).post(
            self.login_url,
            {"username": username, "password": password or self.password},
        )

    def test_valid_credentials_authenticate_case_insensitively_and_rotate_session(self):
        session = self.client.session
        session["unrelated_session_value"] = "preserved"
        session.save()
        old_key = session.session_key

        response = self._login(username="ADA-MEMBER")

        self.assertRedirects(response, self.home_url)
        self.assertNotEqual(self.client.session.session_key, old_key)
        self.assertEqual(self.client.session["unrelated_session_value"], "preserved")
        self.assertEqual(
            self.client.session[PERSONAL_ACCOUNT_SESSION_KEY],
            str(self.personal_account.pk),
        )
        self.assertNotIn(OFFICE_ACCOUNT_SESSION_KEY, self.client.session)
        credential = self.personal_account.account.credential
        self.assertTrue(check_password(self.password, credential.password_hash))
        self.assertNotEqual(credential.password_hash, self.password)

    def test_invalid_username_and_password_have_same_generic_response(self):
        bad_password = self._login(password="incorrect")
        missing_username = self._login(username="no-such-member")

        self.assertEqual(bad_password.status_code, 200)
        self.assertEqual(missing_username.status_code, 200)
        self.assertContains(bad_password, "Invalid username or password")
        self.assertContains(missing_username, "Invalid username or password")
        self.assertNotIn(PERSONAL_ACCOUNT_SESSION_KEY, self.client.session)

    def test_inactive_suspended_and_deactivated_accounts_cannot_authenticate(self):
        for status in (
            Account.Status.INVITED,
            Account.Status.SUSPENDED,
            Account.Status.DEACTIVATED,
        ):
            with self.subTest(status=status):
                self.personal_account.account.status = status
                self.personal_account.account.save(update_fields=["status"])
                response = self._login()
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "Invalid username or password")
                self.assertNotIn(PERSONAL_ACCOUNT_SESSION_KEY, self.client.session)
        self.personal_account.account.status = Account.Status.ACTIVE
        self.personal_account.account.save(update_fields=["status"])

    def test_dashboard_resolves_only_the_signed_in_person_identity(self):
        other_person, _ = self._create_verified_person("Bola", "Other")
        self._create_personal_account(other_person, username="bola-member")
        self._login()

        response = self.client.get(self.home_url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Ada Member")
        self.assertContains(response, self.personal_account.person.membership_identity.official_membership_id)
        self.assertNotContains(response, "Bola Other")
        self.assertContains(response, "Personal Member Account")
        self.assertTemplateUsed(response, "account_system/personal_account_home.html")
        self.assertTemplateUsed(response, "layouts/base_dashboard.html")

    def test_unapproved_person_cannot_be_linked_or_gain_member_access(self):
        pending_person = PersonIdentity.objects.create(
            first_name="Pending",
            last_name="Applicant",
            membership_type=PersonIdentity.MembershipType.DIRECT_DIOCESE,
            registered_diocese=self.diocese,
        )
        MembershipIdentity.objects.create(
            person=pending_person,
            official_membership_id="MOD036/DIR/999999",
            uniform_id="PENDING1",
        )
        application = RegistrationApplication.objects.create(
            person=pending_person,
            verification_route=RegistrationApplication.VerificationRoute.DIOCESE_ONLY,
        )
        PersonVerificationReview.objects.create(
            person=pending_person,
            application=application,
            level=PersonVerificationReview.Level.DIOCESE,
            organizational_unit=self.diocese,
        )
        account = Account.objects.create(
            username="pending-member",
            account_type=Account.AccountType.PERSONAL,
            status=Account.Status.ACTIVE,
        )
        AccountCredential.objects.create(
            account=account,
            password_hash=make_password(self.password),
        )
        with self.assertRaises(ValidationError):
            link_verified_personal_account(person=pending_person, account=account)

        PersonalAccount.objects.create(person=pending_person, account=account)
        response = self._login(username="pending-member")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Invalid username or password")
        self.assertRedirects(self.client.get(self.home_url), self.login_url)

    def test_link_service_rejects_office_accounts_and_duplicate_person_links(self):
        office_account = Account.objects.create(
            username="wrong-account-type",
            account_type=Account.AccountType.OFFICE,
            status=Account.Status.ACTIVE,
        )
        with self.assertRaises(ValidationError):
            link_verified_personal_account(person=self.person, account=office_account)
        with self.assertRaises(ValidationError):
            link_verified_personal_account(
                person=self.person,
                account=self.personal_account.account,
            )
        second_personal_account = Account.objects.create(
            username="ada-member-second",
            account_type=Account.AccountType.PERSONAL,
            status=Account.Status.ACTIVE,
        )
        with self.assertRaises(ValidationError):
            link_verified_personal_account(
                person=self.person,
                account=second_personal_account,
            )
        self.assertEqual(PersonalAccount.objects.filter(person=self.person).count(), 1)

    def test_personal_home_requires_its_own_account_session(self):
        response = self.client.get(self.home_url)
        self.assertRedirects(response, self.login_url)

    def test_personal_session_does_not_become_legacy_django_member_authentication(self):
        self._login()

        response = self.client.get(reverse("members:dashboard"))

        self.assertEqual(response.status_code, 302)
        self.assertNotEqual(response.url, self.home_url)

    def test_logout_rotates_session_and_removes_personal_identity(self):
        self._login()
        self.assertIn(PERSONAL_ACCOUNT_SESSION_KEY, self.client.session)
        old_key = self.client.session.session_key

        response = self.client.post(self.logout_url)

        self.assertRedirects(response, self.login_url)
        self.assertNotEqual(self.client.session.session_key, old_key)
        self.assertNotIn(PERSONAL_ACCOUNT_SESSION_KEY, self.client.session)
        self.assertEqual(
            list(AccountEvent.objects.filter(account=self.personal_account.account).values_list("event_type", flat=True)),
            [
                AccountEvent.EventType.LOGOUT,
                AccountEvent.EventType.LOGIN_SUCCESS,
                AccountEvent.EventType.ACCOUNT_CREATED,
            ],
        )

    def test_idle_expiry_invalidates_personal_session(self):
        self._login()
        now = int(time.time())
        session = self.client.session
        session[PERSONAL_ACCOUNT_AUTHENTICATED_AT_KEY] = now
        session[PERSONAL_ACCOUNT_LAST_ACTIVITY_KEY] = now
        session.save()

        with patch("apps.account_system.authentication.personal_accounts.time.time", return_value=now + PERSONAL_SESSION_IDLE_SECONDS):
            response = self.client.get(self.home_url)

        self.assertRedirects(response, self.login_url)
        self.assertNotIn(PERSONAL_ACCOUNT_SESSION_KEY, self.client.session)

    def test_absolute_expiry_is_not_extended_by_recent_activity(self):
        self._login()
        now = int(time.time())
        session = self.client.session
        session[PERSONAL_ACCOUNT_AUTHENTICATED_AT_KEY] = now - PERSONAL_SESSION_ABSOLUTE_SECONDS
        session[PERSONAL_ACCOUNT_LAST_ACTIVITY_KEY] = now
        session.save()

        with patch("apps.account_system.authentication.personal_accounts.time.time", return_value=now):
            response = self.client.get(self.home_url)

        self.assertRedirects(response, self.login_url)
        self.assertNotIn(PERSONAL_ACCOUNT_SESSION_KEY, self.client.session)

    def test_personal_session_does_not_authenticate_as_office_or_authorize_operations(self):
        self._login()
        request = RequestFactory().get(self.home_url)
        request.session = self.client.session

        from apps.account_system.authentication.office_accounts import get_authenticated_office_account

        self.assertIsNone(get_authenticated_office_account(request))
        with self.assertRaises(ValidationError):
            require_authenticated_office_capability(
                request,
                "account_system.appointments.decide",
                self.diocese,
            )
        self.assertEqual(
            get_authenticated_personal_account(request).pk,
            self.personal_account.pk,
        )

    def test_shared_login_and_home_templates_use_independent_account_shell(self):
        response = self.client.get(self.login_url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Independent Personal Member Account")
        self.assertTemplateUsed(response, "layouts/base_public_page.html")
        self._login()
        response = self.client.get(self.home_url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Personal Member Portal")
        self.assertContains(response, reverse("account_system:personal_account_logout"))
