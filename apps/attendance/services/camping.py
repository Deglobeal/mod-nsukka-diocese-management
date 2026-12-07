from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.attendance.models import (
    AccommodationAssignment, AccommodationUnit, AttendanceEvent,
    AttendanceRecord, CampMovement, RollCallCheckpoint, RollCallResponse,
)
from apps.attendance.services.authorization import member_is_event_participant, require_event_operator, require_event_manager
from apps.attendance.services.attendance import check_out
from apps.attendance.services.windows import lock_window_target


def _audit(event, actor, action, member=None, metadata=None):
    return AuditEvent.objects.create(
        actor=actor,
        actor_name_snapshot=actor.get_full_name().strip() or actor.get_username(),
        action=action,
        content_type=ContentType.objects.get_for_model(AttendanceEvent),
        object_id=event.pk,
        diocese=event.diocese,
        deanery=event.deanery,
        parish=event.parish,
        metadata={"member_id": member.pk if member else None, **(metadata or {})},
    )


@transaction.atomic
def assign_accommodation(*, event, unit, member, actor):
    require_event_manager(actor, event)
    if not member_is_event_participant(event=event, member=member):
        raise ValidationError("Accommodation can only be assigned to an in-scope or registered participant.")
    unit = AccommodationUnit.objects.select_for_update().get(pk=unit.pk, event=event)
    active = AccommodationAssignment.objects.select_for_update().filter(event=event, member=member, released_at__isnull=True).first()
    if active and active.unit_id == unit.pk:
        return active
    occupancy = AccommodationAssignment.objects.filter(unit=unit, released_at__isnull=True).count()
    if occupancy >= unit.capacity:
        raise ValidationError("This accommodation unit is at capacity.")
    if active:
        active.released_at = timezone.now()
        active.released_by = actor
        active.release_reason = "Transferred to another accommodation unit."
        active.save(update_fields=("released_at", "released_by", "release_reason"))
    assignment = AccommodationAssignment.objects.create(event=event, unit=unit, member=member, assigned_by=actor)
    _audit(event, actor, AuditEvent.Action.CAMP_ACCOMMODATION_CHANGED, member, {"unit_id": unit.pk, "unit_name": unit.name, "previous_unit_id": active.unit_id if active else None})
    return assignment


@transaction.atomic
def record_camp_exit(*, event, member, actor, kind, reason, expected_return_at=None, now=None):
    event, _session = lock_window_target(event_id=event.pk)
    require_event_operator(actor, event)
    if not member_is_event_participant(event=event, member=member):
        raise ValidationError("Camp movements can only be recorded for an in-scope or registered participant.")
    if not event.is_camping:
        raise ValidationError("This event is not configured as a camp.")
    if kind == CampMovement.Kind.FINAL_CHECKOUT and (
        not event.check_out_enabled
        or event.check_out_window_status != AttendanceEvent.WindowStatus.OPEN
    ):
        raise ValidationError("The event check-out window is not open.")
    if not reason.strip():
        raise ValidationError({"reason": "Record the reason for leaving the camp."})
    attendance = AttendanceRecord.objects.select_for_update().filter(event=event, member=member, session__isnull=True, checked_in_at__isnull=False, checked_out_at__isnull=True).first()
    if attendance is None:
        raise ValidationError("The member must have an active event check-in before a camp exit can be recorded.")
    if CampMovement.objects.filter(event=event, member=member, closed_at__isnull=True).exists():
        raise ValidationError("This member already has an unresolved camp movement.")
    departed_at = now or timezone.now()
    movement = CampMovement.objects.create(
        event=event, member=member, kind=kind, reason=reason.strip(),
        authorized_by=actor, departed_at=departed_at,
        expected_return_at=expected_return_at,
    )
    movement.full_clean()
    if kind == CampMovement.Kind.FINAL_CHECKOUT:
        attendance.checked_out_at = departed_at
        attendance.checked_out_by = actor
        attendance.status = AttendanceRecord.Status.CHECKED_OUT
        attendance.save(update_fields=("checked_out_at", "checked_out_by", "status", "updated_at"))
        _audit(event, actor, AuditEvent.Action.ATTENDANCE_CHECKED_OUT, member, {"record_id": attendance.pk, "checked_out_at": departed_at.isoformat(), "camp_final_checkout": True})
        movement.closed_at = departed_at
        movement.save(update_fields=("closed_at",))
    else:
        attendance.status = AttendanceRecord.Status.TEMPORARILY_OUT
        attendance.save(update_fields=("status", "updated_at"))
    _audit(event, actor, AuditEvent.Action.CAMP_EXIT_AUTHORIZED, member, {"movement_id": movement.pk, "kind": kind, "expected_return_at": expected_return_at.isoformat() if expected_return_at else None})
    return movement


