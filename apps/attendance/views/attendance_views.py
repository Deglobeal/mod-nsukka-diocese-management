import mimetypes
import re
import uuid

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.attendance.forms import (
    AccommodationUnitForm, AttendanceEventForm, AttendanceEventTypeForm, AttendanceRegistrationForm, AttendanceSessionForm,
    CampMovementForm, CheckInForm, OfficerAssignmentForm, RollCallForm,
    SpecialAuthorizationForm,
)
from apps.attendance.models import (
    AccommodationAssignment, AttendanceEvent, AttendanceRecord,
    CampMovement, EventOfficerAssignment, RollCallCheckpoint,
    SpecialAttendanceAuthorization,
)
from apps.attendance.selectors.dashboard import attendance_dashboard, event_detail_data, member_attendance_history
from apps.attendance.services.attendance import (
    authorize_special_attendance, check_in, check_out, correct_attendance,
    process_attendance_scan, record_attendance_decision, record_blocked_attempt, resolve_attendance_identity,
)
from apps.attendance.services.authorization import (
    active_diocese_ids, assigned_sessions, authorized_events, can_manage_event, is_event_wide_operator,
    member_is_event_participant,
    require_event_manager, require_event_operator,
)
from apps.attendance.services.camping import (
    assign_accommodation, close_roll_call, confirm_camp_return,
    create_roll_call, open_roll_call, record_camp_exit, record_roll_call,
)
from apps.attendance.services.events import (
    assign_event_officer, change_event_status, create_custom_event_type,
    create_event, create_session, register_member, update_event,
)
from apps.attendance.services.reports import nominal_roll_pdf, nominal_roll_xlsx
from apps.attendance.services.windows import change_window, record_programme_transition
from apps.members.models import Member, MemberAccount
from apps.members.presentation.dashboard_shell import (
    member_dashboard_shell_context,
)
from apps.verification.models import MembershipApplication
from apps.accounts.models import OfficeAssignment
from apps.chairman.navigation import diocesan_dashboard_shell_context
from apps.verification.views.membership_review_dashboard_view import (
    office_review_shell_context,
)


TOKEN_RE = re.compile(r"(?:/identity-cards/verify/)?([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[1-8][0-9a-fA-F]{3}-[89abAB][0-9a-fA-F]{3}-[0-9a-fA-F]{12})/?$")


def _attendance_shell_context(request, event=None):
    """Select a presentation shell from the user's existing scoped account."""
    try:
        return diocesan_dashboard_shell_context(
            request, active_section="attendance"
        ) | {"dashboard_template": "chairman/layout.html"}
    except PermissionDenied:
        pass

    assignments = OfficeAssignment.objects.filter(
        user=request.user, is_active=True
    ).select_related("diocese", "deanery", "parish")
    if event is not None:
        if event.parish_id:
            assignments = assignments.filter(parish_id=event.parish_id)
        elif event.deanery_id:
            assignments = assignments.filter(deanery_id=event.deanery_id)
        else:
            assignments = assignments.filter(diocese_id=event.diocese_id)
    assignment = assignments.order_by("role", "diocese_id").first()
    if assignment and assignment.role == OfficeAssignment.Role.PARISH_ADMIN:
        return office_review_shell_context(
            request, dashboard_level="parish", active_page="attendance"
        )
    if assignment and assignment.role == OfficeAssignment.Role.DEANERY_ADMIN:
        return office_review_shell_context(
            request, dashboard_level="deanery", active_page="attendance"
        )

    return {
        "shell_variant": "office",
        "shell_sidebar_id": "attendance-nav",
        "shell_home_url": reverse("attendance:dashboard"),
        "sidebar_label": "Attendance operations",
        "shell_heading": None,
        "page_title": None,
        "navigation_groups": [{"label": "Attendance", "items": [
            {"label": "Attendance Dashboard", "icon": "◉", "href": reverse("attendance:dashboard"), "active": event is None},
        ]}],
        "bottom_navigation": [],
        "show_application_footer": True,
    }


def _event(event_id, user):
    return get_object_or_404(authorized_events(user), pk=event_id)


