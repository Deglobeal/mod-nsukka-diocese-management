from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import OfficeAssignment
from apps.identity_cards.models import (
    MembershipCard,
    MembershipIdentity,
    OfficeAppointment,
    ReservedOffice,
)
from apps.identity_cards.services.membership_card_issuance import (
    replace_membership_card,
    update_membership_card_status,
)
from apps.identity_cards.services.office_appointment import (
    end_reserved_office_appointment,
)
from apps.identity_cards.services.membership_qr import build_membership_verification_url
from apps.members.models import Member, MemberAccount
from apps.medical.models import MemberMedicalProfile
from apps.organizations.models import Diocese, Deanery, Parish
from apps.verification.models import MembershipApplication


class MembershipVerificationAPITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()

        cls.diocese = Diocese.objects.get(code="036")
        cls.deanery = Deanery.objects.create(
            name="Verification Deanery",
            diocese=cls.diocese,
            code="T5C25EDFF",
        )
        cls.parish = Parish.objects.create(
            name="Verification Parish",
            deanery=cls.deanery,
        )

        cls.issuer = User.objects.create_user(
            username="verification-issuer",
            password="test-password",
        )
        OfficeAssignment.objects.create(
            user=cls.issuer,
            role=OfficeAssignment.Role.DIOCESE_ADMIN,
            diocese=cls.diocese,
        )
        cls.current_chairman = Member.objects.create(
            first_name="Current",
            last_name="Chairman",
            parish=cls.parish,
            status=Member.Status.ACTIVE,
        )
        OfficeAppointment.objects.create(
            reserved_office=ReservedOffice.objects.get(
                diocese=cls.diocese,
                office_type=ReservedOffice.OfficeType.DIOCESAN_CHAIRMAN,
            ),
            member=cls.current_chairman,
            appointed_by=cls.issuer,
        )
        MemberAccount.objects.create(
            user=cls.issuer,
            member=cls.current_chairman,
            linked_by=cls.issuer,
        )

        cls.member = Member.objects.create(
            first_name="Ada",
            middle_name="Ngozi",
            last_name="Okafor",
            parish=cls.parish,
            status=Member.Status.ACTIVE,
        )
        MembershipApplication.objects.create(
            member=cls.member,
            stage=MembershipApplication.Stage.APPROVED,
            final_decision_at=timezone.now(),
        )
        cls.card = MembershipCard.objects.create(
            member=cls.member,
            official_membership_id="MOD-VERIFY-0001",
            uniform_id="AB234567",
            issued_by=cls.issuer,
        )
        cls.member_identity = MembershipIdentity.objects.create(
            member=cls.member,
            official_membership_id="MOD-VERIFY-0001",
            uniform_id="AB234567",
        )
        cls.direct_member = Member.objects.create(
            first_name="Sister",
            last_name="Direct",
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
            uniform_id="CD345678",
        )

    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.url = "/api/identity-cards/verify/"

    def test_lookup_by_official_membership_id(self):
        response = self.client.get(
            self.url,
            {"identifier": self.card.official_membership_id},
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["verified"])
        self.assertTrue(response.data["active"])
        self.assertEqual(response.data["name"], "Ada Ngozi Okafor")
        self.assertEqual(response.data["parish"], self.parish.name)
        self.assertEqual(
            response.data["official_membership_id"],
            self.member_identity.official_membership_id,
        )
        self.assertEqual(
            response.data["uniform_id"],
            self.member_identity.uniform_id,
        )

    def test_lookup_by_uniform_id_is_case_insensitive(self):
        response = self.client.get(
            self.url,
            {"identifier": self.card.uniform_id.lower()},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["uniform_id"],
            self.card.uniform_id,
        )
        self.assertEqual(
            response.data["official_membership_id"],
            self.member_identity.official_membership_id,
        )

    def test_browser_verification_by_membership_and_uniform_id_renders_same_profile(self):
        application = self.member.membership_applications.get()
        application.passport_photo = "member-photos/verification-test.jpg"
        application.save(update_fields=("passport_photo",))

        for identifier in (
            self.member_identity.official_membership_id,
            self.member_identity.uniform_id.lower(),
            str(self.card.verification_token),
        ):
            with self.subTest(identifier=identifier):
                response = self.client.get(
                    self.url,
                    {"identifier": identifier},
                    HTTP_ACCEPT="text/html",
                )
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response["Content-Type"].startswith("text/html"))
                self.assertTemplateUsed(
                    response,
                    "identity_cards/public_membership_profile.html",
                )
                self.assertContains(response, "Ada Ngozi Okafor")
                self.assertContains(
                    response,
                    self.member_identity.official_membership_id,
                )
                photo_url = reverse(
                    "identity_cards_web:public-membership-photo",
                    kwargs={"verification_token": self.card.verification_token},
                )
                if identifier == str(self.card.verification_token):
                    self.assertContains(response, photo_url)
                else:
                    self.assertNotContains(response, photo_url)

    def test_browser_verification_resolves_chairman_office_id_to_personal_profile(self):
        personal_id = "MOD036/CHAIR/P001/000001"
        reserved_office_id = ReservedOffice.objects.get(
            diocese=self.diocese,
            office_type=ReservedOffice.OfficeType.DIOCESAN_CHAIRMAN,
        ).official_identifier
        identity = MembershipIdentity.objects.create(
            member=self.current_chairman,
            official_membership_id=personal_id,
            uniform_id="CH123456",
        )
        MembershipApplication.objects.create(
            member=self.current_chairman,
            stage=MembershipApplication.Stage.APPROVED,
            final_decision_at=timezone.now(),
        )
        card = MembershipCard.objects.create(
            member=self.current_chairman,
            official_membership_id=reserved_office_id,
            uniform_id=identity.uniform_id,
            issued_by=self.issuer,
        )

        response = self.client.get(
            self.url,
            {"identifier": reserved_office_id},
            HTTP_ACCEPT="text/html",
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "identity_cards/public_membership_profile.html")
        self.assertContains(response, "Current Chairman")
        self.assertContains(response, personal_id)
        self.assertNotContains(response, reserved_office_id)
        uniform_response = self.client.get(
            self.url,
            {"identifier": card.uniform_id},
            HTTP_ACCEPT="text/html",
        )
        self.assertEqual(uniform_response.status_code, 200)
        self.assertContains(uniform_response, personal_id)

    def test_browser_verification_displays_invalid_and_missing_identifier_results(self):
        missing_response = self.client.get(
            self.url,
            HTTP_ACCEPT="text/html",
        )
        self.assertEqual(missing_response.status_code, 400)
        self.assertTemplateUsed(
            missing_response,
            "identity_cards/public_membership_unavailable.html",
        )
        self.assertContains(
            missing_response,
            "Membership identifier required",
            status_code=400,
        )

        invalid_response = self.client.get(
            self.url,
            {"identifier": "NOT-A-MEMBERSHIP"},
            HTTP_ACCEPT="text/html",
        )
        self.assertEqual(invalid_response.status_code, 404)
        self.assertTemplateUsed(
            invalid_response,
            "identity_cards/public_membership_unavailable.html",
        )
        self.assertContains(
            invalid_response,
            "Member not verified",
            status_code=404,
        )

    def test_front_card_qr_opens_rendered_public_profile_using_permanent_id(self):
        application = self.member.membership_applications.get()
        application.email = "private-applicant@example.test"
        application.phone_number = "+2348000000000"
        application.public_reference = "INTERNAL-APPLICATION-REFERENCE"
        application.residential_address = "12 Private Street, Nsukka"
        application.blood_group = "O+"
        application.genotype = "AA"
        application.allergies_medications = "Application-only medical detail"
        application.save(update_fields=(
            "email",
            "phone_number",
            "public_reference",
            "residential_address",
            "blood_group",
            "genotype",
            "allergies_medications",
        ))
        MemberMedicalProfile.objects.create(
            member=self.member,
            known_allergies="Private allergy",
            emergency_contact_phone="+2348111111111",
        )
        from django.test import override_settings

        with override_settings(PUBLIC_BASE_URL="https://membership.example"):
            from apps.identity_cards.services.membership_qr import generate_card_verification_qr_png
            import cv2
            import numpy as np

            png = generate_card_verification_qr_png(verification_token=self.card.verification_token)
            image = cv2.imdecode(np.frombuffer(png, dtype=np.uint8), cv2.IMREAD_COLOR)
            decoded, _points, _straight = cv2.QRCodeDetector().detectAndDecode(image)
        self.assertIn(f"/identity-cards/verify/{self.card.verification_token}/", decoded)
        response = self.client.get(
            reverse("identity_cards_web:public-membership-profile", kwargs={"verification_token": self.card.verification_token})
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "ACTIVE MEMBER")
        self.assertContains(response, "MOD-VERIFY-0001")
        self.assertContains(response, "official M.O.D. Nsukka Diocese membership records")
        self.assertNotContains(response, "Private allergy")
        for private_value in (
            "private-applicant@example.test",
            "+2348000000000",
            "INTERNAL-APPLICATION-REFERENCE",
            "12 Private Street, Nsukka",
            "Application-only medical detail",
            "+2348111111111",
        ):
            with self.subTest(private_value=private_value):
                self.assertNotContains(response, private_value)

        for identifier in (
            self.member_identity.official_membership_id,
            self.member_identity.uniform_id,
        ):
            with self.subTest(public_identifier=identifier):
                public_response = self.client.get(
                    self.url,
                    {"identifier": identifier},
                    HTTP_ACCEPT="text/html",
                )
                self.assertEqual(public_response.status_code, 200)
                self.assertContains(
                    public_response,
                    self.member_identity.official_membership_id,
                )
                for private_value in (
                    "private-applicant@example.test",
                    "+2348000000000",
                    "INTERNAL-APPLICATION-REFERENCE",
                    "12 Private Street, Nsukka",
                    "Application-only medical detail",
                    "+2348111111111",
                    "Private allergy",
                ):
                    with self.subTest(private_value=private_value):
                        self.assertNotContains(public_response, private_value)

    def test_public_profile_never_uses_reserved_office_id_as_personal_id(self):
        personal_id = "MOD036/CHAIR/P001/000001"
        reserved_office_id = ReservedOffice.objects.get(
            diocese=self.diocese,
            office_type=ReservedOffice.OfficeType.DIOCESAN_CHAIRMAN,
        ).official_identifier
        identity = MembershipIdentity.objects.create(
            member=self.current_chairman,
            official_membership_id=personal_id,
            uniform_id="CH123456",
        )
        card = MembershipCard.objects.create(
            member=self.current_chairman,
            official_membership_id=reserved_office_id,
            uniform_id=identity.uniform_id,
            issued_by=self.issuer,
        )
        MembershipApplication.objects.create(
            member=self.current_chairman,
            stage=MembershipApplication.Stage.APPROVED,
            final_decision_at=timezone.now(),
        )
        response = self.client.get(reverse(
            "identity_cards_web:public-membership-profile",
            kwargs={"verification_token": card.verification_token},
        ))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, personal_id)
        self.assertNotContains(response, reserved_office_id)

    def test_public_profile_reports_suspended_pending_rejected_and_revoked_cards(self):
        profile_url = reverse(
            "identity_cards_web:public-membership-profile",
            kwargs={"verification_token": self.card.verification_token},
        )
        self.member.status = Member.Status.SUSPENDED
        self.member.save(update_fields=("status",))
        self.assertContains(self.client.get(profile_url), "SUSPENDED MEMBER")
        self.assertContains(
            self.client.get(
                self.url,
                {"identifier": self.member_identity.official_membership_id},
                HTTP_ACCEPT="text/html",
            ),
            "SUSPENDED MEMBER",
        )
        self.member.status = Member.Status.PENDING_REVIEW
        self.member.save(update_fields=("status",))
        self.assertContains(self.client.get(profile_url), "PENDING APPROVAL")
        self.assertContains(
            self.client.get(
                self.url,
                {"identifier": self.member_identity.uniform_id},
                HTTP_ACCEPT="text/html",
            ),
            "PENDING APPROVAL",
        )
        application = self.member.membership_applications.first()
        application.stage = MembershipApplication.Stage.REJECTED
        application.save(update_fields=("stage",))
        self.assertContains(self.client.get(profile_url), "NOT APPROVED")
        self.assertContains(
            self.client.get(
                self.url,
                {"identifier": self.member_identity.official_membership_id},
                HTTP_ACCEPT="text/html",
            ),
            "NOT APPROVED",
        )
        application.stage = MembershipApplication.Stage.APPROVED
        application.save(update_fields=("stage",))
        self.member.status = Member.Status.ACTIVE
        self.member.save(update_fields=("status",))
        self.card.status = MembershipCard.Status.SUSPENDED
        self.card.save(update_fields=("status",))
        self.assertContains(
            self.client.get(profile_url),
            "MEMBERSHIP CARD SUSPENDED",
        )
        self.assertContains(
            self.client.get(
                self.url,
                {"identifier": str(self.card.verification_token)},
                HTTP_ACCEPT="text/html",
            ),
            "MEMBERSHIP CARD SUSPENDED",
        )
        self.assertContains(
            self.client.get(
                self.url,
                {"identifier": self.card.uniform_id},
                HTTP_ACCEPT="text/html",
            ),
            "MEMBERSHIP CARD SUSPENDED",
        )
        self.card.status = MembershipCard.Status.REVOKED
        self.card.save(update_fields=("status",))
        self.assertContains(self.client.get(profile_url), "REVOKED MEMBERSHIP")
        self.assertContains(
            self.client.get(
                self.url,
                {"identifier": str(self.card.verification_token)},
                HTTP_ACCEPT="text/html",
            ),
            "REVOKED MEMBERSHIP",
        )
        self.assertContains(
            self.client.get(
                self.url,
                {"identifier": self.member_identity.official_membership_id},
                HTTP_ACCEPT="text/html",
            ),
            "REVOKED MEMBERSHIP",
        )

    def test_unknown_front_token_renders_not_verified_page(self):
        import uuid
        response = self.client.get(reverse(
            "identity_cards_web:public-membership-profile",
            kwargs={"verification_token": uuid.uuid4()},
        ))
        self.assertEqual(response.status_code, 404)
        self.assertContains(response, "Member not verified", status_code=404)

    def test_chairman_qr_returns_permanent_personal_id_not_reserved_office_id(self):
        personal_id = "MOD036/CHAIR/P001/000001"
        reserved_office_id = ReservedOffice.objects.get(
            diocese=self.diocese,
            office_type=ReservedOffice.OfficeType.DIOCESAN_CHAIRMAN,
        ).official_identifier
        identity = MembershipIdentity.objects.create(
            member=self.current_chairman,
            official_membership_id=personal_id,
            uniform_id="CH123456",
        )
        chairman_card = MembershipCard.objects.create(
            member=self.current_chairman,
            official_membership_id=reserved_office_id,
            uniform_id=identity.uniform_id,
            issued_by=self.issuer,
        )

        response = self.client.get(
            self.url,
            {"identifier": str(chairman_card.verification_token)},
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["active"])
        self.assertEqual(response.data["official_membership_id"], personal_id)
        self.assertEqual(response.data["uniform_id"], identity.uniform_id)
        self.assertNotIn(reserved_office_id, response.content.decode())
        self.assertNotIn("office_title", response.data)
        self.assertEqual(identity.official_membership_id, personal_id)

    def test_other_appointed_officeholders_receive_their_permanent_personal_ids(self):
        patron = Member.objects.create(
            first_name="Chief",
            last_name="Patron",
            status=Member.Status.ACTIVE,
        )
        MembershipApplication.objects.create(
            member=patron,
            category=MembershipApplication.Category.RELIGIOUS,
            stage=MembershipApplication.Stage.APPROVED,
            final_decision_at=timezone.now(),
        )
        patron_identity = MembershipIdentity.objects.create(
            member=patron,
            official_membership_id="MOD036/DIR/000002",
            uniform_id="PA123456",
        )

        officeholders = (
            (
                self.direct_member,
                self.direct_identity,
                ReservedOffice.OfficeType.CHIEF_CHAPLAIN,
            ),
            (
                patron,
                patron_identity,
                ReservedOffice.OfficeType.CHIEF_PATRON,
            ),
        )
        for member, identity, office_type in officeholders:
            with self.subTest(office_type=office_type):
                office = ReservedOffice.objects.get(
                    diocese=self.diocese,
                    office_type=office_type,
                )
                OfficeAppointment.objects.create(
                    reserved_office=office,
                    member=member,
                    appointed_by=self.issuer,
                )
                card = MembershipCard.objects.create(
                    member=member,
                    official_membership_id=office.official_identifier,
                    uniform_id=identity.uniform_id,
                    issued_by=self.issuer,
                )

                response = self.client.get(
                    self.url,
                    {"identifier": str(card.verification_token)},
                )

                self.assertEqual(response.status_code, 200)
                self.assertEqual(
                    response.data["official_membership_id"],
                    identity.official_membership_id,
                )
                self.assertEqual(response.data["uniform_id"], identity.uniform_id)
                self.assertNotIn(
                    office.official_identifier,
                    response.content.decode(),
                )

    def test_office_card_qr_stops_verifying_after_appointment_ends(self):
        identity = self.direct_identity
        office = ReservedOffice.objects.get(
            diocese=self.diocese,
            office_type=ReservedOffice.OfficeType.CHIEF_CHAPLAIN,
        )
        appointment = OfficeAppointment.objects.create(
            reserved_office=office,
            member=self.direct_member,
            appointed_by=self.issuer,
        )
        office_card = MembershipCard.objects.create(
            member=self.direct_member,
            official_membership_id=office.official_identifier,
            uniform_id=identity.uniform_id,
            issued_by=self.issuer,
        )
        old_token = office_card.verification_token
        current_response = self.client.get(
            self.url,
            {"identifier": str(old_token)},
        )
        self.assertEqual(current_response.status_code, 200)
        self.assertEqual(
            current_response.data["official_membership_id"],
            identity.official_membership_id,
        )

        end_reserved_office_appointment(
            actor=self.issuer,
            appointment_id=appointment.pk,
            reason="Appointment ended",
        )

        old_response = self.client.get(
            self.url,
            {"identifier": str(old_token)},
        )
        self.assertEqual(old_response.status_code, 404)
        office_card.refresh_from_db()
        self.assertEqual(office_card.status, MembershipCard.Status.REVOKED)

    def test_card_specific_qr_token_verifies_and_is_revoked_on_replacement(self):
        from apps.medical.models import MedicalAccessEvent

        medical_profile = MemberMedicalProfile.objects.create(
            member=self.member,
            known_allergies="Private allergy",
        )
        old_medical_token = medical_profile.secure_access_token
        old_token = self.card.verification_token
        old_response = self.client.get(
            self.url,
            {"identifier": str(old_token)},
        )
        self.assertEqual(old_response.status_code, 200)
        self.assertTrue(old_response.data["active"])

        replaced = replace_membership_card(
            card_id=self.card.pk,
            issuer=self.issuer,
            reason="Card damaged",
        )
        self.assertNotEqual(replaced.verification_token, old_token)
        self.assertEqual(replaced.official_membership_id, "MOD-VERIFY-0001")
        self.assertEqual(replaced.uniform_id, "AB234567")
        self.assertEqual(replaced.status_events.first().action, "replaced")
        self.assertEqual(replaced.replaces_card_id, self.card.pk)
        self.assertEqual(
            MembershipCard.objects.get(pk=self.card.pk).status,
            MembershipCard.Status.REVOKED,
        )
        medical_profile.refresh_from_db()
        self.assertNotEqual(medical_profile.secure_access_token, old_medical_token)
        self.assertTrue(MedicalAccessEvent.objects.filter(
            member=self.member,
            action=MedicalAccessEvent.Action.ACCESS_CODE_ROTATED,
        ).exists())
        self.assertEqual(self.client.get(reverse(
            "medical:secure-member-access",
            kwargs={"access_token": old_medical_token},
        )).status_code, 404)

        old_qr_response = self.client.get(
            self.url,
            {"identifier": str(old_token)},
        )
        legacy_uniform_qr_response = self.client.get(
            self.url,
            {"identifier": self.card.uniform_id},
        )
        new_qr_response = self.client.get(
            self.url,
            {"identifier": str(replaced.verification_token)},
        )
        self.assertEqual(old_qr_response.status_code, 404)
        self.assertEqual(legacy_uniform_qr_response.status_code, 200)
        self.assertTrue(legacy_uniform_qr_response.data["active"])
        self.assertEqual(new_qr_response.status_code, 200)
        self.assertTrue(new_qr_response.data["active"])

    def test_suspended_card_does_not_verify_as_active(self):
        update_membership_card_status(
            card_id=self.card.pk,
            issuer=self.issuer,
            status=MembershipCard.Status.SUSPENDED,
            reason="Pending review",
        )

        response = self.client.get(
            self.url,
            {"identifier": str(self.card.verification_token)},
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["active"])

    def test_direct_diocese_identity_verifies_without_an_issued_card(self):
        for identifier in (
            self.direct_identity.official_membership_id,
            self.direct_identity.uniform_id.lower(),
        ):
            with self.subTest(identifier=identifier):
                response = self.client.get(self.url, {"identifier": identifier})
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.data["verified"])
                self.assertEqual(
                    response.data["official_membership_id"],
                    "MOD036/DIR/000001",
                )
                self.assertEqual(response.data["diocese"], self.diocese.name)
                self.assertIsNone(response.data["parish"])
                self.assertIsNone(response.data["deanery"])

    def test_inactive_member_is_recognized_but_not_active(self):
        self.member.status = Member.Status.SUSPENDED
        self.member.save(update_fields=["status", "updated_at"])

        response = self.client.get(
            self.url,
            {"identifier": self.card.official_membership_id},
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["verified"])
        self.assertFalse(response.data["active"])
        self.assertEqual(response.data["status"], Member.Status.SUSPENDED)

    def test_pending_member_is_verified_but_not_active(self):
        self.member.status = Member.Status.PENDING_REVIEW
        self.member.save(update_fields=["status", "updated_at"])

        response = self.client.get(
            self.url,
            {"identifier": self.member_identity.uniform_id},
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["verified"])
        self.assertFalse(response.data["active"])
        self.assertEqual(response.data["status"], Member.Status.PENDING_REVIEW)

    def test_unknown_identifier_returns_not_found(self):
        response = self.client.get(
            self.url,
            {"identifier": "UNKNOWN-IDENTIFIER"},
        )

        self.assertEqual(response.status_code, 404)
        self.assertNotIn("name", response.data)

    def test_missing_identifier_returns_bad_request(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 400)

    def test_response_contains_only_public_fields(self):
        application = self.member.membership_applications.get()
        application.email = "private-verification@example.test"
        application.phone_number = "+2348000000000"
        application.residential_address = "Private residential address"
        application.medical_conditions = "Private application medical condition"
        application.save(update_fields=(
            "email",
            "phone_number",
            "residential_address",
            "medical_conditions",
        ))
        MemberMedicalProfile.objects.create(
            member=self.member,
            blood_group="O+",
            genotype="AA",
            known_allergies="Private profile allergy",
            important_conditions="Private profile condition",
            emergency_contact_phone="+2348111111111",
        )
        response = self.client.get(
            self.url,
            {"identifier": self.card.official_membership_id},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            set(response.data.keys()),
            {
                "verified",
                "official_membership_id",
                "uniform_id",
                "name",
                "diocese",
                "deanery",
                "parish",
                "station",
                "status",
                "status_label",
                "active",
            },
        )
        forbidden_terms = {
            "medical",
            "address",
            "phone",
            "email",
            "complaint",
            "investigation",
            "genotype",
            "blood_group",
        }
        self.assertTrue(
            forbidden_terms.isdisjoint(
                key.lower() for key in response.data
            )
        )
        response_body = response.content.decode()
        for private_value in (
            "private-verification@example.test",
            "+2348000000000",
            "Private residential address",
            "Private application medical condition",
            "Private profile allergy",
            "Private profile condition",
            "+2348111111111",
        ):
            with self.subTest(private_value=private_value):
                self.assertNotIn(private_value, response_body)

    def test_public_lookup_is_rate_limited(self):
        cache.clear()
        try:
            responses = [
                self.client.get(
                    self.url,
                    {"identifier": self.card.official_membership_id},
                )
                for _ in range(31)
            ]

            self.assertTrue(
                all(response.status_code == 200 for response in responses[:30])
            )
            self.assertEqual(responses[30].status_code, 429)
        finally:
            cache.clear()
