from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.account_system.models import Account


class AccountUsernameConstraintTests(TestCase):
    def test_invited_office_account_can_have_no_username(self):
        account = Account.objects.create(
            account_type=Account.AccountType.OFFICE,
            status=Account.Status.INVITED,
            username=None,
        )

        self.assertIsNone(account.username)

    def test_invited_office_account_cannot_have_username(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Account.objects.create(
                    account_type=Account.AccountType.OFFICE,
                    status=Account.Status.INVITED,
                    username="assigned_username",
                )

    def test_active_office_account_requires_username(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Account.objects.create(
                    account_type=Account.AccountType.OFFICE,
                    status=Account.Status.ACTIVE,
                    username=None,
                )

    def test_personal_account_requires_username_even_when_invited(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Account.objects.create(
                    account_type=Account.AccountType.PERSONAL,
                    status=Account.Status.INVITED,
                    username=None,
                )

    def test_personal_account_can_be_created_with_username(self):
        account = Account.objects.create(
            account_type=Account.AccountType.PERSONAL,
            status=Account.Status.INVITED,
            username="member_owner",
        )

        self.assertEqual(account.username, "member_owner")

    def test_invited_office_account_has_safe_string_representation(self):
        account = Account.objects.create(
            account_type=Account.AccountType.OFFICE,
            status=Account.Status.INVITED,
            username=None,
        )

        self.assertIn("Office Account", str(account))
