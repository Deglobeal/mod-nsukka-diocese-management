"""Hashed, one-time email recovery tokens for active officeholders."""

from django.conf import settings
from django.db import models


class AccountSecurityToken(models.Model):
    class Purpose(models.TextChoices):
        PASSWORD_RESET = "password_reset", "Password reset"
        USERNAME_RECOVERY = "username_recovery", "Username recovery"
        PASSWORD_CHANGED = "password_changed", "Password changed notice"
        USERNAME_CHANGED = "username_changed", "Username changed notice"
        EMAIL_CHANGED = "email_changed", "Registered email changed notice"
        SETUP_COMPLETED = "setup_completed", "Account setup completed notice"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="account_security_tokens",
    )
    purpose = models.CharField(max_length=24, choices=Purpose.choices)
    token_hash = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    consumed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at",)

    @property
    def is_usable(self):
        from django.utils import timezone
        return self.consumed_at is None and self.expires_at > timezone.now()


class AccountRecoveryThrottle(models.Model):
    """Database-backed fixed-window limiter keyed only by an email digest."""
    email_digest = models.CharField(max_length=64, unique=True)
    window_started_at = models.DateTimeField()
    request_count = models.PositiveSmallIntegerField(default=0)


class AccountEmailRecovery(models.Model):
    """Auditable address change approved through existing Commander authority."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="email_recoveries")
    previous_email_digest = models.CharField(max_length=64)
    new_email = models.EmailField()
    authorized_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="email_recoveries_authorized")
    reason = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)
