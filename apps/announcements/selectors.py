from django.db.models import Case, IntegerField, Q, Value, When
from django.utils import timezone
from django.utils.text import slugify

from apps.accounts.models import OfficeAssignment
from apps.account_system.authentication.office_accounts import (
    OFFICE_ACCOUNT_SESSION_KEY,
    get_authenticated_office_account,
)
from apps.account_system.authentication.personal_accounts import (
    PERSONAL_ACCOUNT_SESSION_KEY,
    get_authenticated_personal_account,
)
from apps.announcements.models import Announcement
from apps.members.models import MemberAccount


def _code(code, name):
    return (code or slugify(name)).strip().casefold()


def _add_legacy_unit_keys(keys, *, diocese=None, deanery=None, parish=None):
    if parish is not None:
        deanery = parish.deanery
    if deanery is not None:
        diocese = deanery.diocese
    if diocese is None:
        return
    diocese_key = f"diocese={_code(diocese.code, diocese.name)}"
    keys.add(diocese_key)
    if deanery is not None:
        deanery_key = f"{diocese_key}/deanery={_code(deanery.code, deanery.name)}"
        keys.add(deanery_key)
        if parish is not None:
            keys.add(
                f"{deanery_key}/parish={_code(parish.code, parish.name)}"
            )


def _add_account_unit_keys(keys, unit):
    if unit is None:
        return
    chain = [unit]
    while chain[-1].parent_id:
        chain.append(chain[-1].parent)
    chain.reverse()
    parts = []
    for item in chain:
        parts.append(f"{item.unit_type}={_code(item.code, item.name)}")
        keys.add("/".join(parts))


def get_request_audience(request):
    """Collect authenticated organizational and office audiences once per page."""
    scope_keys = set()
    roles = set()
    office_ids = set()
    user = getattr(request, "user", None)

    if user is not None and getattr(user, "is_authenticated", False):
        assignments = OfficeAssignment.objects.filter(
            user_id=user.pk,
            is_active=True,
        ).select_related("diocese", "deanery", "parish__deanery")
        for assignment in assignments:
            roles.add(assignment.role)
            _add_legacy_unit_keys(
                scope_keys,
                diocese=assignment.diocese,
                deanery=assignment.deanery,
                parish=assignment.parish,
            )

        member_link = (
            MemberAccount.objects.filter(user_id=user.pk, is_active=True)
            .select_related("member__parish__deanery__diocese", "member__deanery__diocese")
            .first()
        )
        if member_link:
            member = member_link.member
            if member.parish_id:
                _add_legacy_unit_keys(scope_keys, parish=member.parish)
            elif member.deanery_id:
                _add_legacy_unit_keys(scope_keys, deanery=member.deanery)
            else:
                # The legacy MemberAccount dashboard is Diocese-only; direct
                # Diocese members have no legacy parish/deanery foreign key.
                scope_keys.add("diocese=036")

    session = getattr(request, "session", {})
    if session.get(PERSONAL_ACCOUNT_SESSION_KEY):
        personal = get_authenticated_personal_account(request)
        if personal:
            person = personal.person
            _add_account_unit_keys(scope_keys, person.registered_diocese)
            _add_account_unit_keys(scope_keys, person.registered_parish)

    if session.get(OFFICE_ACCOUNT_SESSION_KEY):
        office_account = get_authenticated_office_account(request)
        if office_account:
            appointment = office_account.appointment
            unit = appointment.organizational_unit
            _add_account_unit_keys(scope_keys, unit)
            now = timezone.now()
            if (
                appointment.status == appointment.Status.ACTIVE
                and appointment.starts_at <= now
                and (appointment.ends_at is None or appointment.ends_at > now)
            ):
                office_ids.add(appointment.office_id)

    return scope_keys, roles, office_ids


def get_visible_announcements(request, *, now=None):
    if request is None:
        return []
    user = getattr(request, "user", None)
    session = getattr(request, "session", {})
    if not (
        user is not None and getattr(user, "is_authenticated", False)
        or session.get(PERSONAL_ACCOUNT_SESSION_KEY)
        or session.get(OFFICE_ACCOUNT_SESSION_KEY)
    ):
        return []

    scope_keys, roles, office_ids = get_request_audience(request)
    now = now or timezone.now()
    candidates = (
        Announcement.objects.filter(
            status=Announcement.Status.PUBLISHED,
            published_at__isnull=False,
            publication_start__lte=now,
        )
        .filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))
        .select_related(
            "target_diocese",
            "target_deanery__diocese",
            "target_parish__deanery__diocese",
            "target_account_unit__parent__parent",
        )
        .annotate(
            priority_order=Case(
                When(priority=Announcement.Priority.URGENT, then=Value(0)),
                When(priority=Announcement.Priority.IMPORTANT, then=Value(1)),
                default=Value(2),
                output_field=IntegerField(),
            )
        )
        .order_by("priority_order", "published_at", "pk")
    )
    visible = []
    for announcement in candidates:
        if announcement.audience == Announcement.Audience.EVERYONE:
            visible.append(announcement)
        elif announcement.audience == Announcement.Audience.OFFICE_ROLE:
            if (
                announcement.target_role in roles
                or announcement.target_office_id in office_ids
            ):
                visible.append(announcement)
        elif announcement.audience in {
            Announcement.Audience.DIOCESE,
            Announcement.Audience.DEANERY,
            Announcement.Audience.PARISH,
        }:
            try:
                _, current_scope_key = announcement._scope_key()
            except (AttributeError, ValueError):
                continue
            if current_scope_key in scope_keys:
                visible.append(announcement)
    return visible


def get_public_announcements(*, now=None):
    """Return only currently published announcements addressed to everyone."""
    now = now or timezone.now()
    return (
        Announcement.objects.filter(
            status=Announcement.Status.PUBLISHED,
            audience=Announcement.Audience.EVERYONE,
            published_at__isnull=False,
            publication_start__lte=now,
        )
        .filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))
        .select_related("published_by")
        .order_by("-published_at", "-pk")
    )
