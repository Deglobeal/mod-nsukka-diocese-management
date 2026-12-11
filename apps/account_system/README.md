# M.O.D. Independent Account System

**Specification status:** Authoritative  
**Implementation status:** Initial development  
**Application:** `apps/account_system/`

This document is the source of truth for the design, requirements, architecture,
and implementation sequence of the M.O.D. Independent Account System.

All implementation work must follow this specification. Do not silently change,
remove, reinterpret, or bypass an approved requirement.

If an improvement or architectural change becomes necessary:

1. Explain the reason for the proposed change.
2. Identify the affected requirements and components.
3. Propose the exact README modification.
4. Review and agree on the modification before implementing it.
5. Update this document before changing the implementation.

---

## 1. Project Purpose

Build a complete, independent account-management and authentication system
for the Man of Order and Discipline Movement of Nigeria (M.O.D.).

The system must be designed and implemented independently before integration
with the existing M.O.D. platform.

It must own its account creation, account records, authentication, credentials,
password management, activation, recovery, permissions, security controls,
and account lifecycle.

The existing platform's account-creation and login workflows must not be used
as dependencies during this independent implementation.

The purpose is to establish a complete and reliable account foundation that
can later be integrated with the existing platform through deliberate,
controlled integration work.

## 2. Foundational Architecture

There are two distinct categories of accounts:

1. Personal Member Accounts.
2. Office Accounts.

They are separate account identities with independent credentials,
authentication, permissions, and lifecycles.

A person may have one Personal Member Account and multiple Office Accounts.

An account must never be treated as another account merely because both
belong to the same person.

### 2.1 Personal Member Account

Every registered M.O.D. member must have exactly one dedicated personal account.

The Personal Member Account provides access to the Universal Member Portal.

It must support:

- Personal account creation.
- Unique username.
- Password creation and secure password storage.
- Account activation.
- Login and logout.
- Password change.
- Password reset and recovery.
- Account security settings.
- Account status and suspension.
- Session and authentication security.
- Personal account history and audit events.
- Personal Member Portal access.

A member's personal account must remain independent of all office appointments.

Ending, suspending, or changing an office appointment must not deactivate,
suspend, or otherwise alter the member's Personal Member Account.

### 2.2 Office Account

Every individual office appointment must receive a new, dedicated Office Account.

An Office Account represents access to a particular office appointment,
not the person's permanent membership identity.

It must support:

- Office account creation.
- Owner-selected unique username during initial activation.
- Independent password creation and secure password storage.
- Appointment-specific account identity.
- Invitation and activation.
- Login and logout.
- Password change.
- Password reset and recovery.
- Office-specific permissions.
- Office-specific dashboard access.
- Account suspension and deactivation.
- Security and audit history.
- Appointment-linked account lifecycle.

An invited Office Account must not have a username or password assigned
by an administrator.

The office holder must choose their own unique username and password
through the secure initial activation process.

Each Office Account must belong to exactly one office appointment.


### 2.3 Multiple Offices

A member may hold multiple offices simultaneously, subject to the
organization's appointment rules.

Every appointment receives its own Office Account.

For example, a member holding three appointments has:

- One Personal Member Account.
- One Office Account for appointment one.
- One Office Account for appointment two.
- One Office Account for appointment three.

Each office login must be independently usable and independently secured.

## 3. Permanent Account Identity Rules

The following rules are mandatory:

1. Every member has one Personal Member Account.
2. Every office appointment has one Office Account.
3. Office Accounts must never be shared between appointments.
4. Reappointment always creates a new Office Account.
5. A previous Office Account must never be reactivated for a new appointment.
6. Different simultaneous appointments must have different Office Accounts.
7. Ending one appointment affects only its corresponding Office Account.
8. A person's other Office Accounts remain unaffected.
9. The Personal Member Account remains independent of office-account lifecycle.
10. Historical accounts and appointment relationships must be retained for audit
    and historical reference.

An ended appointment's Office Account must be deactivated, not deleted.

An account must not silently acquire a different office identity.

## 4. Independence Requirements

During the initial development phase, this application must not depend on:

- Existing MemberAccount records.
- Existing OfficeAssignment records.
- Existing OfficeAppointment records.
- Existing ChairmanActivation records.
- Existing parish or deanery account-setup workflows.
- Existing office-account provisioning services.
- Existing role-aware login implementation.
- Existing office authorization services.
- Existing password-recovery workflows.

Do not modify those existing workflows to make the new system work.

Do not import their models or services as operational dependencies.

The new application must have its own internal account architecture.

Permanent membership identity and membership ID allocation are owned by this
application. This ownership does not authorize reuse of legacy account,
registration, membership-approval, or authentication workflows.

