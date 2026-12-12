from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from django.test import RequestFactory, SimpleTestCase
from django.urls import resolve, reverse
from django.contrib.auth.models import AnonymousUser
from django.template.loader import get_template

from apps.core.forms.public_contact_form import PublicContactForm
from apps.core.views.contact_page_view import contact_page
from apps.core.views.membership_verification_page_view import membership_verification_page
from apps.notifications.models import EmailNotification


class PublicRouteTests(SimpleTestCase):
    def test_public_pages_and_existing_actions_resolve(self):
        expected = {
            "/": "public_home",
            "/about/": "public_about",
            "/events/": "public_events:event-list",
            "/events/diocesan-meeting-december-2026-ef29fd8f1f6a/": "public_events:event-detail",
            "/events/?section=past": "public_events:event-list",
            "/events/?section=upcoming": "public_events:event-list",
            "/contact/": "public_contact",
            "/updates/": "public_updates:list",
            "/verify/": "public_membership_verification",
            "/accounts/login/": "accounts:login",
            "/members/register/": "members:register",
        }
        for url, route_name in expected.items():
            with self.subTest(url=url):
                match = resolve(url.split("?", 1)[0])
                self.assertEqual(match.view_name, route_name)

        self.assertEqual(
            reverse("public_events:event-detail", kwargs={"slug": "diocesan-meeting-december-2026-ef29fd8f1f6a"}),
            "/events/diocesan-meeting-december-2026-ef29fd8f1f6a/",
        )

    def test_navigation_component_uses_existing_routes_and_no_removed_items(self):
        from pathlib import Path

        template = (
            Path(__file__).resolve().parents[3]
            / "templates/components/public/site_header.html"
        ).read_text()
        for route in (
            "public_about",
            "public_membership_verification",
            "public_events:event-list",
            "public_updates:list",
            "public_contact",
            "accounts:login",
            "members:register",
        ):
            self.assertIn(route, template)
        self.assertNotIn(">Structure<", template)
        self.assertNotIn(">Membership<", template)

    def test_public_page_templates_compile(self):
        for template_name in (
            "about.html",
            "components/public/photo_slideshow.html",
            "public/events/list.html",
            "public/events/detail.html",
            "public/contact.html",
            "public/updates/list.html",
            "public/updates/detail.html",
            "public/verify.html",
        ):
            with self.subTest(template=template_name):
                self.assertIsNotNone(get_template(template_name))


class PublicContactFormTests(SimpleTestCase):
    def valid_payload(self, *, website=""):
        return {
            "name": "  Ada   Okafor ",
            "email": "ada@example.org",
            "phone": "",
            "subject": "  Public enquiry  ",
            "message": "Please share details about the next public programme.",
            "website": website,
            "submission_key": str(uuid4()),
        }

    def test_form_validates_and_normalizes_public_contact_fields(self):
        form = PublicContactForm(self.valid_payload())
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["name"], "Ada Okafor")
        self.assertEqual(form.cleaned_data["subject"], "Public enquiry")

    def test_honeypot_blocks_submission(self):
        form = PublicContactForm(self.valid_payload(website="spam"))
        self.assertFalse(form.is_valid())
        self.assertIn("website", form.errors)

    def test_contact_page_reports_success_only_after_outbox_queue_accepts(self):
        submission_key = str(uuid4())
        payload = self.valid_payload()
        payload["submission_key"] = submission_key
        request = RequestFactory().post("/contact/", payload)
        request.session = {"public_contact_submission_key": submission_key}
        request.user = AnonymousUser()
        queued = SimpleNamespace(status=EmailNotification.Status.QUEUED)

        with patch(
            "apps.core.views.contact_page_view.queue_public_contact_message",
            return_value=(queued, True),
        ) as queue_message:
            response = contact_page(request)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "received and queued for processing")
        queue_message.assert_called_once()

    def test_contact_page_does_not_claim_success_if_outbox_rejects(self):
        submission_key = str(uuid4())
        payload = self.valid_payload()
        payload["submission_key"] = submission_key
        request = RequestFactory().post("/contact/", payload)
        request.session = {"public_contact_submission_key": submission_key}
        request.user = AnonymousUser()

        with patch(
            "apps.core.views.contact_page_view.queue_public_contact_message",
            return_value=(SimpleNamespace(status=EmailNotification.Status.FAILED), False),
        ):
            response = contact_page(request)

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "received and queued for processing")
        self.assertContains(response, "could not queue your message")


class PublicVerificationPageTests(SimpleTestCase):
    def test_verification_page_uses_the_existing_public_api_and_prefills_identifier(self):
        request = RequestFactory().get("/verify/", {"identifier": "MOD036/001/000001"})
        request.user = AnonymousUser()
        request.session = {}

        response = membership_verification_page(request)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse("api:identity_cards:verify-membership"))
        self.assertContains(response, 'value="MOD036/001/000001"')
