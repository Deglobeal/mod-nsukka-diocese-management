import uuid

from django.db import models


class OfficeDefinition(models.Model):
    class OrganizationalLevel(models.TextChoices):
        DIOCESAN = "diocesan", "Diocesan"
        DEANERY = "deanery", "Deanery"
        PARISH = "parish", "Parish"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )
    code = models.SlugField(
        max_length=80,
        unique=True,
    )
    title = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    organizational_level = models.CharField(
        max_length=20,
        choices=OrganizationalLevel.choices,
    )
    dashboard_key = models.SlugField(max_length=100)
    permission_config = models.JSONField(default=dict, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["organizational_level", "title"]
        indexes = [
            models.Index(
                fields=["organizational_level", "is_active"],
                name="acct_office_level_idx",
            ),
        ]

    def __str__(self):
        return f"{self.title} ({self.code})"
