import uuid

from django.core.exceptions import ValidationError
from django.db import models


class RegistrationApplication(models.Model):
    class ApplicantCategory(models.TextChoices):
        GENERAL = "general", "General Member"
        CHAPLAIN = "chaplain", "Chaplain"
        RELIGIOUS = "religious", "Religious"
        SISTERS_ADVISOR_ANIMATOR = (
            "sisters_advisor_animator",
            "Sisters' Advisor/Animator",
        )

    class VerificationRoute(models.TextChoices):
        PARISH_DEANERY_DIOCESE = (
            "parish_deanery_diocese",
            "Parish → Deanery → Diocese",
        )
        DIOCESE_ONLY = "diocese_only", "Direct Diocese"
        BOOTSTRAP_THREE_LEVEL = (
            "bootstrap_three_level",
            "Initial Bootstrap: Parish → Deanery → Diocese",
        )

    DIRECT_DIOCESE_CATEGORIES = {
        ApplicantCategory.CHAPLAIN,
        ApplicantCategory.RELIGIOUS,
        ApplicantCategory.SISTERS_ADVISOR_ANIMATOR,
    }

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )
    person = models.ForeignKey(
        "account_system.PersonIdentity",
        on_delete=models.PROTECT,
        related_name="registration_applications",
    )
    applicant_category = models.CharField(
        max_length=40,
        choices=ApplicantCategory.choices,
        default=ApplicantCategory.GENERAL,
    )
    verification_route = models.CharField(
        max_length=40,
        choices=VerificationRoute.choices,
    )
    submitted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-submitted_at"]

    def clean(self):
        super().clean()

        if not self.person_id:
            return

        if self.applicant_category not in self.ApplicantCategory.values:
            raise ValidationError({
                "applicant_category": "Select a valid applicant category."
            })

        if self.verification_route == self.VerificationRoute.BOOTSTRAP_THREE_LEVEL:
            if self.person.membership_type != self.person.MembershipType.PARISH:
                raise ValidationError({
                    "verification_route": (
                        "The initial bootstrap route requires Parish Membership."
                    )
                })
            return

        if self.verification_route == self.VerificationRoute.DIOCESE_ONLY:
            if (
                self.person.membership_type
                == self.person.MembershipType.DIRECT_DIOCESE
                or self.applicant_category in self.DIRECT_DIOCESE_CATEGORIES
            ):
                return

        elif self.verification_route == self.VerificationRoute.PARISH_DEANERY_DIOCESE:
            if (
                self.person.membership_type == self.person.MembershipType.PARISH
                and self.applicant_category
                not in self.DIRECT_DIOCESE_CATEGORIES
            ):
                return

        raise ValidationError({
            "verification_route": (
                "The selected verification route does not match the person's "
                "membership type and applicant category."
            )
        })

    def __str__(self):
        return (
            f"{self.person.full_name} — "
            f"{self.get_applicant_category_display()} "
            f"({self.get_verification_route_display()})"
        )
