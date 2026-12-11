from email.message import EmailMessage
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.core.mail.backends.smtp import EmailBackend as SMTPEmailBackend
from django.test import SimpleTestCase, override_settings

from apps.notifications.services.gmail_smtp import (
    GmailSMTPConfigurationError,
    send_gmail_smtp_message,
)


@override_settings(
    GMAIL_SMTP_ENABLED=True,
    EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend",
    EMAIL_HOST="smtp.gmail.com",
    EMAIL_PORT=587,
    EMAIL_HOST_USER="sender@example.test",
    EMAIL_HOST_PASSWORD="test-only app password",
    EMAIL_USE_TLS=True,
    EMAIL_USE_SSL=False,
    EMAIL_TIMEOUT=15,
    DEFAULT_FROM_EMAIL="M.O.D. <sender@example.test>",
)
class GmailSMTPTests(SimpleTestCase):
    def setUp(self):
        self.backend = SMTPEmailBackend()
        self.smtp = Mock()
        self.backend.connection = self.smtp
        self.message = EmailMessage()
        self.message["From"] = "M.O.D. <sender@example.test>"
        self.message.set_content("Photo received")
        self.notification = SimpleNamespace(recipient_email="recipient@example.test")

    @patch("apps.notifications.services.gmail_smtp.build_mime_message")
    @patch("apps.notifications.services.gmail_smtp.get_connection")
    def test_uses_django_smtp_connection_and_standard_settings(
        self, get_connection, build_message
    ):
        get_connection.return_value = self.backend
        build_message.return_value = self.message
        self.smtp.sendmail.return_value = {}

        result = send_gmail_smtp_message(notification=self.notification)

        get_connection.assert_called_once_with(fail_silently=False)
        build_message.assert_called_once_with(
            notification=self.notification,
            attachments=(),
            sender="M.O.D. <sender@example.test>",
        )
        self.smtp.sendmail.assert_called_once_with(
            "sender@example.test",
            ["recipient@example.test"],
            self.message.as_bytes(),
        )
        self.assertEqual(result, "")

    @override_settings(EMAIL_HOST_USER="", EMAIL_HOST_PASSWORD="")
    @patch("apps.notifications.services.gmail_smtp.get_connection")
    def test_missing_standard_smtp_credentials_fail_before_connection(
        self, get_connection
    ):
        with self.assertRaises(GmailSMTPConfigurationError):
            send_gmail_smtp_message(notification=self.notification)

        get_connection.assert_not_called()

    @override_settings(GMAIL_SMTP_ENABLED=False)
    @patch("apps.notifications.services.gmail_smtp.get_connection")
    def test_fallback_must_be_explicitly_enabled(self, get_connection):
        with self.assertRaises(GmailSMTPConfigurationError):
            send_gmail_smtp_message(notification=self.notification)

        get_connection.assert_not_called()

    @override_settings(
        EMAIL_USE_TLS=True,
        EMAIL_USE_SSL=True,
    )
    @patch("apps.notifications.services.gmail_smtp.get_connection")
    def test_conflicting_tls_and_ssl_configuration_is_rejected(self, get_connection):
        with self.assertRaises(GmailSMTPConfigurationError):
            send_gmail_smtp_message(notification=self.notification)

        get_connection.assert_not_called()
