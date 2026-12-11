"""Django SMTP fallback used only after a definite Gmail API auth/config error."""

import smtplib
from email.utils import parseaddr

from django.conf import settings
from django.core.mail import get_connection
from django.core.mail.backends.smtp import EmailBackend as SMTPEmailBackend

from apps.notifications.services.gmail_api import (
    EmailDeliveryOutcomeUnknownError,
    GmailSendError,
    build_mime_message,
)


class GmailSMTPConfigurationError(GmailSendError):
    pass


class GmailSMTPAuthenticationError(GmailSendError):
    pass


class GmailSMTPRecipientError(GmailSendError):
    pass


class GmailSMTPTransientError(GmailSendError):
    pass


class GmailSMTPOutcomeUnknownError(EmailDeliveryOutcomeUnknownError):
    pass


def send_gmail_smtp_message(*, notification, attachments=()):
    """Send through Django's configured SMTP backend without exposing secrets."""
    if not getattr(settings, "GMAIL_SMTP_ENABLED", False):
        raise GmailSMTPConfigurationError("Gmail SMTP fallback is disabled.")

    username = (getattr(settings, "EMAIL_HOST_USER", "") or "").strip()
    password = getattr(settings, "EMAIL_HOST_PASSWORD", "") or ""
    host = (getattr(settings, "EMAIL_HOST", "") or "").strip()
    if not username or not password:
        raise GmailSMTPConfigurationError(
            "SMTP fallback requires EMAIL_HOST_USER and EMAIL_HOST_PASSWORD."
        )
    if not host:
        raise GmailSMTPConfigurationError("SMTP fallback requires EMAIL_HOST.")
    if getattr(settings, "EMAIL_USE_TLS", False) and getattr(
        settings, "EMAIL_USE_SSL", False
    ):
        raise GmailSMTPConfigurationError(
            "SMTP fallback cannot use TLS and SSL at the same time."
        )

    connection = None
    submission_started = False
    try:
        connection = get_connection(fail_silently=False)
        if not isinstance(connection, SMTPEmailBackend):
            raise GmailSMTPConfigurationError(
                "SMTP fallback requires Django's SMTP email backend."
            )
        connection.open()
        message = build_mime_message(
            notification=notification,
            attachments=attachments,
            sender=(getattr(settings, "DEFAULT_FROM_EMAIL", "") or "").strip()
            or username,
        )

        # Call the Django backend's established SMTP connection with the
        # existing MIME message, retaining inline images and attachments.
        submission_started = True
        refused = connection.connection.sendmail(
            parseaddr(message["From"])[1] or username,
            [notification.recipient_email],
            message.as_bytes(),
        )
        if refused:
            raise GmailSMTPRecipientError("SMTP rejected the recipient.")
        return ""
    except GmailSendError:
        raise
    except smtplib.SMTPAuthenticationError as exc:
        raise GmailSMTPAuthenticationError("SMTP authentication failed.") from exc
    except smtplib.SMTPRecipientsRefused as exc:
        raise GmailSMTPRecipientError("SMTP rejected the recipient.") from exc
    except smtplib.SMTPResponseException as exc:
        retryable = 400 <= int(exc.smtp_code) < 500
        raise GmailSendError("SMTP rejected the message.", retryable=retryable) from exc
    except (TimeoutError, OSError, smtplib.SMTPServerDisconnected) as exc:
        if submission_started:
            raise GmailSMTPOutcomeUnknownError(
                "SMTP send outcome is unknown; review before retrying."
            ) from exc
        raise GmailSMTPTransientError(
            "SMTP connection failed before message submission.", retryable=True
        ) from exc
    except smtplib.SMTPException as exc:
        if submission_started:
            raise GmailSMTPOutcomeUnknownError(
                "SMTP send outcome is unknown; review before retrying."
            ) from exc
        raise GmailSMTPConfigurationError(
            "Django SMTP could not establish a secure authenticated connection."
        ) from exc
    finally:
        if connection is not None:
            try:
                connection.close()
            except Exception:
                # A close failure cannot reverse a provider acceptance response.
                pass
