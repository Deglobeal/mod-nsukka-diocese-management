from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q
from django.conf import settings
from django.core.validators import MaxValueValidator


class AttendanceSession(models.Model):
    class WindowStatus(models.TextChoices):
        NOT_OPENED = "not_opened", "Not opened"
        OPEN = "open", "Open"
        CLOSED = "closed", "Closed"

    event = models.ForeignKey("attendance.AttendanceEvent", on_delete=models.CASCADE, related_name="sessions")
    name = models.CharField(max_length=160)
    description = models.CharField(max_length=400, blank=True, default="")
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    late_after_minutes = models.PositiveSmallIntegerField(default=0, validators=[MaxValueValidator(1440)], help_text="Minutes after this session's announced start before check-ins are marked late.")
    check_in_window_status = models.CharField(max_length=12, choices=WindowStatus.choices, default=WindowStatus.NOT_OPENED)
    check_in_opened_at = models.DateTimeField(null=True, blank=True)
    check_in_opened_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="attendance_session_checkin_windows_opened")
    check_in_closed_at = models.DateTimeField(null=True, blank=True)
    check_in_closed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="attendance_session_checkin_windows_closed")
    check_in_window_reason = models.CharField(max_length=500, blank=True, default="")
    check_out_window_status = models.CharField(max_length=12, choices=WindowStatus.choices, default=WindowStatus.NOT_OPENED)
    check_out_opened_at = models.DateTimeField(null=True, blank=True)
    check_out_opened_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="attendance_session_checkout_windows_opened")
    check_out_closed_at = models.DateTimeField(null=True, blank=True)
    check_out_closed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="attendance_session_checkout_windows_closed")
    check_out_window_reason = models.CharField(max_length=500, blank=True, default="")
    is_roll_call = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("starts_at", "pk")
        constraints = [models.CheckConstraint(condition=Q(ends_at__gt=F("starts_at")), name="attendance_session_end_after_start")]

    def clean(self):
        super().clean()
        if self.event_id and self.starts_at and self.ends_at:
            if self.starts_at < self.event.starts_at or self.ends_at > self.event.ends_at or self.ends_at <= self.starts_at:
                raise ValidationError("Session times must fall within the event and end after they start.")

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.event.name}: {self.name}"
