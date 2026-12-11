import uuid

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q


class PersonIdentity(models.Model):
    class MembershipType(models.TextChoices):
        PARISH = "parish", "Parish Membership"
        DIRECT_DIOCESE = "direct_diocese", "Direct Diocese Membership"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )
    first_name = models.CharField(max_length=100)
    middle_name = models.CharField(max_length=100, blank=True)
    last_name = models.CharField(max_length=100)
    membership_type = models.CharField(
        max_length=20,
        choices=MembershipType.choices,
        default=MembershipType.PARISH,
    )
    registered_parish = models.ForeignKey(
        "account_system.OrganizationalUnit",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="registered_persons",
        limit_choices_to={"unit_type": "parish"},
    )
    registered_diocese = models.ForeignKey(
        "account_system.OrganizationalUnit",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="directly_registered_persons",
        limit_choices_to={"unit_type": "diocese"},
    )
    email = models.EmailField(blank=True)
    phone_number = models.CharField(max_length=30, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["last_name", "first_name", "middle_name"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(
                        membership_type="parish",
                        registered_parish__isnull=False,
                        registered_diocese__isnull=True,
                    )
                    | Q(
                        membership_type="direct_diocese",
                        registered_parish__isnull=True,
                        registered_diocese__isnull=False,
                    )
                ),
                name="acct_person_membership_scope_ck",
            ),
        ]

    def clean(self):
        super().clean()

        if self.membership_type == self.MembershipType.PARISH:
            if not self.registered_parish_id or self.registered_diocese_id:
                raise ValidationError(
                    "Parish Membership requires exactly one Parish and no "
                    "direct Diocese registration."
                )

            parish = self.registered_parish
            if parish.unit_type != "parish":
                raise ValidationError({
                    "registered_parish": "A member must be registered under a Parish."
                })

            deanery = parish.parent
            if not deanery or deanery.unit_type != "deanery":
                raise ValidationError({
                    "registered_parish": (
                        "The Parish must belong directly to a Deanery."
                    )
                })

            diocese = deanery.parent
            if not diocese or diocese.unit_type != "diocese":
                raise ValidationError({
                    "registered_parish": (
                        "The Parish's Deanery must belong directly to a Diocese."
                    )
                })

        elif self.membership_type == self.MembershipType.DIRECT_DIOCESE:
            if not self.registered_diocese_id or self.registered_parish_id:
                raise ValidationError(
                    "Direct Diocese Membership requires exactly one Diocese "
                    "and no Parish registration."
                )

            if self.registered_diocese.unit_type != "diocese":
                raise ValidationError({
                    "registered_diocese": (
                        "Direct registration must reference a Diocese."
                    )
                })

        else:
            raise ValidationError({
                "membership_type": "Select a valid membership type."
            })

    @property
    def full_name(self):
        return " ".join(
            part
            for part in (self.first_name, self.middle_name, self.last_name)
            if part
        )

    @property
    def registered_diocese_unit(self):
        if self.membership_type == self.MembershipType.DIRECT_DIOCESE:
            return self.registered_diocese

        if self.registered_parish_id:
            deanery = self.registered_parish.parent
            return deanery.parent if deanery else None

        return None

    def __str__(self):
        return self.full_name
