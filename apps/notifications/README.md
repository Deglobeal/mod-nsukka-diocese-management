# Notifications

**Purpose:** Persisted in-app and external notification queues and delivery workers.

**Business functionality:** Email/SMS/WhatsApp outboxes, in-app notices, sponsor verification responses, templates, provider integration and retry processing.

**Important code:** Models `models/*notification.py`; delivery services `email_outbox.py`, `sms_outbox.py`, `whatsapp_outbox.py`, `gmail_api.py`, notification enqueue modules; management commands in `management/commands/`; cron/sponsor views.

**Models and relationships:** Outbox models store recipient/message/context, status, attempts and processing state; in-app notices link user; sponsor verification records support response flow. Workflow-specific foreign keys link applications or account activation records where needed.

**Views/services/forms:** No user-facing Django forms are defined. Services enqueue notifications; commands claim/process queues; protected email cron view processes bounded work; sponsor token views receive responses and serve authorized photos.

**Routes:** Under `/notifications/`: protected email outbox cron, sponsor response and sponsor photo routes.

**Authorization:** Cron uses bearer secret; sponsor pages use limited token access. Internal outbox/admin access must remain restricted.

**Templates/assets:** Email templates under app-owned `templates/notifications/email/`; preview command supports rendering.

**Dependencies:** members/verification, accounts/identity_cards, chairman and audit workflows; Gmail and Sendar integrations are configuration-dependent.

**Security:** Keep tokens and provider credentials secret; escape notification context; limit retries and avoid duplicate sends with idempotency keys. External delivery must stay outside long-running request transactions.

**Tests:** `apps/notifications/tests/`; run `python manage.py test apps.notifications`.

**Limitations:** Actual delivery depends on explicit provider configuration and enable switches. Queueing a notification does not guarantee external delivery.
