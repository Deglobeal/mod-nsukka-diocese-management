"""Independent authentication and session handling for Personal Accounts."""

import hashlib
import time

from django.contrib.auth.hashers import check_password, make_password
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.account_system.models import (
    Account,
    AccountCredential,
    AccountEvent,
    MembershipIdentity,
    OrganizationalUnit,
    PersonIdentity,
    PersonVerificationReview,
    PersonalAccount,
    RegistrationApplication,
)


PERSONAL_ACCOUNT_SESSION_KEY = "account_system.personal_account_id"
PERSONAL_ACCOUNT_AUTHENTICATED_AT_KEY = "account_system.personal_authenticated_at"
PERSONAL_ACCOUNT_LAST_ACTIVITY_KEY = "account_system.personal_last_activity_at"
PERSONAL_SESSION_IDLE_SECONDS = 30 * 60
PERSONAL_SESSION_ABSOLUTE_SECONDS = 8 * 60 * 60
LOGIN_ATTEMPT_WINDOW_SECONDS = 15 * 60
LOGIN_ATTEMPT_LIMIT = 10
GENERIC_LOGIN_ERROR = "Invalid username or password, or this account is unavailable."
_DUMMY_PASSWORD_HASH = make_password("personal-account-login-dummy-secret")


def _login_throttle_key(username, ip_address):
    material = f"{(username or '').strip().casefold()}|{ip_address or ''}"
    digest = hashlib.sha256(material.encode()).hexdigest()
    return f"account_system:personal_login:{digest}"


def _record_event(account, event_type, *, ip_address=None, user_agent=""):
    if account is None:
        return
    is_owner_event = event_type in {
        AccountEvent.EventType.LOGIN_SUCCESS,
        AccountEvent.EventType.LOGOUT,
    }
    AccountEvent.objects.create(
        account=account,
        actor_account=account if is_owner_event else None,
        actor_type=(
            AccountEvent.ActorType.ACCOUNT_OWNER
            if is_owner_event
            else AccountEvent.ActorType.SYSTEM
        ),
        event_type=event_type,
        ip_address=ip_address,
        user_agent=(user_agent or "")[:512],
    )


def _expected_verification_route(person, application):
    """Return the exact route and unit scope required by this application."""
    try:
        application.full_clean()
    except ValidationError:
        return None

    if application.verification_route == RegistrationApplication.VerificationRoute.DIOCESE_ONLY:
        diocese = person.registered_diocese_unit
        if not diocese or diocese.unit_type != OrganizationalUnit.UnitType.DIOCESE:
            return None
        return [(PersonVerificationReview.Level.DIOCESE, diocese)]

    if application.verification_route in {
        RegistrationApplication.VerificationRoute.PARISH_DEANERY_DIOCESE,
        RegistrationApplication.VerificationRoute.BOOTSTRAP_THREE_LEVEL,
    }:
        parish = person.registered_parish
        deanery = parish.parent if parish else None
        diocese = deanery.parent if deanery else None
        if (
            not parish
            or parish.unit_type != OrganizationalUnit.UnitType.PARISH
            or not deanery
            or deanery.unit_type != OrganizationalUnit.UnitType.DEANERY
            or not diocese
            or diocese.unit_type != OrganizationalUnit.UnitType.DIOCESE
        ):
            return None
        return [
            (PersonVerificationReview.Level.PARISH, parish),
            (PersonVerificationReview.Level.DEANERY, deanery),
            (PersonVerificationReview.Level.DIOCESE, diocese),
        ]

    return None


def has_approved_membership_identity(person):
    """Require an allocated identity and one completed approved route."""
    if not isinstance(person, PersonIdentity):
        return False
    if not MembershipIdentity.objects.filter(person=person).exists():
        return False

    applications = RegistrationApplication.objects.filter(person=person)
    for application in applications:
        expected_reviews = _expected_verification_route(person, application)
        if not expected_reviews:
            continue
        if all(
            PersonVerificationReview.objects.filter(
                person=person,
                application=application,
                level=level,
                organizational_unit=unit,
                status=PersonVerificationReview.Status.APPROVED,
            ).exists()
            for level, unit in expected_reviews
        ):
            return True
    return False


def _eligible_for_personal_access(personal_account):
    account = personal_account.account
    return bool(
        account.account_type == Account.AccountType.PERSONAL
        and account.status == Account.Status.ACTIVE
        and account.username
        and AccountCredential.objects.filter(account=account).exists()
        and has_approved_membership_identity(personal_account.person)
    )


