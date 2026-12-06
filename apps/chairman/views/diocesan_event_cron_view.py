import secrets

from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.http import require_GET

from apps.chairman.services.diocesan_news import publish_due_diocesan_news
from apps.chairman.services.diocesan_events import (
    complete_ended_diocesan_events,
    publish_due_diocesan_events,
)


@require_GET
def publish_due_diocesan_events_cron(request):
    configured_secret = getattr(settings, "CRON_SECRET", "")
    authorization = request.headers.get("Authorization", "")
    if not configured_secret:
        return JsonResponse(
            {"detail": "Scheduled event publication is not configured."},
            status=503,
        )
    if not secrets.compare_digest(authorization, f"Bearer {configured_secret}"):
        return JsonResponse({"detail": "Unauthorized."}, status=401)

    publication = publish_due_diocesan_events()
    completed_count = complete_ended_diocesan_events()
    news_publication = publish_due_diocesan_news()

    return JsonResponse(
        {
            **publication,
            "completed": completed_count,
            "news": news_publication,
        }
    )
