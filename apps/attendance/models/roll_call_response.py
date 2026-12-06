from django.conf import settings
from django.db import models


class RollCallResponse(models.Model):
    checkpoint = models.ForeignKey("attendance.RollCallCheckpoint", on_delete=models.CASCADE, related_name="responses")
    member = models.ForeignKey("members.Member", on_delete=models.PROTECT, related_name="camp_roll_call_responses")
    present = models.BooleanField(default=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="camp_roll_call_responses_recorded")
    recorded_at = models.DateTimeField(auto_now_add=True)
    note = models.CharField(max_length=300, blank=True, default="")

    class Meta:
        constraints = [models.UniqueConstraint(fields=("checkpoint", "member"), name="camp_roll_call_member_uniq")]
        ordering = ("member__last_name", "member__first_name")
