from django import forms
from django.core.exceptions import ValidationError

from apps.chairman.forms.diocesan_event_form import (
    MultipleEventImagesField,
    MultipleImageInput,
)
from apps.chairman.models import DiocesanEvent, DiocesanNewsItem


class MultipleNewsImagesField(MultipleEventImagesField):
    widget = MultipleImageInput

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("label", "Additional photographs")
        kwargs.setdefault(
            "help_text",
            "JPEG, PNG, or WebP; up to 8 images per upload and 8 MB each.",
        )
        super().__init__(*args, **kwargs)


class DiocesanNewsItemForm(forms.ModelForm):
    clear_cover_image = forms.BooleanField(
        required=False,
        label="Remove the current cover image",
    )
    class Meta:
        model = DiocesanNewsItem
        fields = (
            "title",
            "content_type",
            "category",
            "summary",
            "body",
            "organizing_department",
            "visibility",
            "scheduled_publish_at",
            "expires_at",
            "is_featured",
            "is_urgent",
            "cover_image",
            "linked_event",
        )
        widgets = {
            "body": forms.Textarea(attrs={"rows": 12}),
            "scheduled_publish_at": forms.DateTimeInput(
                attrs={"type": "datetime-local"},
                format="%Y-%m-%dT%H:%M",
            ),
            "expires_at": forms.DateTimeInput(
                attrs={"type": "datetime-local"},
                format="%Y-%m-%dT%H:%M",
            ),
            "cover_image": forms.FileInput(
                attrs={"accept": "image/jpeg,image/png,image/webp"}
            ),
        }

    def __init__(self, *args, diocese_id=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["linked_event"].required = False
        self.fields["linked_event"].queryset = DiocesanEvent.objects.filter(
            diocese_id=diocese_id
        ).order_by("-starts_at", "-pk")
        self.fields["body"].help_text = (
            "Plain text with safe Markdown formatting is supported. "
            "HTML and scripts are not rendered."
        )
        for name in ("scheduled_publish_at", "expires_at"):
            self.fields[name].input_formats = ["%Y-%m-%dT%H:%M"]

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("clear_cover_image") and cleaned.get("cover_image"):
            self.add_error(
                "cover_image",
                "Choose a replacement image or remove the current image, not both.",
            )
        return cleaned


class DiocesanNewsImagesForm(forms.Form):
    images = MultipleNewsImagesField(required=False)

    def clean_images(self):
        images = self.cleaned_data["images"]
        if len(images) > 8:
            raise ValidationError("Upload no more than 8 photographs at a time.")
        return images
