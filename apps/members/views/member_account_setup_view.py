"""Public, token-protected ordinary member account activation page."""

import hashlib
from functools import wraps

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from apps.members.forms.member_account_setup_form import (
    MemberAccountSetupForm,
)
from apps.members.models import MemberAccountSetup
from apps.members.services.member_account_activation import (
    accept_member_account_setup,
)
from apps.members.models import Member
from apps.verification.models import MembershipApplication



def _protect_setup_response(view_func):
    """Prevent setup tokens from being cached or sent as referrers."""
    @wraps(view_func)
    def wrapped(request, *args, **kwargs):
        response = view_func(request, *args, **kwargs)
        response["Cache-Control"] = "private, no-store"
        response["Referrer-Policy"] = "origin"
        return response

    return wrapped


def _get_available_setup(raw_token):
    """Return a currently usable invitation without exposing member details."""
    if not isinstance(raw_token, str) or not raw_token:
        return None

    digest = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    setup = (
        MemberAccountSetup.objects.select_related(
            "application",
            "member_account__member",
            "member_account__user",
        )
        .filter(token_hash=digest)
        .first()
    )

    if not setup or not setup.is_pending:
        return None

    if not setup.notification_sent_at or not setup.expires_at:
        return None

    if setup.is_expired:
        return None

    if setup.application.stage != MembershipApplication.Stage.APPROVED:
        return None

    if setup.application.member_id != setup.member_account.member_id:
        return None

    if setup.member_account.member.status != Member.Status.ACTIVE:
        return None

    user = setup.member_account.user
    if (
        setup.member_account.is_active
        or user.is_active
        or user.has_usable_password()
    ):
        return None

    return setup


def _unavailable_response(request):
    return render(
        request,
        "members/member_account_setup.html",
        {"unavailable": True},
    )


@_protect_setup_response
@require_http_methods(["GET", "POST"])
def member_account_setup(request, token):
    # An activation link is only for a person who has not logged in yet.
    if request.user.is_authenticated:
        return _unavailable_response(request)

    setup = _get_available_setup(token)
    if setup is None:
        return _unavailable_response(request)

    user = setup.member_account.user

    if request.method == "GET":
        form = MemberAccountSetupForm(user=user)
    else:
        form = MemberAccountSetupForm(request.POST, user=user)

        if form.is_valid():
            try:
                accept_member_account_setup(
                    raw_token=token,
                    username=form.cleaned_data["username"],
                    password=form.cleaned_data["password1"],
                )
            except ValidationError as error:
                for error_message in error.messages:
                    form.add_error(None, error_message)
            else:
                messages.success(
                    request,
                    "Your M.O.D. member account is now active. "
                    "You can sign in with your new username and password.",
                )
                return redirect("accounts:login")

    return render(
        request,
        "members/member_account_setup.html",
        {"form": form},
    )
