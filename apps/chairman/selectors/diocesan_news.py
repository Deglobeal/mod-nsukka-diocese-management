from dataclasses import dataclass
from datetime import datetime

from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from apps.chairman.models import DiocesanEvent, DiocesanNewsItem


@dataclass(frozen=True)
class NewsFeedEntry:
    kind: str
    kind_label: str
    category: str
    title: str
    summary: str
    published_at: datetime
    url: str
    image_url: str
    is_featured: bool = False
    is_urgent: bool = False
    starts_at: datetime | None = None
    venue: str = ""
    linked_event_url: str = ""
    source_id: int = 0


def public_news_items(*, now=None, diocese_code="036"):
    now = now or timezone.now()
    return DiocesanNewsItem.objects.filter(
        diocese__code=diocese_code,
        diocese__is_active=True,
        visibility=DiocesanNewsItem.Visibility.PUBLIC,
        status=DiocesanNewsItem.Status.PUBLISHED,
        published_at__isnull=False,
    ).filter(
        Q(expires_at__isnull=True) | Q(expires_at__gt=now)
    )


def public_news_events(*, now=None, diocese_code="036"):
    now = now or timezone.now()
    return DiocesanEvent.objects.filter(
        diocese__code=diocese_code,
        diocese__is_active=True,
        visibility=DiocesanEvent.Visibility.PUBLIC,
        show_in_news_feed=True,
        status__in=(DiocesanEvent.Status.PUBLISHED, DiocesanEvent.Status.COMPLETED),
        published_at__isnull=False,
    ).filter(
        Q(status=DiocesanEvent.Status.COMPLETED) | Q(ends_at__gt=now)
    )


def _event_entry(event):
    location = event.venue_name or event.venue_address
    return NewsFeedEntry(
        kind="event",
        kind_label="Event",
        category=event.get_category_display(),
        title=event.title,
        summary=event.short_description,
        published_at=event.published_at,
        url=reverse("public_events:event-detail", kwargs={"slug": event.slug}),
        image_url=(
            reverse("public_events:event-poster", kwargs={"slug": event.slug})
            if event.poster
            else ""
        ),
        starts_at=event.starts_at,
        venue=location,
        source_id=event.pk,
    )


def _news_entry(item):
    is_announcement = item.content_type == DiocesanNewsItem.ContentType.ANNOUNCEMENT
    kind = "announcement" if is_announcement else "news"
    if item.linked_event_id:
        linked_event = item.linked_event
        if (
            linked_event.visibility == DiocesanEvent.Visibility.PUBLIC
            and linked_event.status in {
                DiocesanEvent.Status.PUBLISHED,
                DiocesanEvent.Status.COMPLETED,
            }
        ):
            linked_event_url = reverse(
                "public_events:event-detail",
                kwargs={"slug": linked_event.slug},
            )
        else:
            linked_event_url = ""
    else:
        linked_event_url = ""
    return NewsFeedEntry(
        kind=kind,
        kind_label="Official Notice" if is_announcement else "News",
        category=item.get_category_display(),
        title=item.title,
        summary=item.summary,
        published_at=item.published_at,
        url=reverse("public_news:detail", kwargs={"slug": item.slug}),
        image_url=(
            reverse("public_news:cover", kwargs={"slug": item.slug})
            if item.cover_image
            else ""
        ),
        is_featured=item.is_featured,
        is_urgent=item.is_urgent,
        linked_event_url=linked_event_url,
        source_id=item.pk,
    )


def news_feed(*, now=None, diocese_code="036", content_type="", category="", query=""):
    now = now or timezone.now()
    content_type = content_type if content_type in {"news", "announcement", "event"} else ""
    news = public_news_items(now=now, diocese_code=diocese_code).select_related(
        "linked_event"
    )
    events = public_news_events(now=now, diocese_code=diocese_code)

    if content_type in {"news", "announcement"}:
        news = news.filter(content_type=content_type)
        events = events.none()
    elif content_type == "event":
        news = news.none()

    if category:
        if category == DiocesanNewsItem.Category.EVENTS:
            news = news.none()
        else:
            events = events.none()
            news = news.filter(category=category)

    query = query.strip()[:100]
    if query:
        news = news.filter(
            Q(title__icontains=query)
            | Q(summary__icontains=query)
            | Q(body__icontains=query)
        )
        events = events.filter(
            Q(title__icontains=query)
            | Q(short_description__icontains=query)
            | Q(venue_name__icontains=query)
            | Q(venue_address__icontains=query)
        )

    entries = [_news_entry(item) for item in news]
    entries.extend(_event_entry(event) for event in events)
    entries.sort(key=lambda entry: (entry.published_at, entry.kind, entry.source_id), reverse=True)
    return entries


def homepage_news_feed(*, now=None, limit=6):
    entries = news_feed(now=now)
    entries.sort(
        key=lambda entry: (
            entry.is_urgent,
            entry.is_featured,
            entry.published_at,
            entry.kind,
            entry.source_id,
        ),
        reverse=True,
    )
    return entries[:limit]
