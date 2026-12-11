import uuid

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone


class DiocesanAppointmentDecision(models.Model):
    class Method(models.TextChoices):
        ELECTION = "election", "Election"
        APPOINTMENT = "appointment", "Appointment"
        SELECTION = "selection", "Selection"

    class Outcome(models.TextChoices):
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        WITHDRAWN = "withdrawn", "Withdrawn"
        CANCELLED = "cancelled", "Cancelled"

    class DecisionMakerType(models.TextChoices):
        OFFICE_ACCOUNT = "office_account", "Diocesan Office Account"
        SYSTEM_SUPERUSER = "system_superuser", "System superuser bootstrap"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )
    person = models.ForeignKey(
        "account_system.PersonIdentity",
        on_delete=models.PROTECT,
        related_name="diocesan_appointment_decisions",
    )
    office = models.ForeignKey(
        "account_system.OfficeDefinition",
        on_delete=models.PROTECT,
        related_name="diocesan_appointment_decisions",
    )
    organizational_unit = models.ForeignKey(
        "account_system.OrganizationalUnit",
        on_delete=models.PROTECT,
        related_name="diocesan_appointment_decisions",
    )
    method = models.CharField(
        max_length=20,
        choices=Method.choices,
    )
    outcome = models.CharField(
        max_length=20,
        choices=Outcome.choices,
    )
    decision_maker_type = models.CharField(
        max_length=30,
        choices=DecisionMakerType.choices,
    )
    deciding_office_account = models.ForeignKey(
        "account_system.OfficeAccount",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="diocesan_appointment_decisions",
    )
    bootstrap_actor_identifier = models.CharField(
        max_length=255,
        blank=True,
    )
    bootstrap_actor_label = models.CharField(
        max_length=255,
        blank=True,
    )
    decision_reason = models.TextField()
    supporting_evidence = models.TextField(blank=True)
    remarks = models.TextField(blank=True)
    decided_at = models.DateTimeField(default=timezone.now)
    effective_at = models.DateTimeField(null=True, blank=True)
    appointment = models.OneToOneField(
        "account_system.OfficeAppointment",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="diocesan_decision",
    )
    replaced_appointment = models.ForeignKey(
        "account_system.OfficeAppointment",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="replacement_decisions",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-decided_at", "-created_at"]
        indexes = [
            models.Index(
                fields=["office", "organizational_unit", "outcome"],
                name="acct_decision_office_scope",
            ),
            models.Index(
                fields=["person", "decided_at"],
                name="acct_decision_person_date",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(
                        decision_maker_type="office_account",
                        deciding_office_account__isnull=False,
                        bootstrap_actor_identifier="",
                        bootstrap_actor_label="",
                    )
                    | Q(
                        decision_maker_type="system_superuser",
                        deciding_office_account__isnull=True,
                        bootstrap_actor_identifier__gt="",
                        bootstrap_actor_label__gt="",
                    )
                ),
                name="acct_decision_actor_consistent",
            ),
            models.CheckConstraint(
                condition=(
                    Q(outcome="approved")
                    | Q(appointment__isnull=True)
                ),
                name="acct_decision_only_approved_appoints",
            ),
        ]

    def clean(self):
        errors = {}

        if not (self.decision_reason or "").strip():
            errors["decision_reason"] = (
                "A reason for the Diocesan appointment decision is required."
            )

        if self.outcome == self.Outcome.APPROVED and not self.effective_at:
            errors["effective_at"] = (
                "An approved appointment decision requires an effective date."
            )

        if self.outcome != self.Outcome.APPROVED and self.effective_at:
            errors["effective_at"] = (
                "Only an approved appointment decision may have an effective date."
            )

        if self.method in (self.Method.ELECTION, self.Method.SELECTION):
            if not (self.supporting_evidence or "").strip():
                errors["supporting_evidence"] = (
                    "Provide the election or selection result and supporting "
                    "record details."
                )

        if (
            self.appointment_id
            and self.outcome != self.Outcome.APPROVED
        ):
            errors["appointment"] = (
                "Only an approved Diocesan decision may be linked to an appointment."
            )

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return (
            f"{self.get_outcome_display()} — "
            f"{self.person.full_name} — {self.office.title} "
            f"({self.organizational_unit.name})"
        )
