# Accounts

**Purpose:** Authentication, organizational account assignments and account security.

**Business functionality:** Role-aware login redirects; active office assignments; parish-chairman account setup; recovery throttling, one-time hashed security tokens, password reset, username change and authorized email recovery.

**Important code:** Models in `models/office_assignment.py`, `parish_chairman_account_setup.py` and `account_security_token.py`; `services/office_authorization.py` and `account_security.py`; views in `views/`; forms in `forms/`.

**Models and relationships:** `OfficeAssignment` links an auth user to a Diocese and optionally scoped Deanery/Parish; role validation enforces a consistent hierarchy. Setup/security tokens link to users; recovery records retain an authorization trail.

**Views, services, forms:** `RoleAwareLoginView`; account security/setup views and associated forms. Business authorization and token lifecycle belongs in services, not templates.

**Routes:** Mounted under `/accounts/`: login/logout, recovery, password reset, username/email security and parish-chairman setup.

**Authorization:** Login is public; security changes require the authenticated user or a valid one-time token. Email recovery uses current chairman authority as enforced by the service. Organizational assignment is not equivalent to Django staff/superuser status.

**Templates/assets:** Account recovery/setup and registration login templates. Shared static styles are used.

**Dependencies:** Django auth; organizations for scope; members for linked member status; notifications for account emails; audit for security actions.

**Business rules and security:** Token values are hashed, expiring and consumed; recovery requests are throttled. Keep errors from disclosing whether an email is registered. Do not log raw tokens or passwords.

**Tests:** `apps/accounts/tests/`; run `python manage.py test apps.accounts`.

**Limitations:** Account setup is implemented for specific appointed roles; do not infer a general self-service account registration workflow.