A narrowly scoped compatibility mechanism may coordinate permanent identifier
reservations with historical legacy identity and card records during migration.
The independent Account System must not import legacy models or services to
perform its own identity creation or allocation.

## 5. Account Identity and Credentials

Every account must have its own identity and authentication credentials.

The account system must provide:

- Unique account identifiers.
- Unique usernames for activated accounts.
- No username assignment to an invited Office Account before activation.
- Username selection by the Office Account owner during initial activation.
- Case-insensitive username uniqueness.
- Mandatory username validation before account activation.
- Secure password hashing using established framework security mechanisms.
- Password validation.
- Password change.
- Password reset initiated exclusively by the account owner.
- Secure activation tokens.
- Secure recovery tokens.
- Expiration and single-use enforcement for activation and recovery tokens.
- Protection against username and account enumeration.
- Automatic reset-link delivery through Django's configured email backend.
- Delivery only to the verified email address associated with the account.
- No administrator-initiated or administrator-performed password resets.
- Login-attempt protection and appropriate throttling.
- Session security.
- Account status checks during authentication.

Plain-text passwords must never be stored.

Passwords must not be included in audit records, logs, email templates,
or account event metadata.

The design must distinguish an account's identity from its authentication
credentials so that credential changes do not change the account's identity.

## 6. Account Creation and Activation

### 6.1 Personal Account Creation

The system must provide a controlled process for creating a Personal Member
Account.

The account creation process must support:

- Account registration or authorized provisioning.
- Validation of the intended member identity.
- Username assignment.
- Secure password setup.
- Activation.
- Confirmation of successful activation.
- Recording of the account creation event.

A Personal Member Account belongs to a PersonIdentity in this application.
Creating the PersonIdentity and allocating its permanent membership identity
are separate from creating or activating the Personal Member Account.

Every PersonIdentity must select exactly one membership type:

- **Parish Membership:** registration under exactly one Parish. The governing
  Deanery and Diocese are derived from that Parish.
- **Direct Diocese Membership:** registration directly under Nsukka Diocese,
  without a registered Parish or Deanery.

A person cannot have both membership types simultaneously. Deanery-only
registration is invalid.

Membership type and applicant category are separate fields. Chaplain,
Religious, and Sisters' Advisors/Animators applicants may select Parish
Membership or Direct Diocese Membership, where applicable. Selecting one
of these categories does not automatically make the applicant a Direct
Diocese Member.

The Account System allocates the permanent membership identity according
to the selected membership type through its own identity-allocation service.

### 6.2 Office Account Creation

The system must provide a controlled process for provisioning an Office Account
for an approved appointment.

The process must support:

- Office definition selection.
- Appointment identity.
- Independent account creation.
- Creation in INVITED status.
- No administrator-assigned username.
- No password credential before initial activation.
- Account invitation.
- Owner-selected unique username during activation.
- Secure password setup by the account owner.
- Account activation after successful credential setup.
- Permission assignment.
- Recording of provisioning and activation events.

Office account creation must not depend on creating or activating a
Personal Member Account.

Every new appointment must receive a completely new Office Account.


### 6.3 Invitations

Invitations must be securely generated, delivered, validated, and consumed.

They must support:

- Expiration.
- Single use.
- Revocation.
- Resending under controlled conditions.
- Activation status tracking.
- Audit history.

An invitation must allow the intended office holder to establish their
own account credentials.

During initial activation, the office holder must:

1. Open the valid invitation link.
2. Choose an available username.
3. Create and confirm a password.
4. Complete the required activation checks.
5. Activate the Office Account.

The system must validate username uniqueness before activation.

Administrators must not choose, assign, or set passwords for Office Account
owners.

A new appointment must receive a new invitation for its new Office Account.
Previous appointment invitations must never be reused.


## 7. Password Management and Recovery

Both account categories must have complete password-management functionality.

Required capabilities:

- Initial password setup.
- Authenticated password change.
- Forgotten-password recovery initiated only by the account owner
  through the login page.
- Secure, cryptographically generated reset tokens.
- Automatic reset-link delivery through Django's configured email backend
  to the account's verified email address.
- Token expiration.
- Single-use reset tokens.
- Token revocation.
- Password validation.
- Session invalidation where appropriate after credential changes.
- Security-event recording.
- Generic recovery responses that do not disclose whether an account
  or email address exists.

Password reset authority belongs exclusively to the account owner.
Administrators must not initiate, complete, or perform password resets
for another account. They must not view existing passwords or assign
replacement passwords.

Personal account recovery and Office Account recovery must be distinguishable.

Recovery must never allow a personal account to take over an office identity
or an office account to take over a personal identity.

## 8. Office Registry

Office definitions must be centrally managed.

The registry must support:

- Stable office code.
- Office name and display title.
- Organizational level.
- Organizational scope.
- Dashboard destination.
- Approved permission configuration.
- Activation or retirement of an office definition.
- Office-specific account configuration.
- Registry history.

