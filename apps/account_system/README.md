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

Integration with existing organizational, membership, appointment, notification,
dashboard, and audit systems will be designed as a separate phase.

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

The exact integration with the existing membership-registration process
will be designed later.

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
- Map existing members to personal account identities.
- Map existing office appointments to independent office accounts.
- Plan account activation and credential migration.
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

- Personal accounts to existing member records.
- Office accounts to existing office appointments.
- Office definitions to organizational roles.
- Account permissions to existing platform capabilities.
- Account events to the platform's audit and notification systems.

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