@transaction.atomic
def confirm_camp_return(*, movement, actor, now=None):
    movement = CampMovement.objects.select_for_update().select_related("event", "member").get(pk=movement.pk)
    require_event_operator(actor, movement.event)
    if movement.kind == CampMovement.Kind.FINAL_CHECKOUT:
        raise ValidationError("Final checkout does not have a return step.")
    if movement.actual_return_at or movement.closed_at:
        raise ValidationError("This camp movement has already been closed.")
    returned_at = now or timezone.now()
    movement.actual_return_at = returned_at
    movement.return_confirmed_by = actor
    movement.returned_by = actor
    movement.closed_at = returned_at
    movement.save(update_fields=("actual_return_at", "return_confirmed_by", "returned_by", "closed_at"))
    attendance = AttendanceRecord.objects.select_for_update().filter(event=movement.event, member=movement.member, session__isnull=True, checked_out_at__isnull=True).first()
    if attendance:
        attendance.status = AttendanceRecord.Status.PRESENT
        attendance.save(update_fields=("status", "updated_at"))
    _audit(movement.event, actor, AuditEvent.Action.CAMP_RETURN_RECORDED, movement.member, {"movement_id": movement.pk, "actual_return_at": returned_at.isoformat()})
    return movement


@transaction.atomic
def create_roll_call(*, event, actor, name, kind, scheduled_at, session=None):
    require_event_manager(actor, event)
    checkpoint = RollCallCheckpoint(
        event=event, session=session, name=name.strip(), kind=kind,
        scheduled_at=scheduled_at,
    )
    checkpoint.full_clean()
    checkpoint.save()
    return checkpoint


@transaction.atomic
def open_roll_call(*, checkpoint, actor, now=None):
    checkpoint = RollCallCheckpoint.objects.select_for_update().select_related("event").get(pk=checkpoint.pk)
    require_event_operator(actor, checkpoint.event, session=checkpoint.session)
    if checkpoint.opened_at or checkpoint.closed_at:
        raise ValidationError("This roll call is already open or complete.")
    checkpoint.opened_at = now or timezone.now()
    checkpoint.opened_by = actor
    checkpoint.save(update_fields=("opened_at", "opened_by"))
    _audit(checkpoint.event, actor, AuditEvent.Action.CAMP_ROLL_CALL_RECORDED, metadata={"checkpoint_id": checkpoint.pk, "action": "opened"})
    return checkpoint


@transaction.atomic
def record_roll_call(*, checkpoint, member, actor, present=True, note=""):
    checkpoint = RollCallCheckpoint.objects.select_for_update(of=("self",)).select_related("event", "session").get(pk=checkpoint.pk)
    require_event_operator(actor, checkpoint.event, session=checkpoint.session)
    if not checkpoint.opened_at or checkpoint.closed_at:
        raise ValidationError("Open the roll call before recording responses.")
    if not member_is_event_participant(event=checkpoint.event, member=member, session=checkpoint.session):
        raise ValidationError("Roll-call responses are limited to in-scope or registered participants.")
    response = RollCallResponse.objects.create(
        checkpoint=checkpoint, member=member, present=present,
        recorded_by=actor, note=note.strip(),
    )
    _audit(checkpoint.event, actor, AuditEvent.Action.CAMP_ROLL_CALL_RECORDED, member, {"checkpoint_id": checkpoint.pk, "present": present})
    return response


@transaction.atomic
def close_roll_call(*, checkpoint, actor, now=None):
    checkpoint = RollCallCheckpoint.objects.select_for_update(of=("self",)).select_related("event", "session").get(pk=checkpoint.pk)
    require_event_operator(actor, checkpoint.event, session=checkpoint.session)
    if not checkpoint.opened_at or checkpoint.closed_at:
        raise ValidationError("This roll call cannot be closed in its current state.")
    checkpoint.closed_at = now or timezone.now()
    checkpoint.closed_by = actor
    checkpoint.save(update_fields=("closed_at", "closed_by"))
    _audit(checkpoint.event, actor, AuditEvent.Action.CAMP_ROLL_CALL_RECORDED, metadata={"checkpoint_id": checkpoint.pk, "action": "closed"})
    return checkpoint