The architecture must allow new offices to be introduced through the registry
without duplicating the account-creation and provisioning engine.

Permission configuration must use approved application capabilities.
It must not execute arbitrary administrator-supplied code or URLs.

Office definitions and individual office appointments are different concepts.
A definition describes an office; an appointment represents a person's
specific tenure in that office.

## 9. Permissions and Authorization

Authorization must be based on the authenticated account's own identity
and assigned capabilities.

For Office Accounts:

- Permissions must be associated with the specific appointment.
- Scope must be explicit.
- Access must be checked on every protected operation.
- An account must not inherit another appointment's permissions.
- Deactivated accounts must not retain office access.
- Office-specific dashboard access must be enforced server-side.

For Personal Member Accounts:

- Access must be limited to personal-member capabilities.
- Personal access must not automatically grant office authority.

Do not rely on hiding navigation links as an authorization mechanism.

## 10. Account Lifecycle

Every account must have a traceable lifecycle.

The system must support appropriate states, including:

- Pending.
- Invited.
- Active.
- Suspended.
- Deactivated.
- Expired, where applicable.

Lifecycle transitions must be controlled and recorded.


### Office Account Lifecycle

1. An approved appointment is created.
2. A new Office Account is provisioned with INVITED status.
3. The account has no username or password credential.
4. An invitation is issued to the intended office holder.
5. The office holder chooses a unique username and creates a password.
6. The system validates the credentials and activates the Office Account.
7. The account remains associated with that appointment.
8. When the appointment ends, its Office Account is deactivated.
9. The account and its history remain available for authorized audit purposes.

A later reappointment creates a completely new account and invitation.
The previous appointment's account must never be reused or reactivated.


### Personal Account Lifecycle

A Personal Member Account has its own lifecycle.

Office appointment changes must not automatically change the personal account.

## 11. Security and Audit

The account system must record important security and lifecycle events.

Examples include:

- Account creation.
- Invitation issuance.
- Invitation acceptance.
- Account activation.
- Login success and failure, subject to security and privacy controls.
- Password change.
- Owner-initiated password reset.
- Recovery attempts.
- Account suspension.
- Account reactivation where permitted.
- Account deactivation.
- Permission changes.
- Office appointment account provisioning.
- Office appointment account termination.

Audit events must identify the affected account and relevant actor where known.

Do not store passwords, raw activation tokens, raw recovery tokens,
or other authentication secrets in audit records.

Historical records must be retained according to the platform's
approved retention policy.

## 12. Application Structure

The application root is:

`apps/account_system/`

The planned structure is:

```text
apps/account_system/
├── __init__.py
├── apps.py
├── admin.py
├── urls.py
├── README.md
├── models/
│   ├── __init__.py
│   ├── account.py
│   ├── personal_account.py
│   ├── office_account.py
│   ├── account_credential.py
│   ├── account_invitation.py
│   ├── account_recovery.py
│   └── account_event.py
├── services/
│   ├── __init__.py
│   ├── account_creation.py
│   ├── personal_account.py
│   ├── office_account.py
│   ├── authentication.py
│   ├── activation.py
│   ├── password_management.py
│   ├── recovery.py
│   ├── permissions.py
│   └── account_lifecycle.py
├── authentication/
│   ├── __init__.py
│   └── backend.py
├── forms/
│   └── __init__.py
├── views/
│   └── __init__.py
├── selectors/
│   └── __init__.py
├── templates/
│   └── account_system/
├── tests/
│   └── __init__.py
└── migrations/
    └── __init__.py
```

This is the planned logical structure. Additional files may be introduced
when needed, provided they respect the approved architecture.

Each Django model must have its own model file.

## 13. Development Phases

Implementation must proceed in the following order.

### Phase 1 — Account Foundation

- Establish application configuration.
- Establish account identity architecture.
- Define Personal Member Account.
- Define Office Account.
- Define credential architecture.
- Define account status and lifecycle.
- Define account event history.
- Define database constraints and validation.
- Test account separation and identity rules.

### Phase 2 — Personal Member Accounts

- Personal account creation.
- Username assignment.
- Password setup.
- Activation.
- Login and logout.
- Password changes.
- Recovery.
- Personal account security settings.
- Tests.

### Phase 3 — Office Registry and Office Accounts

- Office registry.
- Organizational levels and scopes.
- Office account provisioning.
- Appointment-specific identity.
- Unique office usernames.
- Multiple simultaneous appointments.
- Reappointment handling.
- Tests.

### Phase 4 — Office Activation and Security

- Office invitations.
- Invitation acceptance.
- Password setup.
- Office login.
- Office-specific permissions.
- Dashboard destination resolution.
- Account suspension and termination.
- Recovery.
- Tests.

