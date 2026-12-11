"""Server-side Gmail API transport for notification outbox messages."""

import base64
import hashlib
import hmac
import json
import mimetypes
import os
import stat
from datetime import timedelta
from email.message import EmailMessage
from urllib.parse import urljoin
from pathlib import Path

from httplib2 import HttpLib2Error

from django.conf import settings
from django.core.exceptions import ValidationError
from django.template.loader import render_to_string

from apps.core.services.institutional_branding import (
    INSTITUTIONAL_BRANDING,
    institutional_branding_context,
)


LOGO_CID = "mod-logo"
COAT_CID = "nigeria-coat-of-arms"


class GmailSendError(Exception):
    def __init__(self, safe_message, *, retryable=False):
        super().__init__(safe_message)
        self.safe_message = safe_message
        self.retryable = retryable


class EmailDeliveryOutcomeUnknownError(GmailSendError):
    """A provider may have accepted the message, so automatic resend is unsafe."""


class GmailConfigurationError(GmailSendError):
    pass


class GmailAuthenticationError(GmailSendError):
    pass


class GmailQuotaError(GmailSendError):
    pass


class GmailRecipientError(GmailSendError):
    pass


class GmailTransientError(GmailSendError):
    pass


class GmailOutcomeUnknownError(EmailDeliveryOutcomeUnknownError):
    """The Gmail API send request may have been accepted."""


def _load_credentials():
    inline_credentials = getattr(settings, "GMAIL_OAUTH_CREDENTIALS_JSON", "")
    inline_token = getattr(settings, "GMAIL_OAUTH_TOKEN_JSON", "")
    use_inline_credentials = bool(inline_credentials and inline_token)
    if bool(inline_credentials) != bool(inline_token):
        raise GmailConfigurationError(
            "Both Gmail OAuth JSON environment variables must be configured."
        )

    credentials_path = getattr(settings, "GMAIL_OAUTH_CREDENTIALS_FILE", "")
    token_path = getattr(settings, "GMAIL_OAUTH_TOKEN_FILE", "")
    if not use_inline_credentials:
        if not credentials_path or not token_path:
            raise GmailConfigurationError(
                "Gmail OAuth credential and token file paths are not configured."
            )
        credentials_path = Path(credentials_path).expanduser().resolve()
        token_path = Path(token_path).expanduser().resolve()
        project_root = Path(settings.BASE_DIR).resolve()
        media_root = Path(
            getattr(settings, "MEDIA_ROOT", project_root / "media")
        ).resolve()
        for candidate in (credentials_path, token_path):
            if candidate == project_root or project_root in candidate.parents:
                raise GmailConfigurationError(
                    "Gmail OAuth files must be stored outside the project repository."
                )
            if candidate == media_root or media_root in candidate.parents:
                raise GmailConfigurationError(
                    "Gmail OAuth files must be stored outside public media storage."
                )
        if not credentials_path.is_file() or not token_path.is_file():
            raise GmailConfigurationError(
                "A configured Gmail OAuth credential or token file is unavailable."
            )
        for secret_file in (credentials_path, token_path):
            try:
                if stat.S_IMODE(secret_file.stat().st_mode) & 0o077:
                    os.chmod(secret_file, 0o600)
            except OSError as exc:
                raise GmailConfigurationError(
                    "Gmail OAuth files must be readable only by the application account."
                ) from exc

    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from google.auth.exceptions import DefaultCredentialsError, RefreshError

        credential_config = (
            json.loads(inline_credentials)
            if use_inline_credentials
            else json.loads(credentials_path.read_text(encoding="utf-8"))
        )
        if not isinstance(credential_config, dict) or not (
            "installed" in credential_config or "web" in credential_config
        ):
            raise GmailConfigurationError(
                "The configured Gmail OAuth credential file has an invalid format."
            )

        if use_inline_credentials:
            credentials = Credentials.from_authorized_user_info(
                json.loads(inline_token),
                ["https://www.googleapis.com/auth/gmail.send"],
            )
        else:
            credentials = Credentials.from_authorized_user_file(
                str(token_path), ["https://www.googleapis.com/auth/gmail.send"]
            )
        if not credentials.has_scopes(
            ["https://www.googleapis.com/auth/gmail.send"]
        ):
            raise GmailAuthenticationError(
                "Gmail OAuth token lacks the required send-only authorization scope."
            )
        if not credentials.valid:
            if not credentials.expired or not credentials.refresh_token:
                raise GmailAuthenticationError(
                    "Gmail OAuth token is invalid or cannot be refreshed."
                )
            try:
                credentials.refresh(Request())
            except RefreshError as exc:
                raise GmailAuthenticationError(
                    "Gmail OAuth refresh failed; authorize the sending account again."
                ) from exc
            if not use_inline_credentials:
                replacement = token_path.with_suffix(token_path.suffix + ".new")
                replacement.write_text(credentials.to_json(), encoding="utf-8")
                os.chmod(replacement, 0o600)
                replacement.replace(token_path)
                os.chmod(token_path, 0o600)
        return credentials
    except GmailSendError:
        raise
    except DefaultCredentialsError as exc:
        raise GmailAuthenticationError(
            "The Gmail OAuth token is invalid; authorize the sending account again."
        ) from exc
    except (OSError, ValueError) as exc:
        raise GmailConfigurationError(
            "Gmail OAuth files could not be loaded securely."
        ) from exc


