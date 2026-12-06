# Audit and notifications

## Audit history

The audit app stores `AuditEvent` rows linked to an actor (with a name snapshot), action, target content type/object ID and diocesan organizational scope. The model/queryset prevent ordinary update and delete operations; audit history is intended to be append-only. Workflows in verification, chairman, account and identity services create events for selected consequential actions.

Audit metadata must be minimal and must not contain passwords, raw one-time tokens, full medical data or other unnecessary sensitive values. Extend action choices and tests when introducing a new audited business action.

## Notifications

The notifications app stores in-app notifications and email, SMS and WhatsApp outbox records. Workflow services enqueue notifications; management commands claim and process queued records with retry state. Keep external network calls out of request transactions.

Common commands:

```bash
python manage.py process_email_outbox --help
python manage.py process_sms_outbox --help
python manage.py process_whatsapp_outbox --help
python manage.py preview_email_templates --help
```

Email processing can be run by the protected cron endpoint. Production schedules it daily through Vercel; event publication uses a separate GitHub Actions scheduler. Provider credentials and explicit enablement controls are described in [environment configuration](../deployment/ENVIRONMENT.md). Check command help and existing operations docs before sending real messages.
