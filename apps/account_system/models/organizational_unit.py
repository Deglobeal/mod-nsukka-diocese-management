import uuid

from django.db import models


class OrganizationalUnit(models.Model):
    class UnitType(models.TextChoices):
        DIOCESE = "diocese", "Diocese"
        DEANERY = "deanery", "Deanery"
        PARISH = "parish", "Parish"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )
    name = models.CharField(max_length=150)
    code = models.SlugField(max_length=80)
    unit_type = models.CharField(
        max_length=20,
        choices=UnitType.choices,
    )
    parent = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="children",
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["unit_type", "name"]
        indexes = [
            models.Index(
                fields=["unit_type", "is_active"],
                name="acct_org_type_active",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["unit_type", "code"],
                name="acct_org_type_code_uniq",
            ),
            models.UniqueConstraint(
                fields=["unit_type"],
                condition=models.Q(unit_type="diocese"),
                name="acct_single_diocese",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        unit_type="diocese",
                        parent__isnull=True,
                    )
                    | models.Q(
                        unit_type__in=["deanery", "parish"],
                        parent__isnull=False,
                    )
                ),
                name="acct_org_parent_required",
            ),
        ]

    def __str__(self):
        return f"{self.name} ({self.get_unit_type_display()})"
