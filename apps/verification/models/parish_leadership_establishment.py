from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q


class ParishLeadershipEstablishment(models.Model):
    class Status(models.TextChoices):
        AWAITING_DIOCESE = "awaiting_diocese", "Awaiting Diocese final decision"
        READY_FOR_APPOINTMENT = "ready_for_appointment", "Ready for appointment"
        APPOINTED = "appointed", "Parish Commander appointed"
        REJECTED = "rejected", "Membership application rejected"

    application = models.OneToOneField(
        "verification.MembershipApplication",
        on_delete=models.PROTECT,
        related_name="parish_leadership_establishment",
    )
    parish = models.ForeignKey(
        "organizations.Parish",
        on_delete=models.PROTECT,
        related_name="leadership_establishments",
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="parish_leadership_establishments",
    )
    reason = models.TextField()
    bypassed_stages = models.JSONField(default=list)
    status = models.CharField(
        max_length=30,
        choices=Status.choices,
        default=Status.AWAITING_DIOCESE,
    )
    appointment = models.ForeignKey(
        "accounts.OfficeAssignment",
        on_delete=models.PROTECT,
        related_name="parish_leadership_establishments",
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    appointed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at", "-pk")
        constraints = [
            models.UniqueConstraint(
                fields=("parish",),
                condition=Q(
                    status__in=("awaiting_diocese", "ready_for_appointment")
                ),
                name="uniq_pending_parish_leadership_establishment",
            ),
        ]

    def clean(self):
        super().clean()
        errors = {}
        if self.application_id and self.parish_id:
            if self.application.parish_id != self.parish_id:
                errors["parish"] = (
                    "The establishment Parish must match the application Parish."
                )
        if self.appointment_id:
            if (
                self.appointment.role
                != self.appointment.Role.PARISH_ADMIN
                or self.appointment.parish_id != self.parish_id
            ):
                errors["appointment"] = (
                    "The appointment must be a Parish Commander assignment "
                    "for this Parish."
                )
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)
