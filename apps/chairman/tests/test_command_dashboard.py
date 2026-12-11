from datetime import timedelta
import re

from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.utils import timezone
from django.urls import reverse

from apps.accounts.models import OfficeAssignment
from apps.audit.models import AuditEvent
from apps.identity_cards.models import (
    MembershipCard, MembershipIdentity, OfficeAppointment, ReservedOffice,
)
from apps.members.forms.registration_form import MembershipRegistrationForm
from apps.members.models import Member, MemberAccount
from apps.notifications.models import InAppNotification
from apps.notifications.models import SponsorVerification
from apps.organizations.models import Deanery, Diocese, Parish, Station
from apps.verification.models import MembershipApplication, MembershipReview


class ChairmanCommandDashboardTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        user_model = get_user_model()
        cls.diocese, _ = Diocese.objects.get_or_create(
            code="036",
            defaults={"name": "Nsukka Diocese"},
        )
        cls.deanery = Deanery.objects.create(
            diocese=cls.diocese,
            name="Command Test Deanery",
            code="CTD001",
        )
        cls.parish = Parish.objects.create(
            deanery=cls.deanery,
            name="Command Test Parish",
            code="CTP001",
        )
        cls.station = Station.objects.create(
            parish=cls.parish,
            name="Command Test Station",
            code="CTS001",
        )
        cls.member = Member.objects.create(
            first_name="Ada",
            last_name="Okafor",
            parish=cls.parish,
            station=cls.station,
            status=Member.Status.ACTIVE,
        )
        cls.member_identity = MembershipIdentity.objects.create(
            member=cls.member,
            official_membership_id="MOD036/CTD001/CTP001/000001",
            uniform_id="CTST0001",
        )
        cls.pending_member = Member.objects.create(
            first_name="Chika",
            last_name="Nwosu",
            parish=cls.parish,
            station=cls.station,
            status=Member.Status.PENDING_REVIEW,
        )
        cls.application = MembershipApplication.objects.create(
            member=cls.pending_member,
            parish=cls.parish,
            station=cls.station,
            stage=MembershipApplication.Stage.DIOCESE_REVIEW,
        )

        cls.other_deanery = Deanery.objects.create(
            diocese=cls.diocese,
            name="Outside Scope Deanery",
            code="OSD001",
        )
        cls.other_parish = Parish.objects.create(
            deanery=cls.other_deanery,
            name="Outside Scope Parish",
            code="OSP001",
        )
        cls.other_station = Station.objects.create(
            parish=cls.other_parish,
            name="Outside Scope Station",
            code="OSS001",
        )
        cls.other_member = Member.objects.create(
            first_name="Ngozi",
            last_name="Eze",
            parish=cls.other_parish,
            station=cls.other_station,
        )

        cls.chairman = user_model.objects.create_user(
            username="command_non_staff_chairman",
            password="test-only-password",
        )
        cls.commander_office = ReservedOffice.objects.filter(
            diocese=cls.diocese,
            office_type__in=(
                ReservedOffice.OfficeType.DIOCESAN_COMMANDER,
                "diocesan_chairman",
            ),
        ).first()
        if cls.commander_office is None:
            cls.commander_office = ReservedOffice.objects.create(
                diocese=cls.diocese,
                office_type=ReservedOffice.OfficeType.DIOCESAN_COMMANDER,
                name="Diocesan Commander",
                official_identifier="MODCOMMANDER/036/000001",
            )
        MemberAccount.objects.create(
            user=cls.chairman,
            member=cls.member,
            linked_by=cls.chairman,
        )
        OfficeAssignment.objects.create(
            user=cls.chairman,
            role=OfficeAssignment.Role.DIOCESE_ADMIN,
            diocese=cls.diocese,
        )
        cls.commander_appointment = OfficeAppointment.objects.create(
            reserved_office=cls.commander_office,
            member=cls.member,
            appointed_by=cls.chairman,
        )

        cls.unassigned_staff = user_model.objects.create_user(
            username="command_unassigned_staff",
            password="test-only-password",
            is_staff=True,
        )
        cls.unassigned_superuser = user_model.objects.create_superuser(
            username="command_unassigned_superuser",
            password="test-only-password",
            email="command-superuser@example.test",
        )
        cls.deanery_admin = user_model.objects.create_user(
            username="command_deanery_admin",
            password="test-only-password",
        )
        OfficeAssignment.objects.create(
            user=cls.deanery_admin,
            role=OfficeAssignment.Role.DEANERY_ADMIN,
            diocese=cls.diocese,
            deanery=cls.deanery,
        )
        cls.parish_admin = user_model.objects.create_user(
            username="command_parish_admin",
            password="test-only-password",
        )
        OfficeAssignment.objects.create(
            user=cls.parish_admin,
            role=OfficeAssignment.Role.PARISH_ADMIN,
            diocese=cls.diocese,
            deanery=cls.deanery,
            parish=cls.parish,
        )

        cls.ordinary_member = user_model.objects.create_user(
            username="command_ordinary_member",
            password="test-only-password",
        )

    def test_anonymous_user_is_redirected_to_login(self):
        response = self.client.get(reverse("chairman:dashboard"))

        self.assertRedirects(
            response,
            f"{reverse('accounts:login')}?next={reverse('chairman:dashboard')}",
            fetch_redirect_response=False,
        )

    def test_non_staff_diocese_chairman_can_open_dashboard(self):
        self.assertFalse(self.chairman.is_staff)
        self.client.force_login(self.chairman)

        response = self.client.get(reverse("chairman:dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Diocesan Commander")
        self.assertContains(response, self.diocese.name)
        self.assertContains(response, "css/layouts/mod-application-shell.css")
        self.assertContains(response, 'aria-label="Diocesan Commander navigation"')
        self.assertContains(response, 'aria-label="Mobile quick navigation"')
        self.assertContains(response, "js/layouts/mod-application-shell.js")
        rendered = response.content.decode()
        self.assertEqual(rendered.count("<main"), 1)
        self.assertIn('<div class="site-main site-main--full-width">', rendered)
        workspace_position = rendered.index('class="mod-app__workspace chairman-workspace"')
        sidebar_position = rendered.index('class="mod-sidebar chairman-nav"')
        content_position = rendered.index('class="mod-app__main chairman-content"')
        self.assertLess(workspace_position, sidebar_position)
        self.assertLess(sidebar_position, content_position)
        self.assertRegex(rendered, r'</aside>\s*<main class="mod-app__main chairman-content"')

    def test_dashboard_and_member_directory_share_the_same_header_markup(self):
        self.client.force_login(self.chairman)
        headers = []
        for route_name in ("chairman:dashboard", "chairman:members"):
            response = self.client.get(reverse(route_name))
            self.assertEqual(response.status_code, 200)
            rendered = response.content.decode()
            header_start = rendered.index('<header class="mod-app-header chairman-topbar">')
            header_end = rendered.index("</header>", header_start) + len("</header>")
            header = rendered[header_start:header_end]
            headers.append(re.sub(
                r'(name="csrfmiddlewaretoken" value=")[^"]+',
                r'\1TOKEN',
                header,
            ))
            self.assertContains(response, "mod-application-shell.css?v=20261210-global-announcement-ticker-1")
            self.assertIn('class="mod-app-header__menu chairman-menu-toggle"', header)
            self.assertNotIn('class="mod-brand chairman-brand"', header)
            self.assertIn('class="chairman-topnav"', header)
            self.assertIn('class="chairman-header-search"', header)
            self.assertIn('class="chairman-notification-link"', header)
            self.assertIn('class="chairman-avatar"', header)

        self.assertEqual(headers[0], headers[1])

    def test_dashboard_contains_real_counts_and_org_oversight(self):
        self.client.force_login(self.chairman)

        response = self.client.get(reverse("chairman:dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["member_count"], 3)
        self.assertEqual(response.context["active_member_count"], 1)
        self.assertEqual(response.context["active_deanery_count"], 2)
        self.assertEqual(response.context["active_parish_count"], 2)
        self.assertEqual(response.context["active_station_count"], 2)
        self.assertEqual(response.context["pending_count"], 1)
        self.assertEqual(response.context["applications_in_review_count"], 1)
        self.assertEqual(response.context["identity_record_count"], 1)
        self.assertEqual(response.context["issued_card_count"], 0)
        self.assertEqual(response.context["eligible_card_count"], 0)
        status_counts = {
            item["value"]: item["count"]
            for item in response.context["member_status_counts"]
        }
        self.assertEqual(status_counts[Member.Status.ACTIVE], 1)
        self.assertEqual(status_counts[Member.Status.PENDING_REVIEW], 2)
        self.assertContains(response, "Member status summary")
        self.assertContains(response, "Active membership categories")
        self.assertContains(response, "Membership identity records")
        self.assertContains(response, "Applications awaiting final review")
        self.assertContains(response, "Applications under review")
        self.assertContains(
            response,
            f'action="{reverse("chairman:dashboard")}"',
        )
        self.assertContains(
            response,
            reverse(
                "chairman:membership-application-detail",
                args=[self.application.pk],
            ),
        )
        self.assertNotContains(response, "Ada Okafor")
        self.assertContains(response, "Outside Scope Deanery")
        self.assertContains(response, "Outside Scope Parish")
        self.assertContains(response, "Outside Scope Station")
        self.assertNotContains(response, "Ngozi Eze")

    def test_dashboard_shows_all_organization_creation_actions(self):
        self.client.force_login(self.chairman)
        response = self.client.get(reverse("chairman:dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'aria-label="Quick navigation"')
        for label, route_name in (
            ("Create Deanery", "chairman:deanery-create"),
            ("Create Parish", "chairman:parish-create"),
            ("Create Station", "chairman:station-create"),
        ):
            with self.subTest(label=label):
                self.assertContains(response, label)
                self.assertContains(response, reverse(route_name))

    def test_chairman_can_create_each_organization_at_its_correct_level(self):
        self.client.force_login(self.chairman)
        cases = (
            (
                "chairman:deanery-create",
                {"diocese": self.diocese.pk},
                Deanery,
                "New Command Deanery",
                "NCD001",
                "chairman:deanery-detail",
                self.diocese,
            ),
            (
                "chairman:parish-create",
                {"deanery": self.deanery.pk},
                Parish,
                "New Command Parish",
                "NCP001",
                "chairman:parish-detail",
                self.deanery,
            ),
            (
                "chairman:station-create",
                {"parish": self.parish.pk},
                Station,
                "New Command Station",
                "NCS001",
                "chairman:station-detail",
                self.parish,
            ),
        )

        for (
            route_name,
            parent,
            model,
            name,
            code,
            detail_route,
            expected_parent,
        ) in cases:
            with self.subTest(route=route_name):
                response = self.client.post(
                    reverse(route_name),
                    {**parent, "name": name, "code": code, "is_active": "on"},
                    follow=True,
                )
                organization = model.objects.get(name=name)

                self.assertEqual(response.status_code, 200)
                self.assertTrue(organization.is_active)
                self.assertEqual(
                    organization.diocese
                    if model is Deanery
                    else organization.deanery
                    if model is Parish
                    else organization.parish,
                    expected_parent,
                )
                self.assertEqual(
                    response.redirect_chain,
                    [(reverse(detail_route, args=[organization.pk]), 302)],
                )
                self.assertContains(response, "was created successfully")

    def test_created_active_organizations_are_available_for_registration(self):
        self.client.force_login(self.chairman)
        self.client.post(
            reverse("chairman:deanery-create"),
            {
                "diocese": self.diocese.pk,
                "name": "Registration Ready Deanery",
                "code": "RRD001",
                "is_active": "on",
            },
        )
        deanery = Deanery.objects.get(name="Registration Ready Deanery")
        self.client.post(
            reverse("chairman:parish-create"),
            {
                "deanery": deanery.pk,
                "name": "Registration Ready Parish",
                "code": "RRP001",
                "is_active": "on",
            },
        )
        parish = Parish.objects.get(name="Registration Ready Parish")
        self.client.post(
            reverse("chairman:station-create"),
            {
                "parish": parish.pk,
                "name": "Registration Ready Station",
                "code": "RRS001",
                "is_active": "on",
            },
        )
        station = Station.objects.get(name="Registration Ready Station")

        registration_form = MembershipRegistrationForm()

        self.assertIn(deanery, registration_form.fields["deanery"].queryset)
        self.assertIn(parish, registration_form.fields["parish"].queryset)
        self.assertIn(station, registration_form.fields["station"].queryset)

    def test_deanery_codes_are_unique_within_nsukka_diocese(self):
        self.client.force_login(self.chairman)

        response = self.client.post(
            reverse("chairman:deanery-create"),
            {
                "diocese": self.diocese.pk,
                "name": "Other Diocese Deanery",
                "code": self.deanery.code,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("code", response.context["form"].errors)
        self.assertFalse(
            Deanery.objects.filter(name="Other Diocese Deanery").exists()
        )

        second_deanery = Deanery.objects.create(
            diocese=self.diocese,
            name="Second Authorized Deanery",
            code="SAD001",
        )
        response = self.client.post(
            reverse("chairman:parish-create"),
            {
                "deanery": second_deanery.pk,
                "name": "Second Deanery Parish",
                "code": self.parish.code,
            },
        )
        self.assertEqual(response.status_code, 302)
        second_parish = Parish.objects.get(name="Second Deanery Parish")
        self.assertEqual(second_parish.code, self.parish.code)

        response = self.client.post(
            reverse("chairman:station-create"),
            {
                "parish": second_parish.pk,
                "name": "Second Parish Station",
                "code": self.station.code,
            },
        )
        self.assertEqual(response.status_code, 302)
        second_station = Station.objects.get(name="Second Parish Station")
        self.assertEqual(second_station.code, self.station.code)

    def test_creation_pages_reject_anonymous_and_non_chairman_users(self):
        routes_and_data = (
            (
                "chairman:deanery-create",
                {
                    "diocese": self.diocese.pk,
                    "name": "Unauthorized Deanery",
                    "code": "UND001",
                },
            ),
            (
                "chairman:parish-create",
                {
                    "deanery": self.deanery.pk,
                    "name": "Unauthorized Parish",
                    "code": "UNP001",
                },
            ),
            (
                "chairman:station-create",
                {
                    "parish": self.parish.pk,
                    "name": "Unauthorized Station",
                    "code": "UNS001",
                },
            ),
        )
        non_chairmen = (
            self.unassigned_staff,
            self.unassigned_superuser,
            self.deanery_admin,
            self.parish_admin,
            self.ordinary_member,
        )

        for route_name, data in routes_and_data:
            url = reverse(route_name)
            with self.subTest(route=route_name, user="anonymous"):
                self.client.logout()
                response = self.client.get(url)
                self.assertRedirects(
                    response,
                    f"{reverse('accounts:login')}?next={url}",
                    fetch_redirect_response=False,
                )
            for user in non_chairmen:
                with self.subTest(route=route_name, user=user.username):
                    self.client.force_login(user)
                    self.assertEqual(self.client.get(url).status_code, 403)
                    self.assertEqual(
                        self.client.post(url, data).status_code,
                        403,
                    )

    def test_creation_forms_reject_unknown_parent_ids(self):
        self.client.force_login(self.chairman)
        deanery_response = self.client.get(reverse("chairman:deanery-create"))
        self.assertEqual(
            list(deanery_response.context["form"].fields["diocese"].queryset),
            [self.diocese],
        )

        cases = (
            (
                "chairman:deanery-create",
                "diocese",
                self.diocese.pk + 100000,
                Deanery,
                "Unauthorized Diocese Deanery",
                "UOD001",
            ),
            (
                "chairman:parish-create",
                "deanery",
                self.other_deanery.pk + 100000,
                Parish,
                "Unauthorized Diocese Parish",
                "UDP001",
            ),
            (
                "chairman:station-create",
                "parish",
                self.other_parish.pk + 100000,
                Station,
                "Unauthorized Diocese Station",
                "UDS001",
            ),
        )

        for route_name, parent_field, parent_id, model, name, code in cases:
            with self.subTest(route=route_name):
                get_response = self.client.get(reverse(route_name))
                self.assertNotIn(
                    parent_id,
                    get_response.context["form"].fields[
                        parent_field
                    ].queryset.values_list("pk", flat=True),
                )
                response = self.client.post(
                    reverse(route_name),
                    {
                        parent_field: parent_id,
                        "name": name,
                        "code": code,
                    },
                )
                self.assertEqual(response.status_code, 200)
                self.assertIn(parent_field, response.context["form"].errors)
                self.assertFalse(model.objects.filter(name=name).exists())

    def test_creation_forms_require_codes_and_validate_parent_duplicates(self):
        self.client.force_login(self.chairman)
        cases = (
            (
                "chairman:deanery-create",
                {"diocese": self.diocese.pk},
                Deanery,
                self.deanery.name,
                self.deanery.code,
            ),
            (
                "chairman:parish-create",
                {"deanery": self.deanery.pk},
                Parish,
                self.parish.name,
                self.parish.code,
            ),
            (
                "chairman:station-create",
                {"parish": self.parish.pk},
                Station,
                self.station.name,
                self.station.code,
            ),
        )

        for route_name, parent, model, duplicate_name, duplicate_code in cases:
            with self.subTest(route=route_name, error="missing code"):
                response = self.client.post(
                    reverse(route_name),
                    {**parent, "name": "Missing Official Code"},
                )
                self.assertEqual(response.status_code, 200)
                self.assertIn("code", response.context["form"].errors)
                self.assertContains(response, "This field is required.")
                self.assertContains(response, 'id="id_code_errors"')
                self.assertEqual(
                    response.context["form"]["name"].value(),
                    "Missing Official Code",
                )
                self.assertFalse(
                    model.objects.filter(name="Missing Official Code").exists()
                )

            for field, value in (
                ("name", duplicate_name),
                ("code", duplicate_code),
            ):
                name = (
                    value
                    if field == "name"
                    else f"Unique {model.__name__}"
                )
                code = (
                    value
                    if field == "code"
                    else f"UNQ{model.__name__[0]}01"
                )
                with self.subTest(route=route_name, duplicate=field):
                    response = self.client.post(
                        reverse(route_name),
                        {**parent, "name": name, "code": code},
                    )
                    self.assertEqual(response.status_code, 200)
                    self.assertTrue(response.context["form"].errors)
                    self.assertTrue(
                        any(
                            "already exists" in error
                            for errors in response.context["form"].errors.values()
                            for error in errors
                        )
                    )
                    self.assertEqual(
                        model.objects.filter(name=name).count(),
                        1 if field == "name" else 0,
                    )

    def test_creation_links_are_not_repeated_in_directories(self):
        self.client.force_login(self.chairman)
        all_creation_actions = (
            ("Create Deanery", "chairman:deanery-create"),
            ("Create Parish", "chairman:parish-create"),
            ("Create Station", "chairman:station-create"),
        )
        for route_name in (
            "chairman:deaneries",
            "chairman:parishes",
            "chairman:stations",
        ):
            with self.subTest(route=route_name):
                response = self.client.get(reverse(route_name))
                self.assertEqual(response.status_code, 200)
                self.assertNotContains(
                    response,
                    'aria-label="Create organizational unit"',
                )
                main_content = response.content.decode().split(
                    '<main class="mod-app__main chairman-content"', 1
                )[1].split("</main>", 1)[0]
                for action_label, action_route in all_creation_actions:
                    self.assertNotIn(action_label, main_content)
                    self.assertNotIn(reverse(action_route), main_content)
                self.assertNotContains(
                    response,
                    "Review deaneries and their parish and member coverage.",
                )

        response = self.client.get(
            reverse("chairman:deanery-detail", args=[self.deanery.pk])
        )
        self.assertContains(response, "Create Parish")
        self.assertContains(response, f"?deanery={self.deanery.pk}")
        parish_form_response = self.client.get(
            reverse("chairman:parish-create"),
            {"deanery": self.deanery.pk},
        )
        self.assertEqual(
            parish_form_response.context["form"]["deanery"].value(),
            str(self.deanery.pk),
        )

        response = self.client.get(
            reverse("chairman:parish-detail", args=[self.parish.pk])
        )
        self.assertContains(response, "Create Station")
        self.assertContains(response, f"?parish={self.parish.pk}")
        station_form_response = self.client.get(
            reverse("chairman:station-create"),
            {"parish": self.parish.pk},
        )
        self.assertEqual(
            station_form_response.context["form"]["parish"].value(),
            str(self.parish.pk),
        )

    def test_directory_search_returns_matching_membership_record(self):
        self.client.force_login(self.chairman)

        response = self.client.get(
            reverse("chairman:members"),
            {"q": "MOD036/CTD001/CTP001/000001"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["member_page"].paginator.count, 1)
        self.assertContains(response, "Ada Okafor")
        self.assertContains(
            response,
            self.member_identity.official_membership_id,
        )
        self.assertNotContains(response, "Chika Nwosu")
        self.assertEqual(MembershipIdentity.objects.count(), 1)

    def test_header_search_finds_scoped_members_applications_and_organizations(self):
        self.client.force_login(self.chairman)
        member_response = self.client.get(
            reverse("chairman:search"), {"q": "Chika"},
        )
        self.assertEqual(member_response.status_code, 200)
        self.assertEqual(list(member_response.context["global_search_members"]), [self.pending_member])
        self.assertEqual(list(member_response.context["global_search_applications"]), [self.application])
        self.assertContains(member_response, self.application.public_reference)

        org_response = self.client.get(
            reverse("chairman:search"), {"q": "Command Test Parish"},
        )
        self.assertEqual(org_response.status_code, 200)
        self.assertEqual(list(org_response.context["global_search_parishes"]), [self.parish])
        self.assertContains(org_response, "Open Parish")

    def test_header_search_requires_authorized_diocese_assignment(self):
        self.client.force_login(self.ordinary_member)
        denied = self.client.get(reverse("chairman:search"), {"q": "Chika"})
        self.assertEqual(denied.status_code, 403)

    def test_directory_paginates_members(self):
        Member.objects.bulk_create([
            Member(
                first_name=f"Directory{number:02}",
                last_name="Member",
                parish=self.parish,
            )
            for number in range(25)
        ])
        self.client.force_login(self.chairman)

        first_page = self.client.get(reverse("chairman:members"))
        second_page = self.client.get(
            reverse("chairman:members"),
            {"page": "2"},
        )

        self.assertEqual(first_page.context["member_page"].paginator.count, 28)
        self.assertEqual(len(first_page.context["member_page"].object_list), 25)
        self.assertEqual(len(second_page.context["member_page"].object_list), 3)

    def test_global_directory_filters_are_hierarchical_and_scoped(self):
        self.client.force_login(self.chairman)
        response = self.client.get(reverse("chairman:members"), {
            "deanery": self.deanery.pk,
            "parish": self.parish.pk,
            "station": self.station.pk,
            "status": Member.Status.ACTIVE,
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context["member_page"].object_list), [self.member])
        self.assertEqual(list(response.context["directory_parishes"]), [self.parish])
        self.assertEqual(list(response.context["directory_stations"]), [self.station])

    def test_global_directory_filters_by_approved_membership_category(self):
        self.application.stage = MembershipApplication.Stage.APPROVED
        self.application.category = MembershipApplication.Category.REGULAR_MEMBER
        self.application.save(update_fields=("stage", "category"))
        self.client.force_login(self.chairman)
        response = self.client.get(reverse("chairman:members"), {
            "category": MembershipApplication.Category.REGULAR_MEMBER,
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context["member_page"].object_list), [self.pending_member])

    def test_mobile_and_desktop_navigation_are_present_and_accessible(self):
        self.client.force_login(self.chairman)

        response = self.client.get(reverse("chairman:dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'aria-label="Diocesan Commander navigation"')
        self.assertContains(response, 'aria-label="Quick navigation"')
        self.assertContains(response, 'aria-label="Mobile quick navigation"')
        self.assertContains(response, 'aria-controls="chairman-nav"')
        self.assertContains(response, f'action="{reverse("chairman:search")}"')
        self.assertContains(response, 'data-search-loading role="status" hidden')
        self.assertContains(response, 'aria-current="page"')
        self.assertEqual(
            [item["label"] for item in response.context["chairman_navigation"]],
            [
                "Command Overview", "Command Approval Centre", "Membership Management",
                "Organization Management", "Leadership Management", "Card Management",
                "Finance and Dues", "Events and Programmes", "Complaints and Discipline",
                "Reports and Analytics", "Notifications and Communication",
                "Audit and Accountability", "Settings and Support",
            ],
        )
        navigation = response.context["chairman_navigation"]
        self.assertTrue(navigation[0]["active"])
        self.assertTrue(navigation[0]["items"][0]["active"])
        self.assertTrue(navigation[1]["prominent"])
        self.assertEqual(navigation[1]["label"], "Command Approval Centre")
        self.assertEqual(len(navigation), 13)
        pending_items = [
            item for group in navigation for item in group["items"]
            if item.get("pending")
        ]
        self.assertTrue(pending_items)
        self.assertTrue(all(item.get("href") is None for item in pending_items))
        self.assertContains(response, "Programme Management")
        approval_items = response.context["chairman_navigation"][1]["items"]
        pending_applications_link = next(
            item for item in approval_items
            if item["label"] == "All Pending Applications"
        )
        self.assertEqual(
            pending_applications_link["href"],
            f'{reverse("chairman:dashboard")}#applications-in-progress',
        )
        self.assertContains(
            response,
            f'href="{reverse("chairman:dashboard")}#applications-in-progress"',
        )
        self.assertContains(response, reverse("chairman:event-dashboard"))
        for label in (
            "Command Overview",
            "Command Approval Centre",
            "All Pending Approvals",
            "Membership Applications",
            "Membership Transfers",
            "Membership Management",
            "Membership Directory",
            "Organization Management",
            "Leadership Management",
            "Card Management",
            "Finance and Dues",
            "Events and Programmes",
            "Complaints and Discipline",
            "Reports and Analytics",
            "Notifications and Communication",
            "Audit and Accountability",
            "Settings and Support",
            "M.O.D. NIGERIA",
            "NSUKKA DIOCESE",
            "Diocese Structure",
            "Deanery Commander Establishment",
            "Parish Commander Establishment",
            "Card Issuance",
            "Finance Overview",
            "Complaints Received",
            "Help and Support",
            "Forms, records and membership cards",
        ):
            with self.subTest(label=label):
                self.assertContains(response, label)
        self.assertContains(response, 'title="Pending implementation"')
        self.assertContains(
            response,
            f'href="{reverse("chairman:notifications")}"',
        )
        self.assertContains(
            response,
            f'href="{reverse("chairman:audit-history")}"',
        )
        self.assertNotContains(response, 'href="#"')

    def test_dashboard_redesign_links_only_to_existing_features_and_real_counts(self):
        self.client.force_login(self.chairman)

        response = self.client.get(reverse("chairman:dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["can_manage_membership_cards"])
        self.assertContains(response, "Welcome back, command_non_staff_chairman.")
        self.assertContains(response, "Applications under review")
        self.assertContains(
            response,
            str(response.context["applications_in_review_count"]),
        )
        for route_name in (
            "chairman:members",
            "chairman:audit-history",
            "identity_cards_web:membership-identities",
            "accounts:username-change",
        ):
            with self.subTest(route=route_name):
                self.assertContains(response, f'href="{reverse(route_name)}')
        self.assertEqual(response.content.decode().count('href="/chairman/#membership-applications"'), 1)
        self.assertContains(
            response,
            f'href="{reverse("membership_review_dashboard:application_pdf", args=[self.application.pk])}"',
        )
        self.assertContains(
            response,
            f'href="{reverse("identity_cards_web:dashboard")}"',
        )

    def test_dashboard_has_no_generic_account_creation_or_duplicate_leadership_entry(self):
        self.client.force_login(self.chairman)

        response = self.client.get(reverse("chairman:dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.content.decode().count(
                f'href="{reverse("chairman:parish-leadership")}"'
            ),
            1,
        )
        for route_name in (
            "accounts:username-change",
            "accounts:account-email-recovery",
        ):
            with self.subTest(settings_route=route_name):
                self.assertEqual(
                    response.content.decode().count(
                        f'href="{reverse(route_name)}"'
                    ),
                    1,
                )
        for forbidden_path in (
            "/admin/auth/user/add/",
            "/accounts/parish-chairman/setup/",
        ):
            with self.subTest(path=forbidden_path):
                self.assertNotContains(response, forbidden_path)
        self.assertNotContains(response, "Create user account")
        self.assertNotContains(response, "Create Commander account")
        self.assertContains(response, "Deanery Office Holders")
        self.assertContains(response, "Parish Commander Establishment")

        user_count = get_user_model().objects.count()
        user_model = get_user_model()
        admin_add_url = reverse(
            f"admin:{user_model._meta.app_label}_{user_model._meta.model_name}_add"
        )
        response = self.client.post(admin_add_url, {
            user_model.USERNAME_FIELD: "commander-created-user",
            "password1": "A-Strong-Password-901!",
            "password2": "A-Strong-Password-901!",
        })
        self.assertIn(response.status_code, (302, 403))
        self.assertEqual(get_user_model().objects.count(), user_count)

        for route_name in (
            "first_diocesan_chairman_appointment",
            "chairman_activation_admin",
        ):
            with self.subTest(admin_route=route_name):
                response = self.client.post(reverse(route_name), {})
                self.assertIn(response.status_code, (302, 403))
                self.assertEqual(get_user_model().objects.count(), user_count)

    def test_membership_card_navigation_requires_active_chairman_appointment(self):
        self.client.force_login(self.chairman)

        response = self.client.get(reverse("chairman:dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["can_manage_membership_cards"])
        self.assertContains(response, "Card Issuance")
        self.assertContains(
            response,
            f'href="{reverse("identity_cards_web:dashboard")}"',
        )

        self.commander_appointment.ended_at = timezone.now()
        self.commander_appointment.save(update_fields=("ended_at",))
        response = self.client.get(reverse("chairman:dashboard"))
        self.assertEqual(response.status_code, 403)

    def test_dashboard_shows_recipient_scoped_unread_notification_badge(self):
        InAppNotification.objects.create(
            recipient=self.chairman,
            notification_type=InAppNotification.Type.REVIEW_REQUIRED,
            title="Dashboard notification",
            message="A review is waiting.",
            diocese=self.diocese,
            deanery=self.deanery,
        )
        self.client.force_login(self.chairman)

        response = self.client.get(reverse("chairman:dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["unread_notification_count"], 1)
        self.assertContains(response, 'aria-label="Notifications, 1 unread"')

    def test_notifications_page_uses_commander_account_title(self):
        self.client.force_login(self.chairman)

        response = self.client.get(reverse("chairman:notifications"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            "Workflow updates addressed to your Commander account.",
        )
        self.assertNotContains(response, "your chairman account")

    def test_navigation_routes_render_independent_content_and_active_states(self):
        self.client.force_login(self.chairman)
        route_sections = (
            ("chairman:dashboard", "Command Overview", "Diocese-wide operational statistics"),
            ("chairman:members", "Membership Directory", "Member directory"),
            ("chairman:deaneries", "Deaneries", "Deanery directory"),
            ("chairman:parishes", "Parishes", "Parish directory"),
            ("chairman:stations", "Stations", "Station directory"),
        )

        for route_name, active_label, page_heading in route_sections:
            with self.subTest(route=route_name):
                response = self.client.get(reverse(route_name))

                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'aria-current="page"')
                self.assertContains(response, active_label)
                self.assertContains(response, page_heading)

    def test_membership_directory_and_nested_destinations_mark_parent_group_active(self):
        self.client.force_login(self.chairman)
        for route_name, active_path, active_label, group_label in (
            ("chairman:members", "members", "Membership Directory", "Membership Management"),
            ("chairman:manage-ranks", "manage-ranks", "Manage Ranks", "Membership Management"),
            ("chairman:deanery-leadership", "leadership", "Deanery Office Holders", "Leadership Management"),
        ):
            with self.subTest(route=route_name):
                response = self.client.get(reverse(route_name))
                self.assertEqual(response.status_code, 200)
                group = next(
                    group for group in response.context["chairman_navigation"]
                    if group["label"] == group_label
                )
                self.assertTrue(group["active"])
                self.assertTrue(next(
                    item for item in group["items"]
                    if item["label"] == active_label
                )["active"])

    def test_leadership_page_variants_share_the_complete_navigation(self):
        self.client.force_login(self.chairman)
        expected = [
            "Command Overview", "Command Approval Centre", "Membership Management",
            "Organization Management", "Leadership Management", "Card Management",
            "Finance and Dues", "Events and Programmes", "Complaints and Discipline",
            "Reports and Analytics", "Notifications and Communication",
            "Audit and Accountability", "Settings and Support",
        ]
        for route_name in ("chairman:deanery-leadership", "chairman:parish-leadership"):
            with self.subTest(route=route_name):
                response = self.client.get(reverse(route_name))
                self.assertEqual(response.status_code, 200)
                self.assertEqual(
                    [item["label"] for item in response.context["chairman_navigation"]],
                    expected,
                )

    def test_deanery_detail_only_shows_its_parishes_and_scoped_breadcrumb(self):
        another_parish = Parish.objects.create(
            deanery=self.deanery,
            name="Second Command Parish",
            code="SCP001",
        )
        self.client.force_login(self.chairman)

        response = self.client.get(
            reverse(
                "chairman:deanery-detail",
                args=[self.deanery.pk],
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Command Test Parish")
        self.assertContains(response, "Second Command Parish")
        self.assertContains(response, "Command Test Deanery")

        detail_section = response.content.decode().split(
            'aria-labelledby="deanery-parishes-heading"',
            1,
        )[1].split("</section>", 1)[0]

        self.assertIn("Command Test Parish", detail_section)
        self.assertIn("Second Command Parish", detail_section)
        self.assertNotIn("Outside Scope Parish", detail_section)

        self.assertContains(
            response,
            f'href="{reverse("chairman:parish-detail", args=[another_parish.pk])}"',
        )

    def test_parish_detail_shows_its_stations_and_associated_members(self):
        another_parish = Parish.objects.create(
            deanery=self.deanery,
            name="Second Command Parish",
            code="SCP001",
        )
        another_station = Station.objects.create(
            parish=another_parish,
            name="Second Command Station",
            code="SCS001",
        )
        Member.objects.create(
            first_name="Parish",
            last_name="Only",
            parish=another_parish,
            station=another_station,
        )
        self.client.force_login(self.chairman)

        response = self.client.get(
            reverse("chairman:parish-detail", args=[self.parish.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Command Test Station")
        self.assertContains(response, "Ada Okafor")
        self.assertContains(response, "Chika Nwosu")
        self.assertNotContains(response, "Parish Only")
        self.assertEqual(
            list(response.context["stations"]),
            [self.station],
        )
        self.assertEqual(
            list(response.context["member_page"].object_list),
            [self.pending_member, self.member],
        )
        self.assertContains(
            response,
            f'href="{reverse("chairman:station-detail", args=[self.station.pk])}"',
        )

    def test_station_detail_shows_only_its_associated_members(self):
        unassigned_member = Member.objects.create(
            first_name="No",
            last_name="Station",
            parish=self.parish,
        )
        another_station = Station.objects.create(
            parish=self.parish,
            name="Another Command Station",
            code="ACS001",
        )
        other_station_member = Member.objects.create(
            first_name="Other",
            last_name="Station",
            parish=self.parish,
            station=another_station,
        )
        self.client.force_login(self.chairman)

        response = self.client.get(
            reverse("chairman:station-detail", args=[self.station.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Ada Okafor")
        self.assertContains(response, "Chika Nwosu")
        self.assertNotContains(response, unassigned_member.full_name)
        self.assertNotContains(response, other_station_member.full_name)
        self.assertContains(response, "Command Test Parish")

    def test_organization_detail_urls_include_all_nsukka_diocese_records(self):
        self.client.force_login(self.chairman)

        for route_name, record in (
            ("chairman:deanery-detail", self.other_deanery),
            ("chairman:parish-detail", self.other_parish),
            ("chairman:station-detail", self.other_station),
        ):
            with self.subTest(route=route_name):
                response = self.client.get(
                    reverse(route_name, args=[record.pk])
                )
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, record.name)

    def test_membership_applications_render_inside_chairman_shell(self):
        self.client.force_login(self.chairman)

        response = self.client.get(
            reverse("chairman:membership-applications")
        )

        self.assertRedirects(
            response,
            reverse("chairman:dashboard"),
            fetch_redirect_response=False,
        )
        response = self.client.get(reverse("chairman:dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "chairman/command_dashboard.html")
        self.assertContains(response, "Diocesan Commander")
        self.assertContains(response, "Applications awaiting final review")
        self.assertContains(response, "Chika Nwosu")
        self.assertEqual(response.content.decode().count('href="/chairman/#membership-applications"'), 1)
        self.assertContains(
            response,
            'aria-label="Quick navigation"',
        )
        self.assertContains(
            response,
            reverse("chairman:deanery-create"),
        )
        self.assertContains(
            response,
            reverse("chairman:parish-create"),
        )
        self.assertContains(
            response,
            reverse("chairman:station-create"),
        )
        self.assertNotContains(response, "Parish Commander Dashboard")

    def test_dashboard_tracks_new_applications_through_each_review_stage(self):
        parish_application = MembershipApplication.objects.create(
            first_name="New",
            last_name="Parish Applicant",
            category=MembershipApplication.Category.REGULAR_MEMBER,
            parish=self.parish,
            stage=MembershipApplication.Stage.PARISH_REVIEW,
        )
        deanery_application = MembershipApplication.objects.create(
            first_name="New",
            last_name="Deanery Applicant",
            category=MembershipApplication.Category.REGULAR_MEMBER,
            deanery=self.deanery,
            stage=MembershipApplication.Stage.DEANERY_REVIEW,
        )
        self.client.force_login(self.chairman)

        response = self.client.get(reverse("chairman:dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["pending_count"], 1)
        self.assertEqual(response.context["applications_in_review_count"], 3)
        self.assertContains(response, parish_application.applicant_name)
        self.assertContains(response, deanery_application.applicant_name)
        self.assertContains(response, "Parish Review")
        self.assertContains(response, "Deanery Review")
        self.assertContains(
            response,
            "Parish and Deanery decisions remain with their respective Commanders",
        )
        self.assertNotContains(
            response,
            f'name="application_id" value="{parish_application.pk}"',
        )
        self.assertNotContains(
            response,
            f'name="application_id" value="{deanery_application.pk}"',
        )

    def test_chairman_queue_uses_existing_approval_workflow(self):
        self.client.force_login(self.chairman)

        response = self.client.post(
            reverse("chairman:dashboard"),
            {
                "application_id": self.application.pk,
                "decision": MembershipReview.Decision.APPROVED,
                "comments": "Final diocesan review completed.",
            },
        )
        response_messages = [
            message.message for message in get_messages(response.wsgi_request)
        ]

        self.assertRedirects(
            response,
            reverse("chairman:dashboard"),
            fetch_redirect_response=False,
        )
        self.application.refresh_from_db()
        self.pending_member.refresh_from_db()
        self.assertEqual(
            self.application.stage,
            MembershipApplication.Stage.APPROVED,
            response_messages,
        )
        self.assertEqual(self.pending_member.status, Member.Status.ACTIVE)
        self.assertEqual(self.application.reviews.count(), 1)

    def test_chairman_queue_preserves_sponsor_dispute_approval_block(self):
        SponsorVerification.objects.create(
            application=self.application,
            sponsor=self.member,
            official_membership_id=self.member_identity.official_membership_id,
            recipient_phone="+2348012345678",
            token_hash="chairman-dispute-test-token",
            expires_at=timezone.now() + timedelta(hours=24),
            status=SponsorVerification.Status.DISPUTED,
        )
        self.client.force_login(self.chairman)

        response = self.client.post(
            reverse("chairman:dashboard"),
            {
                "application_id": self.application.pk,
                "decision": MembershipReview.Decision.APPROVED,
                "comments": "Attempted approval.",
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.redirect_chain,
            [
                (
                    reverse("chairman:dashboard"),
                    302,
                )
            ],
        )
        self.assertContains(
            response,
            "Approval is blocked because the sponsor disputed",
        )
        self.assertTemplateUsed(
            response,
            "chairman/command_dashboard.html",
        )
        self.application.refresh_from_db()
        self.pending_member.refresh_from_db()
        self.assertEqual(
            self.application.stage,
            MembershipApplication.Stage.DIOCESE_REVIEW,
        )
        self.assertEqual(
            self.pending_member.status,
            Member.Status.PENDING_REVIEW,
        )
        self.assertEqual(self.application.reviews.count(), 0)
        self.assertEqual(
            SponsorVerification.objects.get(
                application=self.application,
            ).status,
            SponsorVerification.Status.DISPUTED,
        )

    def test_diocese_verification_route_redirects_to_unified_dashboard(self):
        self.client.force_login(self.chairman)

        response = self.client.get(
            reverse("membership_review_dashboard:diocese")
        )

        self.assertRedirects(
            response,
            reverse("chairman:dashboard"),
            fetch_redirect_response=False,
        )

    def test_diocese_application_detail_uses_unified_shell(self):
        self.client.force_login(self.chairman)

        response = self.client.get(
            reverse(
                "chairman:membership-application-detail",
                args=[self.application.pk],
            ),
            {"level": "diocese"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(
            response,
            "chairman/membership_application_detail.html",
        )
        self.assertContains(response, "Diocesan Commander navigation")
        self.assertContains(response, "Approval progress")
        self.assertContains(response, "Chika Nwosu")
        self.assertContains(
            response,
            reverse("chairman:dashboard"),
        )

    def test_membership_applications_reject_unassigned_privileged_and_local_roles(self):
        for user in (
            self.unassigned_staff,
            self.unassigned_superuser,
            self.deanery_admin,
            self.parish_admin,
        ):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                response = self.client.get(
                    reverse("chairman:membership-applications")
                )
                self.assertEqual(response.status_code, 403)

    def test_existing_diocese_membership_review_route_is_preserved(self):
        self.assertEqual(
            reverse("membership_review_dashboard:diocese"),
            "/verification/diocese/",
        )

    def test_unassigned_staff_and_superuser_are_forbidden(self):
        for user in (self.unassigned_staff, self.unassigned_superuser):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                response = self.client.get(reverse("chairman:dashboard"))
                self.assertEqual(response.status_code, 403)

    def test_wrong_role_is_forbidden(self):
        self.client.force_login(self.deanery_admin)

        response = self.client.get(reverse("chairman:dashboard"))

        self.assertEqual(response.status_code, 403)

    def test_current_appointment_preserves_access_without_active_assignment(self):
        assignment = OfficeAssignment.objects.get(user=self.chairman)
        assignment.is_active = False
        assignment.save(update_fields=["is_active"])
        self.client.force_login(self.chairman)

        response = self.client.get(reverse("chairman:dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["pending_count"], 1)
        self.assertFalse(response.context["can_manage_membership_cards"])

        review_response = self.client.post(
            reverse("chairman:dashboard"),
            {
                "application_id": "invalid",
                "decision": MembershipReview.Decision.APPROVED,
            },
        )
        self.assertEqual(review_response.status_code, 302)

    def _create_audit_event(self, diocese, deanery, parish):
        return AuditEvent.objects.create(
            actor=self.chairman,
            actor_name_snapshot=self.chairman.username,
            action=AuditEvent.Action.MEMBERSHIP_REVIEW_RECORDED,
            content_type=ContentType.objects.get_for_model(MembershipApplication),
            object_id=self.application.pk,
            diocese=diocese,
            deanery=deanery,
            parish=parish,
            metadata={"review_level": "diocese", "decision": "approved"},
        )

    def test_audit_history_is_scoped_to_authorized_diocese(self):
        own_event = self._create_audit_event(
            self.diocese, self.deanery, self.parish
        )
        other_event = self._create_audit_event(
            self.diocese, self.other_deanery, self.other_parish
        )
        self.client.force_login(self.chairman)

        response = self.client.get(reverse("chairman:audit-history"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.diocese.name)
        self.assertEqual(
            {event.pk for event in response.context["audit_events"]},
            {own_event.pk, other_event.pk},
        )

    def test_overview_recent_audit_activity_is_scoped(self):
        own_event = self._create_audit_event(
            self.diocese, self.deanery, self.parish
        )
        other_event = self._create_audit_event(
            self.diocese, self.other_deanery, self.other_parish
        )
        self.client.force_login(self.chairman)

        response = self.client.get(reverse("chairman:dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            {event.pk for event in response.context["recent_audit_activity"]},
            {own_event.pk, other_event.pk},
        )

    def test_dashboard_renders_identity_change_audit_metadata(self):
        event = AuditEvent.objects.create(
            actor=self.chairman,
            actor_name_snapshot=self.chairman.username,
            action=AuditEvent.Action.OFFICIAL_IDENTITY_ACTIVATED,
            content_type=ContentType.objects.get_for_model(OfficeAppointment),
            object_id=731,
            diocese=self.diocese,
            metadata={
                "reason": "Appointment approved",
                "member_id": 92,
                "reserved_office_id": "MODCOMMANDER/036/000001",
                "new_active_identity": "MODCOMMANDER/036/000001",
                "office_appointment_id": 731,
                "permanent_membership_id": "MOD036/CTD001/CTP001/000001",
                "previous_active_identity": "MOD036/CTD001/CTP001/000001",
            },
        )
        self.client.force_login(self.chairman)

        response = self.client.get(reverse("chairman:dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Office identity activated")
        self.assertContains(response, "Previous active identity:")
        self.assertContains(response, "New active identity:")
        self.assertContains(response, "MODCOMMANDER/036/000001")
        self.assertContains(response, "Appointment approved")
        self.assertNotContains(response, "Review level:")
        self.assertIn(event, response.context["recent_audit_activity"])

    def test_membership_review_record_keeps_its_review_level_in_dashboard(self):
        MembershipReview.objects.create(
            application=self.application,
            reviewer=self.chairman,
            review_level=MembershipReview.ReviewLevel.PARISH,
            decision=MembershipReview.Decision.APPROVED,
        )
        self.client.force_login(self.chairman)

        response = self.client.get(reverse("chairman:dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "<strong>Parish</strong>")
        self.assertContains(response, "Approved")

    def test_identity_audit_with_missing_optional_metadata_does_not_crash(self):
        AuditEvent.objects.create(
            actor=self.chairman,
            actor_name_snapshot=self.chairman.username,
            action=AuditEvent.Action.OFFICIAL_IDENTITY_RESTORED,
            content_type=ContentType.objects.get_for_model(OfficeAppointment),
            object_id=732,
            diocese=self.diocese,
            metadata={},
        )
        self.client.force_login(self.chairman)

        response = self.client.get(reverse("chairman:dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Permanent personal identity restored")
        self.assertContains(response, "No active office identity")

    def test_identity_audit_history_page_uses_identity_metadata_renderer(self):
        AuditEvent.objects.create(
            actor=self.chairman,
            actor_name_snapshot=self.chairman.username,
            action=AuditEvent.Action.OFFICIAL_IDENTITY_ACTIVATED,
            content_type=ContentType.objects.get_for_model(OfficeAppointment),
            object_id=733,
            diocese=self.diocese,
            metadata={"new_active_identity": "MODCOMMANDER/036/000001"},
        )
        self.client.force_login(self.chairman)

        response = self.client.get(reverse("chairman:audit-history"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "New active identity:")
        self.assertContains(response, "MODCOMMANDER/036/000001")

    def test_inbox_is_limited_to_recipient_and_authorized_diocese(self):
        own = InAppNotification.objects.create(
            recipient=self.chairman,
            notification_type=InAppNotification.Type.REVIEW_REQUIRED,
            title="Own Diocese notification",
            message="A review is waiting.",
            diocese=self.diocese,
            deanery=self.deanery,
        )
        other_deanery = InAppNotification.objects.create(
            recipient=self.chairman,
            notification_type=InAppNotification.Type.REVIEW_REQUIRED,
            title="Other Deanery notification",
            message="Must remain visible within Nsukka Diocese.",
            diocese=self.diocese,
            deanery=self.other_deanery,
        )
        InAppNotification.objects.create(
            recipient=self.deanery_admin,
            notification_type=InAppNotification.Type.REVIEW_REQUIRED,
            title="Another recipient notification",
            message="Must remain private.",
            diocese=self.diocese,
            deanery=self.deanery,
        )
        self.client.force_login(self.chairman)

        response = self.client.get(reverse("chairman:notifications"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, own.title)
        self.assertContains(response, "Other Deanery notification")
        self.assertNotContains(response, "Another recipient notification")
        self.assertEqual(response.context["unread_notification_count"], 2)
        self.assertEqual(
            {notification.pk for notification in response.context["notifications"]},
            {own.pk, other_deanery.pk},
        )

    def test_chairman_can_mark_only_own_notification_read(self):
        own = InAppNotification.objects.create(
            recipient=self.chairman,
            notification_type=InAppNotification.Type.REVIEW_REQUIRED,
            title="Own notification",
            message="Please review.",
            diocese=self.diocese,
            deanery=self.deanery,
        )
        other_recipient = InAppNotification.objects.create(
            recipient=self.deanery_admin,
            notification_type=InAppNotification.Type.REVIEW_REQUIRED,
            title="Deanery notification",
            message="For another recipient.",
            diocese=self.diocese,
            deanery=self.deanery,
        )
        other_deanery_notification = InAppNotification.objects.create(
            recipient=self.chairman,
            notification_type=InAppNotification.Type.REVIEW_REQUIRED,
            title="Other deanery notification",
            message="Still within the authorized Diocese.",
            diocese=self.diocese,
            deanery=self.other_deanery,
        )
        self.client.force_login(self.chairman)

        response = self.client.post(
            reverse("chairman:notification-read", args=[own.pk])
        )
        self.assertRedirects(
            response,
            reverse("chairman:notifications"),
            fetch_redirect_response=False,
        )
        own.refresh_from_db()
        self.assertIsNotNone(own.read_at)

        response = self.client.post(
            reverse(
                "chairman:notification-read",
                args=[other_deanery_notification.pk],
            )
        )
        self.assertRedirects(
            response,
            reverse("chairman:notifications"),
            fetch_redirect_response=False,
        )
        other_deanery_notification.refresh_from_db()
        self.assertIsNotNone(other_deanery_notification.read_at)

        response = self.client.post(
            reverse("chairman:notification-read", args=[other_recipient.pk])
        )
        self.assertEqual(response.status_code, 404)
        other_recipient.refresh_from_db()
        self.assertIsNone(other_recipient.read_at)

    def test_mark_notification_read_requires_post(self):
        notification = InAppNotification.objects.create(
            recipient=self.chairman,
            notification_type=InAppNotification.Type.REVIEW_REQUIRED,
            title="POST only",
            message="Read state changes require POST.",
            diocese=self.diocese,
            deanery=self.deanery,
        )
        self.client.force_login(self.chairman)

        response = self.client.get(
            reverse("chairman:notification-read", args=[notification.pk])
        )

        self.assertEqual(response.status_code, 405)
        notification.refresh_from_db()
        self.assertIsNone(notification.read_at)

    def test_inbox_and_audit_pages_reject_unassigned_and_local_roles(self):
        for user in (
            self.unassigned_staff,
            self.unassigned_superuser,
            self.deanery_admin,
            self.parish_admin,
        ):
            for route in ("chairman:notifications", "chairman:audit-history"):
                with self.subTest(user=user.username, route=route):
                    self.client.force_login(user)
                    response = self.client.get(reverse(route))
                    self.assertEqual(response.status_code, 403)

    def test_dashboard_overview_counts_scoped_members_and_records(self):
        now = timezone.now()

        # The existing self.member is active and already has an identity.
        MembershipApplication.objects.create(
            member=self.member,
            parish=self.parish,
            category=MembershipApplication.Category.PATRON,
            stage=MembershipApplication.Stage.APPROVED,
            final_decision_at=now - timedelta(days=2),
        )
        MembershipApplication.objects.create(
            member=self.member,
            parish=self.parish,
            category=MembershipApplication.Category.REGULAR_MEMBER,
            stage=MembershipApplication.Stage.APPROVED,
            final_decision_at=now - timedelta(days=1),
        )

        chaplain = Member.objects.create(
            first_name="Chinwe",
            last_name="Okoro",
            parish=self.parish,
            status=Member.Status.ACTIVE,
        )
        MembershipApplication.objects.create(
            member=chaplain,
            parish=self.parish,
            category=MembershipApplication.Category.CHAPLAIN,
            stage=MembershipApplication.Stage.APPROVED,
            final_decision_at=now,
        )

        card_holder = Member.objects.create(
            first_name="Emeka",
            last_name="Nwosu",
            parish=self.parish,
            status=Member.Status.ACTIVE,
        )
        MembershipApplication.objects.create(
            member=card_holder,
            parish=self.parish,
            category=MembershipApplication.Category.PATRON,
            stage=MembershipApplication.Stage.APPROVED,
            final_decision_at=now,
        )
        MembershipCard.objects.create(
            member=card_holder,
            official_membership_id="MOD036/CTD001/CTP001/000099",
            uniform_id="CTST0099",
            issued_by=self.chairman,
        )

        awaiting_final_decision = Member.objects.create(
            first_name="Ifeoma",
            last_name="Eze",
            parish=self.parish,
            status=Member.Status.ACTIVE,
        )
        MembershipApplication.objects.create(
            member=awaiting_final_decision,
            parish=self.parish,
            category=MembershipApplication.Category.REGULAR_MEMBER,
            stage=MembershipApplication.Stage.DIOCESE_REVIEW,
        )

        self.client.force_login(self.chairman)
        response = self.client.get(reverse("chairman:dashboard"))

        self.assertEqual(response.status_code, 200)

        self.assertEqual(response.context["active_member_count"], 4)
        self.assertEqual(response.context["active_deanery_count"], 2)
        self.assertEqual(response.context["active_parish_count"], 2)
        self.assertEqual(response.context["identity_record_count"], 1)
        self.assertEqual(response.context["issued_card_count"], 1)
        self.assertEqual(response.context["eligible_card_count"], 1)

        category_totals = {
            item["key"]: item["count"]
            for item in response.context["membership_categories"]
        }
        self.assertEqual(
            category_totals,
            {
                MembershipApplication.Category.REGULAR_MEMBER: 1,
                MembershipApplication.Category.PATRON: 1,
                MembershipApplication.Category.CHAPLAIN: 1,
            },
        )
