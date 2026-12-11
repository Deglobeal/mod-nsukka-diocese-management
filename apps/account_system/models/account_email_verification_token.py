import uuid

from django.db import models


class AccountEmailVerificationToken(models.Model):
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )
    email_address = models.ForeignKey(
        "account_system.AccountEmailAddress",
        on_delete=models.PROTECT,
        related_name="verification_tokens",
    )
    token_hash = models.CharField(
        max_length=64,
        unique=True,
    )
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(
        null=True,
        blank=True,
    )
    revoked_at = models.DateTimeField(
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(used_at__isnull=True)
                    | models.Q(revoked_at__isnull=True)
                ),
                name="acct_email_token_single_outcome",
            ),
        ]
        indexes = [
            models.Index(
                fields=["email_address", "expires_at"],
                name="acct_email_token_exp_idx",
            ),
        ]

    @property
    def is_consumed(self):
        return self.used_at is not None or self.revoked_at is not None

    def __str__(self):
        return f"Email verification token for {self.email_address_id}"
