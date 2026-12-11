import uuid

from django.db import models


class AccountCredential(models.Model):
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )
    account = models.OneToOneField(
        "account_system.Account",
        on_delete=models.PROTECT,
        related_name="credential",
    )
    password_hash = models.CharField(max_length=256)
    password_set_at = models.DateTimeField(
        null=True,
        blank=True,
    )
    password_changed_at = models.DateTimeField(
        null=True,
        blank=True,
    )
    must_change_password = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Credential for account {self.account_id}"
