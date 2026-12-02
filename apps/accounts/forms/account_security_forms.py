from django import forms
from django.contrib.auth import password_validation


class RecoveryRequestForm(forms.Form):
    email = forms.EmailField()


class PasswordResetForm(forms.Form):
    password1 = forms.CharField(strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))
    password2 = forms.CharField(strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))

    def __init__(self, *args, user, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean(self):
        data = super().clean()
        first, second = data.get("password1"), data.get("password2")
        if first and second and first != second:
            self.add_error("password2", "The passwords do not match.")
        if first:
            try:
                password_validation.validate_password(first, user=self.user)
            except forms.ValidationError as error:
                self.add_error("password1", error)
        return data


class UsernameChangeForm(forms.Form):
    username = forms.CharField(max_length=150)
    current_password = forms.CharField(strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}))


class EmailRecoveryAuthorizationForm(forms.Form):
    membership_id = forms.CharField(max_length=40)
    new_email = forms.EmailField()
    reason = forms.CharField(
        min_length=10, max_length=2000,
        help_text="Record the identity checks and authorization. Do not enter passwords, reset links, tokens, or unrelated sensitive data.",
        widget=forms.Textarea,
    )
