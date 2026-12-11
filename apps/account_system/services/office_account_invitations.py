import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.db.models.functions import Lower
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
    PersonIdentity,
)
from apps.notifications.models import EmailNotification


INVITATION_VALIDITY = timedelta(hours=48)
OFFICE_INVITATION_SUBJECT = "M.O.D. Nsukka Diocese – Office Account Invitation"


def _token_hash(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _validate_recipient(person):
    email = (person.email or "").strip()
    if not email:
        raise ValidationError({"email": "The appointed member has no email address."})
    try:
        validate_email(email)
    except ValidationError as exc:
        raise ValidationError({"email": "The appointed member's email address is invalid."}) from exc
    return email


def _validate_approved_appointment(appointment):
    if appointment.status not in (
        OfficeAppointment.Status.PENDING,
        OfficeAppointment.Status.ACTIVE,
    ):
        raise ValidationError(
            {"appointment": "Only an approved appointment can receive an invitation."}
        )

    if appointment.verification_review_id:
        try:
            decision = appointment.diocesan_decision
        except DiocesanAppointmentDecision.DoesNotExist as exc:
            raise ValidationError({
                "appointment": "A linked approved Diocesan decision is required."
            }) from exc
        if (
            decision.outcome != DiocesanAppointmentDecision.Outcome.APPROVED
            or decision.appointment_id != appointment.pk
            or decision.person_id != appointment.person_id
            or decision.office_id != appointment.office_id
            or decision.organizational_unit_id != appointment.organizational_unit_id
            or decision.effective_at != appointment.starts_at
        ):
            raise ValidationError({
                "appointment": "The approved decision does not match this appointment."
            })
        return

    authorization = getattr(appointment, "leadership_authorization", None)
    if (
        authorization is None
        or authorization.person_id != appointment.person_id
        or authorization.office_id != appointment.office_id
        or authorization.organizational_unit_id != appointment.organizational_unit_id
    ):
        raise ValidationError({
            "appointment": "A matching Diocesan leadership authorization is required."
        })


def _queue_invitation_email(invitation, recipient):
    existing_queued = invitation.email_notifications.filter(
        status__in=(
            EmailNotification.Status.QUEUED,
            EmailNotification.Status.PROCESSING,
        ),
    ).order_by("-created_at").first()
    if existing_queued is not None:
        return existing_queued

    invitation.delivery_generation += 1
    invitation.save(update_fields=["delivery_generation"])
    notification, _ = EmailNotification.objects.get_or_create(
        idempotency_key=(
            f"office-account-invitation:{invitation.pk}:"
            f"delivery:{invitation.delivery_generation}"
        ),
        defaults={
            "office_account_invitation": invitation,
            "kind": EmailNotification.Kind.OFFICE_ACCOUNT_INVITATION,
            "recipient_email": recipient,
            "subject": OFFICE_INVITATION_SUBJECT,
            "template_context": {},
        },
    )
    return notification


def _cancel_queued_invitation_emails(invitation, reason):
    invitation.email_notifications.filter(
        status=EmailNotification.Status.QUEUED,
    ).update(
        status=EmailNotification.Status.FAILED,
        last_error=reason[:500],
        updated_at=timezone.now(),
    )


@transaction.atomic
def create_office_account_invitation(*, appointment):
    """Provision one invited Office Account for an approved appointment."""
    if not isinstance(appointment, OfficeAppointment):
        raise ValidationError({"appointment": "A valid appointment is required."})

    try:
        appointment = (
            OfficeAppointment.objects.select_for_update()
            .select_related("person")
            .get(pk=appointment.pk)
        )
    except (OfficeAppointment.DoesNotExist, AttributeError) as exc:
        raise ValidationError({"appointment": "The appointment does not exist."}) from exc

    _validate_approved_appointment(appointment)

    recipient = _validate_recipient(appointment.person)
    office_account = (
        OfficeAccount.objects.select_for_update()
        .filter(appointment=appointment)
        .select_related("account")
        .first()
    )
    created_account = False
    if office_account is None:
        account = Account.objects.create(
            username=None,
            account_type=Account.AccountType.OFFICE,
            status=Account.Status.INVITED,
        )
        office_account = OfficeAccount.objects.create(
            appointment=appointment,
            account=account,
        )
        AccountEvent.objects.create(
            account=account,
            actor_type=AccountEvent.ActorType.SERVICE,
            event_type=AccountEvent.EventType.ACCOUNT_CREATED,
            description="Office Account provisioned for an approved appointment.",
            metadata={"appointment_id": str(appointment.pk)},
        )
        created_account = True
    elif (
        office_account.account.account_type != Account.AccountType.OFFICE
        or office_account.account.status != Account.Status.INVITED
        or office_account.account.username is not None
    ):
        raise ValidationError(
            {"appointment": "This appointment is already linked to an activated or invalid account."}
        )

    invitation, created_invitation = OfficeAccountInvitation.objects.get_or_create(
        office_account=office_account,
    )
    if invitation.is_consumed:
        raise ValidationError({"invitation": "This invitation is no longer available."})

    if created_account or created_invitation:
        AccountEvent.objects.create(
            account=office_account.account,
            actor_type=AccountEvent.ActorType.SERVICE,
            event_type=AccountEvent.EventType.ACCOUNT_INVITED,
            description="Office Account invitation queued for delivery.",
            metadata={"appointment_id": str(appointment.pk)},
        )

        notification = _queue_invitation_email(invitation, recipient)
    else:
        notification = invitation.email_notifications.order_by(
            "-created_at"
        ).first()
        if notification is None:
            notification = _queue_invitation_email(invitation, recipient)
    return office_account, invitation, notification


@transaction.atomic
def resend_office_account_invitation(*, invitation):
    if not isinstance(invitation, OfficeAccountInvitation):
        raise ValidationError({"invitation": "A valid Office Account invitation is required."})
    try:
        invitation = (
            OfficeAccountInvitation.objects.select_for_update()
            .select_related("office_account__appointment__person", "office_account__account")
            .get(pk=invitation.pk)
        )
    except OfficeAccountInvitation.DoesNotExist as exc:
        raise ValidationError({"invitation": "The invitation does not exist."}) from exc

    appointment = invitation.office_account.appointment
    account = invitation.office_account.account
    try:
        _validate_approved_appointment(appointment)
    except ValidationError as exc:
        raise ValidationError({"invitation": "This invitation cannot be resent."}) from exc
    if (
        invitation.is_consumed
        or account.status != Account.Status.INVITED
        or (
            appointment.ends_at is not None
            and appointment.ends_at <= timezone.now()
        )
    ):
        raise ValidationError({"invitation": "This invitation cannot be resent."})

    notification = _queue_invitation_email(
        invitation,
        _validate_recipient(appointment.person),
    )
    AccountEvent.objects.create(
        account=account,
        actor_type=AccountEvent.ActorType.SERVICE,
        event_type=AccountEvent.EventType.ACCOUNT_INVITED,
        description="Office Account invitation email queued again.",
        metadata={
            "appointment_id": str(appointment.pk),
            "delivery_generation": invitation.delivery_generation,
        },
    )
    return notification


@transaction.atomic
def prepare_office_account_invitation_email(*, invitation_id, recipient_email):
    """Issue a short-lived bearer token while rendering an outbox message.

    Only the token hash is persisted. The raw token exists only in this return
    value and is passed directly to the email renderer.
    """
    try:
        invitation = (
            OfficeAccountInvitation.objects.select_for_update()
            .select_related(
                "office_account__appointment__person",
                "office_account__appointment__office",
                "office_account__appointment__organizational_unit",
                "office_account__account",
            )
            .get(pk=invitation_id)
        )
    except OfficeAccountInvitation.DoesNotExist as exc:
        raise ValidationError("The Office Account invitation is unavailable.") from exc

    appointment = invitation.office_account.appointment
    try:
        _validate_approved_appointment(appointment)
    except ValidationError as exc:
        raise ValidationError("The Office Account invitation is unavailable.") from exc
    now = timezone.now()
    if (
        invitation.is_consumed
        or (appointment.ends_at is not None and appointment.ends_at <= now)
        or invitation.office_account.account.status != Account.Status.INVITED
    ):
        raise ValidationError("The Office Account invitation is unavailable.")

    if (
        recipient_email or ""
    ).strip().casefold() != invitation.office_account.appointment.person.email.strip().casefold():
        raise ValidationError("The Office Account invitation recipient is invalid.")

    raw_token = secrets.token_urlsafe(32)
    invitation.token_hash = _token_hash(raw_token)
    invitation.token_issued_at = now
    invitation.expires_at = max(
        now + INVITATION_VALIDITY,
        appointment.starts_at + INVITATION_VALIDITY,
    )
    invitation.sent_at = None
    invitation.save(
        update_fields=["token_hash", "token_issued_at", "expires_at", "sent_at"]
    )

    base_url = getattr(settings, "PUBLIC_BASE_URL", "").strip().rstrip("/")
    if not base_url:
        raise ValidationError("The public application URL is not configured.")
    path = reverse(
        "account_system:accept_office_account_invitation",
        kwargs={"token": raw_token},
    )
    return {
        "activation_url": f"{base_url}{path}",
        "expires_at": timezone.localtime(invitation.expires_at).strftime(
            "%d %B %Y at %H:%M %Z"
        ),
        "recipient_name": invitation.office_account.appointment.person.full_name,
        "office_title": invitation.office_account.appointment.office.title,
        "organizational_unit_name": (
            invitation.office_account.appointment.organizational_unit.name
        ),
    }


def resolve_office_account_invitation(*, token):
    """Resolve a valid bearer invitation to its appointed person."""
    if not isinstance(token, str) or not token:
        raise ValidationError("This invitation is invalid or no longer available.")
    invitation = (
        OfficeAccountInvitation.objects.select_related(
            "office_account__appointment__person",
            "office_account__account",
        )
        .filter(token_hash=_token_hash(token))
        .first()
    )
    now = timezone.now()
    if (
        invitation is None
        or invitation.used_at is not None
        or invitation.revoked_at is not None
        or invitation.expires_at is None
        or invitation.expires_at <= now
        or invitation.office_account.account.status != Account.Status.INVITED
    ):
        raise ValidationError("This invitation is invalid or no longer available.")
    appointment = invitation.office_account.appointment
    try:
        _validate_approved_appointment(appointment)
    except ValidationError as exc:
        raise ValidationError("This invitation is invalid or no longer available.") from exc
    if appointment.ends_at is not None and appointment.ends_at <= now:
        raise ValidationError("This invitation is invalid or no longer available.")
    return invitation.office_account.appointment.person


@transaction.atomic
def accept_office_account_invitation(
    *, token, person, username, password, password_confirmation,
):
    if not isinstance(person, PersonIdentity) or person.pk is None:
        raise ValidationError("This invitation is invalid or no longer available.")
    if not isinstance(token, str) or not token:
        raise ValidationError("This invitation is invalid or no longer available.")

    token_digest = _token_hash(token)
    invitation = (
        OfficeAccountInvitation.objects.select_for_update(of=("self",))
        .select_related("office_account")
        .filter(token_hash=token_digest)
        .first()
    )
    now = timezone.now()
    if (
        invitation is None
        or invitation.used_at is not None
        or invitation.revoked_at is not None
        or invitation.expires_at is None
        or invitation.expires_at <= now
    ):
        raise ValidationError("This invitation is invalid or no longer available.")

    office_account = OfficeAccount.objects.select_for_update().select_related(
        "appointment", "account"
    ).get(pk=invitation.office_account_id)
    appointment = office_account.appointment
    account = Account.objects.select_for_update().get(pk=office_account.account_id)
    if (
        appointment.person_id != person.pk
        or (appointment.ends_at is not None and appointment.ends_at <= now)
        or account.account_type != Account.AccountType.OFFICE
        or account.status != Account.Status.INVITED
        or account.username is not None
    ):
        raise ValidationError("This invitation is invalid or no longer available.")

    try:
        _validate_approved_appointment(appointment)
    except ValidationError as exc:
        raise ValidationError("This invitation is invalid or no longer available.") from exc

    username = (username or "").strip()
    if not username or len(username) > 150:
        raise ValidationError({"username": "Enter a username of 1 to 150 characters."})
    if Account.objects.annotate(username_key=Lower("username")).filter(
        username_key=username.lower()
    ).exists():
        raise ValidationError({"username": "This username is already in use."})
    if password != password_confirmation:
        raise ValidationError({"password_confirmation": "The passwords do not match."})
    if not password or len(password) < 8:
        raise ValidationError({"password": "The password must contain at least 8 characters."})
    validate_password(password)

    account.username = username
    account.status = Account.Status.ACTIVE
    try:
        account.full_clean()
        account.save(update_fields=["username", "status", "updated_at"])
    except ValidationError:
        raise
    except IntegrityError as exc:
        raise ValidationError({"username": "This username is already in use."}) from exc

    AccountCredential.objects.create(
        account=account,
        password_hash=make_password(password),
        password_set_at=now,
    )
    invitation.used_at = now
    invitation.save(update_fields=["used_at"])
    _cancel_queued_invitation_emails(
        invitation,
        "The invitation was accepted before this message was delivered.",
    )
    AccountEvent.objects.create(
        account=account,
        actor_type=AccountEvent.ActorType.ACCOUNT_OWNER,
        event_type=AccountEvent.EventType.ACCOUNT_ACTIVATED,
        description="Office Account activated by its appointed member.",
        metadata={"appointment_id": str(appointment.pk)},
    )
    return office_account


@transaction.atomic
def revoke_office_account_invitation(*, invitation):
    if not isinstance(invitation, OfficeAccountInvitation):
        raise ValidationError({"invitation": "A valid Office Account invitation is required."})
    try:
        invitation = OfficeAccountInvitation.objects.select_for_update().get(
            pk=invitation.pk
        )
    except OfficeAccountInvitation.DoesNotExist as exc:
        raise ValidationError({"invitation": "The invitation does not exist."}) from exc
    if invitation.used_at is not None or invitation.revoked_at is not None:
        raise ValidationError({"invitation": "This invitation is no longer available."})
    invitation.revoked_at = timezone.now()
    invitation.save(update_fields=["revoked_at"])
    _cancel_queued_invitation_emails(
        invitation,
        "The invitation was revoked before this message was delivered.",
    )
    return invitation
