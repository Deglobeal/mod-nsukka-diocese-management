import uuid

from django.db import models


class AccountEvent(models.Model):
    class EventType(models.TextChoices):
        ACCOUNT_CREATED = "account_created", "Account created"
        ACCOUNT_INVITED = "account_invited", "Account invited"
        ACCOUNT_ACTIVATED = "account_activated", "Account activated"
        LOGIN_SUCCESS = "login_success", "Login successful"
        LOGIN_FAILED = "login_failed", "Login failed"
        LOGOUT = "logout", "Logout"
        PASSWORD_SET = "password_set", "Password set"
        PASSWORD_CHANGED = "password_changed", "Password changed"
        PASSWORD_RESET_REQUESTED = (
            "password_reset_requested",
            "Password reset requested",
        )
        PASSWORD_RESET_COMPLETED = (
            "password_reset_completed",
            "Password reset completed",
        )
        EMAIL_ADDED = "email_added", "Email address added"
        EMAIL_VERIFIED = "email_verified", "Email address verified"
        EMAIL_CHANGED = "email_changed", "Email address changed"
        ACCOUNT_SUSPENDED = "account_suspended", "Account suspended"
        ACCOUNT_REACTIVATED = "account_reactivated", "Account reactivated"
        ACCOUNT_DEACTIVATED = "account_deactivated", "Account deactivated"
        PERMISSIONS_CHANGED = "permissions_changed", "Permissions changed"
        RECOVERY_TOKEN_REVOKED = (
            "recovery_token_revoked",
            "Recovery token revoked",
        )
        SECURITY_SETTINGS_CHANGED = (
            "security_settings_changed",
            "Security settings changed",
        )

    class ActorType(models.TextChoices):
        ACCOUNT_OWNER = "account_owner", "Account owner"
        ADMINISTRATOR = "administrator", "Administrator"
        SYSTEM = "system", "System"
        SERVICE = "service", "Service"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )
    account = models.ForeignKey(
        "account_system.Account",
        on_delete=models.PROTECT,
        related_name="events",
    )
    actor_account = models.ForeignKey(
        "account_system.Account",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="performed_events",
    )
    actor_type = models.CharField(
        max_length=20,
        choices=ActorType.choices,
        default=ActorType.SYSTEM,
    )
    event_type = models.CharField(
        max_length=40,
        choices=EventType.choices,
    )
    description = models.CharField(max_length=500, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(
        null=True,
        blank=True,
    )
    user_agent = models.CharField(
        max_length=512,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["account", "-created_at"],
                name="acct_event_history_idx",
            ),
            models.Index(
                fields=["event_type", "-created_at"],
                name="acct_event_type_idx",
            ),
        ]

    def __str__(self):
        return f"{self.event_type} — {self.account_id}"
