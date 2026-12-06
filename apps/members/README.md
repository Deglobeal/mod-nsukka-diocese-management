# Members

**Purpose:** Member records/accounts, public registration entry point, member portal and registration documents.

**Business functionality:** Registration forms and photo processing endpoints, sponsor/registration ID verification, correction/document links, application PDFs/recommendation letters, member dashboard and communication settings.

**Important code:** Models under `models/` for Member, MemberProfile, MemberAccount, Rank and registration/document tokens; `services/` for first member registration, account linking, profile creation and registration ID verification; forms, PDF design and views.

**Models and relationships:** Member has organizational placement and status/rank; MemberProfile holds member details; MemberAccount links Django user to Member. Registration tokens, document/photo access tokens support restricted one-time operations.

**Views/services/forms:** `registration_view.py`, `member_dashboard_view.py`, document/PDF/correction/communication views; `registration_form.py`, edit form; services perform creation/linking/verification. Approval itself is in verification app.

**Routes:** Under `/members/`: register, portal, communication settings, correction/document downloads, photo processing, sponsor verification and generated PDFs.

**Authorization:** Registration is public but includes validation and abuse controls; member portal/settings require linked authenticated account. Document links are token-authorized; do not expose by numeric ID alone.

**Templates/assets:** `templates/registration/`, `templates/members/`; registration camera/photo/signature scripts under `static/js/registration/`; PDF layout in `pdf_design.py`.

**Dependencies:** verification for applications/review state; organizations for placement; identity_cards for official identity; notifications for sponsor/member communications; medical profile creation after approval.

**Security/business rules:** Protect identity/contact data, upload validation, document tokens, photo previews and sponsor checks. Preserve member approval boundary; registration is not membership approval.

**Tests:** `apps/members/tests/`; run `python manage.py test apps.members`.

**Limitations:** This app handles registration/member data but staged approval authority and review transitions belong to verification.
