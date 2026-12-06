from django.core.exceptions import ValidationError
from django.db import models


class AccommodationUnit(models.Model):
    class Kind(models.TextChoices):
        CAMP = "camp", "Camp"
        ZONE = "zone", "Zone"
        ROOM = "room", "Room"
        TENT = "tent", "Tent"
        OTHER = "other", "Other"

    event = models.ForeignKey("attendance.AttendanceEvent", on_delete=models.CASCADE, related_name="accommodation_units")
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="children")
    kind = models.CharField(max_length=12, choices=Kind.choices, default=Kind.TENT)
    name = models.CharField(max_length=120)
    capacity = models.PositiveIntegerField()
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("kind", "name")
        constraints = [models.UniqueConstraint(fields=("event", "name"), name="attendance_accommodation_name_uniq")]

    def clean(self):
        super().clean()
        if not self.event_id or not self.event.is_camping:
            raise ValidationError("Accommodation units are available only for camping events.")
        if self.parent_id and self.parent.event_id != self.event_id:
            raise ValidationError({"parent": "The parent unit must belong to the same event."})

    @property
    def occupied(self):
        return self.assignments.filter(released_at__isnull=True).count()

    def __str__(self):
        return self.name
