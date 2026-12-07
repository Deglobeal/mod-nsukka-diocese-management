# Diocesan events

Official event records are managed from the Commander workspace. Management
requests require an active Diocesan Commander appointment, an active member
account, and the matching active diocesan assignment. A username, staff flag,
or superuser status alone does not grant event access.

Event posters and gallery images use the existing private media storage. They
are served through event-specific views that check the current Commander
authorization or public publication status; they do not have public storage
URLs.

## Scheduled publication

Run due event publication and completion locally or from a scheduler with:

```sh
python manage.py publish_due_diocesan_events
```

The authenticated endpoint is `/cron/diocesan-events/`. Vercel Hobby cron jobs
are limited to daily schedules, so event publication runs through the GitHub
Actions workflow `.github/workflows/diocesan-event-cron.yml` every five minutes.
Add a repository Actions secret named `CRON_SECRET` with the same value as the
Vercel environment variable. GitHub scheduled runs execute from the default
branch and may be delayed during periods of high Actions load. The endpoint can
also be run manually from the Actions tab.

The existing daily email outbox job remains configured in `vercel.json`.

The homepage showcase and public events pages currently use published event
records. The application does not have a public announcement publishing
workflow, so announcements are not synthesized from event data.
