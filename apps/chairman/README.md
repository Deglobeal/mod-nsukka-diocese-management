# Chairman

**Purpose:** Diocesan command dashboard, leadership management and diocesan event administration.

**Business functionality:** Organization/member directories, membership application access, ranks, chaplain and chairman appointment workflows, notifications, audit history, event lifecycle management, and separate news/announcement publishing. Public event and editorial pages are implemented here.

**Important code:** Event models in models/diocesan_event.py and diocesan_event_image.py; editorial models in diocesan_news_item.py and diocesan_news_image.py; event/news services, selectors, forms, views, event_markdown template filter and event publication command.

**Models and relationships:** DiocesanEvent belongs to Diocese and tracks author, publisher, status, timing, visibility and the show_in_news_feed switch; DiocesanEventImage belongs to event. DiocesanNewsItem is a distinct article/announcement record belonging to Diocese and may link to an event with SET_NULL; it has its own publication, expiry, visibility, featured/urgent and cover fields. DiocesanNewsImage belongs to a news item.

**Views/services/forms:** command_dashboard_view.py handles dashboard/directory functions; diocesan_event_view.py and diocesan_news_view.py handle management/public pages, media and actions. Services own transactional changes, publication and audit recording. Event and news forms validate their inputs.

**Routes:** Event management is under /chairman/events/; news/announcement management is under /chairman/news/. Public event pages mount at /events/; public news archive/details mount at /news/. The protected shared publication endpoint is /cron/diocesan-events/.

**Authorization:** Both management features use the same active Diocesan Chairman appointment, active account and diocesan assignment decorator. Deanery/parish officers and superusers without that appointment do not gain access. Public selectors exclude ineligible content; cron requires the configured bearer secret.

**Templates/assets:** `templates/chairman/` and `templates/public/events/`; CSS under `static/css/pages/chairman-events.css`, `public-events.css`; JS for editor/lightbox under `static/js/pages/`.

**Dependencies:** organizations, verification, members, accounts/identity_cards appointments, audit and notifications.

**Rules/security:** Internal events and editorial content must not appear on public pages or media endpoints. Published public events can also appear in News & Announcements when show_in_news_feed is enabled (default true); this projects the existing event rather than creating an article. An announcement can separately link to an event. Images use validators/private storage and controlled views. Event/news text uses the HTML-escaping Markdown renderer. The existing five-minute scheduler publishes events and editorial records.

**Tests:** apps/chairman/tests/; run python manage.py test apps.chairman. Event and editorial lifecycle, permissions, scheduling and public feed cases are in test_diocesan_events.py.

**Limitations:** Event manager authority is appointment-based; superuser status alone does not substitute. Review scheduler configuration and CRON_SECRET availability in each environment.
