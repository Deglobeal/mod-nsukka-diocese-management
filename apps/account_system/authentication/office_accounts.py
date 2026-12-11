"""Independent authentication and session handling for Office Accounts."""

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
    OfficeAccount,
    OfficeAppointment,
)


OFFICE_ACCOUNT_SESSION_KEY = "account_system.office_account_id"
OFFICE_ACCOUNT_AUTHENTICATED_AT_KEY = "account_system.office_authenticated_at"
OFFICE_SESSION_IDLE_SECONDS = 30 * 60
OFFICE_SESSION_ABSOLUTE_SECONDS = 8 * 60 * 60
LOGIN_ATTEMPT_WINDOW_SECONDS = 15 * 60
LOGIN_ATTEMPT_LIMIT = 10
GENERIC_LOGIN_ERROR = "Invalid username or password, or this account is unavailable."
_DUMMY_PASSWORD_HASH = make_password("office-account-login-dummy-secret")


def _login_throttle_key(username, ip_address):
    material = f"{(username or '').strip().casefold()}|{ip_address or ''}"
    digest = hashlib.sha256(material.encode()).hexdigest()
    return f"account_system:office_login:{digest}"


def _record_event(account, event_type, *, ip_address=None, user_agent=""):
    if account is None:
        return
    AccountEvent.objects.create(
        account=account,
        actor_account=account if event_type in (
            AccountEvent.EventType.LOGIN_SUCCESS,
            AccountEvent.EventType.LOGOUT,
        ) else None,
        actor_type=(
            AccountEvent.ActorType.ACCOUNT_OWNER
            if event_type in (
                AccountEvent.EventType.LOGIN_SUCCESS,
                AccountEvent.EventType.LOGOUT,
            ) else AccountEvent.ActorType.SYSTEM
        ),
        event_type=event_type,
        ip_address=ip_address,
        user_agent=(user_agent or "")[:512],
    )


@transaction.atomic
def authenticate_office_account(*, username, password, ip_address=None, user_agent=""):
    """Return an eligible OfficeAccount or None with an enumeration-safe result."""
    normalized = (username or "").strip()
    throttle_key = _login_throttle_key(normalized, ip_address)
    attempts = cache.get(throttle_key, 0)
    if attempts >= LOGIN_ATTEMPT_LIMIT:
        check_password(password or "", _DUMMY_PASSWORD_HASH)
        return None

    account = (
        Account.objects.filter(
            account_type=Account.AccountType.OFFICE,
            username__iexact=normalized,
        ).first()
        if normalized else None
    )
    credential = None
    office_account = None
    if account is not None:
        credential = AccountCredential.objects.filter(account=account).first()
        office_account = (
            OfficeAccount.objects.select_related("appointment__office", "appointment__organizational_unit")
            .filter(account=account)
            .first()
        )

    password_ok = check_password(
        password or "",
        credential.password_hash if credential else _DUMMY_PASSWORD_HASH,
    )
    now = timezone.now()
    appointment = office_account.appointment if office_account else None
    eligible = bool(
        password_ok
        and account
        and account.status == Account.Status.ACTIVE
        and credential
        and office_account
        and appointment.status in (
            OfficeAppointment.Status.PENDING,
            OfficeAppointment.Status.ACTIVE,
        )
        and (appointment.ends_at is None or appointment.ends_at >= now)
        and appointment.office.is_active
        and appointment.organizational_unit.is_active
    )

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

    cache.delete(throttle_key)
    account.last_login_at = now
    account.save(update_fields=["last_login_at", "updated_at"])
    _record_event(
        account,
        AccountEvent.EventType.LOGIN_SUCCESS,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    return office_account


def establish_office_account_session(request, office_account):
    """Start an independent Office Account session and rotate the session key."""
    if not isinstance(office_account, OfficeAccount):
        raise ValidationError("A valid Office Account is required.")
    request.session.cycle_key()
    now = int(time.time())
    request.session[OFFICE_ACCOUNT_SESSION_KEY] = str(office_account.pk)
    request.session[OFFICE_ACCOUNT_AUTHENTICATED_AT_KEY] = now
    request.session.set_expiry(OFFICE_SESSION_IDLE_SECONDS)


def get_authenticated_office_account(request):
    """Resolve the Office Account session, allowing pending appointments to sign in."""
    account_id = request.session.get(OFFICE_ACCOUNT_SESSION_KEY)
    authenticated_at = request.session.get(OFFICE_ACCOUNT_AUTHENTICATED_AT_KEY)
    now = int(time.time())
    try:
        authenticated_at = int(authenticated_at)
    except (TypeError, ValueError):
        authenticated_at = 0
    if (
        not account_id
        or not authenticated_at
        or now - authenticated_at >= OFFICE_SESSION_ABSOLUTE_SECONDS
    ):
        _clear_office_session(request)
        return None

    office_account = (
        OfficeAccount.objects.select_related(
            "account", "appointment__office", "appointment__organizational_unit"
        )
        .filter(pk=account_id, account__account_type=Account.AccountType.OFFICE)
        .first()
    )
    if office_account is None or not _eligible_for_authentication(office_account):
        _clear_office_session(request)
        return None

    request.session.set_expiry(OFFICE_SESSION_IDLE_SECONDS)
    return office_account


def _eligible_for_authentication(office_account):
    account = office_account.account
    appointment = office_account.appointment
    now = timezone.now()
    return bool(
        account.status == Account.Status.ACTIVE
        and account.account_type == Account.AccountType.OFFICE
        and appointment.status in (
            OfficeAppointment.Status.PENDING,
            OfficeAppointment.Status.ACTIVE,
        )
        and (appointment.ends_at is None or appointment.ends_at >= now)
        and appointment.office.is_active
        and appointment.organizational_unit.is_active
    )


def _clear_office_session(request):
    request.session.pop(OFFICE_ACCOUNT_SESSION_KEY, None)
    request.session.pop(OFFICE_ACCOUNT_AUTHENTICATED_AT_KEY, None)
    request.session.cycle_key()


def logout_office_account(request, *, ip_address=None, user_agent=""):
    """Invalidate this browser session key and remove only Office Account identity."""
    account_id = request.session.get(OFFICE_ACCOUNT_SESSION_KEY)
    account = Account.objects.filter(pk=account_id).first() if account_id else None
    _record_event(
        account,
        AccountEvent.EventType.LOGOUT,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    _clear_office_session(request)


def require_authenticated_office_capability(request, capability, required_unit):
    """Revalidate this session's exact Office Account for an operation."""
    office_account = get_authenticated_office_account(request)
    if office_account is None:
        raise ValidationError("An authenticated Office Account is required.")
    from apps.account_system.services.verification import _require_office_capability

    authorized = _require_office_capability(
        office_account, capability, required_unit
    )
    if capability in {
        "account_system.appointments.decide",
        "account_system.appointments.authorize_leadership_establishment",
    }:
        from apps.account_system.models import OfficeDefinition, OrganizationalUnit

        appointment = authorized.appointment
        if (
            appointment.office.code != "diocesan-commander"
            or appointment.office.organizational_level
            != OfficeDefinition.OrganizationalLevel.DIOCESAN
            or appointment.organizational_unit.unit_type
            != OrganizationalUnit.UnitType.DIOCESE
        ):
            raise ValidationError(
                "Only the active Diocesan Commander Office Account may exercise appointment authority."
            )
    return authorized
