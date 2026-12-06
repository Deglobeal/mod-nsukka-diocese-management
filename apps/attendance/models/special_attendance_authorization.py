from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class SpecialAttendanceAuthorization(models.Model):
    class Reason(models.TextChoices):
        OFFICIAL_INVITATION = "official_invitation", "Official invitation"
        ADMIN_MEETING = "administrative_meeting", "Administrative meeting"
        CLARIFICATION = "clarification", "Disciplinary clarification"
        WITNESS = "witness", "Witness participation"
        ASSIGNMENT = "official_assignment", "Official assignment"
        OTHER = "other", "Other approved purpose"

    event = models.ForeignKey("attendance.AttendanceEvent", on_delete=models.CASCADE, related_name="special_authorizations")
    session = models.ForeignKey("attendance.AttendanceSession", null=True, blank=True, on_delete=models.CASCADE, related_name="special_authorizations")
    member = models.ForeignKey("members.Member", on_delete=models.PROTECT, related_name="attendance_special_authorizations")
    membership_status_at_approval = models.CharField(max_length=32)
    reason_category = models.CharField(max_length=32, choices=Reason.choices)
    reason = models.TextField()
    restricted_details = models.TextField(blank=True, default="")
    authorized_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="attendance_authorizations_granted")
    authorized_at = models.DateTimeField(auto_now_add=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="attendance_authorizations_revoked")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("event", "session", "member"), condition=models.Q(session__isnull=False, revoked_at__isnull=True), name="attendance_special_session_auth_uniq"),
            models.UniqueConstraint(fields=("event", "member"), condition=models.Q(session__isnull=True, revoked_at__isnull=True), name="attendance_special_event_auth_uniq"),
        ]
        ordering = ("-authorized_at",)

    def clean(self):
        super().clean()
        if self.session_id and self.event_id and self.session.event_id != self.event_id:
            raise ValidationError({"session": "The session must belong to this event."})
        if self._state.adding and self.member_id and self.membership_status_at_approval == "active":
            raise ValidationError({"membership_status_at_approval": "Active members do not need special attendance approval."})
        if self._state.adding and self.event_id and self.authorized_by_id:
            from apps.attendance.services.authorization import can_manage_event
            from apps.attendance.services.authorization import is_diocesan_leader
            if not can_manage_event(self.authorized_by, self.event):
                raise ValidationError({"authorized_by": "The authorizer must manage this event's organizational scope."})
            if self.membership_status_at_approval in {"rejected", "revoked", "transferred", "deceased", "retired"} and not is_diocesan_leader(self.authorized_by, self.event.diocese_id):
                raise ValidationError({"authorized_by": "Rejected or revoked membership exceptions require diocesan leadership approval."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.member.full_name} — {self.event.name}"