### Phase 5 — Complete Account Administration

- Account administration.
- Account search and inspection.
- Account history.
- Security events.
- Lifecycle administration.
- Recovery administration.
- Comprehensive tests.

### Phase 6 — Independent System Verification

The application must be tested as an independent system before integration.

Verification must cover:

- Personal account isolation.
- Office account isolation.
- One personal account per member identity.
- One office account per appointment.
- Multiple simultaneous offices.
- New account on every reappointment.
- No reactivation of previous appointment accounts.
- Independent passwords and recovery.
- Permission isolation.
- Correct account termination.
- Audit history retention.
- Security and token validation.
- Authentication and session behavior.

### Phase 7 — Integration Planning

Only after the independent system is complete and verified:

- Review existing platform integration requirements.
- Define adapters and migration mappings.
- Map existing members to PersonIdentity records and Personal Member Accounts.
- Map existing permanent membership identities without changing their issued IDs.
- Map existing office appointments to independent office accounts.
- Plan account activation and credential migration.
- Establish the shared identifier-reservation compatibility mechanism before
  enabling concurrent legacy and Account System allocation.
- Plan login and dashboard integration.
- Plan permission integration.
- Plan notification integration.
- Plan audit integration.
- Identify obsolete account-creation logic for eventual retirement.

Integration must preserve existing platform records and history.

### Phase 8 — Controlled Integration and Migration

- Integrate the new account system.
- Migrate existing accounts through reviewed, tested procedures.
- Verify identity and appointment mappings.
- Verify that historical official membership IDs and uniform IDs remain unchanged.
- Verify that no official membership ID or uniform ID can be allocated twice
  across the legacy and Account System allocation paths.
- Verify login and permission behavior.
- Verify account lifecycle.
- Remove obsolete workflows only after successful migration and acceptance.

No production data migration, production schema change, or deployment
is authorized merely by completing the independent application.

## 14. Testing Requirements

Tests must be written alongside implementation.

The system must use the project's PostgreSQL-only database policy.

Do not introduce SQLite as an alternative test or development database.

Tests must verify both successful operations and prohibited operations.

Security-sensitive services must have tests for invalid, expired, reused,
revoked, and unauthorized operations.

The independent system must not require existing account workflows
to pass its own tests.

## 15. Integration Boundary

The initial application is independent.

It may define its own internal identity references and account relationships.
It must not import existing platform models as operational dependencies
during the independent build.

Later integration may connect:

- PersonIdentity and Personal Member Accounts to existing member records.
- Permanent membership identities to historical identity and card records.
- Office accounts to existing office appointments.
- Office definitions to organizational roles.
- Account permissions to existing platform capabilities.
- Account events to the platform's audit and notification systems.

### 15.1 Permanent Membership Identity Ownership

The Account System is the authoritative owner of permanent membership identities
for people registered through the new system.

Each PersonIdentity must have exactly one permanent MembershipIdentity.
The identity contains:

- An official membership ID.
- An eight-character uniform lookup ID.
- Its allocation timestamp.
- A permanent relationship to the PersonIdentity.

The selected membership type determines the official membership ID format:

- Parish Membership: `MOD{diocese code}/{deanery code}/{parish code}/{six-digit number}`.
- Direct Diocese Membership: `MOD{diocese code}/DIR/{six-digit number}`.

For Nsukka Diocese, the Diocese code is `036`.

Parish Membership allocation uses the registered Parish and its derived
Deanery and Diocese. Direct Diocese Membership allocation uses Nsukka Diocese
directly and requires no Parish or Deanery.

Both formats are supported for new registrations. The `DIR` format is not
limited to historical records.

The Account System must preserve the existing uniform-ID alphabet, eight-character
length, and uniqueness rules. Existing IDs must never be silently reformatted
or reassigned.

The Account System must own its allocation sequences and identifier records.
It must not call the legacy Member-based allocation service. Parish and Direct
Diocese allocations must use their respective Account System sequences and
one authoritative allocation service.

#### Compatibility During Migration

Legacy membership identities and issued card records must remain intact while
existing platform consumers are migrated.

A central identifier-reservation mechanism owned by the Account System must
prevent duplicate official IDs and uniform IDs across both allocation paths
during the coexistence period.

Historical identifiers must be represented in that reservation mechanism
through a reviewed, repeatable migration. The legacy allocation path must
participate in the same reservation mechanism before concurrent allocation
is permitted.

The Account System's core identity models and services must not import legacy
Member, Parish, Diocese, MembershipApplication, or MembershipCard models.
Any legacy coordination belongs in a separately scoped compatibility adapter.

The old MembershipIdentity model, sequence records, allocator, and their
consumers must not be deleted or rewritten wholesale as part of the initial
Account System identity implementation.

