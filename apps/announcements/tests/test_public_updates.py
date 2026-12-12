from unittest.mock import Mock, patch

from django.contrib.auth.models import AnonymousUser
from django.test import RequestFactory, SimpleTestCase
from django.utils import timezone

from apps.announcements.models import Announcement
from apps.announcements.selectors import get_public_announcements
from apps.announcements.public_views import public_update_detail, public_update_list


class PublicAnnouncementSelectorTests(SimpleTestCase):
    def test_public_selector_limits_results_to_live_everyone_announcements(self):
        now = timezone.now()
        queryset = Mock()
        queryset.filter.return_value = queryset
        queryset.select_related.return_value = queryset
        queryset.order_by.return_value = queryset

        with patch(
            "apps.announcements.selectors.Announcement.objects.filter",
            return_value=queryset,
        ) as filter_announcements:
            result = get_public_announcements(now=now)

        self.assertIs(result, queryset)
        filter_announcements.assert_called_once_with(
            status=Announcement.Status.PUBLISHED,
            audience=Announcement.Audience.EVERYONE,
            published_at__isnull=False,
            publication_start__lte=now,
        )
        queryset.filter.assert_called_once()
        queryset.select_related.assert_called_once_with("published_by")
        queryset.order_by.assert_called_once_with("-published_at", "-pk")


class PublicAnnouncementPageTests(SimpleTestCase):
    def request(self, path):
        request = RequestFactory().get(path)
        request.user = AnonymousUser()
        request.session = {}
        return request

    def test_updates_page_renders_the_public_selector_results(self):
        with patch(
            "apps.announcements.public_views.get_public_announcements",
            return_value=[],
        ):
            response = public_update_list(self.request("/updates/"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No public updates yet")
        self.assertContains(response, "Updates")

    def test_update_detail_uses_the_publicly_filtered_queryset(self):
        update = Mock()
        request = self.request("/updates/27/")
        with (
            patch(
                "apps.announcements.public_views.get_public_announcements",
                return_value=object(),
            ) as public_queryset,
            patch(
                "apps.announcements.public_views.get_object_or_404",
                return_value=update,
            ) as get_update,
            patch(
                "apps.announcements.public_views.render",
                return_value=Mock(status_code=200),
            ) as render_page,
        ):
            response = public_update_detail(request, 27)

        self.assertEqual(response.status_code, 200)
        get_update.assert_called_once_with(public_queryset.return_value, pk=27)
        self.assertEqual(render_page.call_args.args[1], "public/updates/detail.html")