@login_required
def dashboard(request):
    events = attendance_dashboard(request.user, params=request.GET)
    from apps.attendance.models import AttendanceEventType
    return render(request, "attendance/dashboard.html", {
        **_attendance_shell_context(request),
        "event_rows": events,
        "event_types": AttendanceEventType.objects.filter(is_active=True).filter(
            Q(diocese__isnull=True) | Q(diocese_id__in=active_diocese_ids(request.user))
        ),
        "statuses": AttendanceEvent.Status.choices,
        "filters": request.GET,
    })


@login_required
def event_type_create(request):
    if request.method == "POST":
        form = AttendanceEventTypeForm(request.POST, user=request.user)
        if form.is_valid():
            data = form.cleaned_data
            try:
                create_custom_event_type(
                    actor=request.user, diocese=data["diocese"],
                    name=data["name"], slug=data["slug"],
                    description=data["description"],
                    supports_camping=data["supports_camping"],
                )
            except (PermissionDenied, ValidationError, IntegrityError) as exc:
                form.add_error(None, str(exc))
            else:
                messages.success(request, "Custom attendance event type created.")
                return redirect("attendance:dashboard")
    else:
        form = AttendanceEventTypeForm(user=request.user)
    return render(request, "attendance/event_type_form.html", {
        **_attendance_shell_context(request), "form": form,
    })


@login_required
def event_create(request):
    if request.method == "POST":
        form = AttendanceEventForm(request.POST, user=request.user)
        if form.is_valid():
            fields = dict(form.cleaned_data)
            event_type = fields.pop("event_type")
            try:
                event = create_event(actor=request.user, event_type=event_type, fields=fields)
            except (PermissionDenied, ValidationError) as exc:
                form.add_error(None, str(exc))
            else:
                messages.success(request, "Attendance event created.")
                return redirect("attendance:event-detail", event_id=event.pk)
    else:
        form = AttendanceEventForm(user=request.user)
    return render(request, "attendance/event_form.html", {
        **_attendance_shell_context(request), "form": form,
        "heading": "Create attendance record",
    })


@login_required
def event_edit(request, event_id):
    event = _event(event_id, request.user)
    require_event_manager(request.user, event)
    if request.method == "POST":
        form = AttendanceEventForm(request.POST, user=request.user, instance=event)
        if form.is_valid():
            fields = dict(form.cleaned_data)
            fields.pop("event_type", None)
            try:
                event = update_event(event=event, actor=request.user, fields=fields)
            except (PermissionDenied, ValidationError) as exc:
                form.add_error(None, str(exc))
            else:
                messages.success(request, "Attendance event updated.")
                return redirect("attendance:event-detail", event_id=event.pk)
    else:
        form = AttendanceEventForm(user=request.user, instance=event)
    return render(request, "attendance/event_form.html", {
        **_attendance_shell_context(request, event), "form": form,
        "heading": "Edit attendance record", "event": event,
    })


@login_required
def event_detail(request, event_id):
    event = _event(event_id, request.user)
    manager = can_manage_event(request.user, event)
    can_edit = manager and event.status != AttendanceEvent.Status.COMPLETED
    event_wide = manager or is_event_wide_operator(request.user, event)
    visible_sessions = event.sessions.all() if event_wide else assigned_sessions(request.user, event)
    if not event_wide and not visible_sessions.exists():
        raise PermissionDenied("An active assignment to this event or session is required.")
    session_ids = None if event_wide else visible_sessions.values_list("pk", flat=True)
    visible_records = event.attendance_records.select_related("member", "session").order_by("-checked_in_at")
    if not event_wide:
        visible_records = visible_records.filter(session_id__in=session_ids)
    record_rows = list(visible_records[:100])
    checkout_record_ids = {
        record.pk for record in record_rows
        if event.check_out_enabled
        and not event.is_camping
        and record.checked_in_at
        and not record.checked_out_at
        and (
            record.session.check_out_window_status if record.session_id
            else event.check_out_window_status
        ) == AttendanceEvent.WindowStatus.OPEN
    }
    return render(request, "attendance/event_detail.html", {
        **_attendance_shell_context(request, event),
        "event": event,
        "can_manage": can_edit,
        "event_wide": event_wide,
        "event_window_controls": can_edit,
        "session_window_control_ids": set(visible_sessions.values_list("pk", flat=True)) if can_edit else set(),
        "summary": event_detail_data(event, can_manage=manager, session_ids=session_ids),
        "sessions": visible_sessions,
        "officers": event.officer_assignments.filter(is_active=True).filter(Q(session__isnull=True) | Q(session__in=visible_sessions)).select_related("user", "session"),
        "records": record_rows,
        "checkout_record_ids": checkout_record_ids,
        "units": event.accommodation_units.all() if event.is_camping and event_wide else (),
        "movements": event.camp_movements.select_related("member").filter(closed_at__isnull=True) if event.is_camping and event_wide else (),
        "roll_calls": event.roll_calls.all() if event.is_camping and event_wide else (),
        "registrations": event.registrations.filter(status="registered").select_related("member", "member__membership_identity", "session")[:200] if event_wide else (),
        "camp_unit_form": AccommodationUnitForm(event=event) if can_edit and event.is_camping else None,
        "session_form": AttendanceSessionForm() if can_edit else None,
        "officer_form": OfficerAssignmentForm(event=event, actor=request.user) if can_edit else None,
        "roll_call_form": RollCallForm(event=event) if can_edit and event.is_camping else None,
        "registration_form": AttendanceRegistrationForm(event=event) if can_edit else None,
        "can_view_full_reports": event_wide,
        "attendance_status_choices": AttendanceRecord.Status.choices,
    })


