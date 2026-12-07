"""Email-based security actions for currently appointed Commanders."""
import hashlib
import hmac
import secrets
from datetime import timedelta
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.auth import get_user_model, password_validation
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.db.models import Case, IntegerField, Q, Value, When
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import (
    AccountEmailRecovery, AccountRecoveryThrottle, AccountSecurityToken,
    OfficeAssignment,
)
from apps.audit.models import AuditEvent
from apps.members.models import MemberAccount
from apps.notifications.models import EmailNotification
from apps.identity_cards.models import OfficeAppointment, ReservedOffice
from apps.members.models import Member

TOKEN_LIFETIME = timedelta(
    minutes=getattr(settings, "ACCOUNT_RECOVERY_TOKEN_TTL_MINUTES", 30)
)
THROTTLE_WINDOW = timedelta(minutes=15)
THROTTLE_LIMIT = 4
NOTICE_PURPOSES = {
    AccountSecurityToken.Purpose.USERNAME_RECOVERY,
    AccountSecurityToken.Purpose.PASSWORD_CHANGED,
    AccountSecurityToken.Purpose.USERNAME_CHANGED,
    AccountSecurityToken.Purpose.EMAIL_CHANGED,
    AccountSecurityToken.Purpose.SETUP_COMPLETED,
}


def _digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _eligible_email(user):
    """Only an approved membership application can establish the recovery address."""
    try:
        member = user.member_account.member
    except MemberAccount.DoesNotExist:
        return ""
    authorized_change = AccountEmailRecovery.objects.filter(
        user=user, new_email__iexact=user.email,
    ).first()
    if authorized_change:
        return authorized_change.new_email
    application = member.membership_applications.filter(
        stage="approved", email__gt="",
    ).order_by("-final_decision_at", "-pk").first()
    email = (application.email or "").strip() if application else ""
    return email if email and email.casefold() == user.email.strip().casefold() else ""


def _current_assignment(user):
    assignments = OfficeAssignment.objects.filter(
        user=user, is_active=True,
        role__in=(OfficeAssignment.Role.DIOCESE_ADMIN,
                  OfficeAssignment.Role.DEANERY_ADMIN,
                  OfficeAssignment.Role.PARISH_ADMIN),
    ).select_related("diocese", "deanery", "parish").order_by(
        Case(
            When(role=OfficeAssignment.Role.DIOCESE_ADMIN, then=Value(0)),
            default=Value(1),
            output_field=IntegerField(),
        ),
        "pk",
    )
    try:
        account = user.member_account
    except MemberAccount.DoesNotExist:
        return None
    if not account.is_active or account.member.status != Member.Status.ACTIVE:
        return None
    member = account.member
    now = timezone.now()
    for assignment in assignments:
        if assignment.role == OfficeAssignment.Role.DIOCESE_ADMIN:
            current = OfficeAppointment.objects.filter(
                member=member,
                reserved_office__office_type=ReservedOffice.OfficeType.DIOCESAN_COMMANDER,
                reserved_office__diocese_id=assignment.diocese_id,
                reserved_office__is_active=True,
                appointed_at__lte=now,
                ended_at__isnull=True,
            ).filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now)).exists()
        elif assignment.role == OfficeAssignment.Role.PARISH_ADMIN:
            current = bool(
                assignment.parish_id and assignment.parish.is_active
                and member.parish_id == assignment.parish_id
            )
        else:
            member_deanery_id = member.parish.deanery_id if member.parish_id else member.deanery_id
            current = bool(assignment.deanery_id and assignment.deanery.is_active and member_deanery_id == assignment.deanery_id)
        if current:
            return assignment
    return None


def _audit(user, action, *, actor=None, metadata=None):
    assignment = _current_assignment(user)
    if not assignment:
        return
    from django.contrib.contenttypes.models import ContentType
    AuditEvent.objects.create(
        actor=actor,
        actor_name_snapshot=(actor.get_full_name() or actor.get_username()) if actor else "System",
        action=action,
        content_type=ContentType.objects.get_for_model(user),
        object_id=user.pk,
        diocese=assignment.diocese,
        deanery=assignment.deanery,
        parish=assignment.parish,
        metadata=metadata or {},
    )


def _make_token(user, purpose):
    now = timezone.now()
    AccountSecurityToken.objects.filter(
        user=user, purpose=purpose, consumed_at__isnull=True,
    ).update(consumed_at=now)
    row = AccountSecurityToken.objects.create(
        user=user, purpose=purpose, token_hash=secrets.token_hex(32),
        expires_at=now + (
            timedelta(days=30) if purpose in NOTICE_PURPOSES else TOKEN_LIFETIME
        ),
    )
    raw = _raw_token(row)
    row.token_hash = _digest(raw)
    row.save(update_fields=("token_hash",))
    return row


def _raw_token(row):
    material = f"account-security-v1:{row.pk}:{row.purpose}:{row.created_at.isoformat()}"
    return hmac.new(settings.SECRET_KEY.encode(), material.encode(), hashlib.sha256).hexdigest()


