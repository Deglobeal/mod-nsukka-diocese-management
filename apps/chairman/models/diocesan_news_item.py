import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django.db import models
from django.db.models import Q

from apps.chairman.validators import news_cover_upload_path, validate_event_image
from apps.organizations.models import Diocese
from apps.verification.storage import private_evidence_storage


class DiocesanNewsItem(models.Model):
    class ContentType(models.TextChoices):
        NEWS = "news", "News"
        ANNOUNCEMENT = "announcement", "Official Notice"

    class Category(models.TextChoices):
        OFFICIAL_NOTICE = "official_notice", "Official Notices"
        DIRECTIVE = "directive", "Directives"
        BULLETIN = "bulletin", "Bulletins"
        ADMINISTRATIVE_NEWS = "administrative_news", "Administrative News"
        MEMBERSHIP_UPDATE = "membership_updates", "Membership Updates"
        EVENTS = "events", "Events"
        REPORT = "reports", "Reports"
        ACHIEVEMENT = "achievements", "Achievements"
        URGENT = "urgent_announcements", "Urgent Announcements"
        OTHER = "other", "Other"

    class Visibility(models.TextChoices):
        PUBLIC = "public", "Public"
        INTERNAL = "internal", "Internal"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SCHEDULED = "scheduled", "Scheduled"
        PUBLISHED = "published", "Published"
        UNPUBLISHED = "unpublished", "Unpublished"
        ARCHIVED = "archived", "Archived"

    diocese = models.ForeignKey(
        Diocese,
        on_delete=models.PROTECT,
        related_name="news_items",
    )
    title = models.CharField(max_length=220)
    slug = models.SlugField(max_length=180, unique=True)
    content_type = models.CharField(max_length=16, choices=ContentType.choices)
    category = models.CharField(max_length=32, choices=Category.choices)
    summary = models.CharField(max_length=500)
    body = models.TextField()
    organizing_department = models.CharField(max_length=180, blank=True)
    visibility = models.CharField(
        max_length=12,
        choices=Visibility.choices,
        default=Visibility.INTERNAL,
    )

    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
    )
    scheduled_publish_at = models.DateTimeField(null=True, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)
    published_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="diocesan_news_published",
        null=True,
        blank=True,
    )
    expires_at = models.DateTimeField(null=True, blank=True)
    is_featured = models.BooleanField(default=False)
    is_urgent = models.BooleanField(default=False)

    cover_image = models.ImageField(
        upload_to=news_cover_upload_path,
        storage=private_evidence_storage,
        validators=[
            FileExtensionValidator(allowed_extensions=("jpg", "jpeg", "png", "webp")),
            validate_event_image,
        ],
        blank=True,
        max_length=255,
    )
    linked_event = models.ForeignKey(
        "chairman.DiocesanEvent",
        on_delete=models.SET_NULL,
        related_name="news_items",
        null=True,
        blank=True,
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="diocesan_news_created",
        null=True,
        blank=True,
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="diocesan_news_updated",
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-published_at", "-pk")
        indexes = [
            models.Index(
                fields=("diocese", "visibility", "status", "-published_at"),
                name="news_public_feed_idx",
            ),
            models.Index(
                fields=("status", "scheduled_publish_at"),
                name="news_schedule_lookup_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(expires_at__isnull=True)
                    | Q(published_at__isnull=True)
                    | Q(expires_at__gt=models.F("published_at"))
                ),
                name="news_expiry_after_publish",
            ),
        ]

    def clean(self):
        super().clean()
        errors = {}
        if self.status == self.Status.SCHEDULED and not self.scheduled_publish_at:
            errors["scheduled_publish_at"] = (
                "Scheduled content needs a publication date and time."
            )
        if self.status == self.Status.PUBLISHED and not self.published_at:
            errors["published_at"] = "Published content needs a publication timestamp."
        if (
            self.published_at
            and self.expires_at
            and self.expires_at <= self.published_at
        ):
            errors["expires_at"] = "Expiry must be after publication."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return self.title

    @staticmethod
    def new_slug(title):
        from django.utils.text import slugify
        return f"{slugify(title)[:160].strip('-') or 'update'}-{uuid.uuid4().hex[:12]}"
