import uuid

from django.db import models
from django.db.models.functions import Lower


class AccountEmailAddress(models.Model):
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )
    account = models.ForeignKey(
        "account_system.Account",
        on_delete=models.PROTECT,
        related_name="email_addresses",
    )
    email = models.EmailField(max_length=254)
    is_primary = models.BooleanField(default=False)
    verified_at = models.DateTimeField(
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-is_primary", "email"]
        constraints = [
            models.UniqueConstraint(
                Lower("email"),
                models.F("account"),
                name="acct_email_ci_uniq",
            ),
            models.UniqueConstraint(
                fields=["account"],
                condition=models.Q(is_primary=True),
                name="acct_one_primary_email",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(is_primary=False)
                    | models.Q(verified_at__isnull=False)
                ),
                name="acct_primary_email_verified",
            ),
        ]

    @property
    def is_verified(self):
        return self.verified_at is not None

    def __str__(self):
        return self.email
