"""Provision ordinary member login accounts after membership approval."""

import hashlib
import hmac
import secrets
from dataclasses import dataclass

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.utils import timezone

from apps.members.models import Member, MemberAccount, MemberAccountSetup
from apps.members.models import MemberProfile
from apps.verification.models import MembershipApplication


@dataclass(frozen=True)
class MemberAccountProvisioningResult:
    """Outcome of provisioning an ordinary member login."""

    member_account: MemberAccount | None
    setup: MemberAccountSetup | None
    account_created: bool
    setup_created: bool
    attention_required: bool
    attention_reason: str = ""


def _valid_member_email(*, member, application):
    """Prefer the saved profile email, falling back to the application email."""
    profile_email = ""
    profile = MemberProfile.objects.filter(member=member).only("email").first()
    if profile:
        profile_email = (profile.email or "").strip()

    application_email = (application.email or "").strip()

    for candidate in (profile_email, application_email):
        if not candidate:
            continue
        try:
            validate_email(candidate)
        except ValidationError:
            continue
        return candidate

    return ""


def member_account_setup_token_for(setup):
    """Derive a retry-stable raw token without storing it in the database."""
    if not setup.pk or not setup.created_at:
        raise ValueError("A saved setup invitation is required.")

    secret = settings.SECRET_KEY.encode("utf-8")
    material = (
        "member-account-setup-v1:"
        f"{setup.pk}:{setup.created_at.isoformat()}"
    ).encode("utf-8")
    return hmac.new(secret, material, hashlib.sha256).hexdigest()


def _setup_token_hash(setup):
    raw_token = member_account_setup_token_for(setup)
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _new_inactive_user(*, member, email):
    """Create a unique, inactive login with no usable password."""
    User = get_user_model()
    username_field = User.USERNAME_FIELD
    username_model_field = User._meta.get_field(username_field)
    max_length = getattr(username_model_field, "max_length", None) or 150

    if username_field == "email":
        if not email:
            return None
        username = email
    else:
        username = ""
        for _ in range(10):
            candidate = (
                f"mod-member-{member.pk}-{secrets.token_hex(6)}"
            )[:max_length]
            if not User._default_manager.filter(
                **{f"{username_field}__iexact": candidate}
            ).exists():
                username = candidate
                break
        if not username:
            raise ValidationError(
                "A unique member login identifier could not be generated."
            )

    user = User()
    setattr(user, username_field, username)

    try:
        User._meta.get_field("email")
    except Exception:
        pass
    else:
        user.email = email

    user.is_active = False
    user.set_unusable_password()
    user.save()
    return user


