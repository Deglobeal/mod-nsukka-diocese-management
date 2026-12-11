from django.db import models


class IdentifierReservation(models.Model):
    """Central reservation registry for permanent membership identifiers."""

    class IdentifierType(models.TextChoices):
        OFFICIAL = "official", "Official membership ID"
        UNIFORM = "uniform", "Uniform ID"

    class SourceSystem(models.TextChoices):
        ACCOUNT_SYSTEM = "account_system", "Account System"
        LEGACY = "legacy", "Legacy identity records"

    identifier_type = models.CharField(
        max_length=20,
        choices=IdentifierType.choices,
    )
    value = models.CharField(max_length=80)
    source_system = models.CharField(
        max_length=20,
        choices=SourceSystem.choices,
    )
    source_reference = models.CharField(
        max_length=255,
        blank=True,
        default="",
    )
    membership_identity = models.ForeignKey(
        "account_system.MembershipIdentity",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="identifier_reservations",
    )
    reserved_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Identifier reservation"
        verbose_name_plural = "Identifier reservations"
        constraints = [
            models.UniqueConstraint(
                fields=("identifier_type", "value"),
                name="acct_identifier_type_value_uniq",
            ),
            models.UniqueConstraint(
                fields=("membership_identity", "identifier_type"),
                condition=models.Q(membership_identity__isnull=False),
                name="acct_id_res_identity_type_uniq",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        source_system="account_system",
                        membership_identity__isnull=False,
                    )
                    | models.Q(
                        source_system="legacy",
                        membership_identity__isnull=True,
                    )
                ),
                name="acct_id_res_source_identity_ck",
            ),
        ]
        indexes = [
            models.Index(
                fields=("source_system", "identifier_type"),
                name="acct_id_res_source_type_idx",
            ),
        ]

    def __str__(self):
        return f"{self.get_identifier_type_display()}: {self.value}"
