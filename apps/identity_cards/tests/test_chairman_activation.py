from datetime import timedelta
import re
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.conf import settings
from django.core.exceptions import ValidationError
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import OfficeAssignment
from apps.identity_cards.models import (
    ChairmanActivation,
    ChairmanActivationAuditEvent,
    MembershipIdentity,
    OfficeAppointment,
    ReservedOffice,
)
from apps.identity_cards.services.chairman_activation import (
    accept_chairman_activation,
    activation_token_for,
    activation_state,
    chairman_activation_email_context,
    issue_chairman_activation,
    retry_chairman_activation_email,
    token_digest,
    _activation_base_url,
)
from apps.members.models import Member, MemberAccount, MemberProfile
from apps.notifications.models import (
    EmailNotification,
    SMSNotification,
    WhatsAppNotification,
)
from apps.notifications.services.gmail_api import (
    GmailConfigurationError,
    GmailQuotaError,
    GmailRecipientError,
    build_mime_message,
)
from apps.notifications.services.whatsapp_consent import WHATSAPP_CONSENT_VERSION
from apps.organizations.models import Diocese, Deanery, Parish
from apps.verification.models import MembershipApplication
from config.settings import production as production_settings


User = get_user_model()
CSRF_TEST_MIDDLEWARE = tuple(
    "apps.core.middleware.SafeCsrfViewMiddleware"
    if middleware == "django.middleware.csrf.CsrfViewMiddleware"
    else middleware
    for middleware in settings.MIDDLEWARE
)