Retirement of legacy identity storage and allocation is a later migration
decision, after historical records and all dependent consumers have been
mapped, migrated, tested, and accepted.

The compatibility mechanism must be tested for duplicate prevention,
concurrent allocation, sequence reconciliation, historical ID preservation,
and safe retry behavior.

These connections must be introduced through a separately reviewed integration
design. They must not compromise the independent account architecture.

## 16. Non-Negotiable Rules

The following rules must not be changed without first modifying this README
and agreeing on the change:

1. The new account system is independently built.
2. The old account-creation workflow is not reused during initial development.
3. Every member has one dedicated Personal Member Account.
4. Every office appointment has one dedicated Office Account.
5. Personal and office accounts are independent.
6. Each appointment receives a new account.
7. Reappointment never reuses an old Office Account.
8. Multiple appointments can have independent accounts.
9. Ending one appointment does not affect other accounts.
10. Historical accounts are retained.
11. Credentials are independently managed and securely stored.
12. Integration happens only after the independent system is complete and tested.
13. Old workflows are retired only after successful integration and migration.
14. Production data and production deployments are not changed without explicit
    authorization.

## 17. Change Control and Decision History

This README is the authoritative project specification.

When a requirement changes, update this document first.

Record meaningful approved changes below, including the date, affected section,
reason, and agreed decision.

### Decision history

| Date | Decision |
|---|---|
| 2026-12-08 | Established a new independent account-system application. |
| 2026-12-08 | Confirmed separate Personal Member Accounts and Office Accounts. |
| 2026-12-08 | Confirmed one new Office Account for every appointment, including reappointments. |
| 2026-12-08 | Confirmed independent development before platform integration. |
| 2026-12-08 | Confirmed that existing account workflows must not be dependencies during initial development. |
| 2026-12-08 | Confirmed that Office Account owners choose their own usernames and passwords during initial activation; administrators do not assign credentials. |

---

**Implementation authority:** This README.

**Rule:** If implementation and this README disagree, stop and resolve the
specification before proceeding. Do not silently alter the agreed design.

## 14. Person Verification and Appointment Eligibility

Every person must complete the applicable registration and verification
process before becoming eligible for an ordinary office appointment.

An ordinary appointment must be supported by the person's final approved
Diocese verification decision. The only exception is the narrowly defined
Diocesan leadership-establishment and succession authorization in §14.3.

Verification is independent of account activation, appointment approval,
and Office Account activation.

### 14.1 Verification Levels and Routing

Verification routing depends on the person's membership type and registration
category.

Ordinary Parish Members follow three sequential verification levels:

1. Parish verification.
2. Deanery verification.
3. Diocese verification.

The Parish is the person's registered Parish, the Deanery is the Parish's
governing Deanery, and the Diocese is Nsukka Diocese.

Direct Diocese Members follow direct Diocesan verification. They do not
undergo Parish or Deanery verification because they have no registered
Parish or Deanery.

The following registration categories also follow direct Diocesan verification,
even when the applicant has Parish Membership:

- Chaplain.
- Religious.
- Sisters' Advisors/Animators.

These applicants bypass Parish and Deanery verification. Their registration
and supporting verification letter must be routed directly to the Diocese
and addressed to the appropriate Diocesan authority.

All applicants use the same registration form. The system determines the
review route from the selected membership type and applicant category.
For the direct Diocesan route, the generated printout package contains the
normal registration form and the Diocesan approval PDF.

The system must retain the review history and record each decision required
by the applicable route. Diocese verification is the final verification
decision.

Submitting information or documents does not constitute approval.

Verification must not be conditional on payment of dues, fees, or other
financial contributions.

### 14.2 Appointment Eligibility

Before an ordinary office appointment can be created, the system must
confirm that the person's applicable verification route has been completed
and that the final Diocese verification review is approved.

The final approved Diocese review must:

- Belong to the same PersonIdentity being appointed.
- Be a Diocese-level verification review.
- Have an approved decision.
- Identify the responsible reviewing authority and decision date.
- Be retained as the verification record relied upon by the appointment.

An ordinary appointment must not be created, including in PENDING status,
without this final approved Diocese verification record.

The only exception is a direct Diocesan appointment to a Parish Commander
or Deanery Commander office under the specific conditions and authorization
requirements in §14.3. That authorization does not complete, approve, or
replace the person's ordinary registration verification process.

This requirement applies to every member, regardless of whether the person
has Parish Membership or Direct Diocese Membership, and regardless of the
Parish under which the person registered.

The appointment service must enforce this requirement. Interface or form
validation alone is insufficient.

A vacancy, nomination, election, selection, organizational establishment
request, or leadership shortage must never replace or bypass ordinary
verification requirements. Only the specific Diocesan leadership
authorization described in §14.3 may support the limited appointment
exception defined there.

