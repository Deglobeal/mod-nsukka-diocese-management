# Attendance management

Attendance management is available at `/attendance/`. Administrators with
active `OfficeAssignment` scope and active diocesan office appointees can
manage events in the scope granted by their appointment. Parish Chaplains can
manage events for their parish. Event officers must have an active account,
an active organizational appointment in the event diocese, and an active
assignment to the event or selected session.
Revoked assignments stop granting access immediately. Managers control
attendance windows; event officers cannot change event setup, appoint officers,
or open and close windows.

## Create and prepare an event

1. Open **Attendance Management** and choose **Create attendance record**.
2. Select a system or locally defined event type, organization scope, date,
   venue and attendance options.
3. Optionally link a public, published or completed Diocesan Event. This link
   does not grant permission to create or edit Commander events.
4. Add sessions, register members from the event's organizational scope, and
   assign officers. Open the event before accepting check-ins.

Scheduled event and session times remain the announced schedule. Authorized
event managers separately control check-in/check-out windows and record
actual programme commencement and conclusion. Window changes require a reason
and record the officer and timestamp. Session windows are independent of each
other and of the event windows. Windows do not close automatically at a
scheduled time, and closing one never marks the remaining roster absent.

The event type list includes meetings, camping, burial and wake events,
conferences, training, ceremonies, drills, outreach, fundraising and other.
Diocesan administrators can create additional diocese-specific types.

## Verify and check in

Open the event scanner or a session scanner. Scan the official card QR or enter
the permanent MOD ID. When check-in is open and no check-in record exists, the
scanner records check-in automatically. When a check-in exists and checkout is
open, it records checkout automatically. A closed checkout window never turns
a repeat scan into checkout, and checkout cannot be repeated. If check-in is
closed, a member without a check-in record is not checked in. Camera access
requires an explicit user action and is optional; manual entry remains
available. Voice entry is optional: the screen displays the recognized MOD ID
and member, then requires officer confirmation before recording attendance.

An active member with a current valid credential can be checked in normally.
An invalid card must be handled with independent identity verification using
the permanent MOD ID and a recorded verification note. Pending or suspended
membership requires an event-specific authorization before check-in. A
rejected, deceased, transferred or retired record requires diocesan leadership
approval. Revoked authorizations cannot be used. QR and manual entry use the
same identity, event-scope and membership policies. Public profile URLs do not
authenticate a member; only the existing official card verification token
does. Operations serialize on event/session rows in PostgreSQL, and attendance
rows are locked without nullable joined tables.
The configured lateness threshold is measured from the announced start time;
arrivals after it can be marked late but are never automatically marked absent.

## Scope, corrections and reports

Event managers and event-wide operators can see event-wide records. Session
officers see only assigned sessions and cannot export full-event reports.
Attendance corrections require an authorized manager and an audit reason.
Completed events, sessions, records and officer links are read-only for normal
operations; completed events reject check-in, checkout and corrections.
Members can visit `/attendance/my-history/` to see their own records.

PDF and XLSX nominal rolls contain attendance and verification outcomes, not
special-approval restricted details or medical information. Report downloads
are private and audited.
