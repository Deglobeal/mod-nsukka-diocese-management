# Attendance and camping

`apps.attendance` manages internal event attendance and camping operations. It
does not publish or edit Diocesan Events; an attendance event may reference a
public Diocesan Event for context, while event publication remains under the
existing Commander workflow.

## Main workflows

- Scoped administrators and active office appointees create attendance events
  at their authorized diocese, deanery or parish scope.
- Managers add sessions, register in-scope members, assign event officers,
  approve exceptional attendance, and move events through draft/open/in
  progress/completed or cancelled states.
- Event officers use one responsive scanner for official membership-card QR
  codes or permanent MOD IDs. A shared locked service checks members in or out
  according to the event/session record and open window. Session officers see
  and operate only their assigned sessions.
- Optional voice entry first resolves and displays the recognized member. The
  officer must confirm that identity before the scanner records attendance.
  Unsupported or denied speech recognition leaves manual entry available.
- Event managers control attendance windows. Assigned event officers cannot
  edit events, appoint officers, or open and close windows. Completed events are
  read-only and no longer grant operators attendance access.
- Camp managers maintain accommodation capacity, record authorized exits and
  returns, and run roll calls. Final camp checkout closes the event attendance
  record.
- Authorized event-wide users can export PDF or XLSX nominal rolls. Members
  can view only their own history.

## Security and audit

Membership status and card validity are evaluated at check-in. Lost, stolen,
expired, suspended or revoked cards cannot authenticate a member. Pending or
otherwise inactive membership requires event-specific special approval, with
additional diocesan leadership approval for rejected, deceased, transferred,
or retired records. Special-approval restricted notes are not included in
event pages or exports.

Attendance changes record event/session, permanent MOD ID, actual time,
authenticated officer and QR/manual/voice method. Blocked attempts, approvals,
camp movements and report exports are written to `AuditEvent`. Member photos are served through a
private, no-store endpoint after officer, event-scope and participant checks.
Do not expose private media paths directly.

## Operations

Apply migrations only in the intended environment with the standard deployment
procedure. The event type seed migration installs the system event categories.
For user workflows and permission boundaries, see
[`docs/workflows/ATTENDANCE.md`](../../docs/workflows/ATTENDANCE.md) and
[`docs/workflows/CAMPING.md`](../../docs/workflows/CAMPING.md).
