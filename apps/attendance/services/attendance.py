from dataclasses import dataclass
from datetime import timedelta

from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import models
from django.db import IntegrityError, models, transaction
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.attendance.models import (
    AttendanceEvent, AttendanceRecord, AttendanceSession,
    EventOfficerAssignment, SpecialAttendanceAuthorization,
)
from apps.attendance.services.authorization import (
    can_manage_event, is_diocesan_leader, member_is_event_participant, require_event_operator,
)
from apps.attendance.services.windows import lock_window_target
from apps.identity_cards.models import MembershipCard, MembershipIdentity
from apps.identity_cards.services.official_identity import resolve_active_official_identity
from apps.members.models import Member
from apps.verification.models import MembershipApplication


@dataclass(frozen=True)
class AttendanceIdentity:
    member: Member
    permanent_membership_id: str
    membership_status: str
    card_status: str
    card_is_valid: bool
    verification_method: str
    decision: str
    message: str


def _audit(*, event, actor, action, member=None, metadata=None):
    return AuditEvent.objects.create(
        actor=actor,
        actor_name_snapshot=(actor.get_full_name().strip() or actor.get_username()) if actor else "System",
        action=action,
        content_type=ContentType.objects.get_for_model(AttendanceEvent),
        object_id=event.pk,
        diocese=event.diocese,
        deanery=event.deanery,
        parish=event.parish,
        metadata={"member_id": member.pk if member else None, **(metadata or {})},
    )


def _membership_status(member):
    latest_application = MembershipApplication.objects.filter(member=member).order_by("-submitted_at", "-pk").first()
    if latest_application and latest_application.stage == MembershipApplication.Stage.REJECTED:
        return "rejected"
    return {
        Member.Status.ACTIVE: "active",
        Member.Status.SUSPENDED: "suspended",
        Member.Status.PENDING_REVIEW: "pending",
        Member.Status.TRANSFERRED: "transferred",
        Member.Status.DECEASED: "revoked",
        Member.Status.RETIRED: "retired",
    }.get(member.status, member.status)


def _card_valid_for_member(card, member):
    if not card or card.member_id != member.pk or not card.is_valid_credential:
        return False
    identity = MembershipIdentity.objects.filter(member=member).first()
    active_identity = resolve_active_official_identity(member)
    return bool(
        identity
        and active_identity
        and card.official_membership_id == active_identity.official_membership_id
    )


def _lookup_member_by_mod_id(identifier):
    identifier = (identifier or "").strip()
    if not identifier:
        return None
    if identifier.lower().startswith("member:"):
        try:
            return Member.objects.filter(pk=int(identifier.split(":", 1)[1])).first()
        except (TypeError, ValueError):
            return None
    try:
        identity = MembershipIdentity.objects.select_related("member").get(official_membership_id__iexact=identifier)
    except MembershipIdentity.DoesNotExist:
        return None
    return identity.member