def provision_member_account(*, application, actor):
    """
    Provision an inactive ordinary-member login for a finally approved member.

    This function does not send email. Delivery is handled by the notification
    outbox in a later implementation stage.
    """
    if actor is None or not getattr(actor, "is_authenticated", False):
        raise ValidationError("An authenticated approving user is required.")

    if not getattr(application, "pk", None):
        raise ValidationError("A saved membership application is required.")

    with transaction.atomic():
        try:
            locked_application = (
                MembershipApplication.objects.select_for_update()
                .get(pk=application.pk)
            )
        except MembershipApplication.DoesNotExist as exc:
            raise ValidationError(
                "The membership application could not be found."
            ) from exc

        if locked_application.stage != MembershipApplication.Stage.APPROVED:
            raise ValidationError(
                "A member account can only be provisioned after final approval."
            )

        if not locked_application.member_id:
            raise ValidationError(
                "The approved application is not linked to a member record."
            )

        member = Member.objects.select_for_update().get(
            pk=locked_application.member_id
        )
        if member.status != Member.Status.ACTIVE:
            raise ValidationError(
                "The member must be active before account provisioning."
            )

        email = _valid_member_email(
            member=member,
            application=locked_application,
        )
        attention_reason = (
            "" if email else
            "A valid email address is required before an activation invitation "
            "can be sent. Update the member profile or application email."
        )

        account = (
            MemberAccount.objects.select_for_update()
            .select_related("user")
            .filter(member=member)
            .first()
        )
        account_created = False

        if account is None:
            user = _new_inactive_user(member=member, email=email)
            if user is None:
                return MemberAccountProvisioningResult(
                    member_account=None,
                    setup=None,
                    account_created=False,
                    setup_created=False,
                    attention_required=True,
                    attention_reason=attention_reason or (
                        "The configured login identifier requires an email "
                        "address before an account can be created."
                    ),
                )

            account = MemberAccount.objects.create(
                user=user,
                member=member,
                linked_by=actor,
                is_active=False,
            )
            account_created = True

        # Never reset, deactivate, or replace an already usable login.
        if (
            account.is_active
            or account.user.is_active
            or account.user.has_usable_password()
        ):
            return MemberAccountProvisioningResult(
                member_account=account,
                setup=None,
                account_created=account_created,
                setup_created=False,
                attention_required=bool(attention_reason),
                attention_reason=attention_reason,
            )

        latest_setup = (
            MemberAccountSetup.objects.select_for_update()
            .filter(member_account=account)
            .order_by("-created_at", "-pk")
            .first()
        )

        if latest_setup:
            if latest_setup.accepted_at:
                return MemberAccountProvisioningResult(
                    member_account=account,
                    setup=latest_setup,
                    account_created=account_created,
                    setup_created=False,
                    attention_required=False,
                )

            if latest_setup.revoked_at is None:
                if latest_setup.attention_required_at and not attention_reason:
                    latest_setup.revoked_at = timezone.now()
                    latest_setup.save(update_fields=("revoked_at",))
                elif latest_setup.is_expired:
                    latest_setup.revoked_at = timezone.now()
                    latest_setup.save(update_fields=("revoked_at",))
                else:
                    if attention_reason and not latest_setup.attention_required_at:
                        latest_setup.attention_required_at = timezone.now()
                        latest_setup.last_error = attention_reason[:500]
                        latest_setup.save(
                            update_fields=(
                                "attention_required_at",
                                "last_error",
                            )
                        )
                    return MemberAccountProvisioningResult(
                        member_account=account,
                        setup=latest_setup,
                        account_created=account_created,
                        setup_created=False,
                        attention_required=bool(
                            attention_reason or latest_setup.attention_required_at
                        ),
                        attention_reason=(
                            attention_reason or latest_setup.last_error
                        ),
                    )

        setup = MemberAccountSetup.objects.create(
            member_account=account,
            application=locked_application,
            created_by=actor,
            token_hash=secrets.token_hex(32),
            attention_required_at=timezone.now() if attention_reason else None,
            last_error=attention_reason[:500],
        )
        setup.token_hash = _setup_token_hash(setup)
        setup.save(update_fields=("token_hash",))

        return MemberAccountProvisioningResult(
            member_account=account,
            setup=setup,
            account_created=account_created,
            setup_created=True,
            attention_required=bool(attention_reason),
            attention_reason=attention_reason,
        )


def accept_member_account_setup(*, raw_token, username, password):
    """
    Accept a delivered member setup invitation and activate its login.

    All invitation, membership, account, and username checks are repeated
    inside the transaction so a stale page cannot activate an invalid account.
    """
    from django.contrib.auth import password_validation

    if not isinstance(raw_token, str) or not raw_token:
        raise ValidationError("This account setup link is unavailable.")

    digest = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    User = get_user_model()
    username_field = User.USERNAME_FIELD

    with transaction.atomic():
        setup = (
            MemberAccountSetup.objects.select_for_update()
            .filter(token_hash=digest)
            .first()
        )

        if (
            setup is None
            or not hmac.compare_digest(setup.token_hash, digest)
            or not setup.is_pending
            or not setup.notification_sent_at
            or not setup.expires_at
            or setup.is_expired
        ):
            raise ValidationError(
                "This account setup link is invalid, expired, or no longer available."
            )

        application = (
            MembershipApplication.objects.select_for_update()
            .get(pk=setup.application_id)
        )

        account = (
            MemberAccount.objects.select_for_update()
            .get(pk=setup.member_account_id)
        )

        member = Member.objects.select_for_update().get(
            pk=account.member_id
        )

        user = User._default_manager.select_for_update().get(
            pk=account.user_id
        )

        if (
            application.stage != MembershipApplication.Stage.APPROVED
            or application.member_id != member.pk
            or member.status != Member.Status.ACTIVE
            or account.is_active
            or user.is_active
            or user.has_usable_password()
        ):
            raise ValidationError(
                "This account setup link is no longer available. "
                "Contact the Diocese for assistance."
            )

        username = (username or "").strip()
        username_model_field = User._meta.get_field(username_field)

        try:
            username = username_model_field.clean(username, user)
        except ValidationError:
            raise

        if User._default_manager.exclude(pk=user.pk).filter(
            **{f"{username_field}__iexact": username}
        ).exists():
            raise ValidationError(
                {"username": "That username is already in use."}
            )

        try:
            password_validation.validate_password(password, user=user)
        except ValidationError:
            raise

        setattr(user, username_field, username)
        user.set_password(password)
        user.is_active = True
        user.save(
            update_fields=(username_field, "password", "is_active")
        )

        account.is_active = True
        account.save(update_fields=("is_active",))

        setup.accepted_at = timezone.now()
        setup.save(update_fields=("accepted_at",))

    return setup
