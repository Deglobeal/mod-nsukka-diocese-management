from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from apps.account_system.authentication.office_accounts import (
    GENERIC_LOGIN_ERROR,
    authenticate_office_account,
    establish_office_account_session,
    logout_office_account,
)


def _client_ip(request):
    return request.META.get("REMOTE_ADDR")


def _office_login_shell_context():
    login_url = reverse("account_system:office_account_login")
    return {
        "shell_variant": "office-login",
        "shell_home_url": login_url,
        "shell_sidebar_id": "office-login-nav",
        "sidebar_label": "Office Account sign in",
        "navigation_groups": [{"label": "Account", "items": [
            {"label": "Sign in", "icon": "▣", "href": login_url, "active": True},
        ]}],
        "bottom_navigation": [],
        "shell_profile": None,
        "header_profile": None,
        "notification_url": None,
        "top_navigation_items": [],
        "shell_heading": "Office Account sign in",
        "page_title": "Office Account sign in",
        "hero_heading": "Office Account sign in",
        "hero_eyebrow": "M.O.D. NSUKKA DIOCESE",
        "hero_subtitle": "Use the username and password you selected during invitation acceptance.",
        "hero_background_image": "images/branding/st_theresa.jpeg",
        "show_application_footer": True,
    }


def _office_home_shell_context(office_account):
    appointment = office_account.appointment
    unit = appointment.organizational_unit
    office = appointment.office
    person_name = appointment.person.full_name
    initials = "".join(
        part[0].upper()
        for part in person_name.split()
        if part
    )[:2]
    now = timezone.now()
    commenced = bool(
        appointment.status == appointment.Status.ACTIVE
        and appointment.starts_at <= now
        and (appointment.ends_at is None or appointment.ends_at >= now)
        and office.is_active
        and unit.is_active
    )
    status_label = "Active" if commenced else "Pending commencement"
    dashboard_url = reverse("account_system:office_account_home")
    logout_url = reverse("account_system:office_account_logout")
    profile = {
        "name": person_name,
        "identifier": office_account.account.username,
        "subtitle": office.title,
        "initials": initials or "M",
        "menu_items": [{"label": "Sign out", "href": logout_url, "post": True}],
    }
    return {
        "shell_variant": "office-account-dashboard",
        "shell_home_url": dashboard_url,
        "shell_sidebar_id": "office-account-nav",
        "sidebar_label": f"{office.title} navigation",
        "shell_scope_label": "Assigned scope",
        "shell_scope_items": [unit.name],
        "shell_profile": profile,
        "header_profile": profile,
        "notification_url": None,
        "top_navigation_items": [],
        "shell_heading": office.title,
        "page_title": f"{office.title} Office Account",
        "navigation_groups": [{"label": "Overview", "items": [
            {"label": "Dashboard", "icon": "▦", "href": dashboard_url, "active": True},
        ]}],
        "bottom_navigation": [
            {"label": "Office", "icon": "⌂", "href": dashboard_url, "active": True},
        ],
        "hero_heading": office.title,
        "hero_eyebrow": "OFFICE ACCOUNT",
        "hero_subtitle": f"Appointment-specific access · {unit.name}",
        "hero_identity": f"{person_name} · {office_account.account.username}",
        "hero_status": {
            "label": status_label,
            "variant": "success" if commenced else "warning",
        },
        "hero_background_image": "images/branding/st_theresa.jpeg",
        "office_account": office_account,
        "appointment_commenced": commenced,
        "show_application_footer": True,
    }


@require_http_methods(["GET", "POST"])
@never_cache
def office_account_login_view(request):
    if request.method == "POST":
        office_account = authenticate_office_account(
            username=request.POST.get("username", ""),
            password=request.POST.get("password", ""),
            ip_address=_client_ip(request),
            user_agent=request.META.get("HTTP_USER_AGENT", ""),
        )
        if office_account is None:
            response = render(
                request,
                "account_system/office_account_login.html",
                {**_office_login_shell_context(), "error": GENERIC_LOGIN_ERROR},
                status=200,
            )
            return _no_store(response)
        establish_office_account_session(request, office_account)
        destination = request.POST.get("next", "")
        if not url_has_allowed_host_and_scheme(
            destination,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure(),
        ):
            destination = reverse("account_system:office_account_home")
        return _no_store(redirect(destination))

    response = render(
        request,
        "account_system/office_account_login.html",
        _office_login_shell_context(),
    )
    return _no_store(response)


@require_POST
@never_cache
def office_account_logout_view(request):
    logout_office_account(
        request,
        ip_address=_client_ip(request),
        user_agent=request.META.get("HTTP_USER_AGENT", ""),
    )
    response = redirect("account_system:office_account_login")
    return _no_store(response)


@never_cache
def office_account_home_view(request):
    from apps.account_system.authentication.office_accounts import (
        get_authenticated_office_account,
    )

    office_account = get_authenticated_office_account(request)
    if office_account is None:
        return redirect("account_system:office_account_login")
    response = render(
        request,
        "account_system/office_account_home.html",
        _office_home_shell_context(office_account),
    )
    return _no_store(response)


def _no_store(response):
    response["Cache-Control"] = "no-store"
    response["Referrer-Policy"] = "same-origin"
    return response
