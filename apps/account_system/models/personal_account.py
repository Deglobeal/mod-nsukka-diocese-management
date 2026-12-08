import uuid

from django.db import models


class PersonalAccount(models.Model):
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )
    person = models.OneToOneField(
        "account_system.PersonIdentity",
        on_delete=models.PROTECT,
        related_name="personal_account",
    )
    account = models.OneToOneField(
        "account_system.Account",
        on_delete=models.PROTECT,
        related_name="personal_account",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Personal account: {self.person.full_name}"