@login_required
@require_POST
def event_status(request, event_id, status):
    event = _event(event_id, request.user)
    try:
        change_event_status(event=event, actor=request.user, status=status)
    except ValidationError as exc:
        messages.error(request, "; ".join(exc.messages))
    else:
        messages.success(request, "Event status updated.")
    return redirect("attendance:event-detail", event_id=event.pk)


@login_required
@require_POST
def attendance_window_action(request, event_id, window, action, session_id=None):
    event = _event(event_id, request.user)
    from apps.attendance.models import AttendanceSession
    session = get_object_or_404(AttendanceSession, pk=session_id, event=event) if session_id else None
    try:
        change_window(
            event=event, actor=request.user, window=window, action=action,
            reason=request.POST.get("reason", ""), session=session,
        )
    except (PermissionDenied, ValidationError) as exc:
        messages.error(request, "; ".join(exc.messages) if isinstance(exc, ValidationError) else str(exc))
    else:
        result_word = {"open": "opened", "close": "closed", "reopen": "reopened"}[action]
        messages.success(request, f"{window.title()} window {result_word}.")
    return redirect("attendance:event-detail", event_id=event.pk)


@login_required
@require_POST
def programme_action(request, event_id, action):
    event = _event(event_id, request.user)
    try:
        record_programme_transition(
            event=event, actor=request.user, action=action,
            reason=request.POST.get("reason", ""),
        )
    except (PermissionDenied, ValidationError) as exc:
        messages.error(request, "; ".join(exc.messages) if isinstance(exc, ValidationError) else str(exc))
    else:
        messages.success(request, f"Actual programme {action} recorded.")
    return redirect("attendance:event-detail", event_id=event.pk)


@login_required
@require_POST
def session_add(request, event_id):
    event = _event(event_id, request.user)
    require_event_manager(request.user, event)
    form = AttendanceSessionForm(request.POST)
    if form.is_valid():
        try:
            create_session(event=event, actor=request.user, fields=form.cleaned_data)
        except ValidationError as exc:
            messages.error(request, "; ".join(exc.messages))
        else:
            messages.success(request, "Session added.")
    else:
        messages.error(request, "Check the session details and try again.")
    return redirect("attendance:event-detail", event_id=event.pk)


@login_required
@require_POST
def registration_add(request, event_id):
    event = _event(event_id, request.user)
    require_event_manager(request.user, event)
    form = AttendanceRegistrationForm(request.POST, event=event)
    if form.is_valid():
        try:
            register_member(event=event, actor=request.user, member=form.cleaned_data["member"], notes=form.cleaned_data["notes"], session=form.cleaned_data["session"])
        except (PermissionDenied, ValidationError, IntegrityError) as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, "Member registered for this attendance event.")
    else:
        messages.error(request, "Check the participant and registration details.")
    return redirect("attendance:event-detail", event_id=event.pk)


