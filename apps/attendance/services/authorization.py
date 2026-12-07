from django.core.exceptions import PermissionDenied
from django.db import models
from django.utils import timezone

from apps.accounts.models import OfficeAssignment
from apps.attendance.models import AttendanceEvent, EventOfficerAssignment


def active_assignments(user):
    if not user or not getattr(user, "is_authenticated", False) or not getattr(user, "is_active", False):
        return OfficeAssignment.objects.none()
    return OfficeAssignment.objects.filter(user=user, is_active=True)


def _office_appointment_dioceses(user):
    from apps.identity_cards.models import OfficeAppointment

    now = timezone.now()
    return OfficeAppointment.objects.filter(
        member__account_link__user=user,
        member__account_link__is_active=True,
        member__status="active",
        reserved_office__is_active=True,
        appointed_at__lte=now,
        ended_at__isnull=True,
    ).filter(
        models.Q(expires_at__isnull=True) | models.Q(expires_at__gt=now)
    ).values_list("reserved_office__diocese_id", flat=True)


def _chaplain_parishes(user):
    from apps.identity_cards.models import ParishChaplainAppointment

    return ParishChaplainAppointment.objects.filter(
        member__account_link__user=user,
        member__account_link__is_active=True,
        member__status="active",
        ended_at__isnull=True,
    ).values_list("parish_id", flat=True)


def active_diocese_ids(user):
    ids = set(active_assignments(user).values_list("diocese_id", flat=True))
    if user and getattr(user, "is_authenticated", False) and getattr(user, "is_active", False):
        ids.update(_office_appointment_dioceses(user))
        from apps.organizations.models import Parish
        ids.update(Parish.objects.filter(pk__in=_chaplain_parishes(user)).values_list("deanery__diocese_id", flat=True))
    return ids


def has_active_diocese_scope(user, diocese_id):
    return diocese_id in active_diocese_ids(user)


def is_diocesan_leader(user, diocese_id):
    if not user or not getattr(user, "is_authenticated", False) or not getattr(user, "is_active", False):
        return False
    if active_assignments(user).filter(
        diocese_id=diocese_id, role=OfficeAssignment.Role.DIOCESE_ADMIN,
    ).exists():
        return True
    from apps.identity_cards.models import OfficeAppointment, ReservedOffice

    return OfficeAppointment.objects.filter(
        member__account_link__user=user,
        member__account_link__is_active=True,
        member__status="active",
        reserved_office__diocese_id=diocese_id,
        reserved_office__office_type=ReservedOffice.OfficeType.DIOCESAN_COMMANDER,
        reserved_office__is_active=True,
        appointed_at__lte=timezone.now(),
        ended_at__isnull=True,
    ).filter(models.Q(expires_at__isnull=True) | models.Q(expires_at__gt=timezone.now())).exists()


def event_scope_filter(assignments, prefix=""):
    from django.db.models import Q

    p = f"{prefix}__" if prefix else ""
    result = Q(pk__in=[])
    for assignment in assignments.select_related("diocese", "deanery", "parish"):
        condition = Q(**{f"{p}diocese_id": assignment.diocese_id})
        if assignment.role == OfficeAssignment.Role.DIOCESE_ADMIN:
            result |= condition
        elif assignment.role == OfficeAssignment.Role.DEANERY_ADMIN and assignment.deanery_id:
            result |= condition & Q(**{f"{p}deanery_id": assignment.deanery_id})
        elif assignment.role == OfficeAssignment.Role.PARISH_ADMIN and assignment.parish_id:
            result |= condition & Q(**{f"{p}parish_id": assignment.parish_id})
    return result


def events_in_scope(user):
    scope = event_scope_filter(active_assignments(user))
    if user and getattr(user, "is_authenticated", False) and getattr(user, "is_active", False):
        office_dioceses = _office_appointment_dioceses(user)
        chaplain_parishes = _chaplain_parishes(user)
        scope |= models.Q(diocese_id__in=office_dioceses)
        scope |= models.Q(parish_id__in=chaplain_parishes) | models.Q(station__parish_id__in=chaplain_parishes)
    return AttendanceEvent.objects.filter(scope).distinct()


def can_manage_event(user, event):
    return events_in_scope(user).filter(pk=event.pk).exists()


