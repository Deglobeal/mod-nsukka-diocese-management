from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class EventOfficerAssignment(models.Model):
    class Role(models.TextChoices):
        ORGANIZER = "organizer", "Organizer"
        SUPERVISOR = "supervisor", "Attendance supervisor"
        OFFICER = "officer", "Attendance officer"
        CAMP_SUPERVISOR = "camp_supervisor", "Camp supervisor"

    event = models.ForeignKey("attendance.AttendanceEvent", on_delete=models.CASCADE, related_name="officer_assignments")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="attendance_event_assignments")
    role = models.CharField(max_length=24, choices=Role.choices, default=Role.OFFICER)
    session = models.ForeignKey("attendance.AttendanceSession", null=True, blank=True, on_delete=models.CASCADE, related_name="officer_assignments")
    is_active = models.BooleanField(default=True)
    assigned_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="attendance_assignments_made")
    assigned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("event", "user", "role", "session"), condition=models.Q(session__isnull=False), name="attendance_officer_session_uniq"),
            models.UniqueConstraint(fields=("event", "user", "role"), condition=models.Q(session__isnull=True), name="attendance_officer_event_uniq"),
        ]

    def clean(self):
        super().clean()
        if self.session_id and self.event_id and self.session.event_id != self.event_id:
            raise ValidationError({"session": "The session must belong to this event."})
        if not self.user_id or not self.event_id:
            return
        if not self.user.is_active:
            raise ValidationError({"user": "An inactive account cannot operate attendance."})
        from apps.attendance.services.authorization import has_active_diocese_scope
        if not has_active_diocese_scope(self.user, self.event.diocese_id):
            raise ValidationError({"user": "An assigned officer must have an active organizational appointment in this Diocese."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)