def security_email_context(row):
    if not row or not row.is_usable or not hmac.compare_digest(row.token_hash, _digest(_raw_token(row))):
        raise ValidationError("This account security notification is no longer valid.")
    name = row.user.get_full_name() or row.user.get_username()
    if row.purpose == AccountSecurityToken.Purpose.USERNAME_RECOVERY:
        return {"security_action": "username", "recipient_name": name,
                "username": row.user.get_username(), "action_url": ""}
    if row.purpose == AccountSecurityToken.Purpose.PASSWORD_CHANGED:
        return {"security_action": "password_changed", "recipient_name": name,
                "username": "", "action_url": ""}
    if row.purpose == AccountSecurityToken.Purpose.USERNAME_CHANGED:
        return {"security_action": "username_changed", "recipient_name": name,
                "username": row.user.get_username(), "action_url": ""}
    if row.purpose == AccountSecurityToken.Purpose.EMAIL_CHANGED:
        return {"security_action": "email_changed", "recipient_name": name,
                "username": "", "action_url": ""}
    if row.purpose == AccountSecurityToken.Purpose.SETUP_COMPLETED:
        return {"security_action": "setup_completed", "recipient_name": name,
                "username": "", "action_url": ""}
    base = getattr(settings, "PUBLIC_BASE_URL", "").strip().rstrip("/")
    parsed = urlsplit(base)
    if not parsed.netloc or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment:
        raise ValidationError("A valid PUBLIC_BASE_URL is required for account recovery links.")
    url = f"{base}{reverse('accounts:password-reset', args=(row.pk, _raw_token(row)))}"
    return {"security_action": "password", "recipient_name": name,
            "username": "", "action_url": url}


def _queue(user, row, *, recipient=None, suffix=""):
    email = recipient or _eligible_email(user)
    if not email:
        return
    try:
        validate_email(email)
    except ValidationError:
        return
    EmailNotification.objects.get_or_create(
        idempotency_key=f"account-security:{row.pk}{':' + suffix if suffix else ''}",
        defaults={
            "account_security_token": row,
            "kind": EmailNotification.Kind.ACCOUNT_SECURITY,
            "recipient_email": email,
            "subject": "M.O.D. Nsukka Diocese – Account Security",
            "template_context": {},
        },
    )


@transaction.atomic
def request_account_recovery(email):
    """Always return normally; issue notices only for active officeholders."""
    normalized = (email or "").strip().casefold()
    if not normalized:
        return
    now = timezone.now()
    key = hmac.new(settings.SECRET_KEY.encode(), normalized.encode(), hashlib.sha256).hexdigest()
    throttle, _ = AccountRecoveryThrottle.objects.get_or_create(
        email_digest=key, defaults={"window_started_at": now, "request_count": 0},
    )
    throttle = AccountRecoveryThrottle.objects.select_for_update().get(pk=throttle.pk)
    if now - throttle.window_started_at < THROTTLE_WINDOW and throttle.request_count >= THROTTLE_LIMIT:
        return
    if now - throttle.window_started_at >= THROTTLE_WINDOW:
        throttle.window_started_at, throttle.request_count = now, 0
    throttle.request_count += 1
    throttle.save(update_fields=("window_started_at", "request_count"))
    User = get_user_model()
    users = User.objects.filter(email__iexact=normalized, is_active=True).order_by("pk")
    for user in users:
        if not _current_assignment(user) or _eligible_email(user).casefold() != normalized:
            continue
        for purpose in (AccountSecurityToken.Purpose.USERNAME_RECOVERY,
                        AccountSecurityToken.Purpose.PASSWORD_RESET):
            row = _make_token(user, purpose)
            _queue(user, row)
        _audit(user, AuditEvent.Action.ACCOUNT_RECOVERY_REQUESTED,
               metadata={"channel": "registered_email"})


@transaction.atomic
def reset_password(*, token_id, raw_token, password):
    row = AccountSecurityToken.objects.select_for_update().select_related("user").filter(
        pk=token_id, purpose=AccountSecurityToken.Purpose.PASSWORD_RESET,
    ).first()
    if not row or not row.is_usable or not hmac.compare_digest(row.token_hash, _digest(raw_token)):
        raise ValidationError("This password reset link is invalid, expired, or already used.")
    user = get_user_model().objects.select_for_update().get(pk=row.user_id)
    if not user.is_active or not _current_assignment(user):
        raise ValidationError("This account is no longer eligible for password recovery.")
    password_validation.validate_password(password, user=user)
    user.set_password(password)
    user.save(update_fields=("password",))
    row.consumed_at = timezone.now()
    row.save(update_fields=("consumed_at",))
    AccountSecurityToken.objects.filter(
        user=user, purpose=AccountSecurityToken.Purpose.PASSWORD_RESET,
        consumed_at__isnull=True,
    ).exclude(pk=row.pk).update(consumed_at=timezone.now())
    _audit(user, AuditEvent.Action.ACCOUNT_PASSWORD_RESET,
           metadata={"method": "email_token"})
    _queue(user, _make_token(user, AccountSecurityToken.Purpose.PASSWORD_CHANGED))
    return row


