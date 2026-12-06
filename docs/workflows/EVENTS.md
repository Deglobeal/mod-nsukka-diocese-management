# Diocesan events

The chairman app manages diocesan events. The public event pages are mounted under `/events/`; management routes are under `/chairman/events/`.

## Authority and visibility

Event creation and management require an authenticated account with an active Diocesan Chairman appointment, as enforced by `apps/chairman/services/diocesan_event_authorization.py`. A superuser without the required active appointment does not automatically meet that check.

Events have explicit `public` or `internal` visibility. Public events appear on public listing/detail pages only when in the appropriate published state. Internal events are intended for authenticated/internal workflows and must not leak through public selectors or media routes. Confirm actual selector and view authorization when changing visibility behavior.

## Lifecycle

The event form captures title, category, short and formatted description, timing, venue/location, poster/gallery media and optional registration/contact details. Status values include draft, scheduled, published, unpublished, cancelled and completed. A future publication time is processed by the protected cron endpoint and `publish_due_diocesan_events` management command.

The event workflow records audit events for creation, edits, media updates, scheduling, publication and status changes. Public media is served through application views; files use the private media storage backend. Do not make storage objects public or bypass event visibility checks.

## Scheduling operations

Vercel's cron configuration covers the email outbox, not minute-level event publication. GitHub Actions calls `/cron/diocesan-events/` every five minutes; set the Actions `CRON_SECRET` secret to the same secret as the deployed app. See [scheduler setup](../deployment/DIOCESAN_EVENTS.md). The command can also be run manually in an authorized environment:

```bash
python manage.py publish_due_diocesan_events
```

Never use production shell or invoke production mutation commands without explicit authorization.


## News & Announcements connection

Events remain in the DiocesanEvent table. Its show_in_news_feed setting defaults to enabled and the Chairman can turn it off on the event form. Public, published events with that setting enabled are represented in the News & Announcements feed from the event record itself. The homepage Featured Events selector remains independent and unchanged, so disabling the news-feed setting does not remove the event from Featured Events.

Event feed entries display the event title, short description, poster where available, date, venue and a link to the existing event detail page. Cancelled, unpublished, draft, scheduled-before-publication and internal events are excluded. Completed public events may remain in the updates archive; cancelled events are excluded.

News articles and announcements live in separate DiocesanNewsItem records. An official notice can optionally link to an existing event, allowing both cards to appear without duplicating the event. See the [news and announcement workflow](NEWS_AND_ANNOUNCEMENTS.md).
