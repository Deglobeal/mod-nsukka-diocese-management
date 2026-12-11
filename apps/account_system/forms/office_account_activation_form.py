from django import forms


class OfficeAccountActivationForm(forms.Form):
    username = forms.CharField(max_length=150, strip=True)
    password = forms.CharField(
        min_length=8,
        strip=False,
        widget=forms.PasswordInput,
    )
    password_confirmation = forms.CharField(
        min_length=8,
        strip=False,
        widget=forms.PasswordInput,
    )

    def clean(self):
        cleaned_data = super().clean()
        password = cleaned_data.get("password")
        confirmation = cleaned_data.get("password_confirmation")
        if password and confirmation and password != confirmation:
            self.add_error("password_confirmation", "The passwords do not match.")
        return cleaned_data
