from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.attendance.models import AttendanceEvent, AttendanceSession
from apps.attendance.services.authorization import require_event_manager


WINDOWS = {
    "check-in": ("check_in", "check_in_enabled"),
    "check-out": ("check_out", "check_out_enabled"),
}


def lock_window_target(*, event_id, session_id=None):
    """Read the current parent/session window state under PostgreSQL row locks."""
    event = AttendanceEvent.objects.select_for_update(of=("self",)).get(pk=event_id)
    session = None
    if session_id is not None:
        session = AttendanceSession.objects.select_for_update(of=("self",)).get(
            pk=session_id, event_id=event.pk,
        )
    return event, session


def _audit(*, event, session, actor, action, metadata):
    return AuditEvent.objects.create(
        actor=actor,
        actor_name_snapshot=actor.get_full_name().strip() or actor.get_username(),
        action=action,
        content_type=ContentType.objects.get_for_model(AttendanceEvent),
        object_id=event.pk,
        diocese=event.diocese,
        deanery=event.deanery,
        parish=event.parish,
        metadata={"session_id": session.pk if session else None, **metadata},
    )


@transaction.atomic
def change_window(*, event, actor, window, action, reason, session=None, now=None):
    """Change an event/session attendance window with a serialized, audited transition."""
    if window not in WINDOWS:
        raise ValidationError("Choose check-in or check-out.")
    if action not in {"open", "close", "reopen"}:
        raise ValidationError("Choose open, close or reopen.")
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError({"reason": "A reason is required for every attendance window change."})

    # Lock the parent event first so event settings and concurrent operations
    # serialize. Both lock queries target one table only; no nullable joins.
    event, session = lock_window_target(
        event_id=event.pk, session_id=session.pk if session is not None else None,
    )
    require_event_manager(actor, event)
    if event.status == AttendanceEvent.Status.COMPLETED:
        raise ValidationError("Completed events are read-only.")

    prefix, enabled_field = WINDOWS[window]
    if not getattr(event, enabled_field):
        raise ValidationError(f"{window.title()} is disabled for this event.")
    if event.status == AttendanceEvent.Status.CANCELLED and action != "close":
        raise ValidationError("A cancelled event cannot open or reopen attendance windows.")

    target = session or event
    state_field = f"{prefix}_window_status"
    current_state = getattr(target, state_field)
    if action == "open":
        if current_state != target.WindowStatus.NOT_OPENED:
            raise ValidationError("Only a window that has not been opened can be opened. Use Reopen for a closed window.")
        new_state = target.WindowStatus.OPEN
    elif action == "close":
        if current_state != target.WindowStatus.OPEN:
            raise ValidationError("Only an open attendance window can be closed.")
        new_state = target.WindowStatus.CLOSED
    else:
        if current_state != target.WindowStatus.CLOSED:
            raise ValidationError("Only a closed attendance window can be reopened.")
        new_state = target.WindowStatus.OPEN

    old_state = current_state
    occurred_at = now or timezone.now()
    if timezone.is_naive(occurred_at):
        raise ValidationError("Attendance window timestamps must include a timezone.")
    setattr(target, state_field, new_state)
    if action in {"open", "reopen"}:
        setattr(target, f"{prefix}_opened_at", occurred_at)
        setattr(target, f"{prefix}_opened_by", actor)
    else:
        setattr(target, f"{prefix}_closed_at", occurred_at)
        setattr(target, f"{prefix}_closed_by", actor)
    setattr(target, f"{prefix}_window_reason", reason[:500])
    target.save(update_fields=(
        state_field, f"{prefix}_opened_at", f"{prefix}_opened_by",
        f"{prefix}_closed_at", f"{prefix}_closed_by",
        f"{prefix}_window_reason", "updated_at",
    ) if session is None else (
        state_field, f"{prefix}_opened_at", f"{prefix}_opened_by",
        f"{prefix}_closed_at", f"{prefix}_closed_by", f"{prefix}_window_reason",
    ))
    _audit(
        event=event, session=session, actor=actor,
        action=AuditEvent.Action.ATTENDANCE_WINDOW_CHANGED,
        metadata={
            "window": window, "operation": action,
            "previous_state": old_state, "new_state": new_state,
            "occurred_at": occurred_at.isoformat(), "reason": reason[:500],
        },
    )
    return target


@transaction.atomic
def record_programme_transition(*, event, actor, action, reason, now=None):
    """Record actual programme commencement or conclusion independently of schedule/status."""
    if action not in {"start", "end"}:
        raise ValidationError("Choose start or end programme.")
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError({"reason": "A reason is required when recording actual programme times."})

    event, _session = lock_window_target(event_id=event.pk)
    require_event_manager(actor, event)
    if event.status == AttendanceEvent.Status.COMPLETED:
        raise ValidationError("Completed events are read-only.")
    if action == "start":
        if event.status == AttendanceEvent.Status.CANCELLED:
            raise ValidationError("A cancelled event cannot be started.")
        if event.actual_programme_started_at:
            raise ValidationError("The actual programme start has already been recorded.")
        if event.actual_programme_ended_at:
            raise ValidationError("A concluded programme cannot be started again.")
        timestamp_field = "actual_programme_started_at"
        actor_field = "actual_programme_started_by"
        reason_field = "actual_programme_start_reason"
        audit_action = AuditEvent.Action.ATTENDANCE_PROGRAMME_STARTED
    else:
        if not event.actual_programme_started_at:
            raise ValidationError("Record the actual programme start before its conclusion.")
        if event.actual_programme_ended_at:
            raise ValidationError("The actual programme conclusion has already been recorded.")
        timestamp_field = "actual_programme_ended_at"
        actor_field = "actual_programme_ended_by"
        reason_field = "actual_programme_end_reason"
        audit_action = AuditEvent.Action.ATTENDANCE_PROGRAMME_ENDED

    occurred_at = now or timezone.now()
    if timezone.is_naive(occurred_at):
        raise ValidationError("Programme timestamps must include a timezone.")
    if action == "end" and occurred_at < event.actual_programme_started_at:
        raise ValidationError("The actual conclusion cannot precede the actual commencement.")
    setattr(event, timestamp_field, occurred_at)
    setattr(event, actor_field, actor)
    setattr(event, reason_field, reason[:500])
    event.updated_by = actor
    event.save(update_fields=(timestamp_field, actor_field, reason_field, "updated_by", "updated_at"))
    _audit(
        event=event, session=None, actor=actor, action=audit_action,
        metadata={"operation": action, "occurred_at": occurred_at.isoformat(), "reason": reason[:500]},
    )
    return event
