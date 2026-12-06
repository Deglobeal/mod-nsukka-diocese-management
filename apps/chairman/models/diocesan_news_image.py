from django.conf import settings
from django.core.validators import FileExtensionValidator
from django.db import models

from apps.chairman.validators import news_image_upload_path, validate_event_image
from apps.chairman.models.diocesan_news_item import DiocesanNewsItem
from apps.verification.storage import private_evidence_storage


class DiocesanNewsImage(models.Model):
    news_item = models.ForeignKey(
        DiocesanNewsItem,
        on_delete=models.CASCADE,
        related_name="images",
    )
    image = models.ImageField(
        upload_to=news_image_upload_path,
        storage=private_evidence_storage,
        validators=[
            FileExtensionValidator(allowed_extensions=("jpg", "jpeg", "png", "webp")),
            validate_event_image,
        ],
        max_length=255,
    )
    caption = models.CharField(max_length=180, blank=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="diocesan_news_images_uploaded",
        null=True,
        blank=True,
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("uploaded_at", "pk")

    def __str__(self):
        return f"Image for {self.news_item}"