@login_required
@require_POST
def attendance_decision(request, event_id, member_id):
    event = _event(event_id, request.user)
    member = get_object_or_404(Member, pk=member_id)
    session_id = request.POST.get("session") or None
    from apps.attendance.models import AttendanceSession
    session = get_object_or_404(AttendanceSession, pk=session_id, event=event) if session_id else None
    try:
        record_attendance_decision(
            event=event, session=session, member=member, actor=request.user,
            status=request.POST.get("status", ""), reason=request.POST.get("reason", ""),
        )
    except (PermissionDenied, ValidationError) as exc:
        messages.error(request, "; ".join(exc.messages) if isinstance(exc, ValidationError) else str(exc))
    else:
        messages.success(request, "Attendance decision recorded.")
    return redirect("attendance:event-detail", event_id=event.pk)


@login_required
@require_POST
def officer_add(request, event_id):
    event = _event(event_id, request.user)
    require_event_manager(request.user, event)
    form = OfficerAssignmentForm(request.POST, event=event, actor=request.user)
    if form.is_valid():
        try:
            assign_event_officer(event=event, actor=request.user, user=form.cleaned_data["user"], role=form.cleaned_data["role"], session=form.cleaned_data["session"])
        except (PermissionDenied, ValidationError, IntegrityError) as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, "Attendance officer assigned.")
    else:
        messages.error(request, "Check the officer assignment details.")
    return redirect("attendance:event-detail", event_id=event.pk)


def _parse_credential(value):
    value = (value or "").strip()
    match = TOKEN_RE.search(value)
    if match:
        return {"token": str(uuid.UUID(match.group(1))), "membership_id": ""}
    return {"token": "", "membership_id": value.upper()}


