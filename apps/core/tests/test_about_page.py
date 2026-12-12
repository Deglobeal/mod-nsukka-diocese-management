from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth.models import AnonymousUser
from django.test import RequestFactory, SimpleTestCase
from django.urls import resolve, reverse

from apps.core.views.about_view import ABOUT_SECTIONS, AboutView


class PublicAboutPageTests(SimpleTestCase):
    def render_about(self, *, events=()):
        photographs = []
        for event in events:
            for photo in event.images.all():
                photographs.append(
                    {
                        "src": f"/events/{event.slug}/images/{photo.pk}/",
                        "alt": photo.caption or f"Photograph from {event.title}",
                        "caption": photo.caption or event.title,
                        "event_title": event.title,
                        "event_url": f"/events/{event.slug}/",
                    }
                )
        request = RequestFactory().get("/about/")
        request.user = AnonymousUser()
        with (
            patch(
                "apps.core.views.about_view.public_event_photographs",
                return_value=photographs,
            ),
            patch(
                "apps.core.views.about_view.upcoming_public_events",
                return_value=[],
            ),
        ):
            return AboutView.as_view()(request)

    def test_about_page_has_a_public_route_and_renders(self):
        match = resolve("/about/")
        self.assertEqual(match.url_name, "public_about")
        self.assertEqual(match.func.view_class, AboutView)

        response = self.render_about()

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Man of Order and Discipline Movement of Nigeria")
        self.assertContains(response, "Faith · Discipline · Service")
        self.assertContains(response, "images/branding/mainmodlogo.jpg")

    def test_all_story_sections_are_present_and_unverified_content_is_identified(self):
        response = self.render_about()

        for section in ABOUT_SECTIONS:
            with self.subTest(section=section["key"]):
                self.assertContains(response, section["title"].replace("&", "&amp;"))
        self.assertContains(response, "Founder profile awaiting verified content")
        self.assertContains(response, "Verified history awaiting diocesan text")
        self.assertContains(response, "Diocesan history awaiting verified content")
        self.assertContains(response, "Approved statement awaiting publication")
        self.assertNotContains(response, "Rev. Fr. (Monsignor) Patrick D. Ezeani")

    def test_about_hierarchy_has_only_diocese_deanery_and_parish(self):
        response = self.render_about()

        hierarchy = response.content.decode().split(
            'aria-label="Diocesan organizational hierarchy"', 1
        )[1].split("</ol>", 1)[0]
        self.assertIn("Diocese", hierarchy)
        self.assertIn("Deanery", hierarchy)
        self.assertIn("Parish", hierarchy)
        self.assertNotIn("Station", hierarchy)

    def test_navigation_uses_existing_routes_and_about_links_to_the_story_panel(self):
        response = self.render_about()

        for route in (
            "public_home",
            "public_about",
            "members:register",
            "account_system:personal_account_login",
            "public_events:event-list",
        ):
            with self.subTest(route=route):
                self.assertContains(response, reverse(route))
        self.assertContains(response, 'data-about-trigger="gallery"')
        self.assertContains(response, 'href="/about/" aria-current="page"')

    def test_gallery_uses_published_event_images_and_has_an_empty_state(self):
        empty_response = self.render_about()
        self.assertContains(
            empty_response,
            "No approved public event photographs are available yet.",
        )
        self.assertNotContains(empty_response, "data-image-src=")

        photo = SimpleNamespace(pk=14, caption="Formation gathering")
        event = SimpleNamespace(
            slug="formation-gathering",
            title="Public formation gathering",
            images=SimpleNamespace(all=lambda: [photo]),
        )
        response = self.render_about(events=[event])
        self.assertContains(response, 'data-about-lightbox')
        self.assertContains(response, "/events/formation-gathering/images/14/")
        self.assertContains(response, "Public formation gathering")

    def test_mobile_sections_and_viewer_have_accessible_controls(self):
        response = self.render_about()

        self.assertContains(response, 'aria-controls="about-mobile-navigation"')
        self.assertContains(response, 'aria-expanded="false"')
        self.assertContains(response, 'role="dialog" aria-modal="true"')
        self.assertContains(response, 'data-about-sheet-close')
        self.assertContains(response, 'data-about-lightbox-previous')
        self.assertContains(response, 'data-about-lightbox-next')
        self.assertContains(response, 'data-about-lightbox-close')


class AboutNavigationIntegrationTests(SimpleTestCase):
    def test_homepage_about_navigation_points_to_about_route(self):
        from pathlib import Path

        template = (
            Path(__file__).resolve().parents[3] / "templates" / "home.html"
        ).read_text()
        self.assertGreaterEqual(template.count("{% url 'public_about' %}"), 1)
