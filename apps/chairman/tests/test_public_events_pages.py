from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.contrib.auth.models import AnonymousUser
from django.test import RequestFactory, SimpleTestCase
from django.utils import timezone

from apps.chairman.views.diocesan_event_view import (
    public_event_detail,
    public_events_index,
)
from apps.chairman.services.public_event_photographs import public_event_photographs


class PublicEventPageTests(SimpleTestCase):
    def request(self, path):
        request = RequestFactory().get(path)
        request.user = AnonymousUser()
        request.session = {}
        return request

    def test_event_filters_render_selected_state_and_empty_state(self):
        with (
            patch("apps.chairman.views.diocesan_event_view.ongoing_public_events", return_value=[]),
            patch("apps.chairman.views.diocesan_event_view.upcoming_public_events", return_value=[]),
            patch("apps.chairman.views.diocesan_event_view.past_public_events", return_value=[]),
        ):
            response = public_events_index(self.request("/events/?section=past"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'href="?section=past" aria-current="page"')
        self.assertContains(response, "No past events listed")
        self.assertContains(response, "Back to events overview")

    def test_event_detail_renders_available_information_and_back_link(self):
        starts_at = timezone.now() + timedelta(days=2)
        event = SimpleNamespace(
            pk=21,
            slug="sample-event",
            title="Sample public gathering",
            short_description="A diocesan event introduction.",
            poster="",
            organizing_department="M.O.D. Nsukka Diocese",
            starts_at=starts_at,
            ends_at=starts_at + timedelta(hours=3),
            diocese=SimpleNamespace(name="Catholic Diocese of Nsukka"),
            venue_name="St Theresa's Cathedral",
            venue_address="Nsukka, Enugu State",
            registration_required=False,
            registration_url="",
            registration_deadline=None,
            contact_email="",
            contact_phone="",
            description="A longer description of the public gathering.",
            directions="",
            images=SimpleNamespace(all=lambda: []),
            get_category_display=lambda: "Formation",
            get_status_display=lambda: "Published",
            category="formation",
        )
        lookup_queryset = Mock()
        lookup_queryset.select_related.return_value = lookup_queryset
        related_queryset = Mock()
        related_queryset.filter.return_value.exclude.return_value.order_by.return_value = []

        with (
            patch(
                "apps.chairman.views.diocesan_event_view.public_events",
                side_effect=[lookup_queryset, related_queryset],
            ),
            patch(
                "apps.chairman.views.diocesan_event_view.get_object_or_404",
                return_value=event,
            ),
        ):
            response = public_event_detail(self.request("/events/sample-event/"), "sample-event")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Sample public gathering")
        self.assertContains(response, "St Theresa&#x27;s Cathedral")
        self.assertContains(response, "A longer description")
        self.assertContains(response, "Back to all events")


class PublicEventPhotographTests(SimpleTestCase):
    def test_photo_service_uses_public_event_image_routes_and_meaningful_alt_text(self):
        image = SimpleNamespace(pk=14, caption="Members at a diocesan gathering")
        event = SimpleNamespace(
            slug="diocesan-gathering",
            title="Diocesan gathering",
            images=SimpleNamespace(all=lambda: [image]),
        )
        events = Mock()
        events.filter.return_value.distinct.return_value.prefetch_related.return_value.order_by.return_value = [event]

        with patch(
            "apps.chairman.services.public_event_photographs.public_events",
            return_value=events,
        ):
            photographs = public_event_photographs(limit=1)

        self.assertEqual(len(photographs), 1)
        self.assertEqual(
            photographs[0]["src"],
            "/events/diocesan-gathering/images/14/",
        )
        self.assertEqual(photographs[0]["alt"], "Members at a diocesan gathering")
        self.assertEqual(photographs[0]["caption"], "Members at a diocesan gathering")