def resolve_attendance_identity(*, event, officer, token="", membership_id="", session=None):
    require_event_operator(officer, event, session=session)
    card = None
    member = None
    method = AttendanceRecord.VerificationMethod.MEMBERSHIP_QR
    if token:
        try:
            card = MembershipCard.objects.select_for_update().select_related("member").get(verification_token=token)
        except (MembershipCard.DoesNotExist, ValueError):
            _audit(event=event, actor=officer, action=AuditEvent.Action.ATTENDANCE_BLOCKED, metadata={"attempt": "unknown_card_credential"})
            raise ValidationError("This card credential is unknown. Search by permanent MOD ID for alternative verification.")
        member = card.member
        if not card.is_valid_credential:
            effective_status = card.effective_status
            _audit(event=event, actor=officer, action=AuditEvent.Action.ATTENDANCE_BLOCKED, member=member, metadata={"attempt": "blocked_card", "card_status": effective_status})
            return AttendanceIdentity(member, _permanent_id(member), _membership_status(member), effective_status, False, method, "blocked_card", "This card is lost, stolen, expired, suspended or revoked. Do not accept its QR credential.")
    else:
        method = AttendanceRecord.VerificationMethod.MOD_ID
        member = _lookup_member_by_mod_id(membership_id)
        if member is None:
            _audit(event=event, actor=officer, action=AuditEvent.Action.ATTENDANCE_BLOCKED, metadata={"attempt": "unknown_membership_id"})
            raise ValidationError("No member was found with this MOD ID.")
        card = MembershipCard.objects.filter(member=member, status=MembershipCard.Status.ACTIVE).order_by("-issued_at").first()

    if not member_is_event_participant(event=event, member=member, session=session):
        _audit(event=event, actor=officer, action=AuditEvent.Action.ATTENDANCE_BLOCKED, metadata={"attempt": "member_outside_event_scope"})
        raise ValidationError("This member is not in the event's organizational scope or registered participant list.")

    membership_status = _membership_status(member)
    card_valid = _card_valid_for_member(card, member)
    permanent_id = _permanent_id(member)
    if membership_status in {"rejected", "revoked", "transferred", "deceased", "retired"}:
        decision, message = "special_approval_required", "Membership is not currently active. Admission requires event-specific approval from diocesan leadership."
    elif membership_status in {"suspended", "pending"}:
        decision, message = "special_approval_required", "Review the member's status and obtain event-specific approval before admission."
    elif not card_valid:
        decision, message = "alternative_verification_required", "The card credential is not current. Confirm the member by photograph and permanent MOD ID, then record alternative verification."
        method = AttendanceRecord.VerificationMethod.ALTERNATIVE
    else:
        decision, message = "eligible", "Identity and active membership card verified. Confirm the photograph before check-in."
    return AttendanceIdentity(member, permanent_id, membership_status, card.effective_status if card else "missing", card_valid, method, decision, message)


def _permanent_id(member):
    return MembershipIdentity.objects.filter(member=member).values_list("official_membership_id", flat=True).first() or ""


@transaction.atomic
def process_attendance_scan(*, event, session, officer, token="", membership_id="", method=None, verification_note="", now=None):
    """Resolve and record the next valid attendance operation under the window lock."""
    event, session = lock_window_target(
        event_id=event.pk, session_id=session.pk if session is not None else None,
    )
    require_event_operator(officer, event, session=session)
    if event.status == AttendanceEvent.Status.COMPLETED:
        raise ValidationError("This event is completed. Attendance operations are read-only.")
    if event.status == AttendanceEvent.Status.CANCELLED:
        raise ValidationError("Attendance is unavailable for a cancelled event.")
    identity = resolve_attendance_identity(
        event=event, officer=officer, token=token, membership_id=membership_id,
        session=session,
    )
    if identity.decision == "blocked_card":
        raise ValidationError(identity.message)
    member = Member.objects.select_for_update().get(pk=identity.member.pk)
    record_qs = AttendanceRecord.objects.select_for_update(of=("self",)).filter(
        event=event, session=session, member=member,
    )
    record = record_qs.first()
    target = session or event
    checkin_open = event.check_in_enabled and target.check_in_window_status == AttendanceEvent.WindowStatus.OPEN
    checkout_open = event.check_out_enabled and target.check_out_window_status == AttendanceEvent.WindowStatus.OPEN
    active_approval = None
    if identity.decision == "special_approval_required":
        active_approval = SpecialAttendanceAuthorization.objects.filter(
            event=event, member=member, revoked_at__isnull=True,
            membership_status_at_approval=identity.membership_status,
        ).filter(models.Q(session__isnull=True) | models.Q(session=session) if session else models.Q(session__isnull=True)).order_by("-authorized_at").first()
    if record and record.checked_out_at:
        _audit(event=event, actor=officer, action=AuditEvent.Action.ATTENDANCE_BLOCKED, member=member,
               metadata={"attempt": "duplicate_checkout", "session_id": session.pk if session else None,
                         "permanent_membership_id": _permanent_id(member)})
        return {"operation": "already_checked_out", "message": "This member has already checked out.", "identity": identity, "record": record}
    if record and record.checked_in_at:
        if not checkout_open:
            _audit(event=event, actor=officer, action=AuditEvent.Action.ATTENDANCE_BLOCKED, member=member,
                   metadata={"attempt": "checkout_window_closed", "session_id": session.pk if session else None,
                             "permanent_membership_id": _permanent_id(member)})
            return {"operation": "checkout_closed", "message": "This member is already checked in. Checkout has not opened yet.", "identity": identity, "record": record}
        checked = check_out(record=record, officer=officer, now=now, method=method)
        return {"operation": "checked_out", "message": "CHECK-OUT SUCCESSFUL", "identity": identity, "record": checked}
    if not checkin_open:
        _audit(event=event, actor=officer, action=AuditEvent.Action.ATTENDANCE_BLOCKED, member=member,
               metadata={"attempt": "checkin_window_closed", "session_id": session.pk if session else None,
                         "permanent_membership_id": _permanent_id(member)})
        return {"operation": "checkin_closed", "message": "The check-in window is closed. This member cannot be checked in.", "identity": identity, "record": record}
    approval = active_approval
    if identity.decision == "alternative_verification_required" and not verification_note.strip():
        return {"operation": "review", "message": identity.message, "identity": identity}
    if identity.decision == "special_approval_required" and not approval:
        return {"operation": "review", "message": identity.message, "identity": identity}
    checked = check_in(
        event=event, session=session, officer=officer,
        card_token=token, membership_id=membership_id, now=now, method=method,
        verification_note=verification_note, special_authorization=approval,
    )
    return {"operation": "checked_in", "message": "CHECK-IN SUCCESSFUL", "identity": identity, "record": checked}


