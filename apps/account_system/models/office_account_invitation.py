import uuid

from django.db import models


class OfficeAccountInvitation(models.Model):
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )
    office_account = models.OneToOneField(
        "account_system.OfficeAccount",
        on_delete=models.PROTECT,
        related_name="invitation",
    )
    token_hash = models.CharField(max_length=64, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    token_issued_at = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    used_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    delivery_generation = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(
                        token_hash="",
                        expires_at__isnull=True,
                        token_issued_at__isnull=True,
                    )
                    | models.Q(
                        token_hash__gt="",
                        expires_at__isnull=False,
                        token_issued_at__isnull=False,
                    )
                ),
                name="acct_invite_token_state_ck",
            ),
            models.CheckConstraint(
                condition=~(
                    models.Q(used_at__isnull=False)
                    & models.Q(revoked_at__isnull=False)
                ),
                name="acct_invite_single_outcome_ck",
            ),
        ]
        indexes = [
            models.Index(
                fields=["expires_at", "used_at", "revoked_at"],
                name="acct_invite_state_idx",
            ),
        ]

    @property
    def is_consumed(self):
        return self.used_at is not None or self.revoked_at is not None

    def __str__(self):
        return f"Office account invitation: {self.office_account_id}"
