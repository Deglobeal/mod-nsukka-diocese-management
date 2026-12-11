from datetime import timedelta
import hashlib
from urllib.parse import unquote, urlparse
from unittest.mock import patch

from django.contrib.auth.hashers import check_password
from django.core.exceptions import ValidationError
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.account_system.models import (
    Account,
    AccountCredential,
    AccountEvent,
    DiocesanAppointmentDecision,
    OfficeAccount,
    OfficeAccountInvitation,
    OfficeAppointment,
    OfficeDefinition,
    OrganizationalUnit,
    PersonIdentity,
    PersonVerificationReview,
    PersonalAccount,
)
from apps.account_system.services.office_account_invitations import (
    INVITATION_VALIDITY,
    accept_office_account_invitation,
    create_office_account_invitation,
    prepare_office_account_invitation_email,
    resolve_office_account_invitation,
    resend_office_account_invitation,
    revoke_office_account_invitation,
)
from apps.account_system.services.verification import (
    REVIEW_CAPABILITY,
    _require_office_capability,
)
from apps.account_system.services.organizational_units import (
    create_organizational_unit,
)
from apps.notifications.models import EmailNotification
from apps.notifications.services.gmail_api import build_mime_message
from apps.notifications.services.email_outbox import _claim_next


@override_settings(PUBLIC_BASE_URL="https://accounts.example.test")
class OfficeAccountInvitationTests(TestCase):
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
        self.review = PersonVerificationReview.objects.create(
            person=self.person,
            level=PersonVerificationReview.Level.DIOCESE,
            organizational_unit=self.diocese,
            status=PersonVerificationReview.Status.APPROVED,
            reviewer_type=PersonVerificationReview.ReviewerType.SYSTEM_SUPERUSER,
            bootstrap_actor_identifier="auth.User:1",
            bootstrap_actor_label="Test Superuser",
            decided_at=timezone.now(),
        )
        self.office = OfficeDefinition.objects.create(
            code="parish-test-office", title="Parish Test Office",
            organizational_level=OfficeDefinition.OrganizationalLevel.PARISH,
            dashboard_key="parish-test-office",
        )
        starts_at = timezone.now() - timedelta(days=1)
        decision = DiocesanAppointmentDecision.objects.create(
            person=self.person,
            office=self.office,
            organizational_unit=self.parish,
            method=DiocesanAppointmentDecision.Method.APPOINTMENT,
            outcome=DiocesanAppointmentDecision.Outcome.APPROVED,
            decision_maker_type=(
                DiocesanAppointmentDecision.DecisionMakerType.SYSTEM_SUPERUSER
            ),
            bootstrap_actor_identifier="auth.User:1",
            bootstrap_actor_label="Test Superuser",
            decision_reason="Approved for invitation-service test.",
            effective_at=starts_at,
        )
        self.appointment = OfficeAppointment.objects.create(
            person=self.person,
            office=self.office,
            organizational_unit=self.parish,
            verification_review=self.review,
            starts_at=starts_at,
            status=OfficeAppointment.Status.ACTIVE,
        )
        decision.appointment = self.appointment
        decision.save(update_fields=["appointment"])

    def _create_invitation(self):
        return create_office_account_invitation(appointment=self.appointment)

    def _prepare(self, invitation):
        return prepare_office_account_invitation_email(
            invitation_id=invitation.pk,
            recipient_email=self.person.email,
        )

    def _accept(self, invitation, *, person=None, token=None, username="amina-office", password="case-Sensitive-9"):
        token = token or ""
        person = person or self.person
        return accept_office_account_invitation(
            token=token,
            person=person,
            username=username,
            password=password,
            password_confirmation=password,
        )

    def test_active_appointment_creates_one_invited_office_account_and_queues_email(self):
        office_account, invitation, notification = self._create_invitation()

        self.assertEqual(office_account.appointment, self.appointment)
        self.assertEqual(office_account.account.account_type, Account.AccountType.OFFICE)
        self.assertEqual(office_account.account.status, Account.Status.INVITED)
        self.assertIsNone(office_account.account.username)
        self.assertFalse(AccountCredential.objects.filter(account=office_account.account).exists())
        self.assertEqual(invitation.office_account, office_account)
        self.assertEqual(notification.office_account_invitation, invitation)
        self.assertEqual(notification.recipient_email, self.person.email)
        self.assertEqual(notification.kind, EmailNotification.Kind.OFFICE_ACCOUNT_INVITATION)
        self.assertEqual(notification.status, EmailNotification.Status.QUEUED)
        self.assertEqual(notification.template_context, {})
        self.assertEqual(OfficeAccountInvitation.objects.count(), 1)
        self.assertTrue(
            AccountEvent.objects.filter(
                account=office_account.account,
                event_type=AccountEvent.EventType.ACCOUNT_INVITED,
            ).exists()
        )

    def test_repeated_provisioning_is_idempotent_and_does_not_duplicate_email(self):
        first = self._create_invitation()
        again = self._create_invitation()

        self.assertEqual(first[0].pk, again[0].pk)
        self.assertEqual(first[1].pk, again[1].pk)
        self.assertEqual(first[2].pk, again[2].pk)
        self.assertEqual(Account.objects.count(), 1)
        self.assertEqual(OfficeAccount.objects.count(), 1)
        self.assertEqual(EmailNotification.objects.filter(
            office_account_invitation=first[1]
        ).count(), 1)

    def test_approved_pending_appointment_is_invited_without_account_access(self):
        self.appointment.status = OfficeAppointment.Status.PENDING
        self.appointment.save(update_fields=["status"])

        office_account, invitation, notification = self._create_invitation()

        self.assertEqual(office_account.account.status, Account.Status.INVITED)
        self.assertIsNone(office_account.account.username)
        self.assertFalse(AccountCredential.objects.filter(account=office_account.account).exists())
        self.assertEqual(notification.status, EmailNotification.Status.QUEUED)
        self.assertEqual(invitation.office_account, office_account)

    def test_pending_appointment_without_approved_decision_cannot_be_invited(self):
        unauthorized_appointment = OfficeAppointment.objects.create(
            person=self.person,
            office=self.office,
            organizational_unit=self.parish,
            verification_review=self.review,
            starts_at=timezone.now() - timedelta(hours=1),
            status=OfficeAppointment.Status.PENDING,
        )

        with self.assertRaises(ValidationError):
            create_office_account_invitation(appointment=unauthorized_appointment)

        self.assertFalse(OfficeAccount.objects.filter(
            appointment=unauthorized_appointment
        ).exists())

    @override_settings(PUBLIC_BASE_URL="https://accounts.example.test")
    def test_outbox_rendering_issues_raw_token_without_persisting_it(self):
        office_account, invitation, notification = self._create_invitation()

        message = build_mime_message(notification=notification)
        plain_body = message.get_body(preferencelist=("plain",)).get_content()
        activation_url = next(
            line.strip() for line in plain_body.splitlines()
            if line.strip().startswith("https://accounts.example.test/")
        )
        raw_token = unquote(urlparse(activation_url).path.rstrip("/").split("/")[-1])
        invitation.refresh_from_db()

        self.assertTrue(invitation.token_hash)
        self.assertNotEqual(invitation.token_hash, raw_token)
        self.assertEqual(invitation.token_hash, hashlib.sha256(raw_token.encode()).hexdigest())
        notification.refresh_from_db()
        self.assertNotIn(raw_token, str(notification.template_context))
        self.assertIn(raw_token, plain_body)
        self.assertIn("Amina Member", plain_body)
        self.assertIn("Parish Test Office", plain_body)
        self.assertEqual(office_account.account.status, Account.Status.INVITED)

    def test_outbox_delivers_approved_pending_appointment_without_waiting(self):
        self.appointment.status = OfficeAppointment.Status.PENDING
        self.appointment.save(update_fields=["status"])
        _office_account, invitation, notification = self._create_invitation()

        self.assertEqual(
            _claim_next(
                timezone.now(),
                notification_ids=(notification.pk,),
            ),
            notification.pk,
        )
        notification.refresh_from_db()
        self.assertEqual(notification.status, EmailNotification.Status.PROCESSING)
        self._prepare(invitation)
        invitation.refresh_from_db()
        self.assertTrue(invitation.token_hash)

    def test_future_effective_date_does_not_expire_invitation_before_activation(self):
        future_start = timezone.now() + timedelta(days=14)
        self.appointment.status = OfficeAppointment.Status.PENDING
        self.appointment.starts_at = future_start
        self.appointment.save(update_fields=["status", "starts_at"])
        decision = self.appointment.diocesan_decision
        decision.effective_at = future_start
        decision.save(update_fields=["effective_at"])
        self.office.permission_config = {
            "capabilities": [REVIEW_CAPABILITY],
        }
        self.office.save(update_fields=["permission_config"])
        office_account, invitation, _notification = self._create_invitation()

        delivery = self._prepare(invitation)
        token = urlparse(delivery["activation_url"]).path.rstrip("/").split("/")[-1]
        invitation.refresh_from_db()
        self.assertGreaterEqual(
            invitation.expires_at,
            future_start + INVITATION_VALIDITY,
        )

        activated_office_account = self._accept(invitation, token=token)
        self.assertEqual(activated_office_account.pk, office_account.pk)
        activated_office_account.account.refresh_from_db()
        self.assertEqual(activated_office_account.account.status, Account.Status.ACTIVE)
        self.appointment.refresh_from_db()
        self.assertEqual(self.appointment.status, OfficeAppointment.Status.PENDING)

        with self.assertRaises(ValidationError):
            _require_office_capability(
                activated_office_account,
                REVIEW_CAPABILITY,
                self.parish,
            )

    def test_successful_acceptance_uses_member_credentials_and_keeps_appointment_history(self):
        office_account, invitation, _ = self._create_invitation()
        token = self._prepare(invitation)["activation_url"].rstrip("/").split("/")[-1]
        original_review_id = self.appointment.verification_review_id
        original_appointment_status = self.appointment.status

        activated = self._accept(invitation, token=token)
        account = Account.objects.get(pk=activated.account_id)
        credential = AccountCredential.objects.get(account=account)
        invitation.refresh_from_db()
        self.appointment.refresh_from_db()

        self.assertEqual(activated.pk, office_account.pk)
        self.assertEqual(account.username, "amina-office")
        self.assertEqual(account.status, Account.Status.ACTIVE)
        self.assertTrue(check_password("case-Sensitive-9", credential.password_hash))
        self.assertFalse(check_password("case-sensitive-9", credential.password_hash))
        self.assertIsNotNone(invitation.used_at)
        self.assertEqual(self.appointment.status, original_appointment_status)
        self.assertEqual(self.appointment.verification_review_id, original_review_id)
        self.assertTrue(
            AccountEvent.objects.filter(
                account=account,
                event_type=AccountEvent.EventType.ACCOUNT_ACTIVATED,
                actor_type=AccountEvent.ActorType.ACCOUNT_OWNER,
            ).exists()
        )

    @override_settings(PUBLIC_BASE_URL="https://accounts.example.test")
    def test_activation_view_accepts_valid_invitation_and_disables_token_response_caching(self):
        _office_account, invitation, _notification = self._create_invitation()
        token = self._prepare(invitation)["activation_url"].rstrip("/").split("/")[-1]
        client = Client()
        url = reverse(
            "account_system:accept_office_account_invitation",
            kwargs={"token": token},
        )

        response = client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(response["Referrer-Policy"], "no-referrer")
        response = client.post(url, {
            "username": "view-selected-name",
            "password": "secure-view-password-8",
            "password_confirmation": "secure-view-password-8",
        })

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Office Account activated")
        self.assertEqual(
            OfficeAccount.objects.get(appointment=self.appointment).account.status,
            Account.Status.ACTIVE,
        )

    def test_invalid_activation_view_response_does_not_disclose_account_details(self):
        response = Client().post(
            reverse(
                "account_system:accept_office_account_invitation",
                kwargs={"token": "not-a-valid-token"},
            ),
            {
                "username": "view-selected-name",
                "password": "secure-view-password-8",
                "password_confirmation": "secure-view-password-8",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "This invitation is invalid or no longer available.")
        self.assertNotContains(response, self.person.email)
        self.assertFalse(Account.objects.exists())

    def test_wrong_person_cannot_accept_invitation(self):
        _office_account, invitation, _ = self._create_invitation()
        token = self._prepare(invitation)["activation_url"].rstrip("/").split("/")[-1]
        wrong_person = PersonIdentity.objects.create(
            first_name="Other", last_name="Member",
            membership_type=PersonIdentity.MembershipType.DIRECT_DIOCESE,
            registered_diocese=self.diocese,
            email="other@example.test",
        )

        with self.assertRaises(ValidationError):
            self._accept(invitation, person=wrong_person, token=token)

        invitation.refresh_from_db()
        self.assertIsNone(invitation.used_at)

    def test_invalid_expired_revoked_and_reused_tokens_are_rejected(self):
        _office_account, invitation, _ = self._create_invitation()
        token = self._prepare(invitation)["activation_url"].rstrip("/").split("/")[-1]
        with self.assertRaises(ValidationError):
            self._accept(invitation, token="invalid-token")
        self.assertIs(self.resolve_fails(token="invalid-token"), True)

        OfficeAccountInvitation.objects.filter(pk=invitation.pk).update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )
        with self.assertRaises(ValidationError):
            self._accept(invitation, token=token)

        # Reissuing a link rotates the previous digest; only the newest link works.
        invitation.refresh_from_db()
        first_token = token
        invitation.expires_at = timezone.now() + INVITATION_VALIDITY
        invitation.save(update_fields=["expires_at"])
        second_token = self._prepare(invitation)["activation_url"].rstrip("/").split("/")[-1]
        with self.assertRaises(ValidationError):
            self._accept(invitation, token=first_token)

        revoke_office_account_invitation(invitation=invitation)
        with self.assertRaises(ValidationError):
            self._accept(invitation, token=second_token)

    def resolve_fails(self, *, token):
        with self.assertRaises(ValidationError):
            resolve_office_account_invitation(token=token)
        return True

    def test_successfully_used_token_cannot_be_reused(self):
        _office_account, invitation, _ = self._create_invitation()
        token = self._prepare(invitation)["activation_url"].rstrip("/").split("/")[-1]
        self._accept(invitation, token=token)

        with self.assertRaises(ValidationError):
            self._accept(invitation, token=token)

    def test_case_insensitive_username_collision_and_short_password_are_rejected(self):
        Account.objects.create(
            username="Amina-Office",
            account_type=Account.AccountType.PERSONAL,
            status=Account.Status.ACTIVE,
        )
        _office_account, invitation, _ = self._create_invitation()
        token = self._prepare(invitation)["activation_url"].rstrip("/").split("/")[-1]

        with self.assertRaises(ValidationError):
            self._accept(invitation, token=token, username="amina-office")
        with self.assertRaises(ValidationError):
            self._accept(invitation, token=token, username="new-name", password="short")

        invitation.refresh_from_db()
        self.assertIsNone(invitation.used_at)
        self.assertEqual(invitation.office_account.account.status, Account.Status.INVITED)

    def test_personal_account_remains_independent(self):
        personal = Account.objects.create(
            username="amina-personal",
            account_type=Account.AccountType.PERSONAL,
            status=Account.Status.ACTIVE,
        )
        personal_link = PersonalAccount.objects.create(
            person=self.person,
            account=personal,
        )
        office_account, invitation, _ = self._create_invitation()
        token = self._prepare(invitation)["activation_url"].rstrip("/").split("/")[-1]
        self._accept(invitation, token=token)

        personal.refresh_from_db()
        self.assertEqual(personal.status, Account.Status.ACTIVE)
        self.assertEqual(personal.username, "amina-personal")
        self.assertEqual(personal_link.account, personal)
        self.assertNotEqual(office_account.account, personal)

    def test_reappointment_receives_a_distinct_office_account_and_invitation(self):
        first_office_account, first_invitation, _ = self._create_invitation()
        starts_at = timezone.now() + timedelta(days=365)
        decision = DiocesanAppointmentDecision.objects.create(
            person=self.person,
            office=self.office,
            organizational_unit=self.parish,
            method=DiocesanAppointmentDecision.Method.APPOINTMENT,
            outcome=DiocesanAppointmentDecision.Outcome.APPROVED,
            decision_maker_type=(
                DiocesanAppointmentDecision.DecisionMakerType.SYSTEM_SUPERUSER
            ),
            bootstrap_actor_identifier="auth.User:1",
            bootstrap_actor_label="Test Superuser",
            decision_reason="Approved reappointment for test.",
            effective_at=starts_at,
        )
        second_appointment = OfficeAppointment.objects.create(
            person=self.person,
            office=self.office,
            organizational_unit=self.parish,
            verification_review=self.review,
            starts_at=starts_at,
            status=OfficeAppointment.Status.ACTIVE,
        )
        decision.appointment = second_appointment
        decision.save(update_fields=["appointment"])
        second_office_account, second_invitation, _ = (
            create_office_account_invitation(appointment=second_appointment)
        )

        self.assertNotEqual(first_office_account.pk, second_office_account.pk)
        self.assertNotEqual(first_office_account.account_id, second_office_account.account_id)
        self.assertNotEqual(first_invitation.pk, second_invitation.pk)
        self.assertEqual(first_invitation.office_account.appointment, self.appointment)
        self.assertEqual(second_invitation.office_account.appointment, second_appointment)

    def test_queue_failure_rolls_back_account_invitation_and_events(self):
        with patch(
            "apps.account_system.services.office_account_invitations._queue_invitation_email",
            side_effect=RuntimeError("outbox unavailable"),
        ):
            with self.assertRaises(RuntimeError):
                self._create_invitation()

        self.assertFalse(Account.objects.exists())
        self.assertFalse(OfficeAccount.objects.exists())
        self.assertFalse(OfficeAccountInvitation.objects.exists())
        self.assertFalse(AccountEvent.objects.exists())

    def test_explicit_resend_queues_a_new_outbox_message(self):
        _office_account, invitation, original = self._create_invitation()
        original.status = EmailNotification.Status.ACCEPTED
        original.save(update_fields=["status"])

        resent = resend_office_account_invitation(invitation=invitation)

        self.assertNotEqual(original.pk, resent.pk)
        self.assertEqual(resent.office_account_invitation, invitation)
        self.assertEqual(EmailNotification.objects.filter(
            office_account_invitation=invitation
        ).count(), 2)