def require_event_manager(user, event):
    if not can_manage_event(user, event):
        raise PermissionDenied("An active organizational appointment within this event's scope is required.")


def require_event_creation_scope(user, *, diocese, deanery=None, parish=None, station=None):
    assignments = active_assignments(user)
    scoped = assignments.filter(diocese=diocese)
    if scoped.filter(role=OfficeAssignment.Role.DIOCESE_ADMIN).exists():
        return
    if diocese.pk in _office_appointment_dioceses(user):
        return
    deanery_id = deanery.pk if deanery else parish.deanery_id if parish else station.parish.deanery_id if station else None
    parish_id = parish.pk if parish else station.parish_id if station else None
    if deanery_id and scoped.filter(role=OfficeAssignment.Role.DEANERY_ADMIN, deanery_id=deanery_id).exists():
        return
    if parish_id and scoped.filter(role=OfficeAssignment.Role.PARISH_ADMIN, parish_id=parish_id).exists():
        return
    if parish_id and parish_id in _chaplain_parishes(user):
        return
    raise PermissionDenied("You cannot create attendance events outside your assigned organizational scope.")


def can_operate_event(user, event, *, session=None):
    if not user or not getattr(user, "is_authenticated", False) or not getattr(user, "is_active", False):
        return False
    if event.status == AttendanceEvent.Status.COMPLETED:
        return False
    assignments = EventOfficerAssignment.objects.filter(event=event, user=user, is_active=True)
    if session is not None:
        assignments = assignments.filter(models.Q(session__isnull=True) | models.Q(session=session))
    elif assignments.filter(session__isnull=False).exists():
        assignments = assignments.filter(session__isnull=True)
    return assignments.exists() and has_active_diocese_scope(user, event.diocese_id)


def is_event_wide_operator(user, event):
    return EventOfficerAssignment.objects.filter(
        event=event, user=user, is_active=True, session__isnull=True,
    ).exists() and has_active_diocese_scope(user, event.diocese_id)


def assigned_sessions(user, event):
    from apps.attendance.models import AttendanceSession

    return AttendanceSession.objects.filter(
        event=event, officer_assignments__user=user,
        officer_assignments__is_active=True,
        officer_assignments__session__isnull=False,
    ).distinct()


def require_event_operator(user, event, *, session=None):
    if not can_operate_event(user, event, session=session) and not can_manage_event(user, event):
        raise PermissionDenied("You are not assigned to operate attendance for this event or session.")


def authorized_events(user):
    managed = events_in_scope(user)
    operated = AttendanceEvent.objects.filter(
        officer_assignments__user=user,
        officer_assignments__is_active=True,
        status__in=(AttendanceEvent.Status.DRAFT, AttendanceEvent.Status.OPEN, AttendanceEvent.Status.IN_PROGRESS, AttendanceEvent.Status.CANCELLED),
    ).distinct()
    if user and getattr(user, "is_authenticated", False):
        operated = operated.filter(diocese_id__in=active_diocese_ids(user))
    else:
        operated = operated.none()
    return (managed | operated).distinct()


def member_is_event_participant(*, event, member, session=None):
    """Limit local scanner lookups to local members or the event roster."""
    registrations = event.registrations.filter(member=member, status="registered")
    if session is not None:
        if registrations.exists():
            return registrations.filter(models.Q(session__isnull=True) | models.Q(session=session)).exists()
    elif registrations.exists():
        return True
    return member_in_event_organizational_scope(event=event, member=member)


def member_in_event_organizational_scope(*, event, member):
    """Return whether a member's active organizational placement is in scope."""
    if member.parish_id:
        if member.parish.deanery.diocese_id != event.diocese_id:
            return False
        if event.station_id:
            return member.station_id == event.station_id
        if event.parish_id:
            return member.parish_id == event.parish_id
        if event.deanery_id:
            return member.parish.deanery_id == event.deanery_id
        return True
    if member.deanery_id:
        if member.deanery.diocese_id != event.diocese_id or event.parish_id or event.station_id:
            return False
        return not event.deanery_id or member.deanery_id == event.deanery_id
    # A member without an organizational assignment can only be included through
    # an explicit event registration; there is no safe diocese to infer here.
    return False
