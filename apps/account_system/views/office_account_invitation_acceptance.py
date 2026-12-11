from django.core.exceptions import ValidationError
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from apps.account_system.forms.office_account_activation_form import (
    OfficeAccountActivationForm,
)
from apps.account_system.services.office_account_invitations import (
    accept_office_account_invitation,
    resolve_office_account_invitation,
)


GENERIC_INVALID_INVITATION = "This invitation is invalid or no longer available."


@require_http_methods(["GET", "POST"])
@never_cache
def accept_office_account_invitation_view(request, token):
    form = OfficeAccountActivationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            person = resolve_office_account_invitation(token=token)
            accept_office_account_invitation(
                token=token,
                person=person,
                username=form.cleaned_data["username"],
                password=form.cleaned_data["password"],
                password_confirmation=form.cleaned_data["password_confirmation"],
            )
        except ValidationError:
            response = render(
                request,
                "account_system/office_account_invitation_invalid.html",
                {"message": GENERIC_INVALID_INVITATION},
                status=200,
            )
            return _no_store(response)
        response = render(
            request,
            "account_system/office_account_activated.html",
        )
        return _no_store(response)

    response = render(
        request,
        "account_system/office_account_activation.html",
        {"form": form},
    )
    return _no_store(response)


def _no_store(response):
    response["Cache-Control"] = "no-store"
    response["Referrer-Policy"] = "no-referrer"
    return response
