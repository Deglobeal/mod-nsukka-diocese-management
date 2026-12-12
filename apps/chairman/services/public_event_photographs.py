"""Build public photo slides from images attached to published events."""

from django.urls import reverse

from apps.chairman.selectors.diocesan_events import public_events


def public_event_photographs(*, limit=6):
    """Return approved public event photographs and their public image routes."""
    photographs = []
    events = (
        public_events()
        .filter(images__isnull=False)
        .distinct()
        .prefetch_related("images")
        .order_by("-ends_at", "-pk")
    )
    for event in events:
        for image in event.images.all():
            caption = image.caption or event.title
            photographs.append(
                {
                    "src": reverse(
                        "public_events:event-image",
                        kwargs={"slug": event.slug, "image_id": image.pk},
                    ),
                    "alt": image.caption or f"Photograph from {event.title}",
                    "caption": caption,
                    "event_title": event.title,
                    "event_url": reverse(
                        "public_events:event-detail", kwargs={"slug": event.slug}
                    ),
                }
            )
            if len(photographs) >= limit:
                return photographs
    return photographs
