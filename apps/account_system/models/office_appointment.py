import uuid

from django.db import models


class OfficeAppointment(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        ACTIVE = "active", "Active"
        ENDED = "ended", "Ended"
        REVOKED = "revoked", "Revoked"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )
    person = models.ForeignKey(
        "account_system.PersonIdentity",
        on_delete=models.PROTECT,
        related_name="office_appointments",
    )
    office = models.ForeignKey(
        "account_system.OfficeDefinition",
        on_delete=models.PROTECT,
        related_name="appointments",
    )
    organizational_unit = models.ForeignKey(
        "account_system.OrganizationalUnit",
        on_delete=models.PROTECT,
        related_name="office_appointments",
    )
    verification_review = models.ForeignKey(
        "account_system.PersonVerificationReview",
        on_delete=models.PROTECT,
        related_name="eligible_appointments",
        null=True,
        blank=True,
    )
    leadership_authorization = models.ForeignKey(
        "account_system.DiocesanLeadershipAppointmentAuthorization",
        on_delete=models.PROTECT,
        related_name="appointments",
        null=True,
        blank=True,
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )
    appointed_at = models.DateTimeField(
        null=True,
        blank=True,
    )
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField(
        null=True,
        blank=True,
    )
    termination_reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-starts_at"]
        indexes = [
            models.Index(
                fields=["person", "status"],
                name="acct_appt_person_status",
            ),
            models.Index(
                fields=["office", "organizational_unit", "status"],
                name="acct_appt_office_scope",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(ends_at__isnull=True)
                    | models.Q(ends_at__gte=models.F("starts_at"))
                ),
                name="acct_appt_valid_dates",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        verification_review__isnull=False,
                        leadership_authorization__isnull=True,
                    )
                    | models.Q(
                        verification_review__isnull=True,
                        leadership_authorization__isnull=False,
                    )
                ),
                name="acct_appt_one_eligibility_basis",
            ),
        ]

    def __str__(self):
        return (
            f"{self.person.full_name} — "
            f"{self.office.title} ({self.organizational_unit.name})"
        )
