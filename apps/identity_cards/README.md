# Identity Cards

**Purpose:** Official member identity allocation, membership card issue/lifecycle, QR verification and chairman identity activation.

**Business functionality:** Membership sequence/allocation, reserved-office identities and appointments, card dashboard/PDF preview/lifecycle, public membership profiles, card/identity QR download and membership verification; first chairman and activation flows.

**Important code:** Models under `models/`; services `membership_identity_allocation.py`, `membership_card_issuance.py`, `membership_card_pdf.py`, `membership_qr.py`, `official_identity.py`, `office_appointment.py`, `chairman_activation.py`; selectors/dashboard views and forms.

**Models and relationships:** MembershipIdentity and MembershipCard associate with Member; sequence models allocate IDs. OfficeAppointment/ReservedOffice model offices and occupants; activation and history records track issuance/acceptance/delivery/attempts. Card status events preserve lifecycle history.

**Views/services/forms:** Dashboard, identity records, card issue API, preview PDF, lifecycle, public profile/photo, verification APIs, activation and admin bootstrap views. Forms cover chairman activation, first appointment and card issuance. Services own allocation, issuance, activation and token rules.

**Routes:** Web routes under `/identity-cards/`; API routes under `/api/identity-cards/`; chairman activation routes under `/leadership/chairman/`; administrative bootstrap links under `/admin/`.

**Authorization:** Card issue/dashboard and identity administration require authenticated authorized office scope. Public verification is limited and throttled; private images require the intended QR-token verification.

**Templates/assets:** `templates/identity_cards/`; activation email templates in app templates; shared dashboard CSS.

**Dependencies:** members, organizations, verification, accounts, audit, notifications; reportlab and qrcode for artifacts.

**Security/business rules:** Never allocate IDs outside allocation services. Raw activation/verification tokens are secrets. Preserve status history, token expiration/rate limits and limited public fields.

**Tests:** `apps/identity_cards/tests/`; run `python manage.py test apps.identity_cards`.

**Limitations:** Appointment and OfficeAssignment are separate concepts with separate lifecycles. Do not assume all membership identity changes are card issuance.
