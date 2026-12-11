import hashlib
import hmac
import time

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from apps.accounts.forms.account_security_forms import (
    EmailRecoveryAuthorizationForm, PasswordResetForm, RecoveryRequestForm,
    UsernameChangeForm,
)
from apps.accounts.models import AccountSecurityToken
from apps.accounts.services.account_security import (
    change_username, request_account_recovery, reset_password,
    recover_registered_email,
)

RECOVERY_RESPONSE_FLOOR_SECONDS = 1.0


def _account_security_shell_context(request):
    try:
        from apps.chairman.navigation import diocesan_dashboard_shell_context

        return {
            "dashboard_template": "chairman/layout.html",
            **diocesan_dashboard_shell_context(
            request, active_section="settings"
            ),
        }
    except PermissionDenied:
        pass

    from apps.accounts.models import OfficeAssignment
    from apps.verification.views.membership_review_dashboard_view import (
        office_review_shell_context,
    )
    assignment = OfficeAssignment.objects.filter(
        user=request.user, is_active=True,
        role__in=(OfficeAssignment.Role.PARISH_ADMIN, OfficeAssignment.Role.DEANERY_ADMIN),
    ).order_by("role", "diocese_id").first()
    if assignment:
        dashboard_level = (
            "parish" if assignment.role == OfficeAssignment.Role.PARISH_ADMIN
            else "deanery"
        )
        return {
            "dashboard_template": "layouts/base_office_dashboard.html",
            **office_review_shell_context(
                request, dashboard_level=dashboard_level, active_page="settings"
            ),
        }

    from apps.members.models import Member, MemberAccount
    member_account = MemberAccount.objects.select_related("member").filter(
        user=request.user, is_active=True, member__status=Member.Status.ACTIVE,
    ).first()
    if member_account:
        from apps.members.presentation.dashboard_shell import (
            member_dashboard_shell_context,
        )

        return {
            "dashboard_template": "layouts/base_dashboard.html",
            **member_dashboard_shell_context(
                request=request,
                member=member_account.member,
                active_page="settings",
            ),
        }

    return {
            "dashboard_template": "layouts/base_application.html",
            "shell_variant": "office",
            "shell_sidebar_id": "account-security-nav",
            "shell_home_url": reverse("accounts:login"),
            "sidebar_label": "Account security",
            "shell_heading": None,
            "page_title": None,
            "navigation_groups": [{"label": "Account", "items": [
                {"label": "Account Security", "icon": "⚙", "href": reverse("accounts:username-change"), "active": True},
            ]}],
            "bottom_navigation": [],
            "show_application_footer": True,
        }


@require_http_methods(["GET", "POST"])
def account_recovery_request(request):
    form = RecoveryRequestForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        started = time.monotonic()
        request_account_recovery(form.cleaned_data["email"])
        time.sleep(max(0, RECOVERY_RESPONSE_FLOOR_SECONDS - (time.monotonic() - started)))
        return render(request, "accounts/recovery_requested.html")
    return render(request, "accounts/recovery_request.html", {"form": form})


def _token(token_id, raw_token):
    row = AccountSecurityToken.objects.select_related("user").filter(
        pk=token_id, purpose=AccountSecurityToken.Purpose.PASSWORD_RESET,
    ).first()
    digest = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    return row if row and row.is_usable and hmac.compare_digest(row.token_hash, digest) else None


@require_http_methods(["GET", "POST"])
def password_reset(request, token_id, token):
    row = _token(token_id, token)
    if row is None:
        return render(request, "accounts/password_reset.html", {"unavailable": True})
    form = PasswordResetForm(request.POST or None, user=row.user)
    if request.method == "POST" and form.is_valid():
        try:
            reset_password(token_id=token_id, raw_token=token,
                           password=form.cleaned_data["password1"])
        except ValidationError:
            return render(request, "accounts/password_reset.html", {"unavailable": True})
        return render(request, "accounts/password_reset_complete.html")
    return render(request, "accounts/password_reset.html", {"form": form})


@login_required
@require_http_methods(["GET", "POST"])
def username_change(request):
    form = UsernameChangeForm(request.POST or None, initial={"username": request.user.get_username()})
    if request.method == "POST" and form.is_valid():
        try:
            change_username(user=request.user,
                            new_username=form.cleaned_data["username"],
                            current_password=form.cleaned_data["current_password"])
        except ValidationError as error:
            form.add_error(None, error)
        else:
            messages.success(request, "Your username has been changed.")
            return redirect("accounts:login")
    return render(request, "accounts/username_change.html", {
        **_account_security_shell_context(request), "form": form,
    })


@login_required
@require_http_methods(["GET", "POST"])
def authorized_email_recovery(request):
    form = EmailRecoveryAuthorizationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            recover_registered_email(
                actor=request.user,
                membership_id=form.cleaned_data["membership_id"],
                new_email=form.cleaned_data["new_email"],
                reason=form.cleaned_data["reason"],
            )
        except ValidationError as error:
            form.add_error(None, error)
        else:
            messages.success(request, "Manual recovery was authorized. A notice and fresh reset link were queued for the new registered address.")
            return redirect("accounts:account-email-recovery")
    return render(request, "accounts/email_recovery.html", {
        **_account_security_shell_context(request), "form": form,
    })
