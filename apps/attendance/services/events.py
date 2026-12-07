from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.attendance.models import AttendanceEvent, AttendanceEventType, AttendanceRegistration, EventOfficerAssignment
from apps.attendance.services.authorization import member_in_event_organizational_scope, require_event_creation_scope, require_event_manager


def _audit(event, actor, action, metadata=None):
    return AuditEvent.objects.create(
        actor=actor,
        actor_name_snapshot=actor.get_full_name().strip() or actor.get_username(),
        action=action,
        content_type=ContentType.objects.get_for_model(AttendanceEvent),
        object_id=event.pk,
        diocese=event.diocese,
        deanery=event.deanery,
        parish=event.parish,
        metadata=metadata or {},
    )


@transaction.atomic
def create_event(*, actor, event_type, fields):
    require_event_creation_scope(
        actor, diocese=fields["diocese"], deanery=fields.get("deanery"),
        parish=fields.get("parish"), station=fields.get("station"),
    )
    if event_type.diocese_id not in (None, fields["diocese"].pk):
        raise PermissionDenied("This custom event type belongs to another Diocese.")
    event = AttendanceEvent(event_type=event_type, created_by=actor, **fields)
    event.full_clean()
    event.save()
    _audit(event, actor, AuditEvent.Action.ATTENDANCE_EVENT_CREATED, {"event_type": event_type.slug, "scope": _scope(event)})
    return event


@transaction.atomic
def update_event(*, event, actor, fields):
    event = AttendanceEvent.objects.select_for_update().get(pk=event.pk)
    require_event_manager(actor, event)
    if event.status == AttendanceEvent.Status.COMPLETED:
        raise ValidationError("Completed events are read-only.")
    for field, value in fields.items():
        setattr(event, field, value)
    event.updated_by = actor
    event.full_clean()
    event.save()
    _audit(event, actor, AuditEvent.Action.ATTENDANCE_EVENT_UPDATED, {"changed_fields": sorted(fields), "scope": _scope(event)})
    return event


def _scope(event):
    return {"diocese_id": event.diocese_id, "deanery_id": event.deanery_id, "parish_id": event.parish_id, "station_id": event.station_id}


@transaction.atomic
def change_event_status(*, event, actor, status):
    event = AttendanceEvent.objects.select_for_update().get(pk=event.pk)
    require_event_manager(actor, event)
    allowed = {
        AttendanceEvent.Status.DRAFT: {AttendanceEvent.Status.OPEN, AttendanceEvent.Status.CANCELLED},
        AttendanceEvent.Status.OPEN: {AttendanceEvent.Status.IN_PROGRESS, AttendanceEvent.Status.CANCELLED},
        AttendanceEvent.Status.IN_PROGRESS: {AttendanceEvent.Status.COMPLETED, AttendanceEvent.Status.CANCELLED},
        AttendanceEvent.Status.COMPLETED: set(),
        AttendanceEvent.Status.CANCELLED: set(),
    }
    if status not in allowed[event.status]:
        raise ValidationError(f"Cannot move an event from {event.get_status_display()} to {status}.")
    event.status = status
    if status == AttendanceEvent.Status.COMPLETED:
        event.completed_at = timezone.now()
    event.updated_by = actor
    event.save()
    _audit(event, actor, AuditEvent.Action.ATTENDANCE_EVENT_UPDATED, {"status": status})
    return event


@transaction.atomic
def assign_event_officer(*, event, actor, user, role, session=None):
    event = AttendanceEvent.objects.select_for_update().get(pk=event.pk)
    require_event_manager(actor, event)
    if event.status == AttendanceEvent.Status.COMPLETED:
        raise ValidationError("Completed events are read-only.")
    assignment = EventOfficerAssignment(
        event=event, user=user, role=role, session=session, assigned_by=actor,
    )
    assignment.full_clean()
    assignment.save()
    _audit(event, actor, AuditEvent.Action.ATTENDANCE_OFFICER_ASSIGNED, {"assigned_user_id": user.pk, "role": role, "session_id": session.pk if session else None})
    return assignment


@transaction.atomic
def create_custom_event_type(*, actor, diocese, name, slug, description="", supports_camping=False):
    require_event_creation_scope(actor, diocese=diocese)
    if not name.strip() or not slug.strip():
        raise ValidationError("A name and slug are required for a custom event type.")
    event_type = AttendanceEventType(
        diocese=diocese, name=name.strip(), slug=slug.strip(),
        description=description.strip(), supports_camping=supports_camping,
        created_by=actor,
    )
    event_type.full_clean()
    event_type.save()
    return event_type


@transaction.atomic
def register_member(*, event, actor, member, notes="", session=None):
    require_event_manager(actor, event)
    if event.status == AttendanceEvent.Status.COMPLETED:
        raise ValidationError("Completed events are read-only.")
    if session and session.event_id != event.pk:
        raise ValidationError("The session does not belong to this event.")
    if not member_in_event_organizational_scope(event=event, member=member):
        raise ValidationError("Registration is limited to members in this event's organizational scope.")
    registration = AttendanceRegistration(event=event, session=session, member=member, registered_by=actor, notes=notes.strip())
    registration.full_clean()
    registration.save()
    _audit(event, actor, AuditEvent.Action.ATTENDANCE_REGISTERED, {"member_id": member.pk, "registration_id": registration.pk})
    return registration


@transaction.atomic
def create_session(*, event, actor, fields):
    from apps.attendance.models import AttendanceSession

    require_event_manager(actor, event)
    if event.status == AttendanceEvent.Status.COMPLETED:
        raise ValidationError("Completed events are read-only.")
    session = AttendanceSession(event=event, **fields)
    session.full_clean()
    session.save()
    _audit(event, actor, AuditEvent.Action.ATTENDANCE_SESSION_CREATED, {"session_id": session.pk, "name": session.name})
    return session
