from django.core.management.base import BaseCommand

from apps.chairman.services.diocesan_events import (
    complete_ended_diocesan_events,
    publish_due_diocesan_events,
)
from apps.chairman.services.diocesan_news import publish_due_diocesan_news


class Command(BaseCommand):
    help = "Publish scheduled diocesan events and news, and complete ended events."

    def handle(self, *args, **options):
        event_publication = publish_due_diocesan_events()
        completed_count = complete_ended_diocesan_events()
        news_publication = publish_due_diocesan_news()
        self.stdout.write(
            self.style.SUCCESS(
                "Events: published {published}, expired {expired}, completed {completed}. "
                "News: published {news_published}, archived after expiry {news_archived}.".format(
                    **event_publication,
                    completed=completed_count,
                    news_published=news_publication["published"],
                    news_archived=news_publication["archived"],
                )
            )
        )
