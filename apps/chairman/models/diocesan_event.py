from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django.db import models
from django.db.models import F, Q

from apps.chairman.validators import (
    event_poster_upload_path,
    validate_event_image,
)
from apps.organizations.models import Diocese
from apps.verification.storage import private_evidence_storage


class DiocesanEvent(models.Model):
    class Category(models.TextChoices):
        FORMATION = "formation", "Formation"
        SPIRITUAL = "spiritual", "Spiritual"
        SERVICE = "service", "Service"
        GOVERNANCE = "governance", "Governance"
        CELEBRATION = "celebration", "Celebration"
        FUNDRAISING = "fundraising", "Fundraising"
        OTHER = "other", "Other"

    class Visibility(models.TextChoices):
        PUBLIC = "public", "Public"
        INTERNAL = "internal", "Internal"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SCHEDULED = "scheduled", "Scheduled"
        PUBLISHED = "published", "Published"
        UNPUBLISHED = "unpublished", "Unpublished"
        CANCELLED = "cancelled", "Cancelled"
        COMPLETED = "completed", "Completed"

    diocese = models.ForeignKey(
        Diocese,
        on_delete=models.PROTECT,
        related_name="official_events",
    )
    title = models.CharField(max_length=220)
    slug = models.SlugField(max_length=180, unique=True)
    category = models.CharField(max_length=24, choices=Category.choices)
    short_description = models.CharField(max_length=400)
    description = models.TextField()
    organizing_department = models.CharField(max_length=180, blank=True)
    visibility = models.CharField(
        max_length=12,
        choices=Visibility.choices,
        default=Visibility.INTERNAL,
    )

    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    scheduled_publish_at = models.DateTimeField(null=True, blank=True)

    venue_name = models.CharField(max_length=180, blank=True)
    venue_address = models.CharField(max_length=300, blank=True)
    directions = models.TextField(blank=True)

    poster = models.ImageField(
        upload_to=event_poster_upload_path,
        storage=private_evidence_storage,
        validators=[
            FileExtensionValidator(
                allowed_extensions=("jpg", "jpeg", "png", "webp"),
            ),
            validate_event_image,
        ],
        blank=True,
        max_length=255,
    )

    show_in_news_feed = models.BooleanField(
        default=True,
        help_text="Include this public event in the News & Announcements feed.",
    )
    registration_required = models.BooleanField(default=False)
    registration_url = models.URLField(max_length=500, blank=True)
    registration_deadline = models.DateTimeField(null=True, blank=True)
    contact_email = models.EmailField(blank=True)
    contact_phone = models.CharField(max_length=40, blank=True)

    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.DRAFT,
    )
    published_at = models.DateTimeField(null=True, blank=True)
    published_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="diocesan_events_published",
        null=True,
        blank=True,
    )
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancellation_reason = models.CharField(max_length=500, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="diocesan_events_created",
        null=True,
        blank=True,
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="diocesan_events_updated",
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["starts_at", "pk"]
        indexes = [
            models.Index(
                fields=["diocese", "visibility", "status", "starts_at"],
                name="event_public_status_start_idx",
            ),
            models.Index(
                fields=["status", "scheduled_publish_at"],
                name="event_schedule_lookup_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(ends_at__gt=F("starts_at")),
                name="event_end_after_start",
            ),
            models.CheckConstraint(
                condition=(
                    Q(registration_deadline__isnull=True)
                    | Q(registration_deadline__lte=F("starts_at"))
                ),
                name="event_registration_deadline_before_start",
            ),
        ]

    def clean(self):
        super().clean()
        errors = {}
        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at:
            errors["ends_at"] = "The event end must be after its start."
        if (
            self.starts_at
            and self.registration_deadline
            and self.registration_deadline > self.starts_at
        ):
            errors["registration_deadline"] = (
                "The registration deadline must not be after the event starts."
            )
        if self.registration_required and not self.registration_url:
            errors["registration_url"] = (
                "Provide the registration link when registration is required."
            )
        if (
            self.status in {self.Status.SCHEDULED, self.Status.PUBLISHED}
            and self.visibility != self.Visibility.PUBLIC
        ):
            errors["visibility"] = (
                "Only publicly visible events can be scheduled or published."
            )
        if (
            self.status == self.Status.SCHEDULED
            and self.scheduled_publish_at is None
        ):
            errors["scheduled_publish_at"] = (
                "A scheduled event needs a publication date and time."
            )
        if (
            self.status == self.Status.SCHEDULED
            and self.scheduled_publish_at
            and self.ends_at
            and self.scheduled_publish_at >= self.ends_at
        ):
            errors["scheduled_publish_at"] = (
                "The event must still be in progress when it is published."
            )
        if self.status == self.Status.PUBLISHED and self.published_at is None:
            errors["published_at"] = (
                "A published event needs a publication timestamp."
            )
        if self.status == self.Status.CANCELLED and self.cancelled_at is None:
            errors["cancelled_at"] = (
                "A cancelled event needs a cancellation timestamp."
            )
        if self.status == self.Status.COMPLETED and self.completed_at is None:
            errors["completed_at"] = (
                "A completed event needs a completion timestamp."
            )
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return self.title