@transaction.atomic
def authenticate_personal_account(
    *, username, password, ip_address=None, user_agent=""
):
    """Return the exact eligible PersonalAccount or None, without account disclosure."""
    normalized = (username or "").strip()
    throttle_key = _login_throttle_key(normalized, ip_address)
    attempts = cache.get(throttle_key, 0)
    if attempts >= LOGIN_ATTEMPT_LIMIT:
        check_password(password or "", _DUMMY_PASSWORD_HASH)
        return None

    personal_account = (
        PersonalAccount.objects.select_related("account", "person")
        .filter(
            account__account_type=Account.AccountType.PERSONAL,
            account__username__iexact=normalized,
        )
        .first()
        if normalized
        else None
    )
    credential = None
    if personal_account is not None:
        credential = AccountCredential.objects.filter(
            account=personal_account.account
        ).first()

    password_ok = check_password(
        password or "",
        credential.password_hash if credential else _DUMMY_PASSWORD_HASH,
    )
    eligible = bool(
        password_ok
        and personal_account
        and credential
        and _eligible_for_personal_access(personal_account)
    )
    account = personal_account.account if personal_account else None

    if not eligible:
        cache.add(throttle_key, 0, LOGIN_ATTEMPT_WINDOW_SECONDS)
        try:
            cache.incr(throttle_key)
        except ValueError:
            cache.set(throttle_key, 1, LOGIN_ATTEMPT_WINDOW_SECONDS)
        _record_event(
            account,
            AccountEvent.EventType.LOGIN_FAILED,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return None

    now = timezone.now()
    cache.delete(throttle_key)
    account.last_login_at = now
    account.save(update_fields=["last_login_at", "updated_at"])
    _record_event(
        account,
        AccountEvent.EventType.LOGIN_SUCCESS,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    return personal_account


def establish_personal_account_session(request, personal_account):
    """Create a rotated session tied only to this eligible PersonalAccount."""
    if (
        not isinstance(personal_account, PersonalAccount)
        or not _eligible_for_personal_access(personal_account)
    ):
        raise ValidationError("An eligible Personal Account is required.")
    request.session.cycle_key()
    now = int(time.time())
    request.session[PERSONAL_ACCOUNT_SESSION_KEY] = str(personal_account.pk)
    request.session[PERSONAL_ACCOUNT_AUTHENTICATED_AT_KEY] = now
    request.session[PERSONAL_ACCOUNT_LAST_ACTIVITY_KEY] = now
    request.session.set_expiry(PERSONAL_SESSION_IDLE_SECONDS)


def get_authenticated_personal_account(request):
    """Resolve and refresh only the current browser's PersonalAccount session."""
    account_id = request.session.get(PERSONAL_ACCOUNT_SESSION_KEY)
    authenticated_at = request.session.get(PERSONAL_ACCOUNT_AUTHENTICATED_AT_KEY)
    last_activity = request.session.get(PERSONAL_ACCOUNT_LAST_ACTIVITY_KEY)
    now = int(time.time())
    try:
        authenticated_at = int(authenticated_at)
        last_activity = int(last_activity)
    except (TypeError, ValueError):
        _clear_personal_account_session(request)
        return None

    if (
        not account_id
        or now - authenticated_at >= PERSONAL_SESSION_ABSOLUTE_SECONDS
        or now - last_activity >= PERSONAL_SESSION_IDLE_SECONDS
    ):
        _clear_personal_account_session(request)
        return None

    personal_account = (
        PersonalAccount.objects.select_related("account", "person")
        .filter(
            pk=account_id,
            account__account_type=Account.AccountType.PERSONAL,
        )
        .first()
    )
    if (
        personal_account is None
        or not _eligible_for_personal_access(personal_account)
    ):
        _clear_personal_account_session(request)
        return None

    now = int(time.time())
    request.session[PERSONAL_ACCOUNT_LAST_ACTIVITY_KEY] = now
    request.session.set_expiry(PERSONAL_SESSION_IDLE_SECONDS)
    return personal_account


def _clear_personal_account_session(request):
    request.session.pop(PERSONAL_ACCOUNT_SESSION_KEY, None)
    request.session.pop(PERSONAL_ACCOUNT_AUTHENTICATED_AT_KEY, None)
    request.session.pop(PERSONAL_ACCOUNT_LAST_ACTIVITY_KEY, None)
    request.session.cycle_key()


def logout_personal_account(request, *, ip_address=None, user_agent=""):
    """Invalidate the Personal Account identity without granting office access."""
    account_id = request.session.get(PERSONAL_ACCOUNT_SESSION_KEY)
    personal_account = (
        PersonalAccount.objects.select_related("account")
        .filter(pk=account_id)
        .first()
        if account_id
        else None
    )
    account = personal_account.account if personal_account else None
    if account and account.account_type == Account.AccountType.PERSONAL:
        _record_event(
            account,
            AccountEvent.EventType.LOGOUT,
            ip_address=ip_address,
            user_agent=user_agent,
        )
    _clear_personal_account_session(request)
