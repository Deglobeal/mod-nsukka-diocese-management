from django import forms


class PublicContactForm(forms.Form):
    name = forms.CharField(max_length=120, label="Your name")
    email = forms.EmailField(max_length=254, label="Email address")
    phone = forms.CharField(max_length=40, required=False, label="Phone number (optional)")
    subject = forms.CharField(max_length=160)
    message = forms.CharField(
        min_length=10,
        max_length=5000,
        widget=forms.Textarea(attrs={"rows": 6}),
    )
    website = forms.CharField(required=False, label="Leave this field empty")
    submission_key = forms.UUIDField(widget=forms.HiddenInput)

    def clean_website(self):
        value = self.cleaned_data.get("website", "").strip()
        if value:
            raise forms.ValidationError("Unable to accept this submission.")
        return ""

    def clean_name(self):
        return " ".join(self.cleaned_data["name"].split())

    def clean_subject(self):
        return " ".join(self.cleaned_data["subject"].split())