### 14.3 Diocesan Leadership Establishment and Succession Exception

The Diocese may directly appoint a suitable person to a Parish Commander
or Deanery Commander office without first requiring completion of the
candidate's ordinary Parish and Deanery verification stages, but only
under one of these circumstances:

1. **Initial establishment:** the Parish or Deanery leadership has never
   been established and its Commander office must be established.
2. **Vacancy:** the relevant Commander office is vacant and requires a
   replacement.
3. **Succession or replacement:** the current Commander is no longer
   available to continue in office and a successor must be appointed.

This is a narrow appointment-authority exception. It is not a registration
exemption, membership-verification exemption, or general verification
bypass.

The exception has the following restrictions:

- It applies only to the Parish Commander and Deanery Commander offices.
- The appointment must be made directly by the competent Diocesan authority.
- The reason must be initial establishment, an existing vacancy, or
  replacement of a Commander who cannot continue.
- It does not apply to other offices, even where those offices are vacant.
- It does not permit a Parish or Deanery authority to bypass the ordinary
  verification route.
- It does not change the candidate's membership type, registration
  application, or applicable verification route.
- It does not create approved Parish, Deanery, or Diocese verification
  reviews or mark any outstanding verification stage as complete.

The candidate must still be a registered PersonIdentity and satisfy the
applicable identity and membership requirements. Their ordinary
registration and verification process remains separate and must continue
through its applicable route.

Every use of this exception must create a Diocesan leadership appointment
authorization recording at least:

- The candidate.
- The Parish Commander or Deanery Commander office.
- The relevant Parish or Deanery organizational unit.
- The reason: initial establishment, vacancy, or replacement.
- The responsible Diocesan authority.
- The decision date and any supporting remarks.
- The outgoing appointment, where the authorization concerns replacement.

The authorization must be linked to the resulting OfficeAppointment and
retained as permanent audit evidence. The appointment must still follow
the applicable appointment lifecycle, decision, history, and Office Account
provisioning requirements.

For every appointment outside this narrow exception, the ordinary final
approved Diocese verification requirement remains mandatory.

### 14.4 Separation of Decisions

The system must keep these decisions separate:

1. Person verification: whether the person has completed the applicable
   verification route and received final Diocese approval.
2. Appointment decision: whether the competent authority has approved
   the person's appointment to a particular office and organizational unit.
3. Office Account activation: whether the appointee has completed their
   own initial account activation.

Approval of one does not automatically approve the others.

A verified person is eligible for consideration but is not automatically
appointed to an office.

An appointment decision does not automatically activate an Office Account.

### 14.5 Verification History and Audit

The system must retain:

- Each verification level and its outcome.
- The reviewing authority and review date.
- Remarks and requests for additional information.
- Rejections and resubmissions.
- The final Diocese verification decision.
- The verification decision relied upon for each appointment.
- Appointment nominations, election results, selections, approvals,
  decisions, reasons, responsible authorities, and dates.
- Appointment commencement, termination, revocation, and reappointment
  history.

Verification and appointment records must remain available for authorized
historical review and audit.

A later verification or appointment decision must not erase earlier
verification decisions or appointment history.

### 14.6 Verification Records and Decision History

Verification reviews must be stored as separate records linked to the
PersonIdentity.

Each review record must identify:

- The person being reviewed.
- The verification level: Parish, Deanery, or Diocese.
- The decision: pending, approved, or rejected.
- The reviewing account, where a decision has been made.
- The review date.
- Remarks or reasons.

Review decisions must be retained as history. A rejection followed by a
resubmission must create a new review record rather than erase the previous
decision.

A higher verification level cannot be approved until the preceding level
has been approved.

For ordinary Parish Members, the final Diocese review follows approved
Parish and Deanery reviews.

For Direct Diocese Members and the registration categories routed directly
to the Diocese, the Diocese review is the applicable final verification
decision without Parish or Deanery reviews.

The first bootstrap member follows the special three-level process described
in §14.11.

### 14.7 Appointment Eligibility Record

Every OfficeAppointment must reference exactly one eligibility basis:

1. The person's final approved Diocese verification review, for an ordinary
   appointment.
2. A Diocesan leadership appointment authorization, only for a Parish
   Commander or Deanery Commander appointment made under §14.3.

For the ordinary verification basis, the referenced review must belong to
the same person as the appointment and represent an approved Diocese-level
decision.

For the leadership authorization basis, the authorization must identify
the same candidate, office, and organizational unit as the appointment and
must satisfy every restriction in §14.3.

An appointment must not be created, including in PENDING status, without
exactly one valid eligibility basis. The two bases must never both be set,
and neither may be omitted.

The eligibility evidence must remain attached to the appointment as
historical evidence. Later verification reviews or appointment decisions
must not erase or replace the evidence originally relied upon.

