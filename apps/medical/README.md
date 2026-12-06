# Medical

**Purpose:** Member medical profiles and restricted emergency medical access.

**Business functionality:** Member-owned profile updates, medical records/attachments, staff assignment, emergency QR/token access, access auditing and profile revisions.

**Important code:** Models in `models/member_medical_profile.py`, `medical_record.py`, `medical_staff_assignment.py`, `medical_access_event.py`, `member_medical_profile_revision.py`; services `member_medical_profile.py`, `medical_access_qr.py`; views `medical_profile_views.py` and `emergency_medical_profile_view.py`.

**Models and relationships:** Medical profile links to Member; records and revisions belong to profile/member; staff assignment links user to authorized scope; access events record actor/action; token expiry is represented on profile access state.

**Views/services/forms:** Own-profile view and MemberMedicalProfileForm, authenticated attachment view and token-based secure profile view. Services create profiles from approved applications, require medical staff assignments, rotate access codes and record access.

**Routes:** Under `/medical/`: own profile, record attachment and `secure/<uuid:access_token>/` access.

**Authorization:** Member access is tied to own member account; staff actions require an active MedicalStaffAssignment. Emergency token access is time-limited and separately controlled.

**Templates/assets:** `templates/medical/`; member profile form is in the app.

**Dependencies:** members and verification for source data; QR generation uses qrcode/Pillow; private storage for records.

**Security:** Medical data is highly sensitive and must never be included in public identity verification or event pages. Preserve expiry, rotation, authorization and access event recording. Do not put token URLs in logs or screenshots.

**Tests:** `apps/medical/tests/`; run `python manage.py test apps.medical`.

**Limitations:** Emergency access is token-mediated and is not general authenticated public access; confirm expiry and revocation behavior from current service/tests before changes.
