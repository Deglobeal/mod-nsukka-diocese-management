# External integrations

| Integration | Current use | Reference |
| --- | --- | --- |
| PostgreSQL / Neon | All runtime and test persistence | [Database guide](../deployment/POSTGRESQL.md) |
| Gmail API | Membership and workflow email outbox | [Gmail outbox guide](../notifications/GMAIL_EMAIL_OUTBOX.md) |
| Django SMTP | Separate email flows such as account setup | [Environment guide](../deployment/ENVIRONMENT.md) |
| Sendar | Optional SMS outbox gateway | Notifications services and SENDAR settings |
| Vercel Blob | Production private media backend | Production settings and verification storage |
| Vercel Cron | Daily email outbox retry endpoint | vercel.json |
| GitHub Actions | Five-minute event publication trigger | .github/workflows/diocesan-event-cron.yml |
| QR/PDF/image libraries | Locally generated codes, PDFs and image processing | requirements/base.txt |
| Local signature detection model | Optional detection of signature-like objects in uploaded signatures; not identity/authenticity verification | apps/verification/signature_ai.py and models/signature/ |
| Neon CLI | New non-default branches receive a seven-day TTL; existing/default branches get no override | neon.ts |

The repository does not define a payment processor integration. WhatsApp outbox code exists, but provider delivery must be verified per environment before claiming it is active.
