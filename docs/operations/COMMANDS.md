# Management commands

Django commands live under app management/commands directories. Inspect --help, settings and target database before use. Never run operational commands against production without authorization.

| Command | App | Purpose |
| --- | --- | --- |
| publish_due_diocesan_events | chairman | Publish events whose scheduled time is due and process event completion state |
| expire_office_appointments | identity_cards | Expire office appointments |
| preview_email_templates | notifications | Render email previews with dummy values |
| process_email_outbox | notifications | Simulate or explicitly send queued email, according to flags |
| process_sms_outbox | notifications | Process SMS outbox |
| process_whatsapp_outbox | notifications | Process WhatsApp outbox |

Examples:

```bash
python manage.py publish_due_diocesan_events --help
python manage.py expire_office_appointments --help
python manage.py preview_email_templates
python manage.py process_email_outbox --help
```

Use a local/test database and safe recipients unless a production operation was explicitly approved.
