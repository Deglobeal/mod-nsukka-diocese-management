from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from apps.account_system.models import (
    InitialRegistrationAuthorization,
    OrganizationalUnit,
    PersonIdentity,
)
from apps.account_system.services.initial_registration import (
    issue_initial_registration_authorization,
    revoke_initial_registration_authorization,
    validate_initial_registration_authorization,
)
from apps.account_system.services.organizational_units import (
    create_organizational_unit,
)


class InitialRegistrationAuthorizationTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.superuser = User.objects.create_superuser(
            username="bootstrap-admin",
            email="bootstrap@example.test",
            password="test-password",
        )

    def issue(self):
        return issue_initial_registration_authorization(
            actor=self.superuser,
        )

    def test_superuser_can_issue_authorization(self):
        authorization, raw_token = self.issue()

        self.assertEqual(
            authorization.status,
            InitialRegistrationAuthorization.Status.ISSUED,
        )
        self.assertEqual(len(authorization.token_hash), 64)
        self.assertNotEqual(authorization.token_hash, raw_token)
        self.assertEqual(
            authorization.issued_by_identifier,
            f"{self.superuser._meta.label_lower}:{self.superuser.pk}",
        )
        self.assertAlmostEqual(
            (authorization.expires_at - authorization.issued_at).total_seconds(),
            72 * 60 * 60,
            delta=5,
        )

    def test_non_superuser_cannot_issue_authorization(self):
        User = get_user_model()
        ordinary_user = User.objects.create_user(
            username="ordinary-user",
            email="ordinary@example.test",
            password="test-password",
        )

        with self.assertRaises(ValidationError):
            issue_initial_registration_authorization(actor=ordinary_user)

        self.assertFalse(
            InitialRegistrationAuthorization.objects.exists()
        )

    def test_valid_token_can_be_validated(self):
        authorization, raw_token = self.issue()

        validated = validate_initial_registration_authorization(
            token=raw_token,
        )

        self.assertEqual(validated.pk, authorization.pk)

    def test_invalid_token_is_rejected(self):
        self.issue()

        with self.assertRaises(ValidationError):
            validate_initial_registration_authorization(
                token="not-a-valid-token",
            )

    def test_second_outstanding_authorization_is_rejected(self):
        self.issue()

        with self.assertRaises(ValidationError):
            self.issue()

        self.assertEqual(
            InitialRegistrationAuthorization.objects.filter(
                status=InitialRegistrationAuthorization.Status.ISSUED
            ).count(),
            1,
        )

    def test_expired_authorization_is_marked_and_can_be_replaced(self):
        authorization, raw_token = self.issue()
        now = timezone.now()
        InitialRegistrationAuthorization.objects.filter(
            pk=authorization.pk
        ).update(
            issued_at=now - timedelta(days=2),
            expires_at=now - timedelta(seconds=1),
        )

        with self.assertRaises(ValidationError):
            validate_initial_registration_authorization(token=raw_token)

        authorization.refresh_from_db()
        self.assertEqual(
            authorization.status,
            InitialRegistrationAuthorization.Status.EXPIRED,
        )

        replacement, replacement_token = self.issue()
        self.assertNotEqual(authorization.pk, replacement.pk)
        self.assertTrue(replacement_token)

    def test_superuser_can_revoke_outstanding_authorization(self):
        authorization, _ = self.issue()

        revoked = revoke_initial_registration_authorization(
            authorization_id=authorization.pk,
            actor=self.superuser,
            reason="Bootstrap registration is being postponed.",
        )

        self.assertEqual(
            revoked.status,
            InitialRegistrationAuthorization.Status.REVOKED,
        )
        self.assertIsNotNone(revoked.revoked_at)
        self.assertEqual(
            revoked.revoked_by_identifier,
            f"{self.superuser._meta.label_lower}:{self.superuser.pk}",
        )
        self.assertEqual(
            revoked.revocation_reason,
            "Bootstrap registration is being postponed.",
        )

    def test_revoked_authorization_can_be_replaced(self):
        authorization, _ = self.issue()

        revoke_initial_registration_authorization(
            authorization_id=authorization.pk,
            actor=self.superuser,
            reason="Replace unused authorization.",
        )

        replacement, _ = self.issue()
        self.assertNotEqual(authorization.pk, replacement.pk)

    def test_revocation_requires_a_reason(self):
        authorization, _ = self.issue()

        with self.assertRaises(ValidationError):
            revoke_initial_registration_authorization(
                authorization_id=authorization.pk,
                actor=self.superuser,
                reason=" ",
            )

    def test_non_superuser_cannot_revoke_authorization(self):
        User = get_user_model()
        ordinary_user = User.objects.create_user(
            username="ordinary-revoker",
            email="revoker@example.test",
            password="test-password",
        )
        authorization, _ = self.issue()

        with self.assertRaises(ValidationError):
            revoke_initial_registration_authorization(
                authorization_id=authorization.pk,
                actor=ordinary_user,
                reason="Attempted unauthorized revocation.",
            )

        authorization.refresh_from_db()
        self.assertEqual(
            authorization.status,
            InitialRegistrationAuthorization.Status.ISSUED,
        )

    def test_used_bootstrap_slot_cannot_receive_another_authorization(self):
        diocese = create_organizational_unit(
            name="Nsukka Diocese",
            code="036",
            unit_type=OrganizationalUnit.UnitType.DIOCESE,
        )
        deanery = create_organizational_unit(
            name="Nsukka Deanery",
            code="001",
            unit_type=OrganizationalUnit.UnitType.DEANERY,
            parent=diocese,
        )
        parish = create_organizational_unit(
            name="St Teresa Cathedral Parish",
            code="001-parish",
            unit_type=OrganizationalUnit.UnitType.PARISH,
            parent=deanery,
        )
        person = PersonIdentity.objects.create(
            first_name="First",
            last_name="Member",
            registered_parish=parish,
        )
        now = timezone.now()

        InitialRegistrationAuthorization.objects.create(
            token_hash="a" * 64,
            status=InitialRegistrationAuthorization.Status.USED,
            issued_by_identifier="auth.user:1",
            issued_by_label="Bootstrap Admin",
            expires_at=now + timedelta(hours=72),
            used_at=now,
            used_by_person=person,
        )

        with self.assertRaises(ValidationError):
            self.issue()
