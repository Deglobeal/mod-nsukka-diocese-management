import uuid

from django.core.exceptions import ValidationError
from django.db import models


class PersonVerificationReview(models.Model):
    class Level(models.TextChoices):
        PARISH = "parish", "Parish"
        DEANERY = "deanery", "Deanery"
        DIOCESE = "diocese", "Diocese"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    class ReviewerType(models.TextChoices):
        OFFICE_ACCOUNT = "office_account", "Office Account"
        SYSTEM_SUPERUSER = "system_superuser", "System superuser"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )
    person = models.ForeignKey(
        "account_system.PersonIdentity",
        on_delete=models.PROTECT,
        related_name="verification_reviews",
    )
    application = models.ForeignKey(
        "account_system.RegistrationApplication",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="verification_reviews",
    )
    level = models.CharField(
        max_length=20,
        choices=Level.choices,
    )
    organizational_unit = models.ForeignKey(
        "account_system.OrganizationalUnit",
        on_delete=models.PROTECT,
        related_name="person_verification_reviews",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )
    reviewer_type = models.CharField(
        max_length=30,
        choices=ReviewerType.choices,
        blank=True,
    )
    reviewing_office_account = models.ForeignKey(
        "account_system.OfficeAccount",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="verification_reviews",
    )
    bootstrap_actor_identifier = models.CharField(
        max_length=255,
        blank=True,
    )
    bootstrap_actor_label = models.CharField(
        max_length=255,
        blank=True,
    )
    remarks = models.TextField(blank=True)
    submitted_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-submitted_at"]
        indexes = [
            models.Index(
                fields=["person", "level", "status"],
                name="acct_ver_person_level",
            ),
            models.Index(
                fields=["organizational_unit", "level", "status"],
                name="acct_ver_unit_status",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(
                        status="pending",
                        reviewer_type="",
                        reviewing_office_account__isnull=True,
                        bootstrap_actor_identifier="",
                        bootstrap_actor_label="",
                        decided_at__isnull=True,
                    )
                    | models.Q(
                        status__in=["approved", "rejected"],
                        reviewer_type="office_account",
                        reviewing_office_account__isnull=False,
                        bootstrap_actor_identifier="",
                        bootstrap_actor_label="",
                        decided_at__isnull=False,
                    )
                    | models.Q(
                        status__in=["approved", "rejected"],
                        reviewer_type="system_superuser",
                        reviewing_office_account__isnull=True,
                        bootstrap_actor_identifier__gt="",
                        bootstrap_actor_label__gt="",
                        decided_at__isnull=False,
                    )
                ),
                name="acct_ver_decision_consistent",
            ),
        ]

    def clean(self):
        super().clean()

        if self.status == self.Status.PENDING:
            if (
                self.reviewer_type
                or self.reviewing_office_account_id
                or self.bootstrap_actor_identifier
                or self.bootstrap_actor_label
                or self.decided_at
            ):
                raise ValidationError(
                    "A pending review cannot contain reviewer or decision data."
                )

        elif self.reviewer_type == self.ReviewerType.OFFICE_ACCOUNT:
            if (
                not self.reviewing_office_account_id
                or self.bootstrap_actor_identifier
                or self.bootstrap_actor_label
            ):
                raise ValidationError(
                    "An Office Account decision must identify only its "
                    "responsible Office Account."
                )

        elif self.reviewer_type == self.ReviewerType.SYSTEM_SUPERUSER:
            if (
                self.reviewing_office_account_id
                or not self.bootstrap_actor_identifier.strip()
                or not self.bootstrap_actor_label.strip()
            ):
                raise ValidationError(
                    "A bootstrap decision must identify the system "
                    "superuser and must not identify an Office Account."
                )

        else:
            raise ValidationError(
                "A decided review must identify a valid reviewer type."
            )

    def __str__(self):
        return (
            f"{self.person.full_name} — "
            f"{self.get_level_display()} ({self.get_status_display()})"
        )
