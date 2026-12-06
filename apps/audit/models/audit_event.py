from django.conf import settings
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.db import models


class AuditEventQuerySet(models.QuerySet):
    """Prevent ordinary ORM operations from changing audit history."""

    def update(self, **kwargs):
        raise ValidationError("Audit events cannot be updated.")

    def delete(self):
        raise ValidationError("Audit events cannot be deleted.")

    def bulk_update(self, objs, fields, batch_size=None):
        raise ValidationError("Audit events cannot be updated.")


class AuditEvent(models.Model):
    class Action(models.TextChoices):
        MEMBERSHIP_REVIEW_RECORDED = (
            "membership.review_recorded",
            "Membership review recorded",
        )
        APPLICATION_CORRECTIONS_RESUBMITTED = (
            "membership.corrections_resubmitted",
            "Membership application corrections resubmitted",
        )
        SUPERUSER_APPLICATION_DECISION = (
            "membership.superuser_decision",
            "Superuser membership application decision",
        )
        DEANERY_CHAIRMAN_APPOINTED = (
            "office.deanery_chairman_appointed",
            "Deanery Chairman appointed",
        )
        DEANERY_CHAIRMAN_REPLACED = (
            "office.deanery_chairman_replaced",
            "Deanery Chairman appointment replaced",
        )
        PARISH_LEADERSHIP_ESTABLISHMENT_STARTED = (
            "office.parish_leadership_establishment_started",
            "First Parish leadership establishment started",
        )
        PARISH_CHAIRMAN_APPOINTED = (
            "office.parish_chairman_appointed",
            "Parish Chairman appointed",
        )
        OFFICIAL_IDENTITY_ACTIVATED = (
            "identity.office_activated",
            "Office identity activated",
        )
        OFFICIAL_IDENTITY_RESTORED = (
            "identity.personal_restored",
            "Permanent personal identity restored",
        )
        ACCOUNT_RECOVERY_REQUESTED = ("account.recovery_requested", "Account recovery requested")
        ACCOUNT_PASSWORD_RESET = ("account.password_reset", "Account password reset")
        ACCOUNT_USERNAME_CHANGED = ("account.username_changed", "Account username changed")
        ACCOUNT_EMAIL_RECOVERY_AUTHORIZED = ("account.email_recovery_authorized", "Account email recovery authorized")
        ACCOUNT_EMAIL_RECOVERY_REJECTED = ("account.email_recovery_rejected", "Account email recovery rejected")
        ACCOUNT_SETUP_ACTIVATED = ("account.setup_activated", "Chairman account setup activated")
        DIOCESAN_EVENT_CREATED = ("event.created", "Diocesan event created")
        DIOCESAN_EVENT_UPDATED = ("event.updated", "Diocesan event updated")
        DIOCESAN_EVENT_POSTER_UPDATED = ("event.poster_updated", "Diocesan event poster updated")
        DIOCESAN_EVENT_GALLERY_UPDATED = ("event.gallery_updated", "Diocesan event gallery updated")
        DIOCESAN_EVENT_SCHEDULED = ("event.scheduled", "Diocesan event scheduled")
        DIOCESAN_EVENT_PUBLISHED = ("event.published", "Diocesan event published")
        DIOCESAN_EVENT_UNPUBLISHED = ("event.unpublished", "Diocesan event unpublished")
        DIOCESAN_EVENT_CANCELLED = ("event.cancelled", "Diocesan event cancelled")
        DIOCESAN_EVENT_COMPLETED = ("event.completed", "Diocesan event completed")
        DIOCESAN_NEWS_CREATED = ("news.created", "Diocesan news or announcement created")
        DIOCESAN_NEWS_UPDATED = ("news.updated", "Diocesan news or announcement updated")
        DIOCESAN_NEWS_SCHEDULED = ("news.scheduled", "Diocesan news or announcement scheduled")
        DIOCESAN_NEWS_PUBLISHED = ("news.published", "Diocesan news or announcement published")
        DIOCESAN_NEWS_UNPUBLISHED = ("news.unpublished", "Diocesan news or announcement unpublished")
        DIOCESAN_NEWS_ARCHIVED = ("news.archived", "Diocesan news or announcement archived")
        DIOCESAN_NEWS_EVENT_LINKED = ("news.event_linked", "Event linked to diocesan news or announcement")
        DIOCESAN_NEWS_MEDIA_UPDATED = ("news.media_updated", "Diocesan news media updated")

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="audit_events",
        null=True,
        blank=True,
    )
    actor_name_snapshot = models.CharField(
        max_length=255,
        blank=True,
        default="",
    )

    action = models.CharField(
        max_length=100,
        choices=Action.choices,
    )

    content_type = models.ForeignKey(
        ContentType,
        on_delete=models.PROTECT,
        related_name="audit_events",
    )
    object_id = models.PositiveBigIntegerField()

    diocese = models.ForeignKey(
        "organizations.Diocese",
        on_delete=models.PROTECT,
        related_name="audit_events",
    )
    deanery = models.ForeignKey(
        "organizations.Deanery",
        on_delete=models.PROTECT,
        related_name="audit_events",
        null=True,
        blank=True,
    )
    parish = models.ForeignKey(
        "organizations.Parish",
        on_delete=models.PROTECT,
        related_name="audit_events",
        null=True,
        blank=True,
    )

    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = AuditEventQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at", "-pk"]
        verbose_name = "Audit Event"
        verbose_name_plural = "Audit Events"
        indexes = [
            models.Index(
                fields=["diocese", "-created_at"],
                name="audit_diocese_created_idx",
            ),
            models.Index(
                fields=["actor", "-created_at"],
                name="audit_actor_created_idx",
            ),
        ]

    def clean(self):
        super().clean()

        if self.parish_id:
            if self.parish.deanery_id != self.deanery_id:
                raise ValidationError({
                    "parish": "The parish must belong to the selected deanery."
                })

        if self.deanery_id:
            if self.deanery.diocese_id != self.diocese_id:
                raise ValidationError({
                    "deanery": "The deanery must belong to the selected diocese."
                })

    def save(self, *args, **kwargs):
        if self.pk and type(self).objects.filter(pk=self.pk).exists():
            raise ValidationError("Audit events cannot be updated.")

        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Audit events cannot be deleted.")

    def __str__(self):
        return f"{self.action} — {self.created_at:%Y-%m-%d %H:%M:%S}"