There is no general verification exemption or other alternative
appointment eligibility mechanism beyond the narrowly defined authorization
in §14.3.

### 14.8 Membership Registration and Organizational Hierarchy

Every PersonIdentity must have exactly one membership type.

**Parish Membership**

A Parish Member must be registered under exactly one Parish. A person must
not register under multiple Parishes. The registered Parish is the person's
permanent organizational registration point unless a formally authorized
transfer process is introduced separately.

The governing Deanery and Diocese are derived from the registered Parish.
Members must not independently select a Deanery or Diocese during Parish
registration.

**Direct Diocese Membership**

A Direct Diocese Member is registered directly under Nsukka Diocese and
has no registered Parish or Deanery. Deanery-only registration is invalid.

Direct Diocese Membership is a registration and permanent identity
classification. It does not prevent the member from being appointed to
applicable Diocesan offices, assigned to serve in a Parish, or transferred
between Parishes by the competent Diocesan authority.

Serving in or being transferred to a Parish does not automatically change
the member's Direct Diocese registration or permanent membership ID.

The organizational hierarchy is strictly:

Diocese → Deanery → Parish.

- One Diocese governs multiple Deaneries.
- Each Deanery belongs directly to the Diocese.
- One Deanery may govern multiple Parishes.
- Each Parish belongs to exactly one Deanery.

Stations are subordinate branches of Parishes. They are governed by
their respective Parishes and are not independent organizational units
in this account system.

Stations must not have independent leadership offices, appointments,
verification stages, or organizational authority.

**Verification routing**

Ordinary Parish Members follow the registered Parish verification path:

1. Parish verification by the registered Parish.
2. Deanery verification by the Parish's governing Deanery.
3. Diocese verification by the Diocese.

Direct Diocese Members follow direct Diocesan verification.

Chaplain, Religious, and Sisters' Advisors/Animators applicants also follow
direct Diocesan verification, even when registered under a Parish. Their
verification application and supporting letter bypass Parish and Deanery
review and go directly to the Diocesan authority.

### 14.9 Verification Authorization Capabilities

Verification decisions must require explicit capabilities assigned through
the approved OfficeDefinition permission configuration.

The supported verification capability is:

- `account_system.verification.review`

The capability must be checked against the authenticated Office Account's
own appointment and office definition. The account must be active, and
the appointment must be valid for the operation.

Organizational scope must also be checked:

- Parish review: the reviewer's appointment must be scoped to the
  person's registered Parish.
- Deanery review: the reviewer's appointment must be scoped to the
  Deanery governing the person's registered Parish.
- Diocese review: the reviewer's appointment must be scoped to the
  Diocese.

A Diocesan appointment alone does not grant verification authority.
The required capability must be explicitly assigned.

Personal Member Accounts must not exercise these official review
capabilities.

Vacancy management, candidate consideration, elections, selections,
and appointment decisions are separate authorized operations. Their
permissions must be defined independently from verification-review
permissions.

### 14.10 Vacancies and Appointment Methods

A vacancy is an appointment opportunity. It is not a registration category,
membership type, verification route, or verification exception.

A vacancy must not:

- Prevent a person from registering as a member.
- Prevent a person from completing the applicable verification process.
- Change the person's verification route.
- Reduce or bypass verification requirements.
- Automatically make an unverified person eligible for appointment.
- Automatically appoint a person to an office.

Every member must complete the applicable registration and verification
route and receive final Diocese approval before being eligible for an
ordinary office appointment. The only exception is the specific Diocesan
leadership-establishment and succession appointment process in §14.3.

Any eligible M.O.D. member may be considered for any office for which the
member satisfies the applicable office requirements. Consideration must
not be restricted merely because the person:

- Has Parish Membership or Direct Diocese Membership.
- Registered under a different Parish from the office's organizational unit.
- Is registered under a different Deanery.
- Is a Direct Diocese Member without a registered Parish or Deanery.

The competent authority must determine whether the candidate satisfies
the requirements of the particular office and organizational unit.

An office vacancy may be filled through any applicable authorized method:

1. **Election:** eligible candidates may be nominated and considered
   through the election procedure applicable to that office.
2. **Appointment:** the competent authority may appoint an eligible
   member in accordance with the authority and procedure governing
   that office.
3. **Selection:** the competent authority may select an eligible member
   through the applicable selection procedure.

The system must support the applicable process for each office and retain
its history, including where applicable:

- The office and organizational unit with the vacancy.
- The reason the vacancy arose.
- The authority responsible for conducting or approving the process.
- Candidate nominations and their status.
- Election participation, results, and declared outcome.
- Selection records and reasons.
- Appointment recommendations and approvals.
- The final appointment decision and effective date.
- Any rejection, withdrawal, cancellation, or termination.

