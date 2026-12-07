from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q


class AccommodationAssignment(models.Model):
    event = models.ForeignKey("attendance.AttendanceEvent", on_delete=models.CASCADE, related_name="accommodation_assignments")
    unit = models.ForeignKey("attendance.AccommodationUnit", on_delete=models.PROTECT, related_name="assignments")
    member = models.ForeignKey("members.Member", on_delete=models.PROTECT, related_name="camp_accommodation_assignments")
    assigned_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="camp_assignments_made")
    assigned_at = models.DateTimeField(auto_now_add=True)
    released_at = models.DateTimeField(null=True, blank=True)
    released_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="camp_assignments_released")
    release_reason = models.CharField(max_length=300, blank=True, default="")

    class Meta:
        ordering = ("-assigned_at",)
        constraints = [models.UniqueConstraint(fields=("event", "member"), condition=Q(released_at__isnull=True), name="camp_member_current_unit_uniq")]

    def clean(self):
        super().clean()
        if self.unit_id and self.event_id and self.unit.event_id != self.event_id:
            raise ValidationError({"unit": "The accommodation unit must belong to this event."})