@login_required
def scanner(request, event_id, session_id=None):
    event = _event(event_id, request.user)
    from apps.attendance.models import AttendanceSession
    session = get_object_or_404(AttendanceSession, pk=session_id, event=event) if session_id else None
    require_event_operator(request.user, event, session=session)
    if event.status == AttendanceEvent.Status.COMPLETED and not can_manage_event(request.user, event):
        raise PermissionDenied("Completed events are read-only and no longer grant attendance officer access.")
    form = CheckInForm(request.POST or None)
    identity = None
    result = None
    if request.method == "POST" and event.status == AttendanceEvent.Status.COMPLETED:
        if request.headers.get("x-requested-with") == "XMLHttpRequest":
            return JsonResponse({"operation": "completed", "message": "This event is completed. Attendance operations are read-only."}, status=409)
        messages.error(request, "This event is completed. Attendance operations are read-only.")
    elif request.method == "POST" and form.is_valid():
        parsed = _parse_credential(form.cleaned_data["credential"])
        try:
            if request.POST.get("action") == "voice_lookup":
                identity = resolve_attendance_identity(event=event, officer=request.user, session=session, **parsed)
                if request.headers.get("x-requested-with") == "XMLHttpRequest":
                    return JsonResponse({"operation": "voice_review", "message": identity.message,
                                         "name": identity.member.full_name,
                                         "mod_id": identity.permanent_membership_id,
                                         "decision": identity.decision})
            method = {
                "voice": AttendanceRecord.VerificationMethod.VOICE,
                "manual": AttendanceRecord.VerificationMethod.MOD_ID,
                "qr": AttendanceRecord.VerificationMethod.MEMBERSHIP_QR,
            }.get(request.POST.get("method"), AttendanceRecord.VerificationMethod.MEMBERSHIP_QR if parsed["token"] else AttendanceRecord.VerificationMethod.MOD_ID)
            if request.POST.get("action") == "voice_lookup":
                result = {"operation": "voice_review", "message": identity.message, "identity": identity}
            else:
                result = process_attendance_scan(
                event=event, session=session, officer=request.user, method=method,
                verification_note=request.POST.get("verification_note", ""), **parsed,
                )
            identity = result.get("identity")
            if result["operation"] in {"checked_in", "checked_out"}:
                messages.success(request, f"{identity.member.full_name}: {result['message']}")
            else:
                messages.error(request, result["message"])
        except (PermissionDenied, ValidationError, Http404) as exc:
            detail = "; ".join(exc.messages) if isinstance(exc, ValidationError) else str(exc)
            if isinstance(exc, ValidationError):
                record_blocked_attempt(event=event, actor=request.user, session=session, reason=detail)
            if "No member was found with this MOD ID." in detail:
                operation = "member_not_found"
            elif "lost, stolen, expired, suspended or revoked" in detail:
                operation = "membership_not_eligible"
            else:
                operation = "error"
            result = {"operation": operation, "message": detail}
            messages.error(request, detail)
        if request.headers.get("x-requested-with") == "XMLHttpRequest":
            response_identity = result.get("identity") if result else None
            payload = {
                "operation": result.get("operation", "error"),
                "message": result.get("message", "Attendance could not be recorded."),
                "name": response_identity.member.full_name if response_identity else "",
                "mod_id": response_identity.permanent_membership_id if response_identity else "",
                "decision": response_identity.decision if response_identity else "",
                "member_id": response_identity.member.pk if response_identity else None,
                "can_authorize_special": bool(
                    response_identity
                    and response_identity.decision == "special_approval_required"
                    and can_manage_event(request.user, event)
                    and event.status != AttendanceEvent.Status.COMPLETED
                ),
            }
            if result and result.get("operation") in {"checked_in", "checked_out"}:
                payload["timestamp"] = result["record"].checked_in_at.isoformat() if result["operation"] == "checked_in" else result["record"].checked_out_at.isoformat()
            return JsonResponse(payload, status=200 if result and result.get("operation") in {"checked_in", "checked_out", "voice_review", "member_not_found"} else 400)
    can_manage = can_manage_event(request.user, event)
    roster = event.registrations.filter(status="registered").select_related("member", "member__membership_identity")
    if session:
        roster = roster.filter(Q(session__isnull=True) | Q(session=session))
    auth = None
    if identity and can_manage and identity.decision == "special_approval_required":
        auth = SpecialAuthorizationForm(event=event, initial={"session": session})
    scope_records = event.attendance_records.select_related("member", "session", "checked_in_by", "checked_out_by")
    if session:
        scope_records = scope_records.filter(session=session)
    checked_in_total = scope_records.filter(checked_in_at__isnull=False).count()
    checked_out_total = scope_records.filter(checked_out_at__isnull=False).count()
    return render(request, "attendance/scanner.html", {
        **_attendance_shell_context(request, event),
        "event": event, "session": session, "form": form, "identity": identity,
        "result": result, "completed_read_only": event.status == AttendanceEvent.Status.COMPLETED,
        "checkin_status": (session or event).get_check_in_window_status_display(),
        "checkout_status": (session or event).get_check_out_window_status_display(),
        "checked_in_total": checked_in_total, "checked_out_total": checked_out_total,
        "recent_records": scope_records.filter(checked_in_at__isnull=False).order_by("-checked_in_at")[:100],
        "roster_members": roster[:300],
        "can_manage": can_manage, "authorization_form": auth,
        "active_authorization": (
            identity.member.attendance_special_authorizations.filter(
                event=event, revoked_at__isnull=True,
            ).filter(
                Q(session__isnull=True) | Q(session=session) if session else Q(session__isnull=True),
            ).order_by("-authorized_at").first()
            if identity else None
        ),
    })


@login_required
@require_POST
def special_authorize(request, event_id, member_id):
    event = _event(event_id, request.user)
    member = get_object_or_404(Member, pk=member_id)
    form = SpecialAuthorizationForm(request.POST, event=event)
    if form.is_valid():
        try:
            authorize_special_attendance(
                event=event, session=form.cleaned_data["session"], member=member,
                actor=request.user, reason_category=form.cleaned_data["reason_category"],
                reason=form.cleaned_data["reason"], restricted_details=form.cleaned_data["restricted_details"],
            )
        except (PermissionDenied, ValidationError) as exc:
            messages.error(request, "; ".join(exc.messages) if isinstance(exc, ValidationError) else str(exc))
        else:
            messages.success(request, "Special attendance approval recorded for this event.")
    else:
        messages.error(request, "Provide a reason and approval scope.")
    session = form.cleaned_data.get("session") if form.is_valid() else None
    return redirect("attendance:session-scanner", event_id=event.pk, session_id=session.pk) if session else redirect("attendance:event-scanner", event_id=event.pk)


