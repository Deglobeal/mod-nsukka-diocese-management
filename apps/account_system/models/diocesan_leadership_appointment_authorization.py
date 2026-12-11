import uuid

from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from apps.account_system.models.organizational_unit import (
    OrganizationalUnit,
)
from apps.account_system.models.office_definition import OfficeDefinition
from apps.account_system.models.office_appointment import OfficeAppointment


OfficeLevel = OfficeDefinition.OrganizationalLevel
UnitType = OrganizationalUnit.UnitType


class DiocesanLeadershipAppointmentAuthorization(models.Model):
    class Reason(models.TextChoices):
        INITIAL_ESTABLISHMENT = (
            "initial_establishment",
            "Initial establishment",
        )
        VACANCY = "vacancy", "Vacancy"
        REPLACEMENT = "replacement", "Replacement"

    class IncumbentUnavailabilityReason(models.TextChoices):
        RESIGNATION = "resignation", "Resignation or voluntary withdrawal"
        DEATH = "death", "Death"
        INCAPACITY = "incapacity", "Medical or other incapacity"
        REMOVAL = "removal", "Removal or disciplinary decision"
        OTHER = "other", "Other exceptional circumstances"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )
    person = models.ForeignKey(
        "account_system.PersonIdentity",
        on_delete=models.PROTECT,
        related_name="diocesan_leadership_authorizations",
    )
    office = models.ForeignKey(
        "account_system.OfficeDefinition",
        on_delete=models.PROTECT,
        related_name="leadership_authorizations",
    )
    organizational_unit = models.ForeignKey(
        "account_system.OrganizationalUnit",
        on_delete=models.PROTECT,
        related_name="leadership_authorizations",
    )
    authorizing_office_account = models.ForeignKey(
        "account_system.OfficeAccount",
        on_delete=models.PROTECT,
        related_name="leadership_authorizations",
    )
    reason = models.CharField(
        max_length=30,
        choices=Reason.choices,
    )
    replaced_appointment = models.ForeignKey(
        "account_system.OfficeAppointment",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="replacement_authorizations",
    )
    incumbent_unavailability_reason = models.CharField(
        max_length=30,
        choices=IncumbentUnavailabilityReason.choices,
        blank=True,
    )
    incumbent_unavailability_details = models.TextField(blank=True)
    remarks = models.TextField(blank=True)
    decided_at = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-decided_at", "-created_at"]
        indexes = [
            models.Index(
                fields=["office", "organizational_unit", "reason"],
                name="acct_lead_auth_scope",
            ),
            models.Index(
                fields=["person", "decided_at"],
                name="acct_lead_auth_person",
            ),
        ]

    def clean(self):
        errors = {}

        allowed_offices = {
            "parish-commander": (
                OfficeLevel.PARISH,
                UnitType.PARISH,
            ),
            "deanery-commander": (
                OfficeLevel.DEANERY,
                UnitType.DEANERY,
            ),
        }

        if self.office_id and self.organizational_unit_id:
            expected = allowed_offices.get(self.office.code)

            if expected is None:
                errors["office"] = (
                    "This authorization is restricted to Parish Commander "
                    "and Deanery Commander appointments."
                )
            else:
                expected_level, expected_unit_type = expected

                if self.office.organizational_level != expected_level:
                    errors["office"] = (
                        "The Commander office has an invalid organizational "
                        "level."
                    )

                if self.organizational_unit.unit_type != expected_unit_type:
                    errors["organizational_unit"] = (
                        "The target unit does not match the Commander office."
                    )

        if self.person_id and self.organizational_unit_id:
            person_diocese = self.person.registered_diocese_unit
            target = self.organizational_unit

            if target.unit_type == UnitType.DIOCESE:
                target_diocese = target
            elif target.unit_type in (
                UnitType.DEANERY,
                UnitType.PARISH,
            ):
                target_diocese = target.parent
                if (
                    target_diocese
                    and target_diocese.unit_type == UnitType.DEANERY
                ):
                    target_diocese = target_diocese.parent
            else:
                target_diocese = None

            if (
                not person_diocese
                or not target_diocese
                or person_diocese.pk != target_diocese.pk
            ):
                errors["person"] = (
                    "The candidate and target leadership position must "
                    "belong to the same Diocese."
                )

        if self.reason in (
            self.Reason.INITIAL_ESTABLISHMENT,
            self.Reason.VACANCY,
        ):
            if self.replaced_appointment_id:
                errors["replaced_appointment"] = (
                    "Only a replacement authorization may reference an "
                    "outgoing appointment."
                )

        elif self.reason == self.Reason.REPLACEMENT:
            if not self.incumbent_unavailability_reason:
                errors["incumbent_unavailability_reason"] = (
                    "Select why the incumbent Commander cannot continue."
                )

            if not self.incumbent_unavailability_details.strip():
                errors["incumbent_unavailability_details"] = (
                    "Provide details supporting the incumbent's "
                    "unavailability."
                )

            if not self.replaced_appointment_id:
                errors["replaced_appointment"] = (
                    "A replacement authorization must identify the "
                    "incumbent appointment being replaced."
                )
            elif (
                self.office_id
                and self.organizational_unit_id
            ):
                outgoing = self.replaced_appointment

                if (
                    outgoing.office_id != self.office_id
                    or outgoing.organizational_unit_id
                    != self.organizational_unit_id
                    or outgoing.status
                    != OfficeAppointment.Status.ACTIVE
                ):
                    errors["replaced_appointment"] = (
                        "The outgoing appointment must be the active "
                        "incumbent for this exact office and unit."
                    )

        if self.reason != self.Reason.REPLACEMENT:
            if self.incumbent_unavailability_reason:
                errors["incumbent_unavailability_reason"] = (
                    "Unavailability grounds apply only to replacements."
                )
            if self.incumbent_unavailability_details.strip():
                errors["incumbent_unavailability_details"] = (
                    "Unavailability details apply only to replacements."
                )

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return (
            f"{self.office.title} authorization for "
            f"{self.person.full_name} ({self.organizational_unit.name})"
        )
