import time
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.core.exceptions import ValidationError
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.account_system.authentication.office_accounts import (
    OFFICE_ACCOUNT_AUTHENTICATED_AT_KEY,
    OFFICE_ACCOUNT_SESSION_KEY,
    OFFICE_SESSION_ABSOLUTE_SECONDS,
    get_authenticated_office_account,
    require_authenticated_office_capability,
)
from apps.account_system.models import (
    Account,
    AccountCredential,
    DiocesanAppointmentDecision,
    OfficeAccount,
    OfficeAppointment,
    OfficeDefinition,
    OrganizationalUnit,
    PersonalAccount,
    PersonIdentity,
    PersonVerificationReview,
)
from apps.account_system.services.organizational_units import (
    create_organizational_unit,
)


class OfficeAccountAuthenticationTests(TestCase):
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
        self.person = PersonIdentity.objects.create(
            first_name="Amina", last_name="Member",
            membership_type=PersonIdentity.MembershipType.PARISH,
            registered_parish=self.parish,
            email="amina@example.test",
        )
        self.office = OfficeDefinition.objects.create(
            code="parish-test-office", title="Parish Test Office",
            organizational_level=OfficeDefinition.OrganizationalLevel.PARISH,
            dashboard_key="parish-test-office",
            permission_config={"capabilities": ["parish.test.operation"]},
        )
        self.appointment = self._appointment(self.person, self.office, self.parish)
        self.office_account = self._office_account(
            self.appointment, username="Amina.Office", status=Account.Status.ACTIVE
        )
        self.client = Client()

    def _appointment(self, person, office, unit, *, status=OfficeAppointment.Status.ACTIVE, starts_at=None, ends_at=None):
        starts_at = starts_at or timezone.now() - timedelta(days=1)
        review = PersonVerificationReview.objects.create(
            person=person,
            level=PersonVerificationReview.Level.DIOCESE,
            organizational_unit=self.diocese,
            status=PersonVerificationReview.Status.APPROVED,
            reviewer_type=PersonVerificationReview.ReviewerType.SYSTEM_SUPERUSER,
            bootstrap_actor_identifier="auth.User:1",
            bootstrap_actor_label="Test Superuser",
            decided_at=timezone.now(),
        )
        decision = DiocesanAppointmentDecision.objects.create(
            person=person,
            office=office,
            organizational_unit=unit,
            method=DiocesanAppointmentDecision.Method.APPOINTMENT,
            outcome=DiocesanAppointmentDecision.Outcome.APPROVED,
            decision_maker_type=DiocesanAppointmentDecision.DecisionMakerType.SYSTEM_SUPERUSER,
            bootstrap_actor_identifier="auth.User:1",
            bootstrap_actor_label="Test Superuser",
            decision_reason="Authentication test appointment.",
            effective_at=starts_at,
        )
        appointment = OfficeAppointment.objects.create(
            person=person,
            office=office,
            organizational_unit=unit,
            verification_review=review,
            starts_at=starts_at,
            ends_at=ends_at,
            status=status,
        )
        decision.appointment = appointment
        decision.save(update_fields=["appointment"])
        return appointment

    def _office_account(self, appointment, *, username=None, status=Account.Status.ACTIVE):
        account = Account.objects.create(
            username=username,
            account_type=Account.AccountType.OFFICE,
            status=status,
        )
        if status == Account.Status.ACTIVE:
            AccountCredential.objects.create(
                account=account,
                password_hash=make_password("Case-Sensitive-Password-9"),
            )
        return OfficeAccount.objects.create(appointment=appointment, account=account)

    def _login(self, username="amina.office", password="Case-Sensitive-Password-9"):
        return self.client.post(
            reverse("account_system:office_account_login"),
            {"username": username, "password": password},
        )

    def test_login_accepts_case_insensitive_username_and_rekeys_session(self):
        session = self.client.session
        session["before_office_login"] = "retained"
        session.save()
        old_session_key = session.session_key

        response = self._login()

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            self.client.session[OFFICE_ACCOUNT_SESSION_KEY],
            str(self.office_account.pk),
        )
        self.assertNotEqual(self.client.session.session_key, old_session_key)
        self.assertEqual(self.client.session["before_office_login"], "retained")

    def test_incorrect_password_has_generic_error(self):
        response = self._login(password="wrong")
        self.assertContains(response, "Invalid username or password", status_code=200)
        self.assertNotContains(response, "Amina.Office")

    def test_unknown_username_has_same_generic_error(self):
        response = self._login(username="not-a-user")
        self.assertContains(response, "Invalid username or password", status_code=200)

    def test_personal_account_session_does_not_authenticate_an_office_account(self):
        user = get_user_model().objects.create_user(username="legacy-user", password="x")
        self.client.force_login(user)
        response = self.client.get(reverse("account_system:office_account_home"))
        self.assertEqual(response.status_code, 302)
        self.assertNotIn(OFFICE_ACCOUNT_SESSION_KEY, self.client.session)

    def test_account_system_personal_account_cannot_sign_in_as_an_office_account(self):
        person = PersonIdentity.objects.create(
            first_name="Amina",
            last_name="Personal",
            membership_type=PersonIdentity.MembershipType.PARISH,
            registered_parish=self.parish,
        )
        personal = Account.objects.create(
            username="Amina.Personal",
            account_type=Account.AccountType.PERSONAL,
            status=Account.Status.ACTIVE,
        )
        AccountCredential.objects.create(
            account=personal,
            password_hash=make_password("Case-Sensitive-Password-9"),
        )
        PersonalAccount.objects.create(person=person, account=personal)

        response = self._login(username="amina.personal")

        self.assertContains(response, "Invalid username or password", status_code=200)
        self.assertNotIn(OFFICE_ACCOUNT_SESSION_KEY, self.client.session)

    def test_office_account_home_uses_shared_shell_and_exact_appointment(self):
        self.assertEqual(self._login().status_code, 302)

        response = self.client.get(reverse("account_system:office_account_home"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(
            response,
            "account_system/office_account_home.html",
        )
        self.assertTemplateUsed(response, "layouts/base_office_dashboard.html")
        self.assertContains(response, "Parish Test Office")
        self.assertContains(response, "St Teresa Parish")
        self.assertContains(response, 'aria-controls="office-account-nav"')
        self.assertContains(response, 'aria-label="Mobile quick navigation"')
        self.assertContains(response, "Sign out")
        self.assertNotContains(response, "Other office")

    def test_office_account_login_uses_shared_public_shell(self):
        response = self.client.get(reverse("account_system:office_account_login"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(
            response,
            "account_system/office_account_login.html",
        )
        self.assertContains(response, "css/layouts/mod-application-shell.css")
        self.assertContains(response, "Sign in")

    def test_invited_and_suspended_accounts_cannot_login(self):
        for index, status in enumerate((
            Account.Status.INVITED,
            Account.Status.SUSPENDED,
            Account.Status.DEACTIVATED,
        )):
            with self.subTest(status=status):
                appointment = self._appointment(self.person, self.office, self.parish)
                username = None if status == Account.Status.INVITED else f"inactive-{index}"
                self._office_account(appointment, username=username, status=status)
                response = self._login(username=username or "invited-account")
                self.assertContains(response, "Invalid username or password", status_code=200)

    def test_pending_and_future_appointments_allow_authentication_but_not_operations(self):
        self.appointment.status = OfficeAppointment.Status.PENDING
        self.appointment.starts_at = timezone.now() + timedelta(days=2)
        self.appointment.save(update_fields=["status", "starts_at"])
        response = self._login()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            self.client.session[OFFICE_ACCOUNT_SESSION_KEY],
            str(self.office_account.pk),
        )
        with self.assertRaises(ValidationError):
            require_authenticated_office_capability(
                self._request_from_client(),
                "parish.test.operation",
                self.parish,
            )

    def test_ended_or_revoked_appointment_invalidates_existing_session(self):
        self.assertEqual(self._login().status_code, 302)
        for status in (
            OfficeAppointment.Status.ENDED,
            OfficeAppointment.Status.REVOKED,
        ):
            with self.subTest(status=status):
                self.appointment.status = status
                self.appointment.save(update_fields=["status"])
                response = self.client.get(reverse("account_system:office_account_home"))
                self.assertEqual(response.status_code, 302)
                self.assertNotIn(OFFICE_ACCOUNT_SESSION_KEY, self.client.session)
                self.appointment.status = OfficeAppointment.Status.ACTIVE
                self.appointment.save(update_fields=["status"])
                self.assertEqual(self._login().status_code, 302)

    def test_expired_absolute_session_is_invalidated(self):
        self.assertEqual(self._login().status_code, 302)
        session = self.client.session
        session[OFFICE_ACCOUNT_AUTHENTICATED_AT_KEY] = (
            int(time.time()) - OFFICE_SESSION_ABSOLUTE_SECONDS - 1
        )
        session.save()
        response = self.client.get(reverse("account_system:office_account_home"))
        self.assertEqual(response.status_code, 302)
        self.assertNotIn(OFFICE_ACCOUNT_SESSION_KEY, self.client.session)

    def test_logout_invalidates_office_session(self):
        self.assertEqual(self._login().status_code, 302)
        response = self.client.post(reverse("account_system:office_account_logout"))
        self.assertEqual(response.status_code, 302)
        self.assertNotIn(OFFICE_ACCOUNT_SESSION_KEY, self.client.session)
        self.assertEqual(
            self.client.get(reverse("account_system:office_account_home")).status_code,
            302,
        )

    def test_session_resolves_only_its_exact_office_account_and_scope(self):
        self.assertEqual(self._login().status_code, 302)
        another_appointment = self._appointment(self.person, self.office, self.parish)
        another_office_account = self._office_account(
            another_appointment, username="amina.office.two"
        )
        resolved = get_authenticated_office_account(self._request_from_client())
        self.assertEqual(resolved.pk, self.office_account.pk)
        self.assertNotEqual(resolved.pk, another_office_account.pk)
        with self.assertRaises(ValidationError):
            require_authenticated_office_capability(
                self._request_from_client(),
                "parish.test.operation",
                self.deanery,
            )

    def test_personal_or_wrong_office_account_cannot_use_protected_operation(self):
        request = self._request_from_client()
        with self.assertRaises(ValidationError):
            require_authenticated_office_capability(
                request, "parish.test.operation", self.parish
            )
        self.assertEqual(self._login().status_code, 302)
        with self.assertRaises(ValidationError):
            require_authenticated_office_capability(
                self._request_from_client(), "account_system.appointments.decide", self.diocese
            )

    def test_parish_office_cannot_exercise_appointment_authority(self):
        self.office.permission_config = {
            "capabilities": ["account_system.appointments.decide"]
        }
        self.office.save(update_fields=["permission_config"])
        self.assertEqual(self._login().status_code, 302)
        with self.assertRaises(ValidationError):
            require_authenticated_office_capability(
                self._request_from_client(),
                "account_system.appointments.decide",
                self.parish,
            )

    def _request_from_client(self):
        from django.test import RequestFactory

        request = RequestFactory().get("/")
        request.session = self.client.session
        return request