@login_required
@require_POST
def special_authorization_revoke(request, event_id, authorization_id):
    event = _event(event_id, request.user)
    authorization = get_object_or_404(SpecialAttendanceAuthorization, pk=authorization_id, event=event)
    from apps.attendance.services.attendance import revoke_special_attendance_authorization
    try:
        revoke_special_attendance_authorization(authorization=authorization, actor=request.user)
    except (PermissionDenied, ValidationError) as exc:
        messages.error(request, "; ".join(exc.messages) if isinstance(exc, ValidationError) else str(exc))
    else:
        messages.success(request, "Special attendance approval revoked.")
    return redirect("attendance:event-detail", event_id=event.pk)


@login_required
def member_photo(request, event_id, member_id, session_id=None):
    event = _event(event_id, request.user)
    session = None
    if session_id:
        from apps.attendance.models import AttendanceSession
        session = get_object_or_404(AttendanceSession, pk=session_id, event=event)
    require_event_operator(request.user, event, session=session)
    member = get_object_or_404(Member, pk=member_id)
    if not member_is_event_participant(event=event, member=member, session=session):
        raise Http404
    application = MembershipApplication.objects.filter(
        member_id=member_id, stage=MembershipApplication.Stage.APPROVED,
        passport_photo__gt="",
    ).order_by("-updated_at", "-pk").first()
    if not application or not application.passport_photo:
        raise Http404
    try:
        application.passport_photo.open("rb")
    except (OSError, FileNotFoundError):
        raise Http404
    response = FileResponse(application.passport_photo, content_type=mimetypes.guess_type(application.passport_photo.name)[0] or "application/octet-stream")
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@login_required
def member_history(request):
    link = MemberAccount.objects.filter(user=request.user, is_active=True).select_related("member").first()
    if not link:
        raise PermissionDenied("An active authenticated member account is required.")
    return render(request, "attendance/member_history.html", {
        **member_dashboard_shell_context(
            request=request, member=link.member, active_page="attendance"
        ),
        "member": link.member,
        "records": member_attendance_history(link.member),
    })


