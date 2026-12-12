from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.identity_cards.models import (
    MembershipCard,
    MembershipCardStatusEvent,
    MembershipIdentity,
)
from apps.members.models import Member, MemberAccount
from apps.organizations.models import Diocese, Deanery, Parish
from apps.verification.models import MembershipApplication


class MemberPortalLookupTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()

        cls.diocese = Diocese.objects.get(code="036")
        cls.deanery = Deanery.objects.create(
            name="Portal Test Deanery",
            diocese=cls.diocese,
            code="T5599F4CB",
        )
        cls.parish = Parish.objects.create(
            name="Portal Test Parish",
            deanery=cls.deanery,
        )
        cls.issuer = User.objects.create_user(
            username="portal-test-issuer",
            password="test-password",
        )
        cls.portal_user = User.objects.create_user(
            username="portal-test-member",
            password="test-password",
        )

        cls.member = Member.objects.create(
            first_name="Ada",
            middle_name="Ngozi",
            last_name="Okafor",
            parish=cls.parish,
            status=Member.Status.ACTIVE,
        )
        cls.card = MembershipCard.objects.create(
            member=cls.member,
            official_membership_id="MOD-PORTAL-0001",
            uniform_id="PT123456",
            issued_by=cls.issuer,
        )
        MembershipIdentity.objects.create(
            member=cls.member,
            official_membership_id=cls.card.official_membership_id,
            uniform_id=cls.card.uniform_id,
        )
        MemberAccount.objects.create(
            user=cls.portal_user,
            member=cls.member,
            linked_by=cls.issuer,
        )

        cls.other_member = Member.objects.create(
            first_name="Chika",
            last_name="Eze",
            parish=cls.parish,
            status=Member.Status.ACTIVE,
        )
        cls.other_card = MembershipCard.objects.create(
            member=cls.other_member,
            official_membership_id="MOD-PORTAL-0002",
            uniform_id="PT654321",
            issued_by=cls.issuer,
        )
        MembershipIdentity.objects.create(
            member=cls.other_member,
            official_membership_id=cls.other_card.official_membership_id,
            uniform_id=cls.other_card.uniform_id,
        )
        cls.direct_member = Member.objects.create(
            first_name="Religious",
            last_name="Member",
            status=Member.Status.ACTIVE,
        )
        MembershipApplication.objects.create(
            member=cls.direct_member,
            category=MembershipApplication.Category.RELIGIOUS,
            stage=MembershipApplication.Stage.APPROVED,
            final_decision_at=timezone.now(),
        )
        cls.direct_identity = MembershipIdentity.objects.create(
            member=cls.direct_member,
            official_membership_id="MOD036/DIR/000001",
            uniform_id="DR123456",
        )

    def setUp(self):
        self.url = reverse("members:identity_lookup")

    def test_portal_opens_without_login(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Official membership ID")
        self.assertContains(response, "Uniform tag ID")
        self.assertNotContains(response, self.member.full_name)

    def test_matching_identifiers_show_basic_identity(self):
        response = self.client.post(
            self.url,
            {
                "official_membership_id": self.card.official_membership_id,
                "uniform_id": self.card.uniform_id,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.member.full_name)
        self.assertContains(response, self.card.official_membership_id)
        self.assertContains(response, self.card.uniform_id)
        self.assertContains(response, "IDENTITY MATCH CONFIRMED")

    def test_dir_identity_can_be_verified_before_card_issuance(self):
        response = self.client.post(
            self.url,
            {
                "official_membership_id": self.direct_identity.official_membership_id,
                "uniform_id": self.direct_identity.uniform_id,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.direct_member.full_name)
        self.assertContains(response, "MOD036/DIR/000001")
        self.assertContains(response, "DR123456")
        self.assertContains(response, "Direct Diocese")

    def test_identifiers_from_different_cards_do_not_match(self):
        response = self.client.post(
            self.url,
            {
                "official_membership_id": self.card.official_membership_id,
                "uniform_id": self.other_card.uniform_id,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "could not be verified")
        self.assertNotContains(response, self.member.full_name)
        self.assertNotContains(response, self.other_member.full_name)

    def test_unknown_identifiers_do_not_show_member_details(self):
        response = self.client.post(
            self.url,
            {
                "official_membership_id": "MOD-UNKNOWN",
                "uniform_id": "ZZ999999",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "could not be verified")
        self.assertNotContains(response, self.member.full_name)

    def test_missing_identifier_is_rejected(self):
        response = self.client.post(
            self.url,
            {
                "official_membership_id": self.card.official_membership_id,
                "uniform_id": "",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Enter both")
        self.assertNotContains(response, self.member.full_name)

    def test_result_does_not_expose_private_profile_fields(self):
        response = self.client.post(
            self.url,
            {
                "official_membership_id": self.card.official_membership_id,
                "uniform_id": self.card.uniform_id,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Next-of-kin phone")
        self.assertNotContains(response, "Emergency phone")
        self.assertNotContains(response, "Residential address")
        self.assertNotContains(response, "Medical information")

    def test_authenticated_member_dashboard_requires_login(self):
        response = self.client.get(reverse("members:portal"))

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response["Location"])

    def test_linked_member_sees_own_dashboard_without_a_qr_code(self):
        self.client.force_login(self.portal_user)

        response = self.client.get(reverse("members:portal"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.member.full_name)
        self.assertContains(response, self.card.official_membership_id)
        self.assertContains(response, "One Body. One Faith. One Mission.")
        self.assertContains(response, "Upcoming Activities &amp; Events")
        self.assertNotContains(response, "qr-code")

    def test_member_card_section_links_to_complete_card_preview_and_download(self):
        MembershipCardStatusEvent.objects.create(
            card=self.card,
            action=MembershipCardStatusEvent.Action.ISSUED,
            actor=self.issuer,
        )
        self.client.force_login(self.portal_user)

        response = self.client.get(reverse("members:section", args=["card"]))

        self.assertEqual(response.status_code, 200)
        preview_url = reverse("identity_cards_web:card-preview", args=[self.card.pk])
        self.assertContains(response, "View complete ID card")
        self.assertContains(response, f'href="{preview_url}"')
        self.assertContains(response, f'href="{preview_url}?download=1"')
        self.assertContains(response, "Open public verification details")
        self.assertContains(response, "Your card history")
        self.assertContains(response, str(self.card.card_number).upper())
        self.assertContains(response, "View 1 recorded card events")
        self.assertContains(response, "Issued")
        self.assertNotContains(response, self.other_card.official_membership_id)

    def test_unlinked_account_cannot_use_member_portal(self):
        self.client.force_login(self.issuer)

        response = self.client.get(reverse("members:portal"))

        self.assertEqual(response.status_code, 403)
        self.assertNotContains(
            response,
            self.member.full_name,
            status_code=403,
        )


    def test_all_registered_portal_sections_load_for_linked_member(self):
        sections = (
            "dashboard",
            "events",
            "profile",
            "identity",
            "card",
            "verification",
            "organization",
            "corrections",
            "registrations",
            "dues",
            "payment",
            "payment-history",
            "receipts",
            "notifications",
            "announcements",
            "support",
            "account",
        )
        self.client.force_login(self.portal_user)

        for section in sections:
            with self.subTest(section=section):
                response = self.client.get(
                    reverse("members:section", kwargs={"section": section})
                )

                self.assertEqual(response.status_code, 200)
                self.assertEqual(
                    response.context["active_section"],
                    section,
                )

    def test_unavailable_sections_show_clear_notices(self):
        unavailable_sections = {
            "corrections": (
                "Member correction requests are not available in the portal yet",
            ),
            "dues": (
                "Finance services are not connected to this portal",
            ),
            "payment": (
                "Finance services are not connected to this portal",
            ),
            "payment-history": (
                "Finance services are not connected to this portal",
            ),
            "receipts": (
                "Finance services are not connected to this portal",
            ),
            "support": (
                "The platform does not currently have a member support ticket service.",
            ),
        }
        self.client.force_login(self.portal_user)

        for section, expected_messages in unavailable_sections.items():
            with self.subTest(section=section):
                response = self.client.get(
                    reverse("members:section", kwargs={"section": section})
                )

                self.assertEqual(response.status_code, 200)
                for message in expected_messages:
                    self.assertContains(response, message)

    def test_unknown_portal_section_returns_404(self):
        self.client.force_login(self.portal_user)

        response = self.client.get(
            reverse("members:section", kwargs={"section": "not-a-real-section"})
        )

        self.assertEqual(response.status_code, 404)
