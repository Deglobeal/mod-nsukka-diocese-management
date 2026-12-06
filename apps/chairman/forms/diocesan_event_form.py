from django import forms
from django.core.exceptions import ValidationError

from apps.chairman.models import DiocesanEvent


class MultipleImageInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleEventImagesField(forms.ImageField):
    widget = MultipleImageInput

    def clean(self, data, initial=None):
        if not data:
            return []
        files = data if isinstance(data, (list, tuple)) else [data]
        if len(files) > 8:
            raise ValidationError("Upload no more than 8 event photographs.")
        return [
            forms.ImageField.clean(self, uploaded_file, None)
            for uploaded_file in files
        ]


class DiocesanEventForm(forms.ModelForm):
    clear_poster = forms.BooleanField(
        required=False,
        label="Remove the current poster",
    )

    class Meta:
        model = DiocesanEvent
        fields = (
            "title",
            "category",
            "short_description",
            "description",
            "organizing_department",
            "visibility",
            "show_in_news_feed",
            "starts_at",
            "ends_at",
            "scheduled_publish_at",
            "venue_name",
            "venue_address",
            "directions",
            "poster",
            "registration_required",
            "registration_url",
            "registration_deadline",
            "contact_email",
            "contact_phone",
        )
        widgets = {
            "description": forms.Textarea(attrs={"rows": 8}),
            "directions": forms.Textarea(attrs={"rows": 3}),
            "starts_at": forms.DateTimeInput(
                attrs={"type": "datetime-local"},
                format="%Y-%m-%dT%H:%M",
            ),
            "ends_at": forms.DateTimeInput(
                attrs={"type": "datetime-local"},
                format="%Y-%m-%dT%H:%M",
            ),
            "scheduled_publish_at": forms.DateTimeInput(
                attrs={"type": "datetime-local"},
                format="%Y-%m-%dT%H:%M",
            ),
            "registration_deadline": forms.DateTimeInput(
                attrs={"type": "datetime-local"},
                format="%Y-%m-%dT%H:%M",
            ),
            "poster": forms.FileInput(attrs={"accept": "image/jpeg,image/png,image/webp"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["description"].help_text = (
            "Select text, then use the buttons above to format it."
        )
        for field_name in (
            "starts_at",
            "ends_at",
            "scheduled_publish_at",
            "registration_deadline",
        ):
            self.fields[field_name].input_formats = ["%Y-%m-%dT%H:%M"]

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get("clear_poster") and cleaned_data.get("poster"):
            self.add_error(
                "poster",
                "Choose a replacement poster or remove the current one, not both.",
            )
        return cleaned_data


class DiocesanEventImagesForm(forms.Form):
    images = MultipleEventImagesField(
        required=False,
        label="Additional event photographs",
        help_text=(
            "JPEG, PNG, or WebP; up to 8 images per upload and 8 MB each."
        ),
    )
