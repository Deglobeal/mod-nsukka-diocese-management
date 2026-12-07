from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone
import uuid


class MembershipCardQuerySet(models.QuerySet):
    _protected_update_fields = {
        "member", "member_id", "official_membership_id", "uniform_id",
        "issued_by", "issued_by_id", "issued_at", "expires_at",
        "card_number", "status", "verification_token", "replaces_card",
        "replaces_card_id",
    }

    def update(self, **kwargs):
        protected = self._protected_update_fields.intersection(kwargs)
        if protected:
            raise ValidationError(
                "Membership card records must be changed through the authorized lifecycle service."
            )
        return super().update(**kwargs)

    def delete(self):
        raise ValidationError("Membership card history cannot be deleted.")

    def bulk_create(self, objs, *args, **kwargs):
        raise ValidationError(
            "Membership cards must be issued through the authorized issuance service."
        )


class MembershipCard(models.Model):
    """
    A record for one physical card issuance. Replacement records preserve
    the previous card history and use a fresh, revocable QR credential.
    """

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        SUSPENDED = "suspended", "Suspended"
        LOST = "lost", "Lost"
        STOLEN = "stolen", "Stolen"
        EXPIRED = "expired", "Expired"
        REVOKED = "revoked", "Revoked"
        SUPERSEDED = "superseded", "Superseded"

    member = models.ForeignKey(
        "members.Member",
        on_delete=models.PROTECT,
        related_name="membership_cards",
    )
    official_membership_id = models.CharField(
        max_length=80,
        help_text=(
            "Official identifier assigned according to the approved "
            "national numbering rules."
        ),
    )
    uniform_id = models.CharField(
        max_length=8,
        help_text="Short, system-generated ID for uniform-name-tag lookup.",
    )
    issued_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="issued_membership_cards",
    )
    issued_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    card_number = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.ACTIVE,
    )
    verification_token = models.UUIDField(
        default=uuid.uuid4,
        unique=True,
        editable=False,
    )
    replaces_card = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="replacement_cards",
    )
    objects = MembershipCardQuerySet.as_manager()

    class Meta:
        ordering = ["official_membership_id"]
        verbose_name = "Issued Membership Card"
        verbose_name_plural = "Issued Membership Cards"
        constraints = [
            models.UniqueConstraint(
                fields=("member",),
                condition=models.Q(status="active"),
                name="uniq_active_membership_card_per_member",
            ),
        ]

    def clean(self):
        super().clean()

        if self.official_membership_id:
            self.official_membership_id = (
                self.official_membership_id.strip()
            )

        if self.uniform_id:
            self.uniform_id = self.uniform_id.strip().upper()

        if not self.official_membership_id:
            raise ValidationError({
                "official_membership_id": (
                    "An official membership ID is required."
                )
            })

        if not self.uniform_id:
            raise ValidationError({
                "uniform_id": "A uniform lookup ID is required."
            })

    def save(self, *args, **kwargs):
        if self.verification_token is None:
            self.verification_token = uuid.uuid4()
        if not self._state.adding and self.pk:
            previous = type(self).objects.filter(pk=self.pk).first()
            if previous is not None:
                immutable_fields = (
                    "member_id",
                    "official_membership_id",
                    "uniform_id",
                    "issued_by_id",
                    "issued_at",
                    "expires_at",
                    "card_number",
                    "verification_token",
                    "replaces_card_id",
                )
                if any(
                    getattr(self, field) != getattr(previous, field)
                    for field in immutable_fields
                ):
                    raise ValidationError(
                        "Issued card identity and issuance details are immutable; issue a replacement card."
                    )
                terminal_statuses = {
                    self.Status.LOST,
                    self.Status.STOLEN,
                    self.Status.REVOKED,
                    self.Status.SUPERSEDED,
                }
                if previous.status in terminal_statuses and self.status != previous.status:
                    raise ValidationError(
                        "Lost, stolen, revoked, and superseded cards are terminal and cannot be changed."
                    )
                if (
                    self.status != previous.status
                    and not getattr(self, "_lifecycle_transition_authorized", False)
                ):
                    raise ValidationError(
                        "Card status can only be changed through the authorized lifecycle service."
                    )
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Membership card history cannot be deleted.")

    def __str__(self):
        return (
            f"{self.official_membership_id} — "
            f"{self.member.full_name}"
        )

    @property
    def identity_changed(self):
        from apps.identity_cards.services.official_identity import resolve_card_identity

        return not resolve_card_identity(self).identity_is_current

    @property
    def effective_status(self):
        if self.status == self.Status.ACTIVE and self.expires_at and self.expires_at <= timezone.now():
            return self.Status.EXPIRED
        return self.status

    @property
    def expiry_date_passed(self):
        return bool(self.expires_at and self.expires_at <= timezone.now())

    @property
    def is_valid_credential(self):
        return self.effective_status == self.Status.ACTIVE
