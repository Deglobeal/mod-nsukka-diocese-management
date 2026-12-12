import base64
import re
import zlib
from datetime import timedelta
from io import BytesIO
from unittest.mock import patch
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse
from PIL import Image
from django.utils import timezone

from apps.accounts.models import OfficeAssignment
from apps.identity_cards.models import (
    MembershipIdentity,
    OfficeAppointment,
    ParishChaplainAppointment,
    ReservedOffice,
)
from apps.members.forms.registration_form import (
    NIGERIA_LGAS,
    MembershipRegistrationForm,
)
from apps.members.models import (
    ApplicationDocumentAccessToken,
    Member,
    MemberProfile,
    PassportPhotoPreviewToken,
    Rank,
)
from apps.members.services.first_member_registration import (
    find_available_registration_id,
    hash_registration_id,
    issue_registration_id,
    revoke_registration_id,
)
from apps.members.models import FirstMemberRegistrationToken
from apps.notifications.models import (
    EmailNotification,
    SMSNotification,
    SponsorVerification,
    WhatsAppNotification,
)
from apps.notifications.services.whatsapp_consent import WHATSAPP_CONSENT_VERSION
from apps.members.pdf_design import application_reference
from apps.members.services.application_document_access import hash_document_token
from apps.organizations.models import Diocese, Deanery, Parish, Station
from apps.verification.models import MembershipApplication
from apps.members.views.registration_pdf_view import (
    PASSPORT_FRAME_HEIGHT,
    PASSPORT_FRAME_PIXEL_SIZE,
    PASSPORT_FRAME_WIDTH,
    _fit_passport_photo_to_frame,
)


def _pdf_decoded_stream_text(content):
    decoded = []
    for match in re.finditer(rb"stream\r?\n(.*?)endstream", content, re.S):
        stream = match.group(1)
        try:
            stream = zlib.decompress(stream)
        except zlib.error:
            try:
                ascii85 = base64.a85decode(stream.rstrip()[:-2], adobe=False)
                stream = zlib.decompress(ascii85)
            except (ValueError, zlib.error):
                continue
        if b" Tj" in stream and b"\x00" not in stream:
            decoded.append(stream)
    return b"\n".join(decoded).decode("latin-1", errors="ignore")


