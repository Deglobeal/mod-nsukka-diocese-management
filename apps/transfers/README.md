# Transfers

**Purpose:** Parish transfer request submission and review.

**Business functionality:** Authenticated member transfer request to a destination parish and staged review queue/decisions.

**Important code:** `models/transfer_request.py`, `transfer_review.py`; `services/transfer_workflow.py`; `selectors/transfer_review_queue.py`; three DRF API views.

**Models and relationships:** TransferRequest links a member and destination parish with submission state/reason; TransferReview links request and reviewer with review level, decision and comments.

**Views/services/forms:** No Django forms or HTML views are defined; submission, queue and review APIViews delegate state transitions and reviewer authorization to workflow service.

**Routes:** `/api/transfers/submit/`, `review-queue/`, and `<request_id>/reviews/`.

**Authorization:** All APIs require authentication; reviewers must hold the appropriate active organizational scope. Service-level checks are authoritative.

**Templates/assets:** No dedicated templates; API workflow.

**Dependencies:** members, organizations, accounts/office assignments.

**Business rules/security:** Preserve transfer status transitions and review history; validate destination scope and avoid revealing unrelated transfer records.

**Tests:** `apps/transfers/tests/`; run `python manage.py test apps.transfers`.

**Limitations:** This is transfer request/review functionality, not an online dues or payment system.
