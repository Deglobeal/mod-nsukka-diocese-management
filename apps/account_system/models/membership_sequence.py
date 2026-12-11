from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q


class MembershipSequence(models.Model):
    """Controls permanent membership numbering for a Parish or Diocese."""

    parish = models.OneToOneField(
        "account_system.OrganizationalUnit",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="membership_sequence",
        limit_choices_to={"unit_type": "parish"},
    )
    diocese = models.OneToOneField(
        "account_system.OrganizationalUnit",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="direct_membership_sequence",
        limit_choices_to={"unit_type": "diocese"},
    )
    next_number = models.PositiveIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Membership sequence"
        verbose_name_plural = "Membership sequences"
        constraints = [
            models.CheckConstraint(
                condition=Q(next_number__gte=1),
                name="acct_membership_seq_positive",
            ),
            models.CheckConstraint(
                condition=(
                    Q(parish__isnull=False, diocese__isnull=True)
                    | Q(parish__isnull=True, diocese__isnull=False)
                ),
                name="acct_membership_seq_one_scope",
            ),
        ]

    def clean(self):
        super().clean()

        if self.parish_id and self.parish.unit_type != "parish":
            raise ValidationError({
                "parish": "A Parish membership sequence must reference a Parish."
            })

        if self.diocese_id and self.diocese.unit_type != "diocese":
            raise ValidationError({
                "diocese": "A Direct Diocese sequence must reference a Diocese."
            })

    def __str__(self):
        scope = self.parish or self.diocese
        return f"{scope} — next ID number {self.next_number}"
