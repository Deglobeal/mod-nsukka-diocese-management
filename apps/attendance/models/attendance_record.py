from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q


class AttendanceRecord(models.Model):
    class Status(models.TextChoices):
        REGISTERED = "registered", "Registered"
        PRESENT = "present", "Present"
        LATE = "late", "Late"
        ABSENT = "absent", "Absent"
        EXCUSED = "excused", "Excused"
        TEMPORARILY_OUT = "temporarily_out", "Temporarily outside"
        CHECKED_OUT = "checked_out", "Checked out"
        LEFT_EARLY = "left_early", "Left early"
        COMPLETED = "completed", "Completed"
        UNACCOUNTED = "unaccounted", "Unaccounted for"

    class VerificationMethod(models.TextChoices):
        MEMBERSHIP_QR = "membership_qr", "Membership card QR"
        MOD_ID = "mod_id", "Permanent MOD ID search"
        ALTERNATIVE = "alternative", "Alternative identity verification"
        VOICE = "voice_mod_id", "Voice-assisted MOD ID"

    event = models.ForeignKey("attendance.AttendanceEvent", on_delete=models.CASCADE, related_name="attendance_records")
    session = models.ForeignKey("attendance.AttendanceSession", null=True, blank=True, on_delete=models.CASCADE, related_name="attendance_records")
    member = models.ForeignKey("members.Member", on_delete=models.PROTECT, related_name="attendance_records")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.REGISTERED)
    membership_status_at_checkin = models.CharField(max_length=32, blank=True, default="")
    card_status_at_checkin = models.CharField(max_length=24, blank=True, default="")
    verification_method = models.CharField(max_length=16, choices=VerificationMethod.choices, default=VerificationMethod.MEMBERSHIP_QR)
    check_out_method = models.CharField(max_length=16, choices=VerificationMethod.choices, blank=True, default="")
    verification_note = models.CharField(max_length=500, blank=True, default="")
    station_label = models.CharField(max_length=100, blank=True, default="")
    checked_in_at = models.DateTimeField(null=True, blank=True)
    checked_in_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="attendance_checkins_recorded")
    checked_out_at = models.DateTimeField(null=True, blank=True)
    checked_out_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="attendance_checkouts_recorded")
    special_authorization = models.ForeignKey("attendance.SpecialAttendanceAuthorization", null=True, blank=True, on_delete=models.PROTECT, related_name="attendance_records")
    correction_reason = models.TextField(blank=True, default="")
    corrected_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="attendance_corrections_made")
    corrected_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-checked_in_at", "-pk")
        constraints = [
            models.UniqueConstraint(fields=("event", "member"), condition=Q(session__isnull=True), name="attendance_event_member_once_uniq"),
            models.UniqueConstraint(fields=("event", "session", "member"), condition=Q(session__isnull=False), name="attendance_session_member_once_uniq"),
            models.CheckConstraint(condition=Q(checked_out_at__isnull=True) | Q(checked_in_at__isnull=False), name="attendance_checkout_requires_checkin"),
            models.CheckConstraint(condition=Q(checked_out_at__isnull=True) | Q(checked_out_at__gte=models.F("checked_in_at")), name="attendance_checkout_after_checkin"),
        ]

    def clean(self):
        super().clean()
        if self.session_id and self.event_id and self.session.event_id != self.event_id:
            raise ValidationError({"session": "The session must belong to this event."})
        if self.special_authorization_id:
            authorization = self.special_authorization
            if authorization.event_id != self.event_id or authorization.member_id != self.member_id:
                raise ValidationError({"special_authorization": "The special approval must match this event and member."})

    @property
    def duration(self):
        if not self.checked_in_at or not self.checked_out_at:
            return None
        return self.checked_out_at - self.checked_in_at