@transaction.atomic
def authorize_special_attendance(*, event, session, member, actor, reason_category, reason, restricted_details=""):
    if event.status == AttendanceEvent.Status.COMPLETED:
        raise ValidationError("Completed events are read-only.")
    if session and session.event_id != event.pk:
        raise ValidationError("The session does not belong to this event.")
    status = _membership_status(member)
    if status == "active":
        raise ValidationError("Active members do not need special attendance approval.")
    if not can_manage_event(actor, event):
        # Supervisors/officers may not authorize exceptional attendance.
        raise PermissionDenied("Only an authorized event manager may approve special attendance.")
    if not member_is_event_participant(event=event, member=member, session=session):
        raise PermissionDenied("Special attendance approval is limited to this event's scope or registered participants.")
    if status not in {"active", "suspended", "pending"} and not is_diocesan_leader(actor, event.diocese_id):
        raise PermissionDenied("Inactive, rejected or revoked membership exceptions require diocesan leadership approval.")
    authorization = SpecialAttendanceAuthorization.objects.create(
        event=event, session=session, member=member,
        membership_status_at_approval=status,
        reason_category=reason_category, reason=reason.strip(),
        restricted_details=restricted_details.strip(), authorized_by=actor,
    )
    _audit(event=event, actor=actor, action=AuditEvent.Action.ATTENDANCE_SPECIAL_APPROVED, member=member, metadata={"session_id": session.pk if session else None, "membership_status": status, "reason_category": reason_category, "authorization_id": authorization.pk})
    return authorization


@transaction.atomic
def revoke_special_attendance_authorization(*, authorization, actor):
    authorization = SpecialAttendanceAuthorization.objects.select_for_update().select_related("event", "member").get(pk=authorization.pk)
    if not can_manage_event(actor, authorization.event):
        raise PermissionDenied("Only an authorized event manager may revoke special attendance approval.")
    if authorization.event.status == AttendanceEvent.Status.COMPLETED:
        raise ValidationError("Completed events are read-only.")
    if authorization.revoked_at:
        raise ValidationError("This approval has already been revoked.")
    authorization.revoked_at = timezone.now()
    authorization.revoked_by = actor
    authorization.save(update_fields=("revoked_at", "revoked_by"))
    _audit(event=authorization.event, actor=actor, action=AuditEvent.Action.ATTENDANCE_SPECIAL_REVOKED, member=authorization.member, metadata={"authorization_id": authorization.pk, "session_id": authorization.session_id})
    return authorization


def record_blocked_attempt(*, event, actor, member=None, session=None, reason=""):
    return _audit(event=event, actor=actor, action=AuditEvent.Action.ATTENDANCE_BLOCKED, member=member, metadata={"attempt": "check_in_denied", "session_id": session.pk if session else None, "reason": reason[:300]})


