from django.db.models import Case, IntegerField, Q, Value, When
from django.utils import timezone

from apps.chairman.models import DiocesanEvent


EVENTS_PER_HOMEPAGE_SHOWCASE = 8


def public_events(*, diocese_code="036"):
    return DiocesanEvent.objects.filter(
        diocese__code=diocese_code,
        diocese__is_active=True,
        visibility=DiocesanEvent.Visibility.PUBLIC,
        status__in=(
            DiocesanEvent.Status.PUBLISHED,
            DiocesanEvent.Status.COMPLETED,
        ),
    )


def homepage_event_slides(*, now=None, limit=EVENTS_PER_HOMEPAGE_SHOWCASE):
    now = now or timezone.now()
    today = timezone.localdate(now)
    return list(
        public_events()
        .filter(
            status=DiocesanEvent.Status.PUBLISHED,
            ends_at__gt=now,
        )
        .annotate(
            showcase_priority=Case(
                When(starts_at__date=today, then=Value(0)),
                When(
                    Q(starts_at__lt=now) & Q(ends_at__gt=now),
                    then=Value(1),
                ),
                default=Value(2),
                output_field=IntegerField(),
            )
        )
        .select_related("diocese")
        .order_by("showcase_priority", "starts_at", "pk")[:limit]
    )


def upcoming_public_events(*, now=None):
    now = now or timezone.now()
    return (
        public_events()
        .filter(
            status=DiocesanEvent.Status.PUBLISHED,
            starts_at__gt=now,
            ends_at__gt=now,
        )
        .select_related("diocese")
        .order_by("starts_at", "pk")
    )


def ongoing_public_events(*, now=None):
    now = now or timezone.now()
    return (
        public_events()
        .filter(
            status=DiocesanEvent.Status.PUBLISHED,
            starts_at__lte=now,
            ends_at__gt=now,
        )
        .select_related("diocese")
        .order_by("starts_at", "pk")
    )


def past_public_events(*, now=None):
    now = now or timezone.now()
    return (
        public_events()
        .filter(
            Q(status=DiocesanEvent.Status.COMPLETED)
            | Q(
                status=DiocesanEvent.Status.PUBLISHED,
                ends_at__lte=now,
            )
        )
        .select_related("diocese")
        .order_by("-ends_at", "-pk")
    )