def _branding_image(asset_key):
    image = Path(settings.BASE_DIR) / INSTITUTIONAL_BRANDING["assets"][asset_key]
    try:
        content = image.read_bytes()
    except OSError as exc:
        raise GmailConfigurationError(
            "An institutional email image is unavailable."
        ) from exc
    content_type, _encoding = mimetypes.guess_type(image.name)
    if not content_type or not content_type.startswith("image/"):
        raise GmailConfigurationError(
            "An institutional email image has an unsupported file type."
        )
    return content, content_type, image.name


def build_mime_message(*, notification, attachments=(), sender=None):
    """Render plain/HTML alternatives, add the CID crest and PDF attachments."""
    context = {**institutional_branding_context(), **notification.template_context}
    if notification.kind == "chairman_activation":
        if not notification.chairman_activation_id:
            raise GmailConfigurationError(
                "Commander activation email is missing its activation record."
            )
        from apps.identity_cards.services.chairman_activation import (
            chairman_activation_email_context,
        )

        started_at = notification.processing_started_at
        expires_at = (
            started_at + timedelta(hours=48)
            if started_at
            else None
        )
        try:
            context.update(chairman_activation_email_context(
                notification.chairman_activation,
                expires_at=expires_at,
            ))
        except ValidationError as exc:
            raise GmailConfigurationError("; ".join(exc.messages)) from exc
    elif notification.kind == "parish_chairman_appointment":
        if not notification.parish_chairman_assignment_id:
            raise GmailConfigurationError(
                "Parish Commander appointment email is missing its appointment record."
            )
        from apps.chairman.services.parish_chairman_appointment import (
            parish_chairman_appointment_email_context,
        )

        started_at = notification.processing_started_at
        expires_at = started_at + timedelta(hours=48) if started_at else None
        try:
            context.update(parish_chairman_appointment_email_context(
                assignment=notification.parish_chairman_assignment,
                expires_at=expires_at,
            ))
        except ValidationError as exc:
            raise GmailConfigurationError("; ".join(exc.messages)) from exc
    elif notification.kind == "member_account_setup":
        setup = notification.member_account_setup
        if setup is None:
            raise GmailConfigurationError(
                "Member account setup email is missing its setup record."
            )

        if not setup.is_pending:
            raise GmailConfigurationError(
                "Member account setup is no longer available for delivery."
            )
        if setup.notification_sent_at is not None:
            raise GmailConfigurationError(
                "Member account setup invitation has already been sent."
            )
        if setup.is_expired:
            raise GmailConfigurationError(
                "Member account setup invitation has expired."
            )

        application = setup.application
        member_account = setup.member_account
        member = member_account.member
        user = member_account.user

        if application.stage != "approved" or member.status != "active":
            raise GmailConfigurationError(
                "Member account setup is not linked to an approved active member."
            )
        if (
            member_account.is_active
            or user.is_active
            or user.has_usable_password()
        ):
            raise GmailConfigurationError(
                "Member account setup is not linked to an inactive account."
            )

        from apps.members.services.member_account_activation import (
            member_account_setup_token_for,
        )
        from apps.identity_cards.services.chairman_activation import (
            _activation_base_url,
        )

        try:
            raw_token = member_account_setup_token_for(setup)
            token_hash = hashlib.sha256(
                raw_token.encode("utf-8")
            ).hexdigest()
            if not hmac.compare_digest(token_hash, setup.token_hash):
                raise GmailConfigurationError(
                    "Member account setup token verification failed."
                )

            base_url = _activation_base_url()
        except ValidationError as exc:
            raise GmailConfigurationError("; ".join(exc.messages)) from exc
        except (ValueError, TypeError) as exc:
            raise GmailConfigurationError(
                "Member account setup link could not be prepared."
            ) from exc

        context.update({
            "setup_url": urljoin(
                base_url.rstrip("/") + "/",
                f"members/account-setup/{raw_token}/",
            ),
            # The authoritative expiry is recorded only after Gmail accepts
            # the message, so avoid displaying a pre-acceptance timestamp.
            "expires_at": "48 hours after delivery",
            "account_setup_required": True,
        })
    elif notification.kind == "account_security":
        from apps.accounts.services.account_security import security_email_context
        context.update(security_email_context(notification.account_security_token))
    elif notification.kind == "office_account_invitation":
        if not notification.office_account_invitation_id:
            raise GmailConfigurationError(
                "Office Account invitation email is missing its invitation record."
            )
        from apps.account_system.services.office_account_invitations import (
            prepare_office_account_invitation_email,
        )

        try:
            invitation_context = prepare_office_account_invitation_email(
                invitation_id=notification.office_account_invitation_id,
                recipient_email=notification.recipient_email,
            )
        except ValidationError as exc:
            raise GmailConfigurationError("; ".join(exc.messages)) from exc
        context.update(invitation_context)
    context["logo_cid"] = LOGO_CID
    context["coat_cid"] = COAT_CID
    name = notification.kind
    if name == "chairman_activation":
        plain_body = render_to_string(
            "identity_cards/email/chairman_activation.txt", context
        )
        html_body = render_to_string(
            "identity_cards/email/chairman_activation.html", context
        )
    elif name == "parish_chairman_appointment":
        plain_body = render_to_string(
            "notifications/email/parish_chairman_appointment.txt", context
        )
        html_body = render_to_string(
            "notifications/email/parish_chairman_appointment.html", context
        )
    elif name == "account_security":
        plain_body = render_to_string("notifications/email/account_security.txt", context)
        html_body = render_to_string("notifications/email/account_security.html", context)
    elif name == "office_account_invitation":
        plain_body = render_to_string(
            "notifications/email/office_account_invitation.txt", context
        )
        html_body = render_to_string(
            "notifications/email/office_account_invitation.html", context
        )
    else:
        plain_body = render_to_string(f"notifications/email/{name}.txt", context)
        html_body = render_to_string(f"notifications/email/{name}.html", context)

    message = EmailMessage()
    message["To"] = notification.recipient_email
    message["From"] = sender or getattr(
        settings, "GMAIL_API_SENDER", "deglobeal@gmail.com"
    )
    message["Subject"] = notification.subject
    message["Message-ID"] = (
        f"<mod-email-{notification.idempotency_key.replace(':', '.') }@nsukka.mod.local>"
    )
    message.set_content(plain_body)
    message.add_alternative(html_body, subtype="html")
    html_part = message.get_payload()[-1]
    for asset_key, content_id in (
        ("mod_logo", LOGO_CID),
        ("nigeria_coat", COAT_CID),
    ):
        content, content_type, filename = _branding_image(asset_key)
        maintype, subtype = content_type.split("/", 1)
        html_part.add_related(
            content,
            maintype=maintype,
            subtype=subtype,
            cid=f"<{content_id}>",
            filename=filename,
            disposition="inline",
        )

    for filename, content, content_type in attachments:
        maintype, subtype = content_type.split("/", 1)
        message.add_attachment(
            content, maintype=maintype, subtype=subtype, filename=filename,
        )
    return message


