from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class AttendanceEventType(models.Model):
    name = models.CharField(max_length=100)
    slug = models.SlugField(max_length=110)
    description = models.CharField(max_length=300, blank=True, default="")
    diocese = models.ForeignKey(
        "organizations.Diocese", null=True, blank=True,
        on_delete=models.CASCADE, related_name="attendance_event_types",
    )
    supports_camping = models.BooleanField(default=False)
    is_system = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="attendance_event_types_created",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("name",)
        constraints = [
            models.UniqueConstraint(fields=("diocese", "slug"), name="attendance_type_diocese_slug_uniq"),
            models.UniqueConstraint(fields=("slug",), condition=models.Q(diocese__isnull=True), name="attendance_system_type_slug_uniq"),
        ]

    def clean(self):
        super().clean()
        if self.is_system and self.diocese_id:
            raise ValidationError({"diocese": "System event types are shared across dioceses."})
        if not self.is_system and not self.diocese_id:
            raise ValidationError({"diocese": "Custom event types must belong to a diocese."})

    def __str__(self):
        return self.name