@transaction.atomic
def check_in(*, event, session, officer, card_token="", membership_id="", verification_note="", special_authorization=None, station_label="", now=None, method=None):
    event, session = lock_window_target(
        event_id=event.pk, session_id=session.pk if session is not None else None,
    )
    require_event_operator(officer, event, session=session)
    if event.status in {AttendanceEvent.Status.CANCELLED, AttendanceEvent.Status.COMPLETED}:
        raise ValidationError("Attendance check-in is unavailable for a cancelled or completed event.")
    if not event.check_in_enabled:
        raise ValidationError("Check-in is disabled for this event.")
    check_in_window_status = session.check_in_window_status if session else event.check_in_window_status
    if check_in_window_status != AttendanceEvent.WindowStatus.OPEN:
        raise ValidationError("The check-in window is not open.")
    if session and session.event_id != event.pk:
        raise ValidationError("The selected session does not belong to this event.")
    identity = resolve_attendance_identity(
        event=event, officer=officer, token=card_token, membership_id=membership_id, session=session,
    )
    if identity.decision == "blocked_card":
        raise ValidationError(identity.message)
    if not identity.card_is_valid and not verification_note.strip():
        raise ValidationError({"verification_note": "Describe the independent identity check before check-in."})
    member = Member.objects.select_for_update().get(pk=identity.member.pk)
    membership_status = _membership_status(member)
    if membership_status != "active":
        authorization_session_matches = (
            special_authorization is not None
            and (
                special_authorization.session_id is None
                or special_authorization.session_id == (session.pk if session else None)
            )
        )
        if not special_authorization or special_authorization.event_id != event.pk or special_authorization.member_id != member.pk or special_authorization.revoked_at or special_authorization.membership_status_at_approval != membership_status or not authorization_session_matches:
            _audit(event=event, actor=officer, action=AuditEvent.Action.ATTENDANCE_BLOCKED, member=member, metadata={"attempt": "member_status_requires_approval", "membership_status": membership_status, "session_id": session.pk if session else None})
            raise ValidationError("This member's status requires valid event-specific special approval.")
    verification_method = method or identity.verification_method
    if verification_note.strip() and not identity.card_is_valid:
        verification_method = AttendanceRecord.VerificationMethod.ALTERNATIVE
    checkin_at = now or timezone.now()
    scheduled_start = session.starts_at if session else event.starts_at
    late_after_minutes = session.late_after_minutes if session else event.late_after_minutes
    late_threshold = scheduled_start + timedelta(minutes=late_after_minutes)
    initial_status = AttendanceRecord.Status.LATE if checkin_at > late_threshold else AttendanceRecord.Status.PRESENT
    record = AttendanceRecord.objects.select_for_update(of=("self",)).filter(
        event=event, session=session, member=member,
    ).first()
    if record and record.checked_in_at:
        raise ValidationError("This member is already checked in for this event or session.")
    if record is None:
        record = AttendanceRecord(event=event, session=session, member=member)
    record.status = initial_status
    record.membership_status_at_checkin = membership_status
    record.card_status_at_checkin = identity.card_status
    record.verification_method = verification_method
    record.verification_note = verification_note.strip()
    record.station_label = station_label.strip()[:100]
    record.checked_in_at = checkin_at
    record.checked_in_by = officer
    record.special_authorization = special_authorization
    record.full_clean()
    try:
        record.save()
    except IntegrityError as exc:
        raise ValidationError("This member is already checked in for this event or session.") from exc
    _audit(event=event, actor=officer, action=AuditEvent.Action.ATTENDANCE_CHECKED_IN, member=member, metadata={"record_id": record.pk, "session_id": session.pk if session else None, "membership_status": membership_status, "card_status": identity.card_status, "verification_method": verification_method, "permanent_membership_id": _permanent_id(member), "station_label": record.station_label, "special_authorization_id": special_authorization.pk if special_authorization else None})
    return record