@transaction.atomic
def change_username(*, user, new_username, current_password):
    locked = get_user_model().objects.select_for_update().get(pk=user.pk)
    if not locked.check_password(current_password) or not _eligible_email(locked):
        raise ValidationError("Re-authentication failed.")
    if not _current_assignment(locked):
        raise ValidationError("An active Commander appointment is required.")
    field = locked.USERNAME_FIELD
    normalized = new_username.strip()
    if get_user_model().objects.exclude(pk=locked.pk).filter(**{f"{field}__iexact": normalized}).exists():
        raise ValidationError("That username is already in use.")
    old = locked.get_username()
    setattr(locked, field, normalized)
    locked.save(update_fields=(field,))
    _audit(locked, AuditEvent.Action.ACCOUNT_USERNAME_CHANGED, actor=locked,
           metadata={"old_username": old, "new_username": normalized})
    _queue(locked, _make_token(locked, AccountSecurityToken.Purpose.USERNAME_CHANGED))
    return locked


def queue_account_setup_completed(user):
    _queue(user, _make_token(user, AccountSecurityToken.Purpose.SETUP_COMPLETED))


@transaction.atomic
def recover_registered_email(*, actor, membership_id, new_email, reason):
    """Change a Commander's registered address under existing appointment authority."""
    new_email = (new_email or "").strip()
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError("A reason for the manual recovery is required.")
    User = get_user_model()
    try:
        user = User.objects.select_for_update().get(
            member_account__member__membership_identity__official_membership_id=membership_id,
        )
        account = MemberAccount.objects.select_for_update().select_related("member").get(user=user)
    except (User.DoesNotExist, MemberAccount.DoesNotExist) as error:
        raise ValidationError("No matching appointed Commander account was found.") from error
    assignment = _current_assignment(user)
    if not assignment or not account.is_active or account.member.status != Member.Status.ACTIVE:
        raise ValidationError("The member must have an active Commander account and appointment.")
    appointment = OfficeAppointment.objects.filter(
        member=account.member,
        reserved_office__office_type=ReservedOffice.OfficeType.DIOCESAN_COMMANDER,
        reserved_office__diocese_id=assignment.diocese_id,
        reserved_office__is_active=True,
        appointed_at__lte=timezone.now(),
        ended_at__isnull=True,
    ).first()
    if assignment.role == OfficeAssignment.Role.DIOCESE_ADMIN:
        authorized = bool(actor and actor.is_authenticated and actor.is_active and actor.is_superuser and appointment)
    else:
        authorized = bool(
            actor and actor.is_authenticated and actor.is_active
            and OfficeAppointment.objects.filter(
                member__account_link__user=actor,
                member__account_link__is_active=True,
                reserved_office__office_type=ReservedOffice.OfficeType.DIOCESAN_COMMANDER,
                reserved_office__diocese_id=assignment.diocese_id,
                reserved_office__is_active=True,
                appointed_at__lte=timezone.now(),
                ended_at__isnull=True,
                member__status=Member.Status.ACTIVE,
            ).filter(Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now())).exists()
        )
    if not authorized:
        _audit(
            user,
            AuditEvent.Action.ACCOUNT_EMAIL_RECOVERY_REJECTED,
            actor=actor if actor and actor.is_authenticated else None,
            metadata={"reason_code": "governing_authority_mismatch"},
        )
        raise PermissionDenied("The existing governing authority cannot authorize this email recovery.")
    try:
        validate_email(new_email)
    except ValidationError:
        raise ValidationError("Enter a valid new registered email address.")
    if User.objects.exclude(pk=user.pk).filter(email__iexact=new_email).exists():
        raise ValidationError("That email address is already linked to another account.")
    old_email = user.email.strip()
    if old_email.casefold() == new_email.casefold():
        raise ValidationError("Enter an email address different from the current address.")
    change = AccountEmailRecovery.objects.create(
        user=user,
        previous_email_digest=hmac.new(settings.SECRET_KEY.encode(), old_email.casefold().encode(), hashlib.sha256).hexdigest(),
        new_email=new_email,
        authorized_by=actor,
        reason=reason[:2000],
    )
    user.email = new_email
    user.set_unusable_password()  # invalidate old sessions and require a fresh reset
    user.save(update_fields=("email", "password"))
    _audit(user, AuditEvent.Action.ACCOUNT_EMAIL_RECOVERY_AUTHORIZED,
           actor=actor, metadata={
               "email_recovery_id": change.pk,
               "previous_email_reference": change.previous_email_digest,
               "new_email_reference": hmac.new(settings.SECRET_KEY.encode(), new_email.casefold().encode(), hashlib.sha256).hexdigest(),
               "reason": reason[:2000],
           })
    email_notice = _make_token(user, AccountSecurityToken.Purpose.EMAIL_CHANGED)
    _queue(user, email_notice)
    if old_email:
        _queue(user, email_notice, recipient=old_email, suffix="previous-address")
    _queue(user, _make_token(user, AccountSecurityToken.Purpose.PASSWORD_RESET))
