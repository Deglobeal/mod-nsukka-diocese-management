import uuid

from django.db import models


class OfficeAccount(models.Model):
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )
    appointment = models.OneToOneField(
        "account_system.OfficeAppointment",
        on_delete=models.PROTECT,
        related_name="office_account",
    )
    account = models.OneToOneField(
        "account_system.Account",
        on_delete=models.PROTECT,
        related_name="office_account",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return (
            f"Office account: {self.appointment.office.title} "
            f"({self.appointment.organizational_unit.name})"
        )