class MembershipRegistrationTests(TestCase):
    def setUp(self):
        super().setUp()
        self._passport_processor_patch = patch(
            "apps.members.views.registration_view.process_passport_photo",
            side_effect=lambda raw: raw,
        )
        self.mock_process_passport_photo = (
            self._passport_processor_patch.start()
        )
        self.addCleanup(self._passport_processor_patch.stop)

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from apps.verification.storage import private_evidence_storage

        cls._storage = private_evidence_storage
        cls._original_location = private_evidence_storage._location
        cls._temporary_media = TemporaryDirectory(prefix="mod-registration-tests-")
        private_evidence_storage._location = cls._temporary_media.name
        private_evidence_storage.__dict__.pop("location", None)

    @classmethod
    def tearDownClass(cls):
        try:
            cls._storage._location = cls._original_location
            cls._storage.__dict__.pop("location", None)
            cls._temporary_media.cleanup()
        finally:
            super().tearDownClass()

    def valid_photo_data(self):
        buffer = BytesIO()
        Image.new("RGB", (120, 120), color="white").save(
            buffer, format="JPEG"
        )
        return "data:image/jpeg;base64," + base64.b64encode(
            buffer.getvalue()
        ).decode("ascii")

    def valid_photo(self):
        buffer = BytesIO()
        Image.new("RGB", (120, 120), color="white").save(
            buffer, format="JPEG"
        )
        return SimpleUploadedFile(
            "registration-test.jpg",
            buffer.getvalue(),
            content_type="image/jpeg",
        )

    def test_pdf_passport_cover_crop_fills_frame_and_preserves_subject_proportions(self):
        from PIL import ImageDraw

        source = Image.new("RGB", (200, 300), (20, 90, 40))
        ImageDraw.Draw(source).ellipse((60, 60, 140, 140), fill=(220, 20, 20))
        original = BytesIO()
        source.save(original, format="JPEG", quality=100)
        original_bytes = original.getvalue()

        fitted_bytes = _fit_passport_photo_to_frame(original_bytes)
        with Image.open(BytesIO(fitted_bytes)) as fitted:
            self.assertEqual(fitted.format, "JPEG")
            self.assertEqual(fitted.size, PASSPORT_FRAME_PIXEL_SIZE)
            self.assertEqual(fitted.mode, "RGB")
            for point in (
                (0, 0),
                (fitted.width - 1, 0),
                (0, fitted.height - 1),
                (fitted.width - 1, fitted.height - 1),
            ):
                red, green, blue = fitted.getpixel(point)
                self.assertLess(red, 70)
                self.assertGreater(green, 60)
                self.assertLess(blue, 80)
            fitted_rgb = fitted.convert("RGB")
            red_pixels = [
                (x, y)
                for y in range(fitted.height)
                for x in range(fitted.width)
                if fitted_rgb.getpixel((x, y))[0] > 160
                and fitted_rgb.getpixel((x, y))[1] < 80
            ]
            red_width = max(x for x, _ in red_pixels) - min(x for x, _ in red_pixels)
            red_height = max(y for _, y in red_pixels) - min(y for _, y in red_pixels)
            self.assertAlmostEqual(red_width / red_height, 1, delta=0.08)

        self.assertEqual(original.getvalue(), original_bytes)
        self.assertAlmostEqual(PASSPORT_FRAME_WIDTH, 35 * 72 / 25.4)
        self.assertAlmostEqual(PASSPORT_FRAME_HEIGHT, 40 * 72 / 25.4)
    @classmethod
    def setUpTestData(cls):
        Rank.objects.get_or_create(name="Major")
        cls.diocese, _created = Diocese.objects.get_or_create(
            code="036",
            defaults={"name": "Nsukka Diocese"},
        )
        cls.deanery = Deanery.objects.create(
            diocese=cls.diocese,
            name="Registration Test Deanery",
            code="T83CAEB55",
        )
        cls.parish = Parish.objects.create(
            deanery=cls.deanery,
            name="Registration Test Parish",
        )
        cls.station = Station.objects.create(
            parish=cls.parish,
            name="Registration Test Station",
        )
        cls.other_parish = Parish.objects.create(
            deanery=cls.deanery,
            name="Other Registration Parish",
        )
        cls.other_station = Station.objects.create(
            parish=cls.other_parish,
            name="Other Registration Station",
        )

        cls.sponsor = Member.objects.create(
            first_name="John",
            last_name="Sponsor",
            parish=cls.parish,
            status=Member.Status.ACTIVE,
        )
        MemberProfile.objects.create(
            member=cls.sponsor,
            phone_number="08012345678",
        )
        MembershipIdentity.objects.create(
            member=cls.sponsor,
            official_membership_id="MOD-TEST-0001",
            uniform_id="SP000001",
        )
        from django.contrib.auth import get_user_model
        cls.chaplain_appointing_user = get_user_model().objects.create_superuser(
            username="registration-test-chairman",
            email="chairman@example.com",
            password="test-only-password",
        )
        ParishChaplainAppointment.objects.create(
            parish=cls.parish,
            member=cls.sponsor,
            appointed_by=cls.chaplain_appointing_user,
        )

    def valid_signature_upload(self):
        buffer = BytesIO()
        image = Image.new("RGB", (240, 80), color=(250, 248, 240))
        from PIL import ImageDraw

        draw = ImageDraw.Draw(image)
        draw.line(
            [(12, 48), (42, 22), (68, 58), (102, 26),
             (134, 49), (169, 18), (211, 46)],
            fill=(20, 45, 120),
            width=4,
        )
        image.save(buffer, format="JPEG", quality=90)
        return SimpleUploadedFile(
            "registration-signature.jpg",
            buffer.getvalue(),
            content_type="image/jpeg",
        )

    def valid_data(self, **overrides):
        data = {
            "first_name": "Ada",
            "middle_name": "Chinwe",
            "last_name": "Okafor",
            "email": "ada@example.com",
            "phone_number": "+2348012345678",
            "sex": "Female",
            "date_of_birth": "1995-04-12",
            "state_of_origin": "Enugu",
            "local_government_area": "Nsukka",
            "village_town": "Nsukka",
            "residential_address": "1 Nsukka Road",
            "occupation": "Teacher",
            "passport_photo_data": self.valid_photo_data(),
            "signature_image": self.valid_signature_upload(),
            "admission_date": "2020-01-15",
            "next_of_kin_name": "Example Next of Kin",
            "next_of_kin_phone": "08012345678",
            "next_of_kin_relationship": "Brother",
            "emergency_contact_name": "Example Emergency Contact",
            "emergency_contact_phone": "08087654321",
            "emergency_contact_2_name": "Example Second Emergency Contact",
            "emergency_contact_2_phone": "08044445555",
            "blood_group": "O+",
            "genotype": "AA",
            "height_cm": "170",
            "weight_kg": "65.0",
            "category": MembershipApplication.Category.REGULAR_MEMBER,
            # Required fields recently added to the approved registration form.
            "baptized_catholic": "yes",
            "confirmed": "yes",
            "parish_priest_name": "Rev. Example Priest",
            "sponsor_membership_id": "MOD-TEST-0001",
            "deanery": str(self.deanery.pk),
            "parish": str(self.parish.pk),
            "station": "",
            "declaration_accepted": "on",
            "verification_consent": "on",
            "marital_status": "Single",
            "medical_confidentiality_acknowledged": "on",
        }
        data.update(overrides)
        photo_preview = self.client.post(
            reverse("members:passport_photo_process"),
            {"passport_photo_data": data["passport_photo_data"]},
        )
        self.assertEqual(photo_preview.status_code, 200)
        data["passport_photo_data"] = photo_preview.json()["photo_data"]
        data["passport_photo_token"] = photo_preview.json()["photo_token"]
        verification = self.client.post(
            reverse("members:sponsor_verify"),
            {"sponsor_membership_id": data["sponsor_membership_id"]},
        )
        if verification.status_code == 200:
            data["registration_id_confirmation"] = verification.json()["confirmation"]
        return data

    def remove_fixture_sponsor(self):
        ParishChaplainAppointment.objects.filter(member=self.sponsor).delete()
        MembershipIdentity.objects.filter(member=self.sponsor).delete()
        MemberProfile.objects.filter(member=self.sponsor).delete()
        Member.objects.filter(pk=self.sponsor.pk).delete()

    def test_registration_page_loads(self):
        response = self.client.get(reverse("members:register"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Membership registration")
        self.assertContains(response, "Regular Member")
        self.assertContains(response, "Patron")
        self.assertContains(response, "Chaplain")
        self.assertContains(response, "Select your deanery")
        self.assertContains(response, "Verify ID")
        self.assertNotContains(response, "First Member Registration ID")
        self.assertContains(
            response,
            reverse("members:sponsor_verify"),
        )
        self.assertContains(
            response,
            'data-lga-data-url="/static/data/nigeria-lgas.json"',
        )

    def test_registration_checkboxes_share_accessible_checkbox_markup(self):
        response = self.client.get(reverse("members:register"))

        for field_id in (
            "id_declaration_accepted",
            "id_verification_consent",
            "id_medical_confidentiality_acknowledged",
        ):
            with self.subTest(field_id=field_id):
                self.assertContains(
                    response,
                    f'<input type="checkbox" name="{field_id.removeprefix("id_")}" class="registration-checkbox"',
                    html=False,
                )
                self.assertContains(
                    response,
                    f'<label class="registration-checkbox-label" for="{field_id}">',
                    html=False,
                )
                self.assertNotRegex(
                    response.content.decode(),
                    rf'<input type="checkbox"[^>]*id="{field_id}"[^>]*checked',
                )

    def test_contact_relationships_reject_unknown_values_through_direct_post(self):
        cases = (
            ("next_of_kin_relationship", "Cousin", "Cousin is not one of the available choices."),
            ("emergency_contact_relationship", "Parent", "Parent is not one of the available choices."),
            ("emergency_contact_2_relationship", "Friend", "Friend is not one of the available choices."),
        )
        for field, value, error in cases:
            with self.subTest(field=field, value=value):
                response = self.client.post(
                    reverse("members:register"),
                    self.valid_data(**{field: value}),
                )
                self.assertEqual(response.status_code, 200)
                self.assertIn(error, str(response.context["form"].errors[field]))
                self.assertFalse(MembershipApplication.objects.filter(email="ada@example.com").exists())

    def test_empty_relationship_values_are_accepted(self):
        response = self.client.post(
            reverse("members:register"),
            self.valid_data(
                next_of_kin_relationship="",
                emergency_contact_relationship="",
                emergency_contact_2_relationship="",
            ),
        )
        self.assertEqual(response.status_code, 302)

    def test_duplicate_contact_names_are_rejected_after_whitespace_and_case_normalization(self):
        cases = (
            ({"next_of_kin_name": "  MARY   EXAMPLE ", "emergency_contact_name": "mary example"}, "emergency_contact_name"),
            ({"next_of_kin_name": "  ADA   EXAMPLE ", "emergency_contact_2_name": "ada example"}, "emergency_contact_2_name"),
            ({"emergency_contact_name": "  JOHN   EXAMPLE ", "emergency_contact_2_name": "john example"}, "emergency_contact_2_name"),
        )
        for overrides, field in cases:
            with self.subTest(overrides=overrides):
                response = self.client.post(
                    reverse("members:register"), self.valid_data(**overrides)
                )
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.context["form"].errors.get(field))
                self.assertIn("different full name", str(response.context["form"].errors[field]))
                self.assertFalse(MembershipApplication.objects.filter(email="ada@example.com").exists())

    def test_duplicate_relationships_are_rejected_across_all_contacts(self):
        cases = (
            ({"next_of_kin_relationship": "Brother", "emergency_contact_relationship": "Brother"}, "emergency_contact_relationship"),
            ({"next_of_kin_relationship": "Mother", "emergency_contact_2_relationship": "Mother"}, "emergency_contact_2_relationship"),
            ({"emergency_contact_relationship": "Uncle", "emergency_contact_2_relationship": "Uncle"}, "emergency_contact_2_relationship"),
        )
        for overrides, field in cases:
            with self.subTest(overrides=overrides):
                response = self.client.post(
                    reverse("members:register"), self.valid_data(**overrides)
                )
                self.assertEqual(response.status_code, 200)
                self.assertIn("different relationship", str(response.context["form"].errors[field]))
                self.assertEqual(
                    response.context["form"]["next_of_kin_relationship"].value(),
                    overrides.get("next_of_kin_relationship", "Brother"),
                )
                self.assertFalse(MembershipApplication.objects.filter(email="ada@example.com").exists())

    def test_emergency_contact_2_details_are_required_and_relationship_is_optional(self):
        response = self.client.post(
            reverse("members:register"),
            self.valid_data(
                emergency_contact_relationship="",
                emergency_contact_2_relationship="",
            ),
        )
        self.assertEqual(response.status_code, 302)
        for overrides, field in (
            ({"emergency_contact_2_name": ""}, "emergency_contact_2_name"),
            ({"emergency_contact_2_phone": ""}, "emergency_contact_2_phone"),
            ({"emergency_contact_2_name": "", "emergency_contact_2_relationship": "Father"}, "emergency_contact_2_name"),
        ):
            with self.subTest(overrides=overrides):
                response = self.client.post(
                    reverse("members:register"), self.valid_data(**overrides)
                )
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.context["form"].errors.get(field))

    def test_valid_three_distinct_contacts_with_distinct_relationships_register(self):
        response = self.client.post(
            reverse("members:register"),
            self.valid_data(
                next_of_kin_name="Mary Example",
                next_of_kin_relationship="Mother",
                emergency_contact_name="John Example",
                emergency_contact_relationship="Brother",
                emergency_contact_2_name="Ada Example",
                emergency_contact_2_phone="08011112222",
                emergency_contact_2_relationship="Uncle",
            ),
        )
        self.assertEqual(response.status_code, 302)

    def test_state_and_local_government_area_fields_use_nigeria_lists(self):
        form = MembershipRegistrationForm()

        self.assertEqual(len(NIGERIA_LGAS), 37)
        self.assertEqual(sum(map(len, NIGERIA_LGAS.values())), 774)
        self.assertIn("Nasarawa", NIGERIA_LGAS)
        self.assertNotIn("Nassarawa", NIGERIA_LGAS)
        self.assertEqual(len(form.fields["state_of_origin"].choices), 38)
        self.assertIn(
            ("Federal Capital Territory", "Federal Capital Territory"),
            form.fields["state_of_origin"].choices,
        )
        self.assertEqual(
            list(form.fields["local_government_area"].choices),
            [("", "Select a state first")],
        )

        enugu_form = MembershipRegistrationForm(
            data={"state_of_origin": "Enugu"}
        )
        self.assertIn(
            ("Nsukka", "Nsukka"),
            enugu_form.fields["local_government_area"].choices,
        )
        self.assertNotIn(
            ("Aba North", "Aba North"),
            enugu_form.fields["local_government_area"].choices,
        )

    def test_local_government_area_must_belong_to_selected_state(self):
        form = MembershipRegistrationForm(
            data={
                "state_of_origin": "Enugu",
                "local_government_area": "Aba North",
            }
        )

        self.assertFalse(form.is_valid())
        self.assertIn("local_government_area", form.errors)

        valid_form = MembershipRegistrationForm(
            data={
                "state_of_origin": "Enugu",
                "local_government_area": "Nsukka",
            }
        )
        valid_form.is_valid()
        self.assertNotIn("state_of_origin", valid_form.errors)
        self.assertNotIn("local_government_area", valid_form.errors)

    def test_sponsor_lookup_returns_name_and_masked_registered_phone(self):
        response = self.client.post(
            reverse("members:sponsor_verify"),
            {"sponsor_membership_id": "MOD-TEST-0001"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["kind"], "ordinary_sponsor")
        self.assertEqual(response.json()["name"], "John Sponsor")
        self.assertEqual(response.json()["registered_phone"], "+234******5678")
        self.assertTrue(response.json()["confirmation"])

    def test_sponsor_lookup_identifies_reserved_commander_office(self):
        commander = Member.objects.create(
            first_name="Grace",
            last_name="Commander",
            parish=self.parish,
            status=Member.Status.ACTIVE,
        )
        MemberProfile.objects.create(
            member=commander,
            phone_number="08087654321",
        )
        office = ReservedOffice.objects.get(
            diocese=self.diocese,
            office_type=ReservedOffice.OfficeType.DIOCESAN_COMMANDER,
        )
        OfficeAppointment.objects.create(
            reserved_office=office,
            member=commander,
        )

        response = self.client.post(
            reverse("members:sponsor_verify"),
            {"sponsor_membership_id": "MODCOMMANDER/036/000001"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["kind"], "ordinary_sponsor")
        self.assertEqual(response.json()["name"], "Grace Commander")
        self.assertEqual(response.json()["office_title"], "Diocesan Commander")
        self.assertEqual(response.json()["registered_phone"], "+234******4321")

    def test_first_member_id_uses_same_verification_endpoint(self):
        self.remove_fixture_sponsor()
        token, raw_id = issue_registration_id(actor=get_user_model().objects.create_superuser(
            username="first-member-admin", email="first-member-admin@example.com", password="pass"
        ))
        response = self.client.post(
            reverse("members:sponsor_verify"),
            {"sponsor_membership_id": raw_id},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["kind"], "first_member_bootstrap")
        self.assertIn("Diocese-issued first-member", response.json()["message"])
        self.assertNotIn(raw_id, response.json()["confirmation"])
        self.assertNotIn(token.token_hash, response.content.decode())

    def test_expired_revoked_and_redeemed_bootstrap_ids_are_rejected_generically(self):
        self.remove_fixture_sponsor()
        admin = get_user_model().objects.create_superuser(
            username="state-admin", email="state-admin@example.com", password="pass"
        )
        for state in ("expired", "revoked", "redeemed"):
            with self.subTest(state=state):
                token, raw_id = issue_registration_id(actor=admin)
                if state == "expired":
                    token.expires_at = timezone.now() - timedelta(minutes=1)
                    token.save(update_fields=["expires_at"])
                elif state == "revoked":
                    token.status = FirstMemberRegistrationToken.Status.REVOKED
                    token.revoked_at = timezone.now()
                    token.revoked_by = admin
                    token.save(update_fields=["status", "revoked_at", "revoked_by"])
                else:
                    application = MembershipApplication.objects.create(
                        first_name="Pending", parish=self.parish
                    )
                    token.status = FirstMemberRegistrationToken.Status.REDEEMED
                    token.redeemed_application = application
                    token.redeemed_at = timezone.now()
                    token.save(update_fields=["status", "redeemed_application", "redeemed_at"])
                response = self.client.post(
                    reverse("members:sponsor_verify"),
                    {"sponsor_membership_id": raw_id},
                )
                self.assertEqual(response.status_code, 400)
                self.assertEqual(
                    response.json()["error"],
                    "This ID is invalid, inactive, expired, revoked, or not authorized for registration. Please check the ID and try again.",
                )

    def test_registration_rejects_direct_post_without_signed_confirmation(self):
        data = self.valid_data()
        data.pop("registration_id_confirmation")
        response = self.client.post(reverse("members:register"), data)
        self.assertEqual(response.status_code, 200)
        self.assertFormError(
            response.context["form"],
            "sponsor_membership_id",
            "Verify the ID before submitting your registration.",
        )
        self.assertFalse(MembershipApplication.objects.filter(email="ada@example.com").exists())
        self.assertFalse(EmailNotification.objects.exists())

    def test_registration_confirmation_is_bound_to_submitted_id(self):
        data = self.valid_data()
        data["sponsor_membership_id"] = "MOD-UNKNOWN-0001"
        response = self.client.post(reverse("members:register"), data)
        self.assertEqual(response.status_code, 200)
        self.assertFormError(
            response.context["form"],
            "sponsor_membership_id",
            "The verified ID changed. Verify the ID again before submitting.",
        )
        self.assertFalse(MembershipApplication.objects.filter(email="ada@example.com").exists())
        self.assertFalse(EmailNotification.objects.exists())

    def test_bootstrap_registration_redeems_only_after_application_creation(self):
        self.remove_fixture_sponsor()
        admin = get_user_model().objects.create_superuser(
            username="bootstrap-registration-admin",
            email="bootstrap-registration-admin@example.com",
            password="pass",
        )
        _token, raw_id = issue_registration_id(actor=admin)
        response = self.client.post(
            reverse("members:register"),
            self.valid_data(sponsor_membership_id=raw_id),
        )
        self.assertEqual(response.status_code, 302)
        application = MembershipApplication.objects.get(email="ada@example.com")
        token = FirstMemberRegistrationToken.objects.get(
            token_hash=hash_registration_id(raw_id)
        )
        self.assertEqual(token.status, FirstMemberRegistrationToken.Status.REDEEMED)
        self.assertEqual(token.redeemed_application_id, application.pk)
        self.assertIsNone(token.redeemed_by_id)
        self.assertEqual(
            application.stage,
            MembershipApplication.Stage.FIRST_MEMBER_BOOTSTRAP_REVIEW,
        )
        self.assertEqual(application.sponsor_membership_id, "")
        self.assertFalse(SponsorVerification.objects.filter(application=application).exists())
        self.assertTrue(EmailNotification.objects.filter(
            application=application,
            kind=EmailNotification.Kind.REGISTRATION_RECEIVED,
        ).exists())
        self.assertFalse(EmailNotification.objects.filter(
            application=application,
            kind=EmailNotification.Kind.SPONSOR_VERIFICATION,
        ).exists())

    def test_bootstrap_id_remains_available_when_application_save_fails(self):
        self.remove_fixture_sponsor()
        admin = get_user_model().objects.create_superuser(
            username="bootstrap-save-failure-admin",
            email="bootstrap-save-failure-admin@example.com",
            password="pass",
        )
        _token, raw_id = issue_registration_id(actor=admin)
        data = self.valid_data(sponsor_membership_id=raw_id)
        with self.assertLogs(
            "apps.members.views.registration_view", level="ERROR"
        ) as captured_logs:
            with patch(
                "apps.members.views.registration_view.MembershipApplication.save",
                side_effect=RuntimeError("simulated database failure"),
            ):
                response = self.client.post(reverse("members:register"), data)
        self.assertEqual(response.status_code, 500)
        logged_traceback = "\n".join(captured_logs.output)
        self.assertIn("RuntimeError: simulated database failure", logged_traceback)
        self.assertRegex(logged_traceback, r"reference=[0-9a-f]{32}")
        self.assertIn("stage=membership_application_save_and_private_file_storage", logged_traceback)
        self.assertIn("path=/members/register/", logged_traceback)
        self.assertIsNotNone(find_available_registration_id(raw_id))
        self.assertFalse(MembershipApplication.objects.filter(email="ada@example.com").exists())
        self.assertFalse(EmailNotification.objects.exists())

    def test_revoked_id_after_verification_is_rejected_at_submission(self):
        self.remove_fixture_sponsor()
        admin = get_user_model().objects.create_superuser(
            username="bootstrap-revoke-admin",
            email="bootstrap-revoke-admin@example.com",
            password="pass",
        )
        token, raw_id = issue_registration_id(actor=admin)
        data = self.valid_data(sponsor_membership_id=raw_id)
        revoke_registration_id(token_id=token.pk, actor=admin, reason="Compromised")
        response = self.client.post(reverse("members:register"), data)
        self.assertEqual(response.status_code, 200)
        self.assertFormError(
            response.context["form"],
            "sponsor_membership_id",
            "This ID is invalid, inactive, expired, revoked, or not authorized for registration. Please verify it again.",
        )
        self.assertFalse(MembershipApplication.objects.filter(email="ada@example.com").exists())

    def test_sponsor_lookup_rejects_unknown_membership_id(self):
        response = self.client.post(
            reverse("members:sponsor_verify"),
            {"sponsor_membership_id": "MOD-UNKNOWN-9999"},
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json()["error"],
            "This ID is invalid, inactive, expired, revoked, or not authorized for registration. Please check the ID and try again.",
        )

    def test_sponsor_lookup_only_accepts_post(self):
        response = self.client.get(reverse("members:sponsor_verify"))

        self.assertEqual(response.status_code, 405)

    def test_registration_id_verification_endpoint_requires_csrf(self):
        client = Client(enforce_csrf_checks=True)
        response = client.post(
            reverse("members:sponsor_verify"),
            {"sponsor_membership_id": "MOD-TEST-0001"},
        )
        self.assertEqual(response.status_code, 403)

    def test_registration_uses_active_organizations_within_nsukka_diocese(self):
        other_deanery = Deanery.objects.create(
            diocese=self.diocese,
            name="Awgu Deanery",
            code="AWG001",
        )
        other_parish = Parish.objects.create(
            deanery=other_deanery,
            name="Awgu Parish",
            code="AWP001",
        )
        other_station = Station.objects.create(
            parish=other_parish,
            name="Awgu Station",
            code="AWS001",
        )

        inactive_deanery = Deanery.objects.create(
            diocese=self.diocese,
            name="Inactive Deanery",
            code="IND001",
            is_active=False,
        )
        inactive_deanery_parish = Parish.objects.create(
            deanery=inactive_deanery,
            name="Inactive Deanery Parish",
            code="IDP001",
        )
        inactive_parish = Parish.objects.create(
            deanery=self.deanery,
            name="Inactive Parish",
            code="INP001",
            is_active=False,
        )
        inactive_station = Station.objects.create(
            parish=self.parish,
            name="Inactive Station",
            code="INS001",
            is_active=False,
        )

        form = MembershipRegistrationForm()

        self.assertIn(other_deanery, form.fields["deanery"].queryset)
        self.assertIn(other_parish, form.fields["parish"].queryset)
        self.assertIn(other_station, form.fields["station"].queryset)
        self.assertNotIn(
            inactive_deanery_parish,
            form.fields["parish"].queryset,
        )
        self.assertNotIn(inactive_parish, form.fields["parish"].queryset)
        self.assertNotIn(
            inactive_station,
            form.fields["station"].queryset,
        )

    def test_valid_application_is_recorded_for_parish_review(self):
        response = self.client.post(
            reverse("members:register"),
            self.valid_data(
                station=str(self.station.pk),
                sponsor_additional_phone="08011112222",
            ),
        )

        application = MembershipApplication.objects.get(
            email="ada@example.com"
        )
        self.assertTrue(application.passport_photo, "The registration must retain the applicant's passport photograph.")

        self.assertRedirects(
            response,
            reverse(
                "members:registration_received",
                kwargs={"application_id": application.pk},
            ),
        )
        self.assertEqual(
            application.stage,
            MembershipApplication.Stage.PARISH_REVIEW,
        )
        self.assertIsNone(application.member_id)
        self.assertEqual(application.parish, self.parish)
        self.assertEqual(application.station, self.station)
        self.assertEqual(application.applicant_name, "Ada Chinwe Okafor")
        self.assertTrue(application.signature_image)
        self.assertTrue(
            application.signature_image.storage.exists(
                application.signature_image.name
            )
        )
        self.assertIn(
            "membership-signatures/",
            application.signature_image.name,
        )

        verification = SponsorVerification.objects.get(
            application=application
        )
        notification = SMSNotification.objects.get(
            sponsor_verification=verification
        )
        self.assertEqual(verification.sponsor, self.sponsor)
        self.assertEqual(
            verification.official_membership_id,
            "MOD-TEST-0001",
        )
        self.assertEqual(
            notification.recipient_phone,
            "+2348012345678",
        )
        self.assertNotEqual(
            notification.recipient_phone,
            "08011112222",
        )
        self.assertEqual(
            notification.status,
            SMSNotification.Status.QUEUED,
        )
        self.assertEqual(
            SMSNotification.objects.filter(
                sponsor_verification=verification
            ).count(),
            1,
        )
        applicant_sms = SMSNotification.objects.get(
            idempotency_key=f"registration:{application.pk}:sms"
        )
        access = ApplicationDocumentAccessToken.objects.get(
            application=application
        )
        self.assertIn(application_reference(application), applicant_sms.message)
        self.assertIn("Status: UNDER REVIEW.", applicant_sms.message)
        token_match = re.search(
            r"/members/register/documents/([A-Za-z0-9_-]{43})/",
            applicant_sms.message,
        )
        self.assertIsNotNone(token_match)
        self.assertEqual(access.token_hash, hash_document_token(token_match.group(1)))
        self.assertEqual(applicant_sms.status, SMSNotification.Status.QUEUED)
        self.assertFalse(WhatsAppNotification.objects.exists())

    def test_successful_registration_queues_whatsapp_only_with_saved_applicant_consent(
        self,
    ):
        consent_member = Member.objects.create(
            first_name="Ada",
            last_name="Okafor",
            parish=self.parish,
            status=Member.Status.ACTIVE,
        )
        MemberProfile.objects.create(
            member=consent_member,
            email="ada@example.com",
            phone_number="08012345678",
            whatsapp_opted_in_at=timezone.now(),
            whatsapp_consent_phone="+2348012345678",
            whatsapp_consent_version=WHATSAPP_CONSENT_VERSION,
        )
        response = self.client.post(
            reverse("members:register"),
            self.valid_data(station="", sponsor_additional_phone="08011112222"),
        )
        self.assertEqual(response.status_code, 302)
        application = MembershipApplication.objects.get(email="ada@example.com")
        sms = SMSNotification.objects.get(
            idempotency_key=f"registration:{application.pk}:sms"
        )
        whatsapp = WhatsAppNotification.objects.get(
            idempotency_key=f"registration:{application.pk}:whatsapp"
        )
        self.assertIn(application_reference(application), whatsapp.message)
        self.assertIn("Application Status: UNDER REVIEW.", whatsapp.message)
        sms_url = re.search(r"https?://\S+", sms.message).group(0)
        whatsapp_url = re.search(r"https?://\S+", whatsapp.message).group(0)
        self.assertEqual(sms_url, whatsapp_url)

    def test_unexpected_save_failure_is_logged_with_safe_reference(self):
        data = self.valid_data()
        with (
            patch.object(
                MembershipApplication,
                "save",
                side_effect=RuntimeError("sensitive applicant detail"),
            ),
            patch("apps.members.views.registration_view.logger.exception") as log_error,
        ):
            response = self.client.post(reverse("members:register"), data)

        self.assertEqual(response.status_code, 500)
        page = response.content.decode()
        self.assertIn("securely save your registration", page)
        self.assertRegex(page, r"Reference: [0-9a-f]{32}")
        self.assertNotIn("sensitive applicant detail", page)
        self.assertFalse(
            MembershipApplication.objects.filter(email="ada@example.com").exists()
        )
        log_error.assert_called_once()
        log_args = log_error.call_args
        self.assertEqual(
            log_args.kwargs["extra"]["registration_stage"],
            "membership_application_save_and_private_file_storage",
        )
        self.assertEqual(log_args.kwargs["extra"]["request_path"], "/members/register/")
        self.assertEqual(
            log_args.kwargs["extra"]["registration_reference"],
            re.search(r"Reference: ([0-9a-f]{32})", page).group(1),
        )

    def test_registration_rejects_unknown_sponsor_without_saving(self):
        response = self.client.post(
            reverse("members:register"),
            self.valid_data(
                sponsor_membership_id="MOD-UNKNOWN-9999",
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertFormError(
            response.context["form"],
            "sponsor_membership_id",
            "Verify the ID before submitting your registration.",
        )
        self.assertFalse(
            MembershipApplication.objects.filter(
                email="ada@example.com"
            ).exists()
        )
        self.assertEqual(SponsorVerification.objects.count(), 0)
        self.assertEqual(SMSNotification.objects.count(), 0)

    def test_registration_rejects_photo_when_background_processing_fails(self):
        from django.core.exceptions import ValidationError

        self.mock_process_passport_photo.side_effect = ValidationError(
            "Background removal failed."
        )

        response = self.client.post(
            reverse("members:passport_photo_process"),
            {"passport_photo_data": self.valid_photo_data()},
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"], "Background removal failed.")
        self.assertFalse(MembershipApplication.objects.exists())

    def test_failed_photo_processing_does_not_revoke_existing_preview_token(self):
        from django.core.exceptions import ValidationError

        photo_data = self.valid_photo_data()
        successful_preview = self.client.post(
            reverse("members:passport_photo_process"),
            {"passport_photo_data": photo_data},
        )
        self.assertEqual(successful_preview.status_code, 200)
        token = PassportPhotoPreviewToken.objects.get()
        self.assertIsNone(token.revoked_at)

        self.mock_process_passport_photo.side_effect = ValidationError(
            "Background removal is temporarily unavailable. Please retry."
        )
        failed_preview = self.client.post(
            reverse("members:passport_photo_process"),
            {"passport_photo_data": photo_data},
        )

        self.assertEqual(failed_preview.status_code, 400)
        token.refresh_from_db()
        self.assertIsNone(token.revoked_at)
        self.assertIsNone(token.redeemed_at)
        self.assertEqual(PassportPhotoPreviewToken.objects.count(), 1)

    def test_registration_rejects_missing_signature(self):
        data = self.valid_data()
        data.pop("signature_image")

        response = self.client.post(reverse("members:register"), data)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Applicant’s handwritten signature")
        self.assertContains(response, "This field is required.")
        self.assertFalse(
            MembershipApplication.objects.filter(email="ada@example.com").exists()
        )

    def test_station_is_optional(self):
        response = self.client.post(
            reverse("members:register"),
            self.valid_data(),
        )

        self.assertEqual(response.status_code, 302)
        application = MembershipApplication.objects.get(
            email="ada@example.com"
        )
        self.assertIsNone(application.station)


    def test_parish_from_another_deanery_is_rejected(self):
        other_deanery = Deanery.objects.create(
            diocese=self.diocese,
            name="Another Registration Deanery",
            code="TEA39DA07",
        )
        other_parish = Parish.objects.create(
            deanery=other_deanery,
            name="Another Deanery Parish",
        )

        response = self.client.post(
            reverse("members:register"),
            self.valid_data(parish=str(other_parish.pk)),
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            MembershipApplication.objects.filter(
                email="ada@example.com"
            ).exists()
        )

    def test_registration_pdf_downloads_as_a_private_pdf(self):
        self.client.post(
            reverse("members:register"),
            self.valid_data(
                baptized_catholic="yes",
                confirmed="yes",
                previous_diocese="Awgu Diocese",
                sponsor_membership_id="MOD-TEST-0001",
                sponsor_additional_phone="08011112222",
                sponsor_rank="Major",
                marital_status="Single",
                next_of_kin_relationship="Sibling",
                emergency_contact_relationship="Uncle",
                emergency_contact_2_name="Second Contact",
                emergency_contact_2_phone="08033334444",
                emergency_contact_2_relationship="Auntie",
            ),
        )
        application = MembershipApplication.objects.get(
            email="ada@example.com"
        )
        self.assertTrue(
            application.passport_photo,
            "The PDF's source application must retain the passport photograph.",
        )
        application.refresh_from_db()
        self.assertEqual(application.baptized_catholic, "yes")
        self.assertEqual(application.confirmed, "yes")
        self.assertEqual(application.previous_diocese, "Awgu Diocese")
        self.assertEqual(application.sponsor_membership_id, "MOD-TEST-0001")
        self.assertEqual(application.marital_status, "Single")
        self.assertEqual(
            application.next_of_kin_relationship, "Sibling"
        )
        self.assertEqual(
            application.emergency_contact_2_name, "Second Contact"
        )

        response = self.client.get(
            reverse(
                "members:registration_pdf",
                kwargs={"application_id": application.pk},
            )
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertTrue(response.content.startswith(b"%PDF-"))
        self.assertGreaterEqual(
            response.content.count(b"/Subtype /Image"),
            3,
            "The PDF should embed both letterhead logos and the applicant signature.",
        )
        self.assertRegex(
            response.content.decode("latin-1"),
            r"/ca\s+(?:0?\.06)",
            "The official logo watermark should use the approved subtle opacity.",
        )
        from apps.members.pdf_design import application_reference
        self.assertIn(application_reference(application), _pdf_decoded_stream_text(response.content))
        pdf_text = _pdf_decoded_stream_text(response.content)
        page_count = len(re.findall(rb"/Type\s*/Page\b", response.content))
        self.assertEqual(page_count, 2)
        from pypdf import PdfReader
        from pypdf.generic import ContentStream
        reader = PdfReader(BytesIO(response.content))
        for page_index, page in enumerate(reader.pages):
            page_text = page.extract_text()
            for brand_text in (
                "CATHOLIC DIOCESE OF NSUKKA",
                "MAN OF ORDER & DISCIPLINE MOVEMENT, NIGERIA (MOD).",
                "DIOCESAN M.O.D. COUNCIL (D.M.C.)",
                "036 COMMAND NSUKKA",
                "GOVT. REG. NO. MOI/YO/06/17",
            ):
                self.assertIn(brand_text, page_text)
            annotation_uris = [
                annotation.get_object().get("/A", {}).get("/URI")
                for annotation in page.get("/Annots", [])
            ]
            if page_index == 0:
                for brand_text in (
                    "036nsukkadmcmd@gmail.com",
                    "@Modnsukkadmcmd036",
                    "DIOCESAN HEADQUARTERS",
                    "St. Theresa's Cathedral,",
                    "P.O. Box 32, Nsukka,",
                    "Enugu State, Nigeria.",
                ):
                    self.assertIn(brand_text, page_text)
                self.assertIn("mailto:036nsukkadmcmd@gmail.com", annotation_uris)
                self.assertIn("https://t.me/Modnsukkadmcmd036", annotation_uris)
            content = page.get_contents()
            self.assertIn(b"gs", content.get_data())
            draw_positions = []
            current_x = None
            for operands, operator in ContentStream(content, reader).operations:
                if operator == b"cm":
                    current_x = float(operands[4])
                elif operator == b"Do" and current_x is not None:
                    draw_positions.append(current_x)
            self.assertGreaterEqual(len(draw_positions), 3)
            self.assertLess(
                draw_positions[1], draw_positions[2],
                "The M.O.D. emblem must precede the Nigerian Coat of Arms from left to right.",
            )
        for heading in (
            "SECTION A: PARISH CHAPLAIN'S ENDORSEMENT",
            "SECTION B: DEANERY COMMANDER'S ENDORSEMENT",
            "SECTION C: DIOCESAN ENDORSEMENT",
        ):
            self.assertIn(heading, pdf_text)
        self.assertNotIn("DEANERY CHAIRMAN", pdf_text)
        self.assertEqual(pdf_text.count("Signature"), 3)
        self.assertEqual(pdf_text.count("Full Name"), 3)
        self.assertGreaterEqual(pdf_text.count("Date"), 4)
        self.assertIn("Example Next of Kin", pdf_text)
        self.assertIn("Second Contact", pdf_text)
        self.assertIn("CONFIDENTIAL MEDICAL DETAILS", pdf_text)
        self.assertIn("Accuracy declaration accepted", pdf_text)
        self.assertIn("Applicant's handwritten signature", pdf_text)
        self.assertNotIn("Reviewing officer", pdf_text)
        self.assertIn("private, no-store", response["Cache-Control"])
        self.assertIn(
            f"MOD-Membership-Application-{application.public_reference.replace('/', '-')}.pdf",
            response["Content-Disposition"],
        )

    def test_registration_pdf_is_not_accessible_without_submitting_session(self):
        application = MembershipApplication.objects.create(
            first_name="Private",
            last_name="Applicant",
            parish=self.parish,
        )

        for route_name in (
            "members:registration_pdf",
            "members:registration_chaplain_letter_pdf",
            "members:registration_society_letter_pdf",
        ):
            with self.subTest(route_name=route_name):
                response = self.client.get(
                    reverse(route_name, kwargs={"application_id": application.pk})
                )
                self.assertEqual(response.status_code, 404)

    def test_three_registration_documents_share_reference_and_keep_offline_fields_blank(self):
        self.sponsor.profile.email = "verified-sponsor@example.com"
        self.sponsor.profile.save(update_fields=("email",))
        data = self.valid_data()
        self.assertFalse({
            "church_society_name",
            "society_representative_name",
        }.intersection(data))
        response = self.client.post(reverse("members:register"), data)
        self.assertEqual(response.status_code, 302)
        application = MembershipApplication.objects.get(email="ada@example.com")
        applicant_email = EmailNotification.objects.get(
            application=application,
            kind=EmailNotification.Kind.REGISTRATION_RECEIVED,
        )
        sponsor_email = EmailNotification.objects.get(
            application=application,
            kind=EmailNotification.Kind.SPONSOR_VERIFICATION,
        )
        self.assertEqual(applicant_email.recipient_email, "ada@example.com")
        self.assertEqual(sponsor_email.recipient_email, "verified-sponsor@example.com")
        self.assertEqual(applicant_email.status, EmailNotification.Status.QUEUED)
        self.assertEqual(sponsor_email.status, EmailNotification.Status.QUEUED)
        application_count = MembershipApplication.objects.count()

        success = self.client.get(response["Location"])
        from apps.members.pdf_design import application_reference
        reference = application_reference(application)
        self.assertContains(success, reference)
        self.assertContains(success, reverse(
            "members:registration_pdf",
            kwargs={"application_id": application.pk},
        ))
        self.assertContains(success, reverse(
            "members:registration_chaplain_letter_pdf",
            kwargs={"application_id": application.pk},
        ))
        self.assertContains(success, reverse(
            "members:registration_society_letter_pdf",
            kwargs={"application_id": application.pk},
        ))

        document_urls = (
            reverse("members:registration_pdf", kwargs={"application_id": application.pk}),
            reverse("members:registration_chaplain_letter_pdf", kwargs={"application_id": application.pk}),
            reverse("members:registration_society_letter_pdf", kwargs={"application_id": application.pk}),
        )
        decoded_documents = []
        for url in document_urls:
            pdf = self.client.get(url)
            self.assertEqual(pdf.status_code, 200)
            self.assertEqual(pdf["Content-Type"], "application/pdf")
            self.assertTrue(pdf.content.startswith(b"%PDF-"))
            self.assertIn("private, no-store", pdf["Cache-Control"])
            decoded = _pdf_decoded_stream_text(pdf.content)
            self.assertIn(reference, decoded)
            self.assertRegex(
                pdf.content.decode("latin-1"),
                r"/ca\s+(?:0?\.06)",
            )
            decoded_documents.append(decoded)

        for decoded in decoded_documents:
            for brand_text in (
                "CATHOLIC DIOCESE OF NSUKKA",
                "036 COMMAND NSUKKA",
                "GOVT. REG. NO. MOI/YO/06/17",
                "036nsukkadmcmd@gmail.com",
                "@Modnsukkadmcmd036",
                "St. Theresa's Cathedral,",
            ):
                self.assertIn(brand_text, decoded)

        self.assertIn("Ada Chinwe Okafor", decoded_documents[1])
        self.assertIn("Registration Test Parish", decoded_documents[1])
        self.assertIn("Registration Test Deanery", decoded_documents[1])
        self.assertIn("[ ] RECOMMEND", decoded_documents[1])
        self.assertIn("FOR OFFICIAL USE ONLY", decoded_documents[1])
        self.assertIn("John Sponsor", decoded_documents[1])
        self.assertIn("MOD-TEST-0001", decoded_documents[1])
        self.assertIn("To the best of my knowledge, the information verified above is accurate.", decoded_documents[1])
        for approved_text in (
            "I have reviewed the applicant's provided information and made reasonable enquiries",
            "identified through, the stated Catholic parish community",
            "aims, principles, discipline, values, and responsibilities expected of members",
            "uphold the teachings of the Catholic Church, Christian values",
            "[ ] DO NOT RECOMMEND",
            "does not constitute final",
            "membership approval or confer membership status on the applicant",
            "Final consideration and approval remain subject to the established",
            "Deanery and Diocesan verification and approval procedures",
        ):
            self.assertIn(approved_text, decoded_documents[1])
        self.assertNotIn("pending user submission", decoded_documents[1])
        self.assertIn("Ada Chinwe Okafor", decoded_documents[2])
        self.assertIn("Name of Society / Organization", decoded_documents[2])
        self.assertIn("Name of Representative", decoded_documents[2])
        self.assertIn("FOR OFFICIAL USE ONLY", decoded_documents[2])
        self.assertIn("We confirm that the above-named applicant is known to our Church Society", decoded_documents[2])
        self.assertIn("We therefore recommend the applicant for further consideration by the appropriate authorities of the Man of Order and Discipline", decoded_documents[2])
        self.assertIn("Movement of Nigeria.", decoded_documents[2])
        self.assertNotIn("pending user submission", decoded_documents[2])

        reprint = self.client.get(document_urls[2])
        self.assertEqual(reprint.status_code, 200)
        self.assertIn(reference, _pdf_decoded_stream_text(reprint.content))
        self.assertEqual(MembershipApplication.objects.count(), application_count)

        self.assertNotIn("church_society_name", MembershipRegistrationForm().fields)
        self.assertNotIn("society_representative_name", MembershipRegistrationForm().fields)

    def test_station_from_another_parish_is_rejected(self):
        response = self.client.post(
            reverse("members:register"),
            self.valid_data(station=str(self.other_station.pk)),
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            "Choose a station that belongs to the selected parish.",
        )
        self.assertFalse(
            MembershipApplication.objects.filter(
                email="ada@example.com"
            ).exists()
        )

    def test_regular_registration_is_allowed_without_parish_chaplain(self):
        ParishChaplainAppointment.objects.filter(parish=self.parish).delete()
        self.assertFalse(
            OfficeAssignment.objects.filter(
                parish=self.parish,
                role=OfficeAssignment.Role.PARISH_ADMIN,
                is_active=True,
            ).exists()
        )
        response = self.client.post(reverse("members:register"), self.valid_data())
        self.assertEqual(response.status_code, 302)
        application = MembershipApplication.objects.get(email="ada@example.com")
        self.assertEqual(application.stage, MembershipApplication.Stage.PARISH_REVIEW)

    def test_patron_registration_is_allowed_without_parish_chaplain(self):
        ParishChaplainAppointment.objects.filter(parish=self.parish).delete()
        self.assertFalse(
            OfficeAssignment.objects.filter(
                parish=self.parish,
                role=OfficeAssignment.Role.PARISH_ADMIN,
                is_active=True,
            ).exists()
        )
        response = self.client.post(
            reverse("members:register"),
            self.valid_data(category=MembershipApplication.Category.PATRON),
        )
        self.assertEqual(response.status_code, 302)
        application = MembershipApplication.objects.get(email="ada@example.com")
        self.assertEqual(application.stage, MembershipApplication.Stage.PARISH_REVIEW)
        self.assertEqual(application.category, MembershipApplication.Category.PATRON)

    def test_required_fields_are_validated(self):
        response = self.client.post(
            reverse("members:register"),
            {"first_name": "Ada"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(MembershipApplication.objects.exists())

    def test_patron_category_is_saved(self):
        response = self.client.post(
            reverse("members:register"),
            self.valid_data(
                category=MembershipApplication.Category.PATRON,
            ),
        )

        self.assertEqual(response.status_code, 302)
        application = MembershipApplication.objects.get(
            email="ada@example.com"
        )
        self.assertEqual(
            application.category,
            MembershipApplication.Category.PATRON,
        )

    def test_registration_does_not_create_login_account(self):
        user_model = get_user_model()
        users_before = user_model.objects.count()

        self.client.post(
            reverse("members:register"),
            self.valid_data(),
        )

        self.assertEqual(user_model.objects.count(), users_before)

    def test_registration_does_not_create_member_record(self):
        members_before = Member.objects.count()

        self.client.post(
            reverse("members:register"),
            self.valid_data(),
        )

        self.assertEqual(Member.objects.count(), members_before)
        application = MembershipApplication.objects.get(
            email="ada@example.com"
        )
        self.assertIsNone(application.member_id)

    def test_confirmation_page_displays_reference_for_authorized_session(self):
        application = MembershipApplication.objects.create(
            first_name="Ada",
            last_name="Okafor",
            email="ada@example.com",
            phone_number="+2348012345678",
            category=MembershipApplication.Category.CHAPLAIN,
            parish=self.parish,
        )

        session = self.client.session
        session["registration_application_ids"] = [application.pk]
        session.save()

        response = self.client.get(
            reverse(
                "members:registration_received",
                kwargs={"application_id": application.pk},
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, str(application.pk))
        self.assertContains(response, "not an approval")

    def test_confirmation_page_rejects_session_without_authorized_ids(self):
        application = MembershipApplication.objects.create(
            first_name="Ada",
            last_name="Okafor",
            email="ada@example.com",
            phone_number="+2348012345678",
            category=MembershipApplication.Category.CHAPLAIN,
            parish=self.parish,
        )

        response = self.client.get(
            reverse(
                "members:registration_received",
                kwargs={"application_id": application.pk},
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_confirmation_page_rejects_a_different_browser_session(self):
        application = MembershipApplication.objects.create(
            first_name="Ada",
            last_name="Okafor",
            email="ada@example.com",
            phone_number="+2348012345678",
            category=MembershipApplication.Category.CHAPLAIN,
            parish=self.parish,
        )

        session = self.client.session
        session["registration_application_ids"] = [application.pk]
        session.save()

        another_client = Client()
        response = another_client.get(
            reverse(
                "members:registration_received",
                kwargs={"application_id": application.pk},
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_confirmation_page_returns_404_for_authorized_nonexistent_id(self):
        last_id = (
            MembershipApplication.objects.order_by("-pk")
            .values_list("pk", flat=True)
            .first()
            or 0
        )
        missing_id = last_id + 1000

        session = self.client.session
        session["registration_application_ids"] = [missing_id]
        session.save()

        response = self.client.get(
            reverse(
                "members:registration_received",
                kwargs={"application_id": missing_id},
            )
        )

        self.assertEqual(response.status_code, 404)


    def test_accuracy_declaration_is_required(self):
        data = self.valid_data()
        data.pop("declaration_accepted")

        response = self.client.post(reverse("members:register"), data)

        self.assertEqual(response.status_code, 200)
        self.assertFalse(MembershipApplication.objects.exists())
        self.assertContains(response, "This field is required.")

    def test_verification_consent_is_required(self):
        data = self.valid_data()
        data.pop("verification_consent")

        response = self.client.post(reverse("members:register"), data)

        self.assertEqual(response.status_code, 200)
        self.assertFalse(MembershipApplication.objects.exists())
        self.assertContains(response, "This field is required.")

    def test_expanded_application_details_are_saved(self):
        response = self.client.post(
            reverse("members:register"),
            self.valid_data(
                sex="Female",
                date_of_birth="1995-04-12",
                current_rank="Major",
                current_rank_date="2020-01-15",
                current_rank_place="Nsukka",
                first_rank="Major",
                first_rank_date="2018-05-20",
                first_rank_place="Nsukka",
                admission_date="2018-05-20",
                membership_status="Active",
                department="Example Department",
                administrative_level="Parish",
                current_office="Secretary",
                other_office_held="Former coordinator",
                village_town="Example Town",
                state_of_origin="Enugu",
                local_government_area="Nsukka",
                occupation="Teacher",
                residential_address="Example residential address",
                home_diocese="Nsukka Diocese",
                next_of_kin_name="Example Next of Kin",
                next_of_kin_phone="08012345678",
                emergency_contact_name="Example Emergency Contact",
                emergency_contact_phone="08087654321",
            ),
        )

        self.assertEqual(response.status_code, 302)
        application = MembershipApplication.objects.get(
            email="ada@example.com"
        )
        self.assertEqual(application.sex, "Female")
        self.assertEqual(
            application.date_of_birth.isoformat(), "1995-04-12"
        )
        self.assertEqual(application.current_rank, "Major")
        self.assertEqual(application.first_rank, "Major")
        self.assertEqual(application.admission_date.isoformat(), "2018-05-20")
        self.assertEqual(application.admission_year, 2018)
        self.assertEqual(application.current_office, "Secretary")
        self.assertEqual(application.residential_address, "Example residential address")
        self.assertTrue(application.declaration_accepted)
        self.assertTrue(application.verification_consent)
        self.assertIsNone(application.member_id)

    def test_passport_photo_rejects_invalid_image_contents(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        invalid_photo = SimpleUploadedFile(
            "portrait.jpg",
            b"this is not a real JPEG image",
            content_type="image/jpeg",
        )

        data = self.valid_data()
        data["passport_photo_data"] = (
            "data:image/jpeg;base64,"
            + base64.b64encode(invalid_photo.read()).decode("ascii")
        )

        response = self.client.post(
            reverse("members:register"),
            data,
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(MembershipApplication.objects.exists())
        self.assertTrue(
            response.context["form"].errors.get("passport_photo")
        )

    def test_passport_photo_accepts_a_valid_jpeg(self):
        from apps.verification.validators import validate_passport_photo

        image_buffer = BytesIO()
        Image.new("RGB", (120, 120), color="white").save(
            image_buffer,
            format="JPEG",
        )

        photo = SimpleUploadedFile(
            "portrait.jpg",
            image_buffer.getvalue(),
            content_type="image/jpeg",
        )

        # Validate in memory; do not save the file to private media.
        self.assertIsNone(validate_passport_photo(photo))

    def test_private_passport_storage_has_no_public_url(self):
        from apps.verification.storage import private_evidence_storage

        with self.assertRaisesMessage(
            ValueError,
            "Membership evidence has no public URL.",
        ):
            private_evidence_storage.url(
                "membership-passports/example.jpg"
            )

    def test_passport_photo_is_required(self):
        data = self.valid_data()
        data.pop("passport_photo_data")

        response = self.client.post(reverse("members:register"), data)

        self.assertEqual(response.status_code, 200)
        self.assertFalse(MembershipApplication.objects.exists())
        self.assertTrue(
            response.context["form"].errors.get("passport_photo")
        )

    def test_passport_preview_token_is_bound_to_the_issuing_session(self):
        data = self.valid_data()
        other_session = Client()

        response = other_session.post(reverse("members:register"), data)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors.get("passport_photo"))
        self.assertFalse(MembershipApplication.objects.exists())

    def test_invalid_registration_does_not_consume_passport_preview_token(self):
        data = self.valid_data(first_name="")

        response = self.client.post(reverse("members:register"), data)

        self.assertEqual(response.status_code, 200)
        self.assertIsNone(PassportPhotoPreviewToken.objects.get().redeemed_at)

    def test_passport_preview_token_is_consumed_after_successful_registration(self):
        data = self.valid_data()

        first_response = self.client.post(reverse("members:register"), data)

        self.assertEqual(first_response.status_code, 302)
        self.assertIsNotNone(
            PassportPhotoPreviewToken.objects.get().redeemed_at
        )

        replay_response = self.client.post(reverse("members:register"), data)

        self.assertEqual(replay_response.status_code, 200)
        self.assertTrue(
            replay_response.context["form"].errors.get("passport_photo")
        )
        self.assertEqual(MembershipApplication.objects.count(), 1)

    def test_expired_passport_preview_token_is_rejected(self):
        data = self.valid_data()
        PassportPhotoPreviewToken.objects.update(
            issued_at=timezone.now() - timedelta(minutes=31)
        )

        response = self.client.post(reverse("members:register"), data)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors.get("passport_photo"))
        self.assertFalse(MembershipApplication.objects.exists())

    def test_replaced_passport_preview_token_is_revoked(self):
        data = self.valid_data()
        replacement = self.client.post(
            reverse("members:passport_photo_process"),
            {"passport_photo_data": data["passport_photo_data"]},
        )
        self.assertEqual(replacement.status_code, 200)

        response = self.client.post(reverse("members:register"), data)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors.get("passport_photo"))
        self.assertFalse(MembershipApplication.objects.exists())

    def test_future_date_of_birth_is_rejected(self):
        future_date = (timezone.localdate() + timedelta(days=1)).isoformat()
        response = self.client.post(
            reverse("members:register"),
            self.valid_data(date_of_birth=future_date),
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(MembershipApplication.objects.exists())
        self.assertTrue(
            response.context["form"].errors.get("date_of_birth")
        )

    def test_admission_year_is_derived_from_admission_date(self):
        response = self.client.post(
            reverse("members:register"),
            self.valid_data(admission_date="2019-06-15"),
        )

        self.assertEqual(response.status_code, 302)
        application = MembershipApplication.objects.get(
            email="ada@example.com"
        )
        self.assertEqual(application.admission_year, 2019)

    def test_health_measurements_are_optional(self):
        response = self.client.post(
            reverse("members:register"),
            self.valid_data(
                blood_group="",
                genotype="",
                height_cm="",
                weight_kg="",
            ),
        )

        self.assertEqual(response.status_code, 302)
        application = MembershipApplication.objects.get(
            email="ada@example.com"
        )
        self.assertEqual(application.blood_group, "")
        self.assertEqual(application.genotype, "")
        self.assertIsNone(application.height_cm)
        self.assertIsNone(application.weight_kg)

    def test_email_is_required(self):
        response = self.client.post(
            reverse("members:register"),
            self.valid_data(email=""),
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("email", response.context["form"].errors)
        self.assertFalse(
            MembershipApplication.objects.filter(
                phone_number="+2348012345678"
            ).exists()
        )

    def test_email_must_have_valid_format(self):
        response = self.client.post(
            reverse("members:register"),
            self.valid_data(email="invalid-email-address"),
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("email", response.context["form"].errors)

    def test_required_registration_profile_fields_reject_empty_and_whitespace(self):
        invalid_values = {
            "sex": "",
            "email": " ",
            "state_of_origin": "",
            "local_government_area": "",
            "village_town": "   ",
            "residential_address": "  \n ",
            "occupation": "\t",
        }
        for field_name, value in invalid_values.items():
            with self.subTest(field=field_name):
                response = self.client.post(
                    reverse("members:register"),
                    self.valid_data(**{field_name: value}),
                )
                self.assertEqual(response.status_code, 200)
                self.assertIn(field_name, response.context["form"].errors)
