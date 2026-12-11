import uuid

from django.db import models
from django.db.models.functions import Lower


class Account(models.Model):
    class AccountType(models.TextChoices):
        PERSONAL = "personal", "Personal Member Account"
        OFFICE = "office", "Office Account"

    class Status(models.TextChoices):
        INVITED = "invited", "Invited"
        ACTIVE = "active", "Active"
        SUSPENDED = "suspended", "Suspended"
        DEACTIVATED = "deactivated", "Deactivated"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )
    username = models.CharField(
        max_length=150,
        null=True,
        blank=True,
    )
    account_type = models.CharField(
        max_length=20,
        choices=AccountType.choices,
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.INVITED,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    last_login_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                Lower("username"),
                name="acct_username_ci_uniq",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        account_type="office",
                        status="invited",
                        username__isnull=True,
                    )
                    | models.Q(
                        account_type="office",
                        status__in=["active", "suspended", "deactivated"],
                        username__isnull=False,
                    )
                    | models.Q(
                        account_type="personal",
                        username__isnull=False,
                    )
                ),
                name="acct_username_state_ck",
            ),
        ]
        indexes = [
            models.Index(
                fields=["account_type", "status"],
                name="acct_type_status_idx",
            ),
        ]

    def __str__(self):
        return self.username or (
            f"{self.get_account_type_display()} ({self.pk})"
        )