@transaction.atomic
def check_out(*, record, officer, now=None, left_early=False, method=None):
    # Follow the same event -> session -> attendance row order as check-in and
    # camp checkout so closing a window cannot race with a pending checkout.
    record_reference = AttendanceRecord.objects.only("event_id", "session_id").get(pk=record.pk)
    event, session = lock_window_target(
        event_id=record_reference.event_id,
        session_id=record_reference.session_id,
    )
    # `session` is nullable, so select_related() introduces an outer join.
    # Restrict the row lock to AttendanceRecord to avoid PostgreSQL attempting
    # to lock the nullable joined row while retaining the related data and lock.
    record = AttendanceRecord.objects.select_for_update(of=("self",)).select_related(
        "event", "session", "member",
    ).get(pk=record.pk, event_id=event.pk, session_id=record_reference.session_id)
    record.event = event
    record.session = session
    require_event_operator(officer, record.event, session=record.session)
    if record.event.status == AttendanceEvent.Status.COMPLETED:
        raise ValidationError("This event is completed. Attendance operations are read-only.")
    if not record.event.check_out_enabled:
        raise ValidationError("Check-out is disabled for this event.")
    checkout_window_status = record.session.check_out_window_status if record.session_id else record.event.check_out_window_status
    if checkout_window_status != AttendanceEvent.WindowStatus.OPEN:
        raise ValidationError("The check-out window is not open.")
    if record.event.is_camping:
        raise ValidationError("Use the officer-controlled camp final-checkout workflow for camping events.")
    if not record.checked_in_at:
        raise ValidationError("A member must be checked in before check-out.")
    if record.checked_out_at:
        raise ValidationError("This member has already been checked out.")
    record.checked_out_at = now or timezone.now()
    record.checked_out_by = officer
    record.check_out_method = method or record.verification_method
    record.status = AttendanceRecord.Status.LEFT_EARLY if left_early else AttendanceRecord.Status.CHECKED_OUT
    record.save(update_fields=("checked_out_at", "checked_out_by", "check_out_method", "status", "updated_at"))
    _audit(event=record.event, actor=officer, action=AuditEvent.Action.ATTENDANCE_CHECKED_OUT, member=record.member, metadata={"record_id": record.pk, "session_id": record.session_id, "checked_out_at": record.checked_out_at.isoformat(), "status": record.status, "verification_method": record.check_out_method, "permanent_membership_id": _permanent_id(record.member)})
    return record


@transaction.atomic
def correct_attendance(*, record, actor, status, reason, checked_in_at=None, checked_out_at=None):
    record = AttendanceRecord.objects.select_for_update().select_related("event", "member").get(pk=record.pk)
    if not can_manage_event(actor, record.event):
        raise PermissionDenied("Only an authorized event manager may correct attendance.")
    if record.event.status == AttendanceEvent.Status.COMPLETED:
        raise ValidationError("Completed events are read-only.")
    if not reason.strip():
        raise ValidationError({"reason": "Explain the attendance correction."})
    record.status = status
    if checked_in_at is not None:
        record.checked_in_at = checked_in_at
    if checked_out_at is not None:
        record.checked_out_at = checked_out_at
    record.correction_reason = reason.strip()
    record.corrected_by = actor
    record.corrected_at = timezone.now()
    record.full_clean()
    record.save()
    _audit(event=record.event, actor=actor, action=AuditEvent.Action.ATTENDANCE_CORRECTED, member=record.member, metadata={"record_id": record.pk, "status": status, "reason": reason.strip(), "session_id": record.session_id})
    return record


@transaction.atomic
def record_attendance_decision(*, event, session, member, actor, status, reason):
    """Record an audited absent/excused decision for an event participant."""
    if not can_manage_event(actor, event):
        raise PermissionDenied("Only an authorized event manager may record absence decisions.")
    if event.status == AttendanceEvent.Status.COMPLETED:
        raise ValidationError("Completed events are read-only.")
    if status not in {AttendanceRecord.Status.ABSENT, AttendanceRecord.Status.EXCUSED}:
        raise ValidationError("Attendance decisions must be Absent or Excused.")
    if not reason.strip():
        raise ValidationError({"reason": "Explain the absence or excuse."})
    if not member_is_event_participant(event=event, member=member, session=session):
        raise PermissionDenied("Attendance decisions are limited to in-scope or registered participants.")
    existing = AttendanceRecord.objects.select_for_update().filter(
        event=event, session=session, member=member,
    ).first()
    if existing:
        raise ValidationError("An attendance record already exists; use the correction action.")
    record = AttendanceRecord(
        event=event, session=session, member=member, status=status,
        correction_reason=reason.strip(), corrected_by=actor,
        corrected_at=timezone.now(),
    )
    record.full_clean()
    record.save()
    _audit(event=event, actor=actor, action=AuditEvent.Action.ATTENDANCE_CORRECTED, member=member, metadata={"record_id": record.pk, "status": status, "reason": reason.strip(), "session_id": session.pk if session else None, "decision": True})
    return record
