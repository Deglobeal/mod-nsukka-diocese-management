"""Secure one-time setup invitation for an ordinary M.O.D. member account."""

from django.conf import settings
from django.db import models
from django.utils import timezone


class MemberAccountSetup(models.Model):
    """Track an ordinary member's one-time account activation invitation."""

    member_account = models.ForeignKey(
        "members.MemberAccount",
        on_delete=models.PROTECT,
        related_name="account_setups",
    )

    application = models.ForeignKey(
        "verification.MembershipApplication",
        on_delete=models.PROTECT,
        related_name="member_account_setups",
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="member_account_setups_created",
    )

    # Store only a SHA-256 digest. The raw activation token is never persisted.
    token_hash = models.CharField(max_length=64, unique=True)

    created_at = models.DateTimeField(auto_now_add=True)
    notification_sent_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    # Missing/invalid recipient details must not undo membership approval.
    attention_required_at = models.DateTimeField(null=True, blank=True)
    last_error = models.CharField(max_length=500, blank=True, default="")

    class Meta:
        ordering = ["-created_at", "-pk"]
        verbose_name = "Member Account Setup"
        verbose_name_plural = "Member Account Setups"
        indexes = [
            models.Index(fields=("expires_at",)),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=("member_account",),
                condition=(
                    models.Q(accepted_at__isnull=True)
                    & models.Q(revoked_at__isnull=True)
                    & models.Q(attention_required_at__isnull=True)
                ),
                name="uniq_current_member_account_setup",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(notification_sent_at__isnull=True)
                    | models.Q(expires_at__isnull=False)
                ),
                name="member_setup_sent_requires_expiry",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(accepted_at__isnull=True)
                    | models.Q(revoked_at__isnull=True)
                ),
                name="member_setup_not_accepted_and_revoked",
            ),
        ]

    @property
    def is_pending(self):
        """Whether this setup has not been accepted, revoked, or flagged."""
        return (
            self.accepted_at is None
            and self.revoked_at is None
            and self.attention_required_at is None
        )

    @property
    def is_expired(self):
        return self.expires_at is not None and self.expires_at <= timezone.now()

    def __str__(self):
        return f"Member account setup #{self.pk}"
