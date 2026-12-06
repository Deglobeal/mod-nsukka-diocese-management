# Verification

**Purpose:** Membership application intake, evidence handling, review decisions, corrections and profile change approval.

**Business functionality:** Staged parish/deanery/diocese membership review; first-member bootstrap review; direct superuser decisions; correction requests; private evidence; member profile edit requests/proposals; parish directory/edit workflows.

**Important code:** Optional `signature_ai.py` lazily loads the local object-detection artifact to identify a signature-like mark. It is not signature authenticity or identity verification. Models in `models/`; services `membership_submission.py`, `membership_approval.py`, `membership_evidence.py`, `application_corrections.py`, profile request services and reference generation; selectors/review queues; admin/forms/views and validators/storage.

**Models and relationships:** MembershipApplication relates to applicant/member and organization scope; reviews/evidence/correction requests attach to it. ParishLeadershipEstablishment links an application/parish to appointment. ProfileEditRequest → ProfileChangeProposal → ProfileChangeReview stages member-requested updates. Admin decisions are separately recorded.

**Views/services/forms:** DRF submission/review/evidence APIs; membership correction, application decision and profile edit forms; web review dashboards/detail, private file download, parish directory/edit, bootstrap review, admin decision and correction forms. Services own transitions and approval provisioning.

**Routes:** Web under `/verification/`; API under `/api/verification/`; admin actions under Django admin. See API map.

**Authorization:** Review actions are stage/organization scoped; evidence access checks application scope; member edit uses parish assignment; direct admin decision requires superuser authority. Public applicant links are tokenized and limited.

**Templates/assets:** `templates/verification/`, `templates/admin/verification/membershipapplication/`; member registration form templates are in members app.

**Dependencies:** members, organizations, identity_cards, medical, accounts, notifications and audit.

**Business rules/security:** Keep staged authority and final approval boundary; validate uploads and private storage; raw correction/document tokens are never stored as credentials; proposed profile values are not written until approval.

**Tests:** `apps/verification/tests/`; run `python manage.py test apps.verification`.

**Limitations:** Multiple review/admin paths exist with different authority. Avoid bypassing the normal chain except through the explicitly audited direct superuser workflow.
