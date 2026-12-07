from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class CampMovement(models.Model):
    class Kind(models.TextChoices):
        TEMPORARY_EXIT = "temporary_exit", "Temporary exit"
        OVERNIGHT_ABSENCE = "overnight_absence", "Overnight absence"
        FINAL_CHECKOUT = "final_checkout", "Final checkout"

    event = models.ForeignKey("attendance.AttendanceEvent", on_delete=models.CASCADE, related_name="camp_movements")
    member = models.ForeignKey("members.Member", on_delete=models.PROTECT, related_name="camp_movements")
    kind = models.CharField(max_length=24, choices=Kind.choices)
    reason = models.TextField()
    authorized_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="camp_movements_authorized")
    departed_at = models.DateTimeField()
    expected_return_at = models.DateTimeField(null=True, blank=True)
    actual_return_at = models.DateTimeField(null=True, blank=True)
    return_confirmed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="camp_returns_confirmed")
    returned_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="camp_returns_recorded")
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-departed_at",)
        indexes = [models.Index(fields=("event", "actual_return_at", "expected_return_at"), name="camp_movement_account_idx")]

    def clean(self):
        super().clean()
        if self.event_id and not self.event.is_camping:
            raise ValidationError("Camp movements require a camping event.")
        if self.kind == self.Kind.FINAL_CHECKOUT and self.expected_return_at:
            raise ValidationError({"expected_return_at": "Final checkout has no expected return."})
        if self.expected_return_at and self.expected_return_at < self.departed_at:
            raise ValidationError({"expected_return_at": "Expected return must be after departure."})
