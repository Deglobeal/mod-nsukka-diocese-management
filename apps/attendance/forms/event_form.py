from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import OfficeAssignment
from apps.attendance.models import AttendanceEvent, AttendanceEventType, AttendanceRegistration, AttendanceSession, EventOfficerAssignment, SpecialAttendanceAuthorization
from apps.members.models import Member
from apps.attendance.services.authorization import active_diocese_ids, require_event_creation_scope
from apps.chairman.models import DiocesanEvent
from apps.organizations.models import Deanery, Diocese, Parish, Station


class AttendanceEventForm(forms.ModelForm):
    class Meta:
        model = AttendanceEvent
        fields = (
            "name", "event_type", "description", "purpose", "diocese",
            "deanery", "parish", "station", "linked_diocesan_event",
            "starts_at", "ends_at", "late_after_minutes", "venue", "organizer_name",
            "registration_required", "check_in_enabled", "check_out_enabled",
            "special_approval_required", "expected_participants",
        )
        widgets = {
            "starts_at": forms.DateTimeInput(attrs={"type": "datetime-local"}),
            "ends_at": forms.DateTimeInput(attrs={"type": "datetime-local"}),
            "late_after_minutes": forms.NumberInput(attrs={"min": 0, "max": 1440}),
            "description": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args, user, instance=None, **kwargs):
        super().__init__(*args, instance=instance, **kwargs)
        self.user = user
        diocese_ids = active_diocese_ids(user)
        self.fields["diocese"].queryset = Diocese.objects.filter(pk__in=diocese_ids, is_active=True)
        self.fields["deanery"].queryset = Deanery.objects.filter(diocese_id__in=diocese_ids, is_active=True)
        self.fields["parish"].queryset = Parish.objects.filter(deanery__diocese_id__in=diocese_ids, is_active=True)
        self.fields["station"].queryset = Station.objects.filter(parish__deanery__diocese_id__in=diocese_ids, is_active=True)
        self.fields["event_type"].queryset = AttendanceEventType.objects.filter(is_active=True).filter(
            Q(diocese__isnull=True) | Q(diocese_id__in=diocese_ids)
        )
        linkable_events = DiocesanEvent.objects.filter(
            diocese_id__in=diocese_ids,
            visibility=DiocesanEvent.Visibility.PUBLIC,
            status__in=(DiocesanEvent.Status.PUBLISHED, DiocesanEvent.Status.COMPLETED),
        )
        if instance and instance.linked_diocesan_event_id:
            linkable_events = DiocesanEvent.objects.filter(
                Q(pk=instance.linked_diocesan_event_id) | Q(pk__in=linkable_events.values("pk"))
            )
        self.fields["linked_diocesan_event"].queryset = linkable_events
        for field in ("deanery", "parish", "station", "linked_diocesan_event"):
            self.fields[field].required = False

    def clean(self):
        cleaned = super().clean()
        diocese = cleaned.get("diocese")
        if diocese:
            try:
                require_event_creation_scope(
                    self.user, diocese=diocese, deanery=cleaned.get("deanery"),
                    parish=cleaned.get("parish"), station=cleaned.get("station"),
                )
            except PermissionDenied as exc:
                raise forms.ValidationError(str(exc)) from exc
        return cleaned


class AttendanceSessionForm(forms.ModelForm):
    class Meta:
        model = AttendanceSession
        fields = ("name", "description", "starts_at", "ends_at", "late_after_minutes", "is_roll_call")
        widgets = {
            "starts_at": forms.DateTimeInput(attrs={"type": "datetime-local"}),
            "ends_at": forms.DateTimeInput(attrs={"type": "datetime-local"}),
            "late_after_minutes": forms.NumberInput(attrs={"min": 0, "max": 1440}),
        }


class OfficerAssignmentForm(forms.ModelForm):
    class Meta:
        model = EventOfficerAssignment
        fields = ("user", "role", "session")

    def __init__(self, *args, event, actor, **kwargs):
        super().__init__(*args, **kwargs)
        self.event = event
        self.actor = actor
        User = get_user_model()
        office_user_ids = OfficeAssignment.objects.filter(
            is_active=True, diocese=event.diocese, user__is_active=True,
        ).values_list("user_id", flat=True)
        from apps.identity_cards.models import OfficeAppointment, ParishChaplainAppointment
        office_user_ids = list(office_user_ids) + list(OfficeAppointment.objects.filter(
            reserved_office__diocese=event.diocese, reserved_office__is_active=True,
            appointed_at__lte=timezone.now(),
            member__status="active", member__account_link__is_active=True,
            ended_at__isnull=True,
        ).filter(Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now())).exclude(
            member__account_link__user__is_active=False,
        ).values_list("member__account_link__user_id", flat=True))
        office_user_ids += list(ParishChaplainAppointment.objects.filter(
            parish__deanery__diocese=event.diocese, member__status="active",
            member__account_link__is_active=True, ended_at__isnull=True,
        ).exclude(member__account_link__user__is_active=False).values_list("member__account_link__user_id", flat=True))
        allowed_user_ids = set(office_user_ids)
        self.fields["user"].queryset = User.objects.filter(pk__in=allowed_user_ids).order_by("username")
        self.fields["session"].queryset = event.sessions.all()
        self.fields["session"].required = False


class IdentityLookupForm(forms.Form):
    credential = forms.CharField(max_length=500, label="Scan membership card QR or enter permanent MOD ID")


class CheckInForm(forms.Form):
    credential = forms.CharField(max_length=500, label="Scan membership card QR or enter permanent MOD ID")
    verification_note = forms.CharField(max_length=500, required=False, label="Alternative verification details")
    authorization_id = forms.IntegerField(required=False, widget=forms.HiddenInput)
    station_label = forms.CharField(max_length=100, required=False, label="Check-in station/device")


class SpecialAuthorizationForm(forms.ModelForm):
    class Meta:
        model = SpecialAttendanceAuthorization
        fields = ("reason_category", "reason", "restricted_details", "session")
        widgets = {"reason": forms.Textarea(attrs={"rows": 3}), "restricted_details": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, event, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["session"].queryset = event.sessions.all()
        self.fields["session"].required = False


class AttendanceRegistrationForm(forms.ModelForm):
    class Meta:
        model = AttendanceRegistration
        fields = ("member", "session", "notes")

    def __init__(self, *args, event, **kwargs):
        super().__init__(*args, **kwargs)
        self.event = event
        self.fields["session"].queryset = event.sessions.all()
        self.fields["session"].required = False
        members = Member.objects.filter(
            Q(parish__deanery__diocese=event.diocese)
            | Q(deanery__diocese=event.diocese)
        )
        if event.station_id:
            members = members.filter(station=event.station)
        elif event.parish_id:
            members = members.filter(parish=event.parish)
        elif event.deanery_id:
            members = members.filter(Q(parish__deanery=event.deanery) | Q(deanery=event.deanery))
        self.fields["member"].queryset = members.select_related(
            "membership_identity", "parish", "deanery",
        ).order_by("last_name", "first_name")
        self.fields["member"].label_from_instance = lambda member: (
            f"{member.full_name} · "
            f"{member.membership_identity.official_membership_id if hasattr(member, 'membership_identity') else 'No permanent MOD ID'} · Record {member.pk}"
        )


class AttendanceEventTypeForm(forms.ModelForm):
    class Meta:
        model = AttendanceEventType
        fields = ("diocese", "name", "slug", "description", "supports_camping")

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        diocese_ids = active_diocese_ids(user)
        self.fields["diocese"].queryset = Diocese.objects.filter(pk__in=diocese_ids, is_active=True)