def send_gmail_message(*, notification, attachments=()):
    """Send one message and return Gmail's accepted message ID."""
    credentials = _load_credentials()
    request_started = False
    try:
        from googleapiclient.discovery import build
        from googleapiclient.errors import HttpError

        service = build("gmail", "v1", credentials=credentials, cache_discovery=False)
        mime_message = build_mime_message(
            notification=notification, attachments=attachments
        )
        raw = base64.urlsafe_b64encode(mime_message.as_bytes()).decode("ascii")
        request = service.users().messages().send(userId="me", body={"raw": raw})
        request_started = True
        result = request.execute()
        message_id = result.get("id")
        if not message_id:
            raise GmailOutcomeUnknownError(
                "Gmail did not return a message ID; review before retrying."
            )
        return message_id
    except GmailSendError:
        raise
    except HttpError as exc:
        status = getattr(exc, "status_code", None) or getattr(
            getattr(exc, "resp", None), "status", None
        )
        reason = ""
        try:
            reason = exc.error_details[0].get("reason", "")
        except (AttributeError, IndexError, TypeError):
            pass
        if status == 401:
            raise GmailAuthenticationError("Gmail rejected OAuth authentication.") from exc
        if status == 403 and reason in {"rateLimitExceeded", "userRateLimitExceeded", "quotaExceeded"}:
            raise GmailQuotaError("Gmail sending quota or rate limit was reached.", retryable=True) from exc
        if status == 429:
            raise GmailTransientError("Gmail service is temporarily unavailable.", retryable=True) from exc
        if status is not None and status >= 500:
            raise GmailOutcomeUnknownError(
                "Gmail server response did not confirm acceptance; review before retrying."
            ) from exc
        if status in {400, 404}:
            raise GmailRecipientError("Gmail rejected the recipient or message.") from exc
        if status == 403:
            raise GmailAuthenticationError("Gmail authorization does not permit sending.") from exc
        raise GmailSendError("Gmail rejected the message.") from exc
    except (TimeoutError, OSError, HttpLib2Error) as exc:
        if request_started:
            raise GmailOutcomeUnknownError(
                "Gmail send outcome is unknown; review before retrying to prevent duplicates."
            ) from exc
        raise GmailTransientError("Gmail connection failed temporarily.", retryable=True) from exc
