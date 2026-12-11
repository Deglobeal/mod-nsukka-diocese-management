from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.identity_cards.models import MembershipIdentity
from apps.members.models import Member, MemberAccount
from apps.organizations.models import Diocese


class GeneralMembershipDashboardDesignRegressionTests(TestCase):
    def setUp(self):
        self.diocese, _ = Diocese.objects.get_or_create(
            code="036",
            defaults={"name": "Nsukka Diocese"},
        )
        self.member = Member.objects.create(
            first_name="Ada",
            last_name="Okafor",
            status=Member.Status.ACTIVE,
        )
        self.identity = MembershipIdentity.objects.create(
            member=self.member,
            official_membership_id="MOD036/PORTAL/000001",
            uniform_id="PORT0001",
        )

    def test_public_membership_portal_keeps_its_identity_lookup(self):
        response = self.client.post(
            reverse("members:portal"),
            {
                "official_membership_id": self.identity.official_membership_id,
                "uniform_id": self.identity.uniform_id,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Verify membership")
        self.assertContains(response, "Ada Okafor")
        self.assertContains(
            response,
            "css/layouts/mod-application-shell.css",
        )
        self.assertContains(response, 'data-mod-drawer-toggle')
        self.assertContains(response, 'id="mod-sidebar"')
        self.assertContains(response, "One Body. One Faith. One Mission.")
        self.assertContains(response, "images/branding/st_theresa.jpeg")
        self.assertContains(response, "js/layouts/mod-application-shell.js")
        self.assertNotContains(response, "dashboard-design-language.css")

    def test_authenticated_general_membership_dashboard_uses_shared_dashboard(self):
        user = get_user_model().objects.create_user(
            username="ada-member",
            password="secure-test-password",
            first_name="Ada",
            last_name="Okafor",
        )
        MemberAccount.objects.create(user=user, member=self.member, linked_by=user)
        self.client.force_login(user)

        response = self.client.get(reverse("members:dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "members/member_dashboard_legacy.html")
        self.assertContains(response, "Welcome back, Ada Okafor")
        self.assertContains(response, self.identity.official_membership_id)
        self.assertContains(response, "css/layouts/mod-application-shell.css")
        self.assertContains(response, 'aria-controls="member-nav"')
        self.assertContains(response, 'aria-label="Mobile quick navigation"')
        self.assertContains(response, "images/branding/st_theresa.jpeg")
        self.assertContains(response, "Emergency medical profile")
        self.assertNotContains(response, "Verify membership")

    def test_member_dashboard_requires_login(self):
        response = self.client.get(reverse("members:dashboard"))
        self.assertEqual(response.status_code, 302)

    def test_unlinked_account_cannot_open_member_dashboard(self):
        user = get_user_model().objects.create_user(
            username="unlinked-member",
            password="secure-test-password",
        )
        self.client.force_login(user)

        response = self.client.get(reverse("members:dashboard"))

        self.assertEqual(response.status_code, 403)
