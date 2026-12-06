from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_date

from apps.attendance.models import AttendanceEvent, AttendanceRecord, CampMovement
from apps.attendance.services.authorization import authorized_events, assigned_sessions, can_manage_event, is_event_wide_operator


def attendance_dashboard(user, *, params=None):
    params = params or {}
    events = authorized_events(user).select_related("event_type", "diocese", "deanery", "parish", "station")
    if params.get("q"):
        events = events.filter(Q(name__icontains=params["q"]) | Q(description__icontains=params["q"]))
    if params.get("type"):
        events = events.filter(event_type__slug=params["type"])
    if params.get("status") in AttendanceEvent.Status.values:
        events = events.filter(status=params["status"])
    date_from = parse_date(params.get("from", ""))
    date_to = parse_date(params.get("to", ""))
    if date_from:
        events = events.filter(starts_at__date__gte=date_from)
    if date_to:
        events = events.filter(starts_at__date__lte=date_to)
    rows = []
    now = timezone.now()
    for event in events[:100]:
        records = AttendanceRecord.objects.filter(event=event, session__isnull=True)
        sessions = assigned_sessions(user, event)
        event_wide = can_manage_event(user, event) or is_event_wide_operator(user, event)
        if not event_wide:
            records = AttendanceRecord.objects.filter(event=event, session__in=sessions)
        current = records.filter(checked_in_at__isnull=False, checked_out_at__isnull=True)
        rows.append({
            "event": event,
            "checked_in": records.filter(checked_in_at__isnull=False).count(),
            "present": current.count(),
            "checked_out": records.filter(checked_out_at__isnull=False).count(),
            "registered": event.registrations.filter(status="registered").count() if event_wide else 0,
            "camp": event.is_camping,
            "assigned_sessions": sessions if not event_wide else (),
            "overdue_returns": CampMovement.objects.filter(event=event, expected_return_at__lt=now, actual_return_at__isnull=True, closed_at__isnull=True).count() if event.is_camping and event_wide else 0,
        })
    return rows


def event_detail_data(event, *, can_manage=False, session_ids=None):
    records = event.attendance_records.select_related("member", "session", "checked_in_by", "checked_out_by").all()
    if session_ids is not None:
        records = records.filter(session_id__in=session_ids)
    data = {
        "expected": (event.expected_participants or event.registrations.filter(status="registered").count()) if session_ids is None else 0,
        "checked_in": records.filter(checked_in_at__isnull=False).count(),
        "present": records.filter(checked_in_at__isnull=False, checked_out_at__isnull=True).count(),
        "checked_out": records.filter(checked_out_at__isnull=False).count(),
        "special_approvals": event.special_authorizations.filter(revoked_at__isnull=True).count() if can_manage else 0,
        "recent_activity": records.order_by("-checked_in_at")[:10],
        "blocked_attempts": [],
    }
    if can_manage:
        from apps.audit.models import AuditEvent
        from django.contrib.contenttypes.models import ContentType
        content_type = ContentType.objects.get_for_model(AttendanceEvent)
        data["blocked_attempts"] = AuditEvent.objects.filter(
            content_type=content_type, object_id=event.pk,
            action="attendance.blocked",
        ).order_by("-created_at")[:10]
    if event.is_camping and (session_ids is None or can_manage):
        now = timezone.now()
        data["camp"] = {
            "members_accounted": data["present"],
            "checked_in": data["checked_in"],
            "temporarily_out": records.filter(status="temporarily_out", checked_out_at__isnull=True).count(),
            "overdue_returns": event.camp_movements.filter(expected_return_at__lt=now, actual_return_at__isnull=True, closed_at__isnull=True).count(),
            "missed_roll_calls": event.roll_calls.filter(closed_at__isnull=False, responses__present=False).values("pk").distinct().count(),
            "not_yet_accounted": max(data["expected"] - data["checked_in"], 0),
            "occupancy": sum(unit.assignments.filter(released_at__isnull=True).count() for unit in event.accommodation_units.all()),
            "capacity": sum(unit.capacity for unit in event.accommodation_units.all()),
            "unresolved_discrepancies": event.camp_movements.filter(closed_at__isnull=True).count(),
        }
    return data


def member_attendance_history(member):
    return member.attendance_records.select_related(
        "event", "session", "event__event_type", "event__parish", "event__deanery",
    ).order_by("-checked_in_at", "-pk")
