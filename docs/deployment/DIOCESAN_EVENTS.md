# Diocesan events

Official event records are managed from the Chairman workspace. Management
requests require an active Diocesan Chairman appointment, an active member
account, and the matching active diocesan assignment. A username, staff flag,
or superuser status alone does not grant event access.

Event posters and gallery images use the existing private media storage. They
are served through event-specific views that check the current Chairman
authorization or public publication status; they do not have public storage
URLs.

## Scheduled publication

Run due event publication and completion locally or from a scheduler with:

```sh
python manage.py publish_due_diocesan_events
```

The Vercel cron endpoint is `/cron/diocesan-events/`. It requires the existing
`CRON_SECRET` environment variable and runs once per minute as configured in
`vercel.json`. The hosting plan must support a per-minute cron frequency for
scheduled events to publish close to their configured time. If it does not,
use a scheduler that can call the authenticated endpoint at least once per
minute.

The homepage showcase and public events pages currently use published event
records. The application does not have a public announcement publishing
workflow, so announcements are not synthesized from event data.
