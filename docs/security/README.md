# Security and data handling

This system stores personally identifying information and may store identity documents, private membership evidence, contact details and medical records. Apply least privilege and data minimization throughout development and operations.

## Database and secrets

- PostgreSQL is mandatory. Never add SQLite fallback settings or use SQLite for tests.
- Keep `.env`, database URLs, SMTP passwords, Gmail OAuth material, SMS API keys and cron secrets out of Git and logs.
- Use separate local/test credentials. Do not copy production data to a development database unless an authorized, documented de-identification process exists.
- Never run destructive database commands or apply production migrations without explicit authorization. Production data changes and deployment require explicit approval.

## Authentication and authorization

- Require authentication for private dashboards and enforce organizational scope and active appointment checks on the server.
- A superuser flag is not equivalent to every operational appointment.
- Protect state-changing browser requests with Django CSRF and API permissions.
- Keep token-based links single-use/expiring as implemented. Avoid putting raw tokens into logs, analytics, screenshots or issue trackers.

## Public and restricted data

- Public event pages expose only public, published event information and corresponding event media.
- Public membership verification provides a limited identity response. Photos require the intended card QR token flow.
- Membership evidence and documents use private storage and authorized download views.
- Medical profiles are separate from public identity pages. Secure medical access requires an expiring token and records access events; medical staff operations are assignment-gated.
- Do not expose private storage URLs or use public file fields for sensitive evidence.

## Audit

Consequential decisions and office/event actions have audit requirements. Preserve append-only audit semantics, record the actor and necessary context, and do not include secrets or full sensitive data in audit metadata. Follow current audit service conventions and tests.

## Security-sensitive changes

Before changing permissions, tokens, file storage, public serializers or logging, read relevant app guides and tests. Add tests for anonymous access, wrong scope, expired/revoked credentials and sensitive field exclusion where appropriate.