@login_required
def event_report(request, event_id, format):
    event = _event(event_id, request.user)
    if not can_manage_event(request.user, event) and not is_event_wide_operator(request.user, event):
        raise PermissionDenied("Session officers cannot export the full event nominal roll.")
    if format == "pdf":
        response = HttpResponse(nominal_roll_pdf(event=event, actor=request.user), content_type="application/pdf")
        response["Content-Disposition"] = f'attachment; filename="attendance-{event.pk}-nominal-roll.pdf"'
    elif format == "xlsx":
        response = HttpResponse(nominal_roll_xlsx(event=event, actor=request.user), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        response["Content-Disposition"] = f'attachment; filename="attendance-{event.pk}-nominal-roll.xlsx"'
    else:
        raise Http404
    response["Cache-Control"] = "private, no-store"
    return response


@login_required
@require_POST
def check_out_view(request, event_id, record_id):
    event = _event(event_id, request.user)
    record = get_object_or_404(AttendanceRecord, pk=record_id, event=event)
    try:
        check_out(record=record, officer=request.user, left_early=request.POST.get("left_early") == "1")
    except (PermissionDenied, ValidationError) as exc:
        messages.error(request, "; ".join(exc.messages) if isinstance(exc, ValidationError) else str(exc))
    else:
        messages.success(request, "Member check-out recorded.")
    return redirect("attendance:event-detail", event_id=event.pk)


@login_required
@require_POST
def attendance_correction(request, event_id, record_id):
    event = _event(event_id, request.user)
    record = get_object_or_404(AttendanceRecord, pk=record_id, event=event)
    try:
        correct_attendance(record=record, actor=request.user, status=request.POST.get("status"), reason=request.POST.get("reason", ""))
    except (PermissionDenied, ValidationError) as exc:
        messages.error(request, "; ".join(exc.messages) if isinstance(exc, ValidationError) else str(exc))
    else:
        messages.success(request, "Attendance correction recorded.")
    return redirect("attendance:event-detail", event_id=event.pk)


@login_required
@require_POST
def accommodation_unit_add(request, event_id):
    event = _event(event_id, request.user)
    require_event_manager(request.user, event)
    form = AccommodationUnitForm(request.POST, event=event)
    if form.is_valid():
        unit = form.save(commit=False)
        unit.event = event
        try:
            unit.full_clean()
            unit.save()
        except ValidationError as exc:
            messages.error(request, "; ".join(exc.messages))
        else:
            messages.success(request, "Accommodation unit created.")
    return redirect("attendance:event-detail", event_id=event.pk)


@login_required
@require_POST
def accommodation_assign(request, event_id):
    event = _event(event_id, request.user)
    require_event_manager(request.user, event)
    from apps.attendance.models import AccommodationUnit
    from apps.members.models import Member
    member = get_object_or_404(Member, pk=request.POST.get("member_id"))
    unit = get_object_or_404(AccommodationUnit, pk=request.POST.get("unit"), event=event)
    try:
        assign_accommodation(event=event, unit=unit, member=member, actor=request.user)
    except (PermissionDenied, ValidationError) as exc:
        messages.error(request, "; ".join(exc.messages) if isinstance(exc, ValidationError) else str(exc))
    else:
        messages.success(request, "Accommodation assigned.")
    return redirect("attendance:event-detail", event_id=event.pk)


@login_required
@require_POST
def camp_exit(request, event_id, member_id):
    event = _event(event_id, request.user)
    from apps.members.models import Member
    member = get_object_or_404(Member, pk=member_id)
    form = CampMovementForm(request.POST)
    if form.is_valid():
        try:
            record_camp_exit(event=event, member=member, actor=request.user, **form.cleaned_data)
        except (PermissionDenied, ValidationError) as exc:
            messages.error(request, "; ".join(exc.messages) if isinstance(exc, ValidationError) else str(exc))
        else:
            messages.success(request, "Camp movement recorded.")
    else:
        messages.error(request, "Check the camp movement information.")
    return redirect("attendance:event-detail", event_id=event.pk)


@login_required
@require_POST
def camp_return(request, event_id, movement_id):
    event = _event(event_id, request.user)
    movement = get_object_or_404(CampMovement, pk=movement_id, event=event)
    try:
        confirm_camp_return(movement=movement, actor=request.user)
    except (PermissionDenied, ValidationError) as exc:
        messages.error(request, "; ".join(exc.messages) if isinstance(exc, ValidationError) else str(exc))
    else:
        messages.success(request, "Return recorded by an attendance officer.")
    return redirect("attendance:event-detail", event_id=event.pk)


@login_required
@require_POST
def roll_call_add(request, event_id):
    event = _event(event_id, request.user)
    form = RollCallForm(request.POST, event=event)
    if form.is_valid():
        try:
            create_roll_call(event=event, actor=request.user, **form.cleaned_data)
        except (PermissionDenied, ValidationError) as exc:
            messages.error(request, "; ".join(exc.messages) if isinstance(exc, ValidationError) else str(exc))
        else:
            messages.success(request, "Roll-call checkpoint created.")
    return redirect("attendance:event-detail", event_id=event.pk)


@login_required
@require_POST
def roll_call_action(request, event_id, checkpoint_id, action):
    event = _event(event_id, request.user)
    checkpoint = get_object_or_404(RollCallCheckpoint, pk=checkpoint_id, event=event)
    try:
        if action == "open":
            open_roll_call(checkpoint=checkpoint, actor=request.user)
        elif action == "close":
            close_roll_call(checkpoint=checkpoint, actor=request.user)
        elif action == "respond":
            from apps.members.models import Member
            member = get_object_or_404(Member, pk=request.POST.get("member_id"))
            record_roll_call(checkpoint=checkpoint, member=member, actor=request.user, present=request.POST.get("present") == "1", note=request.POST.get("note", ""))
        else:
            raise Http404
    except (PermissionDenied, ValidationError, IntegrityError) as exc:
        messages.error(request, "; ".join(exc.messages) if isinstance(exc, ValidationError) else str(exc))
    else:
        messages.success(request, "Roll-call update saved.")
    return redirect("attendance:event-detail", event_id=event.pk)
