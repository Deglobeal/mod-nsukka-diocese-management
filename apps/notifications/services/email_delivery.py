"""Primary Gmail API delivery with safe, narrowly scoped SMTP fallback."""

from dataclasses import dataclass

from apps.notifications.services.gmail_api import (
    EmailDeliveryOutcomeUnknownError,
    GmailAuthenticationError,
    GmailConfigurationError,
    GmailOutcomeUnknownError,
    GmailSendError,
    send_gmail_message,
)
from apps.notifications.services.gmail_smtp import send_gmail_smtp_message


@dataclass(frozen=True)
class EmailDeliveryResult:
    provider: str
    provider_message_id: str = ""
    safe_error: str = ""


class EmailDeliveryFailure(GmailSendError):
    """Both configured transports failed with known safe outcomes."""


def _combined_error(api_error, smtp_error):
    return (
        f"Gmail API: {api_error.safe_message} "
        f"Gmail SMTP: {smtp_error.safe_message}"
    )[:500]


def send_email_notification(
    *, notification, attachments=(), api_sender=None, smtp_sender=None,
):
    """Use Gmail API first and SMTP only after a definite API auth/config error."""
    api_sender = api_sender or send_gmail_message
    smtp_sender = smtp_sender or send_gmail_smtp_message
    try:
        message_id = api_sender(
            notification=notification,
            attachments=attachments,
        )
        return EmailDeliveryResult(
            provider="gmail_api",
            provider_message_id=message_id,
        )
    except (GmailConfigurationError, GmailAuthenticationError) as api_error:
        try:
            smtp_sender(
                notification=notification,
                attachments=attachments,
            )
        except EmailDeliveryOutcomeUnknownError as smtp_error:
            raise EmailDeliveryOutcomeUnknownError(
                _combined_error(api_error, smtp_error)
            ) from smtp_error
        except GmailSendError as smtp_error:
            raise EmailDeliveryFailure(
                _combined_error(api_error, smtp_error),
                retryable=smtp_error.retryable,
            ) from smtp_error

        return EmailDeliveryResult(
            provider="gmail_smtp",
            safe_error=f"Gmail API: {api_error.safe_message}"[:500],
        )
    except GmailOutcomeUnknownError:
        # API submission may have succeeded; never risk a duplicate via SMTP.
        raise
