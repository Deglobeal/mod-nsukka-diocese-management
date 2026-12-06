from django.core.exceptions import ValidationError
from django.conf import settings
from django.db import models


class RollCallCheckpoint(models.Model):
    class Kind(models.TextChoices):
        MORNING = "morning", "Morning roll call"
        NIGHT = "night", "Night roll call"
        ACTIVITY = "activity", "Training or activity"
        CUSTOM = "custom", "Additional checkpoint"

    event = models.ForeignKey("attendance.AttendanceEvent", on_delete=models.CASCADE, related_name="roll_calls")
    session = models.ForeignKey("attendance.AttendanceSession", null=True, blank=True, on_delete=models.SET_NULL, related_name="roll_calls")
    name = models.CharField(max_length=140)
    kind = models.CharField(max_length=12, choices=Kind.choices, default=Kind.CUSTOM)
    scheduled_at = models.DateTimeField()
    opened_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    opened_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="camp_roll_calls_opened")
    closed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="camp_roll_calls_closed")

    class Meta:
        ordering = ("scheduled_at",)

    def clean(self):
        super().clean()
        if self.event_id and not self.event.is_camping:
            raise ValidationError("Roll-call checkpoints are available only for camping events.")
        if self.session_id and self.event_id and self.session.event_id != self.event_id:
            raise ValidationError({"session": "The session must belong to this event."})