A nomination, election result, selection, or recommendation does not by
itself create an appointment. The required appointment approval and
appointment record must still be completed.

The appointment service must independently enforce the final approved
Diocese verification requirement before creating an appointment.

Vacancy management and appointment procedures must not create a
parallel registration or verification workflow.

## 14.11 Initial System Establishment and First Diocesan Commander

The initial establishment of the independent M.O.D. Nsukka Diocese account
system must use a controlled superuser bootstrap process. This process exists
to establish the first Diocesan Commander before normal Diocesan verification
and appointment authority is available.

### Initial Organizational Structure

The initial organizational structure must include:

- Nsukka Diocese, code `036`.
- The first Deanery, code `001`.
- The first Parish, code `001`, under that Deanery.

The first member must register under this established Parish. The person's
Deanery and Diocese must be derived from the Parish hierarchy.

### One-Time Initial Registration Authorization

The system superuser may generate a one-time registration authorization for
the first member.

This authorization:

- Allows the first person to register without an existing sponsor.
- Must be single-use.
- Must be securely generated and validated.
- Must be revocable by the system superuser and expires 72 hours after issuance if unused.
- Must record the issuing superuser and its use.
- Must not become a permanent membership identity.
- Must not be reusable as an ordinary sponsorship reference.

The first member receives their own permanent membership identity through
the normal registration process.

### First Member Verification

The first member must undergo all three verification levels:

1. Parish verification.
2. Governing Deanery verification.
3. Diocese verification.

For this initial bootstrap process only, the system superuser is authorized
to complete and record each of these three verification decisions.

Each level must have its own retained verification record, decision,
decision date, remarks and responsible superuser identity.

The superuser's bootstrap authority must be explicit, restricted to initial
system establishment and auditable. It must not be represented as an ordinary
Office Account review.

The final approved Diocese verification record is the eligibility basis
for the first Diocesan Commander appointment.

### Appointment of the First Diocesan Commander

After the first member has received all three approved verification decisions,
the system superuser may create the first Diocesan Commander appointment.

The appointment must:

- Belong to the verified first member.
- Identify the correct Diocesan office.
- Be scoped to Nsukka Diocese.
- Reference the approved Diocese verification record.
- Follow the normal appointment lifecycle and audit requirements.

The first appointment must receive its own independent Office Account.
The Office Account must be provisioned as an invitation without an assigned
username or password. The office holder chooses their own credentials during
initial activation.

### Transfer to Normal Diocesan Administration

After the first Diocesan Commander has activated the Office Account and
received the required office capabilities, normal organizational administration
transfers to that office.

The Diocesan Commander assumes responsibility for authorized Diocesan
administration, including:

- Establishing and managing Deanery leadership.
- Establishing and managing Parish leadership.
- Managing authorized vacancies and candidate consideration.
- Managing elections and selections under the applicable procedures.
- Making authorized office appointments.
- Reviewing members at Diocese level.
- Managing subsequent organizational establishment within the Diocese.

The system superuser must not continue exercising ordinary Diocesan
organizational authority merely because the superuser performed the initial
bootstrap.

The superuser remains a technical system administrator, subject to the
separation between technical administration and organizational authority.

### Registration After Initial Establishment

After the first member has registered, that member's permanent membership
identity may be used as a normal sponsorship reference by subsequent
registrants.

Normal registration must not be blocked merely because:

- A Parish has no Parish Commander.
- A Parish has no Chaplain.
- A Deanery has no Deanery Commander.
- The verification chain has not yet been completed.
- An office vacancy has not yet been filled.

Registration, verification, appointment approval and Office Account
activation are separate processes.

Every subsequent registrant must select exactly one membership type:

- Parish Membership: the person registers under exactly one Parish, and the
  governing Deanery and Diocese are derived from that Parish.
- Direct Diocese Membership: the person registers directly under Nsukka
  Diocese, without a registered Parish or Deanery.

The selected membership type and applicant category determine the applicable
verification route, as specified in §14.1. Ordinary Parish Members follow
Parish → Deanery → Diocese verification. Direct Diocese Members and
Chaplain, Religious, and Sisters' Advisors/Animators applicants follow
direct Diocesan verification.

The first bootstrap member remains subject to the special three-level
Parish → Deanery → Diocese verification process described above.
All subsequent members remain subject to the applicable appointment
eligibility rules.

### Bootstrap Security and Audit

The bootstrap process must be narrowly restricted to the initial establishment
of the first Diocesan Commander.

It must not create a permanent verification bypass, a general administrator
appointment permission, or an automatic organizational capability for
ordinary superusers.

Every bootstrap authorization, registration, verification decision and
initial appointment must be auditable and retain the identity of the
responsible superuser.

The bootstrap authority must not be reusable to bypass verification or
appointment requirements for subsequent office holders.
