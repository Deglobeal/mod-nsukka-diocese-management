from pathlib import Path
from unittest.mock import Mock, patch

from django.contrib.auth.models import AnonymousUser
from django.test import RequestFactory, SimpleTestCase, TestCase
from django.urls import reverse

from apps.core.views.home_view import HomeView
from apps.members.models import Member, Rank
from apps.organizations.models import Deanery, Diocese, Parish, Station


class PublicHomepageTests(TestCase):
    def test_homepage_returns_success(self):
        response = self.client.get(reverse("public_home"))
        self.assertEqual(response.status_code, 200)

    def test_homepage_uses_home_template(self):
        response = self.client.get(reverse("public_home"))
        self.assertTemplateUsed(response, "home.html")

    def test_homepage_includes_membership_and_login_links(self):
        response = self.client.get(reverse("public_home"))
        self.assertContains(response, reverse("members:register"))
        self.assertContains(response, reverse("members:communication_settings"))
        self.assertContains(response, reverse("accounts:login"))

    def test_public_statistics_count_only_active_records(self):
        diocese = Diocese.objects.get(code="036")
        deanery = Deanery.objects.create(
            diocese=diocese,
            name="Homepage Test Deanery",
            code="HPT",
        )
        parish = Parish.objects.create(
            deanery=deanery,
            name="Homepage Test Parish",
        )
        Station.objects.create(parish=parish, name="Homepage Test Station")
        inactive_deanery = Deanery.objects.create(
            diocese=diocese,
            name="Inactive Homepage Test Deanery",
            code="HPI",
            is_active=False,
        )
        Parish.objects.create(
            deanery=inactive_deanery,
            name="Inactive Deanery Test Parish",
        )
        Parish.objects.create(
            deanery=deanery,
            name="Inactive Homepage Test Parish",
            is_active=False,
        )
        Station.objects.create(
            parish=parish,
            name="Inactive Homepage Test Station",
            is_active=False,
        )
        Member.objects.create(
            first_name="Active",
            last_name="Member",
            status=Member.Status.ACTIVE,
        )
        Member.objects.create(
            first_name="Suspended",
            last_name="Member",
            status=Member.Status.SUSPENDED,
        )

        response = self.client.get(reverse("public_home"))

        self.assertEqual(
            response.context["public_statistics"],
            (
                {"label": "Active members", "value": 1},
                {"label": "Deaneries", "value": 1},
                {"label": "Parishes", "value": 1},
                {"label": "Stations", "value": 1},
            ),
        )

    def test_homepage_shows_structure_and_membership_categories(self):
        response = self.client.get(reverse("public_home"))
        for label in (
            "Deaneries",
            "Parishes",
            "Stations",
            "Regular Member",
            "Patron",
            "Chaplain",
        ):
            with self.subTest(label=label):
                self.assertContains(response, label)

    def test_homepage_shows_empty_state_when_no_ranks_exist(self):
        Rank.objects.all().delete()

        response = self.client.get(reverse("public_home"))

        self.assertContains(response, "No ranks have been added yet.")

    def test_homepage_renders_three_principle_cards(self):
        response = self.client.get(reverse("public_home"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.content.count(b'class="home-principle"'),
            3,
        )

    def test_homepage_renders_four_hierarchy_cards(self):
        response = self.client.get(reverse("public_home"))

        self.assertEqual(
            response.content.count(b'class="home-hierarchy-card'),
            4,
        )
        self.assertEqual(
            response.content.count(b'class="home-hierarchy-connector"'),
            3,
        )

    def test_homepage_renders_three_membership_cards_with_featured_patron(self):
        response = self.client.get(reverse("public_home"))

        self.assertEqual(
            response.content.count(b'class="home-membership-card'),
            3,
        )
        self.assertContains(
            response,
            'class="home-membership-card home-membership-card-featured"',
        )


class PublicHomepageContentTests(SimpleTestCase):
    def test_homepage_hero_markup_does_not_use_a_runtime_partial_lookup(self):
        home_template = (
            Path(__file__).resolve().parents[3] / "templates" / "home.html"
        ).read_text()

        self.assertIn('<section class="public-home-hero"', home_template)
        self.assertNotIn(
            '{% include "public/partials/_hero.html" %}',
            home_template,
        )

    def render_homepage(self):
        request = RequestFactory().get("/")
        request.user = AnonymousUser()
        with (
            patch("apps.core.views.home_view.Rank.objects.all", return_value=[]),
            patch(
                "apps.core.views.home_view.Member.objects.filter",
                return_value=Mock(count=Mock(return_value=4)),
            ),
            patch(
                "apps.core.views.home_view.Deanery.objects.filter",
                return_value=Mock(count=Mock(return_value=2)),
            ),
            patch(
                "apps.core.views.home_view.Parish.objects.filter",
                return_value=Mock(count=Mock(return_value=8)),
            ),
            patch(
                "apps.core.views.home_view.Station.objects.filter",
                return_value=Mock(count=Mock(return_value=12)),
            ),
            patch(
                "apps.core.views.home_view.homepage_event_slides",
                return_value=[],
            ),
            patch(
                "apps.core.views.home_view.public_event_photographs",
                return_value=[],
            ),
            patch(
                "apps.core.views.home_view.get_public_announcements",
                return_value=[],
            ),
        ):
            return HomeView.as_view()(request)

    def test_public_verification_form_opens_dedicated_verification_page(self):
        response = self.render_homepage()

        self.assertContains(
            response,
            reverse("public_membership_verification"),
        )
        self.assertContains(response, 'name="identifier"')
        self.assertContains(response, "MOD036/001/001/000001 or MCZAWH35")
        self.assertContains(response, "8-character Uniform ID")
        self.assertContains(response, "Medical information, private contact details")

    def test_homepage_uses_approved_contact_channels_and_empty_content_states(self):
        response = self.render_homepage()

        self.assertContains(response, reverse("members:communication_settings"))
        self.assertContains(response, "mailto:036nsukkadmcmd@gmail.com")
        self.assertContains(response, "https://t.me/Modnsukkadmcmd036")
        self.assertContains(response, 'name="description"')
        self.assertContains(response, "No public announcements yet")
        self.assertContains(response, "No activities listed yet")

    def test_homepage_renders_reusable_institutional_hero_fallback(self):
        response = self.render_homepage()

        self.assertContains(response, 'data-public-hero')
        self.assertContains(response, 'data-public-hero-slide')
        self.assertContains(
            response,
            "MAN OF ORDER AND DISCIPLINE",
        )
        self.assertContains(response, "MOVEMENT OF NIGERIA")
        self.assertContains(
            response,
            "Faith. Order. Discipline. Unity. Service.",
        )
        self.assertContains(response, "public-photo-slideshow--empty")
        self.assertNotContains(response, "images/branding/st_theresa.jpeg")
        self.assertContains(response, "Photographs from approved public M.O.D. events will appear here.")
        self.assertContains(response, reverse("members:register"))
        self.assertContains(response, 'data-public-hero-controls')
