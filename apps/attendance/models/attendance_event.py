from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q
from django.core.validators import MaxValueValidator
from django.utils import timezone


class AttendanceEvent(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        OPEN = "open", "Open"
        IN_PROGRESS = "in_progress", "In progress"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    class WindowStatus(models.TextChoices):
        NOT_OPENED = "not_opened", "Not opened"
        OPEN = "open", "Open"
        CLOSED = "closed", "Closed"

    name = models.CharField(max_length=220)
    event_type = models.ForeignKey(
        "attendance.AttendanceEventType", on_delete=models.PROTECT,
        related_name="events",
    )
    description = models.TextField(blank=True, default="")
    purpose = models.CharField(max_length=500, blank=True, default="")
    diocese = models.ForeignKey("organizations.Diocese", on_delete=models.PROTECT, related_name="attendance_events")
    deanery = models.ForeignKey("organizations.Deanery", null=True, blank=True, on_delete=models.PROTECT, related_name="attendance_events")
    parish = models.ForeignKey("organizations.Parish", null=True, blank=True, on_delete=models.PROTECT, related_name="attendance_events")
    station = models.ForeignKey("organizations.Station", null=True, blank=True, on_delete=models.PROTECT, related_name="attendance_events")
    linked_diocesan_event = models.ForeignKey(
        "chairman.DiocesanEvent", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="attendance_events",
    )
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    late_after_minutes = models.PositiveSmallIntegerField(default=0, validators=[MaxValueValidator(1440)], help_text="Minutes after the announced start before check-ins are marked late.")
    actual_programme_started_at = models.DateTimeField(null=True, blank=True)
    actual_programme_started_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="attendance_programmes_started")
    actual_programme_start_reason = models.CharField(max_length=500, blank=True, default="")
    actual_programme_ended_at = models.DateTimeField(null=True, blank=True)
    actual_programme_ended_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="attendance_programmes_ended")
    actual_programme_end_reason = models.CharField(max_length=500, blank=True, default="")
    check_in_window_status = models.CharField(max_length=12, choices=WindowStatus.choices, default=WindowStatus.NOT_OPENED)
    check_in_opened_at = models.DateTimeField(null=True, blank=True)
    check_in_opened_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="attendance_checkin_windows_opened")
    check_in_closed_at = models.DateTimeField(null=True, blank=True)
    check_in_closed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="attendance_checkin_windows_closed")
    check_in_window_reason = models.CharField(max_length=500, blank=True, default="")
    check_out_window_status = models.CharField(max_length=12, choices=WindowStatus.choices, default=WindowStatus.NOT_OPENED)
    check_out_opened_at = models.DateTimeField(null=True, blank=True)
    check_out_opened_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="attendance_checkout_windows_opened")
    check_out_closed_at = models.DateTimeField(null=True, blank=True)
    check_out_closed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="attendance_checkout_windows_closed")
    check_out_window_reason = models.CharField(max_length=500, blank=True, default="")
    venue = models.CharField(max_length=250, blank=True, default="")
    organizer_name = models.CharField(max_length=180, blank=True, default="")
    registration_required = models.BooleanField(default=False)
    check_in_enabled = models.BooleanField(default=True)
    check_out_enabled = models.BooleanField(default=True)
    special_approval_required = models.BooleanField(default=True)
    expected_participants = models.PositiveIntegerField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.DRAFT)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="attendance_events_created")
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="attendance_events_updated")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-starts_at", "-pk")
        indexes = [
            models.Index(fields=("diocese", "starts_at"), name="att_event_diocese_start_idx"),
            models.Index(fields=("status", "starts_at"), name="att_event_status_start_idx"),
        ]
        constraints = [models.CheckConstraint(condition=Q(ends_at__gt=F("starts_at")), name="attendance_event_end_after_start")]

    def clean(self):
        super().clean()
        errors = {}
        if self.ends_at and self.starts_at and self.ends_at <= self.starts_at:
            errors["ends_at"] = "The event must end after it starts."
        if self.deanery_id and self.deanery.diocese_id != self.diocese_id:
            errors["deanery"] = "The Deanery must belong to the selected Diocese."
        if self.parish_id:
            if self.parish.deanery.diocese_id != self.diocese_id:
                errors["parish"] = "The Parish must belong to the selected Diocese."
            if self.deanery_id and self.parish.deanery_id != self.deanery_id:
                errors["parish"] = "The Parish must belong to the selected Deanery."
        if self.station_id:
            if not self.parish_id or self.station.parish_id != self.parish_id:
                errors["station"] = "The Station must belong to the selected Parish."
        if self.event_type_id and self.event_type.diocese_id not in (None, self.diocese_id):
            errors["event_type"] = "This event type belongs to another Diocese."
        if self.linked_diocesan_event_id and self.linked_diocesan_event.diocese_id != self.diocese_id:
            errors["linked_diocesan_event"] = "The linked event must belong to the same Diocese."
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    @property
    def is_camping(self):
        return self.event_type.supports_camping

    @property
    def get_scope_label(self):
        if self.station_id:
            return f"{self.station.name} Station · {self.parish.name} Parish"
        if self.parish_id:
            return f"{self.parish.name} Parish"
        if self.deanery_id:
            return f"{self.deanery.name} Deanery"
        return self.diocese.name

    @property
    def public_linked_event(self):
        if not self.linked_diocesan_event_id:
            return None
        from apps.chairman.models import DiocesanEvent
        linked = self.linked_diocesan_event
        if linked.visibility == DiocesanEvent.Visibility.PUBLIC and linked.status in {
            DiocesanEvent.Status.PUBLISHED, DiocesanEvent.Status.COMPLETED,
        }:
            return linked
        return None

    def __str__(self):
        return self.name
