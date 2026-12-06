# News & Announcements

News articles and official announcements are separate from the event model and managed in the Chairman app.

## Authority and lifecycle

Management routes use the same active_diocesan_chairman_required decorator as event management. The user must have an active account, exactly one eligible active Diocesan Chairman appointment, and the matching active diocesan assignment. Deanery and parish roles do not authorize access. Appointment expiry/end or assignment deactivation revokes access.

An item may be saved as a draft, scheduled, published immediately, unpublished or archived. Publication timestamps, scheduled time, optional expiry, public/internal visibility, featured and urgent flags are stored on DiocesanNewsItem. Scheduled publication is handled by the existing protected /cron/diocesan-events/ endpoint and publish_due_diocesan_events command. Row locks and status filtering make repeated scheduler calls safe.

## Public visibility

The public archive and detail pages select only public, published items whose expiry has not passed. Internal, draft, scheduled, unpublished, archived and expired items are excluded. Cover photos and galleries use private storage and application media views; public media views first verify that the related item is currently public and eligible. Body text uses the existing HTML-escaping Markdown renderer; arbitrary HTML and scripts are not emitted.

The archive supports search, content type, category and pagination. The Chairman workspace supports scoped search/filtering by title, status, category and type, plus a per-item audit history.

## Linking and event feed

An editorial item may link to an existing Diocese event; it never creates or copies that event. The event link is shown publicly only when that event is itself public and published/completed.

A public event is also eligible for the updates feed when its show_in_news_feed field is enabled (defaults to true). This event projection displays its title, short description, poster, schedule and venue and points to the existing event detail page. It remains independently listed in Featured Events. The Chairman can disable its News & Announcements card without changing Featured Events visibility. Cancelled/internal/non-published events do not appear in the public updates feed.

## Audit

Creation, edits, schedule, publication, unpublication, archiving, event links and media operations create append-only audit events with actor and scoped Diocese. Changes to visibility, urgency and featured state are recorded in update metadata. No all-member notification is sent; notification delivery remains separate and requires an authorized workflow.
