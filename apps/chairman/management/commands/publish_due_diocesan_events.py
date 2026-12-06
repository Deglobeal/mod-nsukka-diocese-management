from django.core.management.base import BaseCommand

from apps.chairman.services.diocesan_events import (
    complete_ended_diocesan_events,
    publish_due_diocesan_events,
)


class Command(BaseCommand):
    help = "Publish due diocesan events and complete events that have ended."

    def handle(self, *args, **options):
        publication = publish_due_diocesan_events()
        completed_count = complete_ended_diocesan_events()
        self.stdout.write(
            self.style.SUCCESS(
                "Published {published} scheduled event(s); expired "
                "{expired} schedule(s); completed {completed} event(s).".format(
                    **publication,
                    completed=completed_count,
                )
            )
        )
