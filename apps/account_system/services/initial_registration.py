import hashlib
import secrets
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.account_system.models import InitialRegistrationAuthorization


AUTHORIZATION_VALIDITY = timedelta(hours=72)


def _superuser_snapshot(actor):
    if (
        actor is None
        or getattr(actor, "is_authenticated", False) is not True
        or getattr(actor, "is_active", False) is not True
        or getattr(actor, "is_superuser", False) is not True
    ):
        raise ValidationError(
            "Only an authenticated, active system superuser may perform this action."
        )

    actor_pk = getattr(actor, "pk", None)
    if actor_pk is None:
        raise ValidationError("The system superuser identity is invalid.")

    identifier = f"{actor._meta.label_lower}:{actor_pk}"

    label = ""
    get_full_name = getattr(actor, "get_full_name", None)
    if callable(get_full_name):
        label = get_full_name().strip()

    if not label:
        label = (
            str(getattr(actor, "username", "")).strip()
            or str(getattr(actor, "email", "")).strip()
            or identifier
        )

    return identifier[:255], label[:255]


def _hash_token(token):
    if not isinstance(token, str) or not token.strip():
        raise ValidationError("A valid registration authorization token is required.")

    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def issue_initial_registration_authorization(*, actor):
    issuer_identifier, issuer_label = _superuser_snapshot(actor)
    now = timezone.now()

    try:
        with transaction.atomic():
            outstanding = (
                InitialRegistrationAuthorization.objects
                .select_for_update()
                .filter(status=InitialRegistrationAuthorization.Status.ISSUED)
                .first()
            )

            if outstanding is not None:
                if outstanding.expires_at <= now:
                    outstanding.status = InitialRegistrationAuthorization.Status.EXPIRED
                    outstanding.save(update_fields=["status"])
                else:
                    raise ValidationError(
                        "An initial registration authorization is already outstanding."
                    )

            if InitialRegistrationAuthorization.objects.filter(
                status=InitialRegistrationAuthorization.Status.USED
            ).exists():
                raise ValidationError(
                    "The initial-member bootstrap registration has already been completed."
                )

            raw_token = secrets.token_urlsafe(32)
            authorization = InitialRegistrationAuthorization(
                token_hash=_hash_token(raw_token),
                status=InitialRegistrationAuthorization.Status.ISSUED,
                issued_by_identifier=issuer_identifier,
                issued_by_label=issuer_label,
                expires_at=now + AUTHORIZATION_VALIDITY,
            )
            authorization.save()

    except IntegrityError as exc:
        raise ValidationError(
            "An initial registration authorization already exists or has been used."
        ) from exc

    # The raw token is returned once and must not be stored or logged.
    return authorization, raw_token


def validate_initial_registration_authorization(*, token):
    token_hash = _hash_token(token)
    expired = False

    with transaction.atomic():
        authorization = (
            InitialRegistrationAuthorization.objects
            .select_for_update()
            .filter(token_hash=token_hash)
            .first()
        )

        if authorization is None:
            raise ValidationError(
                "This registration authorization is invalid or no longer available."
            )

        if authorization.status != InitialRegistrationAuthorization.Status.ISSUED:
            raise ValidationError(
                "This registration authorization is invalid or no longer available."
            )

        if authorization.expires_at <= timezone.now():
            authorization.status = InitialRegistrationAuthorization.Status.EXPIRED
            authorization.save(update_fields=["status"])
            expired = True

    if expired:
        raise ValidationError(
            "This registration authorization has expired."
        )

    return authorization


def revoke_initial_registration_authorization(
    *,
    authorization_id,
    actor,
    reason,
):
    revoker_identifier, revoker_label = _superuser_snapshot(actor)
    reason = (reason or "").strip()

    if not reason:
        raise ValidationError("A reason is required to revoke the authorization.")

    expired = False

    with transaction.atomic():
        authorization = (
            InitialRegistrationAuthorization.objects
            .select_for_update()
            .filter(pk=authorization_id)
            .first()
        )

        if authorization is None:
            raise ValidationError("The registration authorization was not found.")

        if authorization.status != InitialRegistrationAuthorization.Status.ISSUED:
            raise ValidationError(
                "Only an unused, outstanding authorization can be revoked."
            )

        if authorization.expires_at <= timezone.now():
            authorization.status = InitialRegistrationAuthorization.Status.EXPIRED
            authorization.save(update_fields=["status"])
            expired = True
        else:
            authorization.status = InitialRegistrationAuthorization.Status.REVOKED
            authorization.revoked_at = timezone.now()
            authorization.revoked_by_identifier = revoker_identifier
            authorization.revoked_by_label = revoker_label
            authorization.revocation_reason = reason
            authorization.save(
                update_fields=[
                    "status",
                    "revoked_at",
                    "revoked_by_identifier",
                    "revoked_by_label",
                    "revocation_reason",
                ]
            )

    if expired:
        raise ValidationError(
            "The authorization had already expired and has been marked expired."
        )

    return authorization
