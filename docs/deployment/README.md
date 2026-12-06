# Deployment and operations

## Current hosting shape

- Django application and static files are configured for Vercel through `vercel.json`, `config/asgi.py` and production settings.
- PostgreSQL is the only supported database. A Neon PostgreSQL database can be connected through the hosted PostgreSQL URL variables.
- Production static assets use WhiteNoise's compressed manifest storage.
- Sensitive uploads use the private storage abstraction; production selects Vercel Blob by default.
- The Vercel cron schedule in `vercel.json` invokes the email outbox once daily at 07:00 UTC.
- A GitHub Actions workflow at `.github/workflows/diocesan-event-cron.yml` invokes the event publisher every five minutes. Configure its repository secret `CRON_SECRET` to the same value as the Vercel variable. Scheduled GitHub workflows can be delayed during high load.

## Production migration behavior

The Vercel production build command runs `python manage.py migrate --noinput` before deployment using an unpooled PostgreSQL URL when available. Review every migration and compatibility implications before merging. Never manually point local commands at production or run destructive database operations. Coordinate any production schema/data operation and deployment with the authorized owner.

## Guides

- [PostgreSQL and Neon](POSTGRESQL.md)
- [Environment variables](ENVIRONMENT.md)
- [Diocesan event scheduler](DIOCESAN_EVENTS.md)
- [Gmail email outbox](../notifications/GMAIL_EMAIL_OUTBOX.md)

## Deployment checklist for maintainers

1. Confirm environment variables and provider secrets are configured without exposing values.
2. Review migration operations, storage behavior, cron endpoint authorization and static manifest changes.
3. Run required tests against PostgreSQL in CI.
4. Obtain explicit deployment approval under team policy.
5. After deployment, verify health, static assets, cron execution and notification outbox status.