@override_settings(
    PUBLIC_BASE_URL="https://modnsukkadiocese.vercel.app/",
    GMAIL_API_ENABLED=True,
)
class ChairmanActivationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.diocese = Diocese.objects.get(code="036")
        cls.deanery = Deanery.objects.create(
            name="Chairman Activation Deanery", code="CA901", diocese=cls.diocese
        )
        cls.parish = Parish.objects.create(
            name="Chairman Activation Parish", code="CA901", deanery=cls.deanery
        )
        cls.member = Member.objects.create(
            first_name="Gerard",
            middle_name="Ugwu",
            last_name="Onyedikachi",
            parish=cls.parish,
            status=Member.Status.ACTIVE,
        )
        cls.identity = MembershipIdentity.objects.create(
            member=cls.member,
            official_membership_id="MOD036/001/001/000001",
            uniform_id="CA0001",
        )
        cls.application = MembershipApplication.objects.create(
            member=cls.member,
            stage=MembershipApplication.Stage.APPROVED,
            email="gerard@example.test",
            phone_number="",
        )
        cls.office = ReservedOffice.objects.get(
            diocese=cls.diocese,
            official_identifier="MODCOMMANDER/036/000001",
        )

    def setUp(self):
        self.admin = User.objects.create_superuser(
            username="activation-admin", email="admin@example.test", password="Admin-password-901!"
        )
        self.gmail_send = patch(
            "apps.notifications.services.email_outbox.send_gmail_message",
            return_value="gmail-accepted-message-id",
        )
        self.gmail_mock = self.gmail_send.start()
        self.addCleanup(self.gmail_send.stop)
        self.appointment = OfficeAppointment.objects.create(
            reserved_office=self.office,
            member=self.member,
            appointed_by=self.admin,
        )

    def issue(self):
        with self.captureOnCommitCallbacks(execute=True):
            result = issue_chairman_activation(
                appointment_id=self.appointment.pk,
                actor=self.admin,
            )
        result[0].refresh_from_db()
        return result

    def token_for(self, activation):
        return activation_token_for(activation)

    def test_issue_creates_inactive_linked_account_and_single_use_token(self):
        activation, user = self.issue()

        self.assertFalse(user.is_active)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertEqual(MemberAccount.objects.get(member=self.member).user, user)
        activation.refresh_from_db()
        self.assertEqual(activation.expires_at - activation.notification_sent_at, timedelta(hours=48))
        token = self.token_for(activation)
        self.assertNotEqual(token, activation.token_hash)
        self.assertEqual(EmailNotification.objects.get().status, EmailNotification.Status.ACCEPTED)
        self.assertEqual(activation.deliveries.get(channel="email").status, "accepted")
        self.assertEqual(self.member.membership_identity.official_membership_id, "MOD036/001/001/000001")
        self.assertEqual(activation_state(token), activation)

    @override_settings(PUBLIC_BASE_URL="", DEBUG=False)
    def test_missing_public_base_url_prevents_account_creation(self):
        with self.assertRaisesMessage(
            ValidationError,
            "Set PUBLIC_BASE_URL to the site's absolute HTTPS origin",
        ):
            self.issue()

        self.assertFalse(MemberAccount.objects.filter(member=self.member).exists())
        self.assertFalse(ChairmanActivation.objects.filter(appointment=self.appointment).exists())

    @override_settings(PUBLIC_BASE_URL="http://localhost:8001/", DEBUG=True)
    def test_local_development_base_url_is_allowed(self):
        self.assertEqual(_activation_base_url(), "http://localhost:8001")

    @override_settings(PUBLIC_BASE_URL="http://modnsukkadiocese.vercel.app", DEBUG=False)
    def test_production_http_public_base_url_is_rejected(self):
        with self.assertRaisesMessage(
            ValidationError,
            "Production PUBLIC_BASE_URL must use HTTPS",
        ):
            self.issue()

    @override_settings(PUBLIC_BASE_URL="https://modnsukkadiocese.vercel.app/preview", DEBUG=False)
    def test_public_base_url_with_path_is_rejected(self):
        with self.assertRaisesMessage(
            ValidationError,
            "PUBLIC_BASE_URL must contain only the site's origin",
        ):
            self.issue()

    def test_production_public_base_url_and_rendered_activation_link_are_canonical(self):
        activation, _user = self.issue()
        token = self.token_for(activation)
        context = chairman_activation_email_context(activation)
        notification = EmailNotification.objects.get(chairman_activation=activation)

        self.assertEqual(_activation_base_url(), "https://modnsukkadiocese.vercel.app")
        self.assertTrue(context["activation_url"].startswith(
            "https://modnsukkadiocese.vercel.app/"
        ))
        self.assertTrue(context["activation_url"].endswith(token + "/"))
        self.assertNotIn(token, str(notification.template_context))

        with patch(
            "apps.notifications.services.gmail_api._branding_image",
            return_value=(b"image", "image/png", "logo.png"),
        ):
            rendered_message = build_mime_message(notification=notification)
        plain_body = rendered_message.get_body(preferencelist=("plain",)).get_content()
        self.assertIn(context["activation_url"], plain_body)
        self.assertIn("official Diocesan Commander account", plain_body)

    def test_existing_linked_user_is_reused_without_duplicate_account(self):
        user = User.objects.create_user(username="gerard-existing", password="Existing-password-901!")
        MemberAccount.objects.create(user=user, member=self.member, linked_by=self.admin)

        _activation, returned_user = self.issue()

        self.assertEqual(returned_user, user)
        self.assertEqual(MemberAccount.objects.filter(member=self.member).count(), 1)
        self.assertEqual(User.objects.filter(member_account__member=self.member).count(), 1)

    def test_activation_sets_credentials_and_consumes_token(self):
        activation, user = self.issue()
        raw_token = self.token_for(activation)

        accepted = accept_chairman_activation(
            raw_token=raw_token,
            username="gerard-chairman",
            password="A-strong-chairman-password-901!",
            actor_ip="127.0.0.1",
        )

        user.refresh_from_db()
        self.assertEqual(accepted, activation)
        self.assertTrue(user.is_active)
        self.assertTrue(user.check_password("A-strong-chairman-password-901!"))
        self.assertTrue(
            OfficeAssignment.objects.filter(
                user=user,
                role=OfficeAssignment.Role.DIOCESE_ADMIN,
                diocese=self.diocese,
                is_active=True,
            ).exists()
        )
        self.assertIsNotNone(accepted.accepted_at)
        self.assertIsNone(activation_state(raw_token))
        self.assertEqual(self.member.membership_identity.official_membership_id, "MOD036/001/001/000001")
        with self.assertRaises(ValidationError):
            accept_chairman_activation(
                raw_token=raw_token,
                username="gerard-chairman",
                password="A-strong-chairman-password-901!",
            )

    def test_transition_starts_on_first_dashboard_login_and_does_not_restart(self):
        activation, user = self.issue()
        accept_chairman_activation(
            raw_token=self.token_for(activation),
            username="gerard-chairman",
            password="A-strong-chairman-password-901!",
        )
        user.refresh_from_db()
        activation.refresh_from_db()
        self.assertIsNone(activation.first_dashboard_login_at)
        self.assertIsNone(activation.transition_ends_at)

        self.client.force_login(user)
        url = reverse("chairman:dashboard")
        self.assertEqual(self.client.get(url).status_code, 200)
        activation.refresh_from_db()
        first_login = activation.first_dashboard_login_at
        self.assertIsNotNone(first_login)
        self.assertEqual(activation.transition_ends_at, first_login + timedelta(hours=72))
        self.assertEqual(activation.transition_tasks.count(), 4)

        self.assertEqual(self.client.get(url).status_code, 200)
        activation.refresh_from_db()
        self.assertEqual(activation.first_dashboard_login_at, first_login)
        self.assertEqual(
            activation.audit_events.filter(
                action=ChairmanActivationAuditEvent.Action.TRANSITION_STARTED
            ).count(),
            1,
        )

    @override_settings(SENDAR_ENABLED=True)
    def test_sms_queue_does_not_store_activation_token(self):
        self.application.phone_number = "08012345678"
        self.application.save(update_fields=("phone_number",))

        activation, _user = self.issue()

        sms = SMSNotification.objects.get()
        self.assertEqual(sms.status, SMSNotification.Status.QUEUED)
        self.assertEqual(activation.expires_at - activation.notification_sent_at, timedelta(hours=48))
        self.assertNotIn("/activate/", sms.message)
        self.assertIsNotNone(activation_state(self.token_for(activation)))
        self.assertEqual(activation.deliveries.get(channel="email").status, "accepted")
        self.assertEqual(activation.deliveries.get(channel="whatsapp").status, "unavailable")

    @override_settings(SENDAR_ENABLED=True)
    def test_whatsapp_queue_requires_matching_current_consent(self):
        phone = "08012345678"
        self.application.phone_number = phone
        self.application.save(update_fields=("phone_number",))
        profile = MemberProfile.objects.create(
            member=self.member,
            phone_number=phone,
            whatsapp_opted_in_at=timezone.now(),
            whatsapp_consent_phone="+2348012345678",
            whatsapp_consent_version=WHATSAPP_CONSENT_VERSION,
        )

        activation, _user = self.issue()

        whatsapp = WhatsAppNotification.objects.get()
        self.assertEqual(whatsapp.status, WhatsAppNotification.Status.QUEUED)
        self.assertEqual(whatsapp.recipient_phone, profile.whatsapp_consent_phone)
        self.assertEqual(activation.deliveries.get(channel="whatsapp").status, "queued")
        self.assertEqual(activation.expires_at - activation.notification_sent_at, timedelta(hours=48))

    @override_settings(SENDAR_ENABLED=True)
    def test_email_failure_does_not_prevent_sms_queue(self):
        self.application.phone_number = "08012345678"
        self.application.save(update_fields=("phone_number",))
        with patch(
            "apps.notifications.services.email_outbox.send_gmail_message",
            side_effect=GmailConfigurationError("Gmail OAuth environment is invalid."),
        ):
            activation, _user = self.issue()

        self.assertEqual(SMSNotification.objects.count(), 1)
        self.assertEqual(activation.deliveries.get(channel="email").status, "failed")
        self.assertEqual(activation.deliveries.get(channel="sms").status, "queued")
        self.assertIsNone(activation.notification_sent_at)

    def test_oauth_failure_is_recorded_without_logging_the_activation_token(self):
        self.gmail_mock.side_effect = GmailConfigurationError(
            "Gmail OAuth environment is invalid."
        )
        with self.assertLogs("apps.notifications.services.email_outbox", level="WARNING") as logs:
            activation, _user = self.issue()

        notification = EmailNotification.objects.get(chairman_activation=activation)
        self.assertEqual(notification.status, EmailNotification.Status.FAILED)
        self.assertIn("Gmail OAuth environment is invalid.", notification.last_error)
        self.assertIn("Gmail SMTP fallback is disabled", notification.last_error)
        self.assertEqual(activation.deliveries.get(channel="email").status, "failed")
        self.assertIsNone(activation.notification_sent_at)
        self.assertNotIn(self.token_for(activation), "\n".join(logs.output))

    def test_temporary_gmail_failure_is_retryable(self):
        self.gmail_mock.side_effect = GmailQuotaError(
            "Gmail quota was reached.", retryable=True
        )

        activation, _user = self.issue()

        notification = EmailNotification.objects.get(chairman_activation=activation)
        self.assertEqual(notification.status, EmailNotification.Status.QUEUED)
        self.assertGreater(notification.next_attempt_at, timezone.now())
        self.assertEqual(notification.attempt_count, 1)
        self.assertEqual(activation.deliveries.get(channel="email").status, "queued")
        self.assertIsNone(activation.notification_sent_at)

    def test_permanent_failure_retry_reuses_activation_and_token(self):
        self.gmail_mock.side_effect = GmailRecipientError("Gmail rejected the recipient.")
        activation, _user = self.issue()
        token = self.token_for(activation)
        self.assertEqual(
            EmailNotification.objects.get(chairman_activation=activation).status,
            EmailNotification.Status.FAILED,
        )

        self.gmail_mock.side_effect = None
        self.gmail_mock.return_value = "gmail-accepted-on-retry"
        with self.captureOnCommitCallbacks(execute=True):
            retry_chairman_activation_email(
                appointment_id=self.appointment.pk,
                activation_id=activation.pk,
                actor=self.admin,
            )
        activation.refresh_from_db()
        notification = EmailNotification.objects.get(chairman_activation=activation)

        self.assertEqual(ChairmanActivation.objects.filter(appointment=self.appointment).count(), 1)
        self.assertEqual(MemberAccount.objects.filter(member=self.member).count(), 1)
        self.assertEqual(activation.token_hash, token_digest(token))
        self.assertEqual(notification.status, EmailNotification.Status.ACCEPTED)
        self.assertEqual(notification.attempt_count, 2)
        self.assertIsNotNone(activation.notification_sent_at)
        self.assertEqual(
            activation.audit_events.filter(
                action=ChairmanActivationAuditEvent.Action.NOTIFICATION_RETRIED
            ).count(),
            1,
        )

    def test_invalid_token_is_rejected(self):
        with self.assertRaises(ValidationError):
            accept_chairman_activation(
                raw_token="not-a-valid-token",
                username="gerard-chairman",
                password="A-strong-chairman-password-901!",
            )

    def test_expired_token_is_rejected(self):
        activation, _user = self.issue()
        raw_token = self.token_for(activation)
        activation.expires_at = activation.notification_sent_at - timedelta(seconds=1)
        activation.save(update_fields=("expires_at",))

        self.assertIsNone(activation_state(raw_token))
        with self.assertRaises(ValidationError):
            accept_chairman_activation(
                raw_token=raw_token,
                username="gerard-chairman",
                password="A-strong-chairman-password-901!",
            )

    def test_ended_appointment_cannot_be_activated(self):
        _activation, _user = self.issue()
        raw_token = self.token_for(_activation)
        self.appointment.ended_at = timezone.now()
        self.appointment.save(update_fields=("ended_at",))

        self.assertIsNone(activation_state(raw_token))
        with self.assertRaises(ValidationError):
            accept_chairman_activation(
                raw_token=raw_token,
                username="gerard-chairman",
                password="A-strong-chairman-password-901!",
            )

    @override_settings(
        SENDAR_ENABLED=False,
        GMAIL_API_ENABLED=False,
        GMAIL_SMTP_ENABLED=False,
    )
    def test_unavailable_email_and_disabled_sms_do_not_make_link_redeemable(self):
        self.gmail_mock.side_effect = GmailConfigurationError(
            "Gmail OAuth credentials are unavailable."
        )
        activation, user = self.issue()

        self.assertFalse(user.is_active)
        self.assertIsNone(activation.notification_sent_at)
        self.assertIsNone(activation.expires_at)
        self.assertIsNone(activation_state("unknown-token"))
        self.assertIsNone(activation_state(self.token_for(activation)))
        self.assertEqual(activation.deliveries.get(channel="email").status, "failed")
        notification = EmailNotification.objects.get(chairman_activation=activation)
        self.assertNotIn(self.token_for(activation), str(notification.template_context))
        self.assertEqual(
            set(activation.deliveries.exclude(channel="email").values_list("status", flat=True)),
            {"unavailable"},
        )

    def test_activation_admin_reissue_does_not_create_another_appointment(self):
        self.client.force_login(self.admin)
        url = reverse("chairman_activation_admin")

        response = self.client.post(url, {"action": "issue_or_resend"})

        self.assertRedirects(response, url)
        self.assertEqual(OfficeAppointment.objects.count(), 1)
        self.assertEqual(ChairmanActivation.objects.filter(appointment=self.appointment).count(), 1)

    def test_reissuing_existing_link_does_not_duplicate_activation_or_appointment(self):
        first_activation, _user = self.issue()

        second_activation, _user = self.issue()

        self.assertEqual(first_activation.pk, second_activation.pk)
        self.assertIsNotNone(activation_state(self.token_for(first_activation)))
        self.assertEqual(OfficeAppointment.objects.count(), 1)

    def test_activation_page_requires_explicit_appointment_acceptance(self):
        self.issue()
        activation = ChairmanActivation.objects.get(appointment=self.appointment)
        token = self.token_for(activation)
        response = self.client.post(
            reverse("chairman_activation:activate", kwargs={"token": token}),
            {
                "username": "gerard-chairman",
                "password1": "A-strong-chairman-password-901!",
                "password2": "A-strong-chairman-password-901!",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.get(member_account__member=self.member).is_active)

    def _production_csrf_client(self):
        return Client(enforce_csrf_checks=True)

    def test_production_csrf_and_redirect_settings_do_not_trust_forwarded_scheme(self):
        self.assertFalse(hasattr(production_settings, "SECURE_PROXY_SSL_HEADER"))
        self.assertFalse(production_settings.SECURE_SSL_REDIRECT)
        self.assertEqual(
            production_settings.CSRF_TRUSTED_ORIGINS,
            ["https://modnsukkadiocese.vercel.app"],
        )
        self.assertTrue(production_settings.CSRF_COOKIE_SECURE)
        self.assertTrue(production_settings.SESSION_COOKIE_SECURE)

    def _production_activation_request(
        self, client, method, url, data=None, *, forwarded_proto="http"
    ):
        request = getattr(client, method)
        return request(
            url,
            data or {},
            HTTP_HOST="modnsukkadiocese.vercel.app",
            HTTP_ORIGIN="https://modnsukkadiocese.vercel.app",
            HTTP_X_FORWARDED_PROTO=forwarded_proto,
        )

    @override_settings(
        MIDDLEWARE=CSRF_TEST_MIDDLEWARE,
        SECURE_PROXY_SSL_HEADER=None,
        SECURE_SSL_REDIRECT=False,
        CSRF_COOKIE_SECURE=True,
        SESSION_COOKIE_SECURE=True,
        ALLOWED_HOSTS=["modnsukkadiocese.vercel.app", "testserver"],
        CSRF_TRUSTED_ORIGINS=["https://modnsukkadiocese.vercel.app"],
    )
    def test_activation_get_renders_same_origin_form_with_csrf_token(self):
        activation, _user = self.issue()
        token = self.token_for(activation)
        client = self._production_csrf_client()

        response = self._production_activation_request(
            client,
            "get",
            reverse("chairman_activation:activate", kwargs={"token": token}),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'method="post"')
        self.assertRegex(
            response.content.decode(),
            r'name="csrfmiddlewaretoken" value="[^"]+"',
        )
        self.assertIn("csrftoken", client.cookies)
        self.assertTrue(client.cookies["csrftoken"]["secure"])

    @override_settings(
        MIDDLEWARE=CSRF_TEST_MIDDLEWARE,
        SECURE_PROXY_SSL_HEADER=None,
        SECURE_SSL_REDIRECT=False,
        CSRF_COOKIE_SECURE=True,
        SESSION_COOKIE_SECURE=True,
        ALLOWED_HOSTS=["modnsukkadiocese.vercel.app", "testserver"],
        CSRF_TRUSTED_ORIGINS=["https://modnsukkadiocese.vercel.app"],
    )
    def test_csrf_rejected_posts_do_not_consume_activation_token(self):
        activation, user = self.issue()
        token = self.token_for(activation)
        url = reverse("chairman_activation:activate", kwargs={"token": token})
        client = self._production_csrf_client()
        get_response = self._production_activation_request(client, "get", url)
        valid_csrf_token = re.search(
            r'name="csrfmiddlewaretoken" value="([^"]+)"',
            get_response.content.decode(),
        ).group(1)

        payload = {
            "username": "gerard-chairman",
            "password1": "A-strong-chairman-password-901!",
            "password2": "A-strong-chairman-password-901!",
            "accept_appointment": "on",
        }
        with self.assertLogs("django.security.csrf", level="WARNING") as logs:
            missing_token = self._production_activation_request(
                client, "post", url, payload, forwarded_proto="https"
            )
        self.assertEqual(missing_token.status_code, 403)
        self.assertNotIn(token, "\n".join(logs.output))
        self.assertIn("category=token_missing", "\n".join(logs.output))
        self.assertIn("secure=False forwarded_proto=https", "\n".join(logs.output))
        self.assertIsNotNone(activation_state(token))

        invalid_payload = {**payload, "csrfmiddlewaretoken": "invalid-token"}
        with self.assertLogs("django.security.csrf", level="WARNING") as logs:
            invalid_token = self._production_activation_request(
                client, "post", url, invalid_payload
            )
        self.assertEqual(invalid_token.status_code, 403)
        self.assertNotIn(token, "\n".join(logs.output))
        self.assertNotIn("invalid-token", "\n".join(logs.output))
        self.assertIsNotNone(activation_state(token))

        valid_payload = {
            **payload,
            "csrfmiddlewaretoken": valid_csrf_token,
        }
        accepted = self._production_activation_request(
            client, "post", url, valid_payload
        )
        self.assertEqual(accepted.status_code, 302)
        self.assertIsNone(activation_state(token))
        user.refresh_from_db()
        self.assertTrue(user.is_active)

    @override_settings(
        MIDDLEWARE=CSRF_TEST_MIDDLEWARE,
        SECURE_PROXY_SSL_HEADER=None,
        SECURE_SSL_REDIRECT=False,
        CSRF_COOKIE_SECURE=True,
        SESSION_COOKIE_SECURE=True,
        ALLOWED_HOSTS=["modnsukkadiocese.vercel.app", "testserver"],
        CSRF_TRUSTED_ORIGINS=["https://modnsukkadiocese.vercel.app"],
    )
    def test_https_origin_activates_once_without_trusting_forwarded_proto(self):
        activation, user = self.issue()
        token = self.token_for(activation)
        url = reverse("chairman_activation:activate", kwargs={"token": token})
        client = self._production_csrf_client()
        get_response = self._production_activation_request(client, "get", url)
        csrf_token = re.search(
            r'name="csrfmiddlewaretoken" value="([^"]+)"',
            get_response.content.decode(),
        ).group(1)
        payload = {
            "username": "gerard-chairman",
            "password1": "A-strong-chairman-password-901!",
            "password2": "A-strong-chairman-password-901!",
            "accept_appointment": "on",
            "csrfmiddlewaretoken": csrf_token,
        }

        response = self._production_activation_request(
            client, "post", url, payload
        )

        self.assertRedirects(response, reverse("accounts:login"), fetch_redirect_response=False)
        activation.refresh_from_db()
        user.refresh_from_db()
        self.assertTrue(user.is_active)
        self.assertIsNotNone(activation.accepted_at)
        self.assertIsNone(activation_state(token))
        self.assertEqual(MemberAccount.objects.filter(member=self.member).count(), 1)
        self.assertEqual(OfficeAppointment.objects.filter(member=self.member).count(), 1)

        accepted_at = activation.accepted_at
        replay = self._production_activation_request(client, "post", url, payload)
        activation.refresh_from_db()
        self.assertEqual(replay.status_code, 200)
        self.assertIsNone(activation_state(token))
        self.assertEqual(activation.accepted_at, accepted_at)
        self.assertEqual(MemberAccount.objects.filter(member=self.member).count(), 1)
        self.assertEqual(OfficeAppointment.objects.filter(member=self.member).count(), 1)
