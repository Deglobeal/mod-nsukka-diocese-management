from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class AttendanceRegistration(models.Model):
    class Status(models.TextChoices):
        REGISTERED = "registered", "Registered"
        CANCELLED = "cancelled", "Cancelled"

    event = models.ForeignKey("attendance.AttendanceEvent", on_delete=models.CASCADE, related_name="registrations")
    session = models.ForeignKey("attendance.AttendanceSession", null=True, blank=True, on_delete=models.CASCADE, related_name="registrations")
    member = models.ForeignKey("members.Member", on_delete=models.PROTECT, related_name="attendance_registrations")
    registered_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="attendance_registrations_recorded")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.REGISTERED)
    registered_at = models.DateTimeField(auto_now_add=True)
    notes = models.CharField(max_length=300, blank=True, default="")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("event", "member"), condition=models.Q(session__isnull=True), name="attendance_event_member_registration_uniq"),
            models.UniqueConstraint(fields=("event", "session", "member"), condition=models.Q(session__isnull=False), name="attendance_session_member_registration_uniq"),
        ]

    def clean(self):
        super().clean()
        if self.session_id and self.event_id and self.session.event_id != self.event_id:
            raise ValidationError({"session": "The session must belong to this event."})

    def __str__(self):
        return f"{self.event.name}: {self.member.full_name}"
