from types import SimpleNamespace
from unittest.mock import Mock

from django.test import SimpleTestCase

from apps.notifications.services.email_delivery import (
    EmailDeliveryFailure,
    send_email_notification,
)
from apps.notifications.services.gmail_api import (
    EmailDeliveryOutcomeUnknownError,
    GmailAuthenticationError,
    GmailConfigurationError,
    GmailOutcomeUnknownError,
    GmailRecipientError,
)
from apps.notifications.services.gmail_smtp import GmailSMTPTransientError


class EmailDeliveryServiceTests(SimpleTestCase):
    def setUp(self):
        self.notification = SimpleNamespace(recipient_email="recipient@example.test")
        self.smtp_sender = Mock(return_value="")

    def test_api_success_does_not_attempt_smtp(self):
        api_sender = Mock(return_value="api-message-id")

        result = send_email_notification(
            notification=self.notification,
            api_sender=api_sender,
            smtp_sender=self.smtp_sender,
        )

        self.assertEqual(result.provider, "gmail_api")
        self.assertEqual(result.provider_message_id, "api-message-id")
        self.assertEqual(result.safe_error, "")
        self.smtp_sender.assert_not_called()

    def test_oauth_failure_uses_smtp_and_retains_safe_api_reason(self):
        api_sender = Mock(
            side_effect=GmailAuthenticationError("Gmail OAuth refresh failed safely.")
        )

        result = send_email_notification(
            notification=self.notification,
            api_sender=api_sender,
            smtp_sender=self.smtp_sender,
        )

        self.assertEqual(result.provider, "gmail_smtp")
        self.assertEqual(result.safe_error, "Gmail API: Gmail OAuth refresh failed safely.")
        self.smtp_sender.assert_called_once()

    def test_missing_api_credentials_uses_smtp(self):
        result = send_email_notification(
            notification=self.notification,
            api_sender=Mock(
                side_effect=GmailConfigurationError("API credentials unavailable.")
            ),
            smtp_sender=self.smtp_sender,
        )

        self.assertEqual(result.provider, "gmail_smtp")
        self.smtp_sender.assert_called_once()

    def test_both_provider_failures_keep_both_safe_errors_and_retry_classification(self):
        with self.assertRaises(EmailDeliveryFailure) as raised:
            send_email_notification(
                notification=self.notification,
                api_sender=Mock(
                    side_effect=GmailAuthenticationError("API auth failed safely.")
                ),
                smtp_sender=Mock(
                    side_effect=GmailSMTPTransientError(
                        "SMTP connection failed before submission.", retryable=True
                    )
                ),
            )

        self.assertTrue(raised.exception.retryable)
        self.assertIn("API auth failed safely.", raised.exception.safe_message)
        self.assertIn("SMTP connection failed", raised.exception.safe_message)

    def test_ambiguous_api_result_does_not_attempt_smtp(self):
        smtp_sender = Mock()
        with self.assertRaises(GmailOutcomeUnknownError):
            send_email_notification(
                notification=self.notification,
                api_sender=Mock(
                    side_effect=GmailOutcomeUnknownError("API result is unknown.")
                ),
                smtp_sender=smtp_sender,
            )
        smtp_sender.assert_not_called()

    def test_recipient_rejection_does_not_attempt_smtp(self):
        smtp_sender = Mock()
        with self.assertRaises(GmailRecipientError):
            send_email_notification(
                notification=self.notification,
                api_sender=Mock(
                    side_effect=GmailRecipientError("Recipient was rejected.")
                ),
                smtp_sender=smtp_sender,
            )
        smtp_sender.assert_not_called()

    def test_smtp_ambiguous_result_requires_review(self):
        with self.assertRaises(EmailDeliveryOutcomeUnknownError) as raised:
            send_email_notification(
                notification=self.notification,
                api_sender=Mock(
                    side_effect=GmailConfigurationError("API config failed safely.")
                ),
                smtp_sender=Mock(
                    side_effect=EmailDeliveryOutcomeUnknownError(
                        "SMTP outcome is unknown."
                    )
                ),
            )
        self.assertIn("API config failed safely.", raised.exception.safe_message)
        self.assertIn("SMTP outcome is unknown.", raised.exception.safe_message)
