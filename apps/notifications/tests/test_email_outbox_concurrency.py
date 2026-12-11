from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import patch

from django.db import connections
from django.test import TransactionTestCase

from apps.notifications.models import EmailNotification
from apps.notifications.services.email_outbox import process_email_outbox


class EmailOutboxConcurrencyTests(TransactionTestCase):
    reset_sequences = True

    def test_concurrent_workers_claim_and_send_one_notification_once(self):
        notification = EmailNotification.objects.create(
            kind=EmailNotification.Kind.PARISH_VERIFIED,
            recipient_email="test-recipient@example.test",
            subject="Parish verified",
            idempotency_key="parallel-outbox-claim-test",
        )
        send_started = Event()
        release_send = Event()

        def slow_api_send(**_kwargs):
            send_started.set()
            if not release_send.wait(timeout=10):
                raise TimeoutError("Mock sender was not released.")
            return "parallel-test-message-id"

        def run_worker():
            try:
                return process_email_outbox(
                    simulate=False,
                    notification_ids=(notification.pk,),
                )
            finally:
                # Django connections are thread-local; close the worker's
                # connection before the test database is torn down.
                connections.close_all()

        with patch(
            "apps.notifications.services.email_outbox.send_gmail_message",
            side_effect=slow_api_send,
        ) as send:
            with ThreadPoolExecutor(max_workers=2) as executor:
                first = executor.submit(
                    run_worker,
                )
                try:
                    self.assertTrue(send_started.wait(timeout=5))
                    second = executor.submit(run_worker)
                    second_result = second.result(timeout=5)
                finally:
                    release_send.set()
                first_result = first.result(timeout=5)

        notification.refresh_from_db()
        self.assertEqual(send.call_count, 1)
        self.assertEqual(first_result["accepted_by_gmail"], 1)
        self.assertEqual(second_result["processed"], 0)
        self.assertEqual(notification.status, EmailNotification.Status.ACCEPTED)
