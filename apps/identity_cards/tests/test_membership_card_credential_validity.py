from datetime import timedelta

from django.test import SimpleTestCase
from django.utils import timezone

from apps.identity_cards.models import MembershipCard


class MembershipCardCredentialValidityTests(SimpleTestCase):
    def test_active_card_without_expiry_is_valid(self):
        card = MembershipCard(status=MembershipCard.Status.ACTIVE)

        self.assertTrue(card.is_valid_credential)

    def test_active_card_with_future_expiry_is_valid(self):
        card = MembershipCard(
            status=MembershipCard.Status.ACTIVE,
            expires_at=timezone.now() + timedelta(days=1),
        )

        self.assertTrue(card.is_valid_credential)

    def test_active_card_past_expiry_is_effectively_expired(self):
        card = MembershipCard(
            status=MembershipCard.Status.ACTIVE,
            expires_at=timezone.now() - timedelta(seconds=1),
        )

        self.assertEqual(card.effective_status, MembershipCard.Status.EXPIRED)
        self.assertFalse(card.is_valid_credential)

    def test_lost_stolen_expired_and_revoked_cards_are_invalid(self):
        for status in (
            MembershipCard.Status.LOST,
            MembershipCard.Status.STOLEN,
            MembershipCard.Status.EXPIRED,
            MembershipCard.Status.REVOKED,
        ):
            with self.subTest(status=status):
                card = MembershipCard(status=status)
                self.assertFalse(card.is_valid_credential)
