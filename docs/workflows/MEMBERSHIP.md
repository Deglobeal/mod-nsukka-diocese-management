# Membership lifecycle

This guide describes the implemented application and review path across `members`, `verification`, `organizations`, `identity_cards`, `medical` and `notifications`.

## Registration and review

1. An applicant submits the registration form under `/members/register/`. The members app validates the form, registration ID/sponsor relationship and uploaded data; the verification app persists the application and protected evidence.
2. The application receives a public reference. Review state is tracked by `MembershipApplication`, stage-specific `MembershipReview` records and, when applicable, correction/evidence records.
3. Authorized parish, deanery and diocesan reviewers use scoped review dashboards. A review may approve at its stage, request information, or reject according to the current workflow. Diocesan review is the final normal approval stage.
4. A reviewer may issue a limited-use correction link. The applicant can resubmit requested corrections; the raw token is not stored as the durable credential.
5. Final approval provisions/updates the member record and related profile and membership identity. Account linking and access are separate from merely submitting an application.
6. The notification app queues status and sponsor messages. Delivery is processed by its outboxes rather than being part of the browser request.

The exact transition rules and authorizations live in `apps/verification/services/membership_approval.py`, `membership_submission.py`, application correction services, review views and their tests. Read those before changing stages or reviewer authority.

## Authority

- Applicants submit their own information and respond to correction requests through scoped links.
- Reviewers act only within assigned organizational scope and the review level enforced by the verification views/services.
- Superusers have a distinct direct decision workflow with a recorded reason/history; it is not the normal staged review.
- Parish member directory and edit operations are limited to the authorized parish scope.

## Records and privacy

Applications may include identity evidence, contact information, sponsor details and medical declarations/evidence. Evidence is stored through the private storage abstraction and delivered by authorized views. Do not use unrestricted public media URLs for these files. Member profile changes use a request/proposal/review process; proposed values are not applied until final approval.

See [identity and QR workflows](IDENTITY_AND_QR.md) for membership identifiers and cards, and [security guidance](../security/README.md) for sensitive records.
