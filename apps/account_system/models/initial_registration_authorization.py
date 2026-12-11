import uuid

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q


class InitialRegistrationAuthorization(models.Model):
    class Status(models.TextChoices):
        ISSUED = "issued", "Issued"
        USED = "used", "Used"
        EXPIRED = "expired", "Expired"
        REVOKED = "revoked", "Revoked"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )
    bootstrap_key = models.CharField(
        max_length=40,
        default="initial_member",
        editable=False,
    )
    token_hash = models.CharField(
        max_length=64,
        unique=True,
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ISSUED,
    )
    issued_by_identifier = models.CharField(max_length=255)
    issued_by_label = models.CharField(max_length=255)
    issued_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()

    used_at = models.DateTimeField(null=True, blank=True)
    used_by_person = models.OneToOneField(
        "account_system.PersonIdentity",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="initial_registration_authorization",
    )

    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by_identifier = models.CharField(max_length=255, blank=True)
    revoked_by_label = models.CharField(max_length=255, blank=True)
    revocation_reason = models.TextField(blank=True)

    class Meta:
        ordering = ["-issued_at"]
        indexes = [
            models.Index(
                fields=["status", "expires_at"],
                name="acct_init_auth_status_exp",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(bootstrap_key="initial_member"),
                name="acct_init_auth_fixed_slot",
            ),
            models.CheckConstraint(
                condition=Q(expires_at__gt=F("issued_at")),
                name="acct_init_auth_exp_after_issue",
            ),
            models.UniqueConstraint(
                fields=["bootstrap_key"],
                condition=Q(status="issued"),
                name="acct_one_init_auth_issued",
            ),
            models.UniqueConstraint(
                fields=["bootstrap_key"],
                condition=Q(status="used"),
                name="acct_one_init_auth_used",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        status="issued",
                        used_at__isnull=True,
                        used_by_person__isnull=True,
                        revoked_at__isnull=True,
                        revoked_by_identifier="",
                        revoked_by_label="",
                    )
                    | Q(
                        status="used",
                        used_at__isnull=False,
                        used_by_person__isnull=False,
                        revoked_at__isnull=True,
                        revoked_by_identifier="",
                        revoked_by_label="",
                    )
                    | Q(
                        status="expired",
                        used_at__isnull=True,
                        used_by_person__isnull=True,
                        revoked_at__isnull=True,
                        revoked_by_identifier="",
                        revoked_by_label="",
                    )
                    | Q(
                        status="revoked",
                        used_at__isnull=True,
                        used_by_person__isnull=True,
                        revoked_at__isnull=False,
                        revoked_by_identifier__gt="",
                        revoked_by_label__gt="",
                    )
                ),
                name="acct_init_auth_state_valid",
            ),
        ]

    def clean(self):
        super().clean()

        if not self.issued_by_identifier.strip():
            raise ValidationError({
                "issued_by_identifier": "The issuing superuser must be identified."
            })

        if not self.issued_by_label.strip():
            raise ValidationError({
                "issued_by_label": "The issuing superuser label is required."
            })

        if self.status == self.Status.REVOKED:
            if not self.revoked_by_identifier.strip():
                raise ValidationError({
                    "revoked_by_identifier": "The revoking superuser must be identified."
                })
            if not self.revoked_by_label.strip():
                raise ValidationError({
                    "revoked_by_label": "The revoking superuser label is required."
                })

    def __str__(self):
        return f"Initial registration authorization ({self.get_status_display()})"
