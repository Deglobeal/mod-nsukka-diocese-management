from django import forms

from apps.attendance.models import AccommodationUnit, CampMovement, RollCallCheckpoint


class AccommodationUnitForm(forms.ModelForm):
    class Meta:
        model = AccommodationUnit
        fields = ("parent", "kind", "name", "capacity")

    def __init__(self, *args, event, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["parent"].queryset = event.accommodation_units.all()
        self.fields["parent"].required = False


class CampMovementForm(forms.Form):
    kind = forms.ChoiceField(choices=CampMovement.Kind.choices)
    reason = forms.CharField(widget=forms.Textarea(attrs={"rows": 2}))
    expected_return_at = forms.DateTimeField(required=False, widget=forms.DateTimeInput(attrs={"type": "datetime-local"}))

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("kind") == CampMovement.Kind.FINAL_CHECKOUT and cleaned.get("expected_return_at"):
            self.add_error("expected_return_at", "Final checkout does not have an expected return.")
        if cleaned.get("kind") != CampMovement.Kind.FINAL_CHECKOUT and not cleaned.get("expected_return_at"):
            self.add_error("expected_return_at", "Provide the expected return time.")
        return cleaned


class RollCallForm(forms.ModelForm):
    class Meta:
        model = RollCallCheckpoint
        fields = ("session", "name", "kind", "scheduled_at")
        widgets = {"scheduled_at": forms.DateTimeInput(attrs={"type": "datetime-local"})}

    def __init__(self, *args, event, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["session"].queryset = event.sessions.all()
        self.fields["session"].required = False
