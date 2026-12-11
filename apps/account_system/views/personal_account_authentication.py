"""Personal Account sign-in and protected member access."""

from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from apps.account_system.authentication.personal_accounts import (
    GENERIC_LOGIN_ERROR,
    authenticate_personal_account,
    establish_personal_account_session,
    get_authenticated_personal_account,
    logout_personal_account,
)
from apps.account_system.models import PersonIdentity


def _client_ip(request):
    return request.META.get("REMOTE_ADDR")


def _personal_login_shell_context():
    login_url = reverse("account_system:personal_account_login")
    return {
        "shell_variant": "personal-login",
        "shell_home_url": login_url,
        "shell_sidebar_id": "personal-login-nav",
        "sidebar_label": "Personal Account sign in",
        "navigation_groups": [{"label": "Account", "items": [
            {"label": "Sign in", "icon": "▣", "href": login_url, "active": True},
        ]}],
        "bottom_navigation": [],
        "shell_profile": None,
        "header_profile": None,
        "notification_url": None,
        "top_navigation_items": [],
        "shell_heading": "Personal Account sign in",
        "page_title": "Personal Account sign in",
        "hero_heading": "Personal Account sign in",
        "hero_eyebrow": "M.O.D. NSUKKA DIOCESE",
        "hero_subtitle": "Sign in to your personal member account.",
        "hero_background_image": "images/branding/st_theresa.jpeg",
        "show_application_footer": True,
    }


def _personal_home_shell_context(personal_account):
    person = personal_account.person
    membership_identity = person.membership_identity
    parish = person.registered_parish
    deanery = parish.parent if parish else None
    diocese = person.registered_diocese if person.membership_type == PersonIdentity.MembershipType.DIRECT_DIOCESE else (deanery.parent if deanery else None)
    initials = "".join(
        part[0].upper()
        for part in person.full_name.split()
        if part
    )[:2]
    home_url = reverse("account_system:personal_account_home")
    logout_url = reverse("account_system:personal_account_logout")
    profile = {
        "name": person.full_name,
        "identifier": membership_identity.official_membership_id,
        "subtitle": "Personal Member Account",
        "initials": initials or "M",
        "menu_items": [{"label": "Sign out", "href": logout_url, "post": True}],
    }
    unit = parish or person.registered_diocese
    return {
        "shell_variant": "personal-account-dashboard",
        "shell_home_url": home_url,
        "shell_sidebar_id": "personal-account-nav",
        "sidebar_label": "Personal Member navigation",
        "shell_scope_label": "Membership registration",
        "shell_scope_items": [unit.name] if unit else [],
        "shell_profile": profile,
        "header_profile": profile,
        "notification_url": None,
        "top_navigation_items": [],
        "navigation_groups": [{"label": "Overview", "items": [
            {"label": "Dashboard", "icon": "▦", "href": home_url, "active": True},
        ]}, {
            "label": "Membership Services", "items": [
                {"label": "Public membership lookup", "icon": "▣", "href": reverse("members:identity_lookup")},
            ],
        }],
        "bottom_navigation": [
            {"label": "Home", "icon": "⌂", "href": home_url, "active": True},
            {"label": "Identity", "icon": "▣", "href": reverse("members:identity_lookup")},
        ],
        "shell_heading": "Personal Member Portal",
        "page_title": "Personal Member Portal",
        "hero_heading": f"Welcome back, {person.full_name}",
        "hero_eyebrow": "ONE BODY. ONE FAITH. ONE MISSION.",
        "hero_subtitle": "Your verified membership identity.",
        "hero_identity": membership_identity.official_membership_id,
        "hero_status": {"label": "Verified member", "variant": "success"},
        "hero_background_image": "images/branding/st_theresa.jpeg",
        "personal_account": personal_account,
        "person_identity": person,
        "membership_identity": membership_identity,
        "parish_name": parish.name if parish else "Not registered under a Parish",
        "deanery_name": deanery.name if deanery else "Direct Diocese membership",
        "diocese_name": diocese.name if diocese else "Not available",
        "show_application_footer": True,
    }


@require_http_methods(["GET", "POST"])
@never_cache
def personal_account_login_view(request):
    existing_account = get_authenticated_personal_account(request)
    if existing_account is not None and request.method == "GET":
        return redirect("account_system:personal_account_home")

    if request.method == "POST":
        personal_account = authenticate_personal_account(
            username=request.POST.get("username", ""),
            password=request.POST.get("password", ""),
            ip_address=_client_ip(request),
            user_agent=request.META.get("HTTP_USER_AGENT", ""),
        )
        if personal_account is None:
            return render(
                request,
                "account_system/personal_account_login.html",
                {
                    **_personal_login_shell_context(),
                    "error": GENERIC_LOGIN_ERROR,
                    "next_url": request.POST.get("next", ""),
                },
            )
        establish_personal_account_session(request, personal_account)
        destination = request.POST.get("next", "")
        if not url_has_allowed_host_and_scheme(
            destination,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure(),
        ):
            destination = reverse("account_system:personal_account_home")
        response = redirect(destination)
        return _no_store(response)

    response = render(
        request,
        "account_system/personal_account_login.html",
        {
            **_personal_login_shell_context(),
            "next_url": request.GET.get("next", ""),
        },
    )
    return _no_store(response)


@require_POST
@never_cache
def personal_account_logout_view(request):
    logout_personal_account(
        request,
        ip_address=_client_ip(request),
        user_agent=request.META.get("HTTP_USER_AGENT", ""),
    )
    response = redirect("account_system:personal_account_login")
    return _no_store(response)


@never_cache
def personal_account_home_view(request):
    personal_account = get_authenticated_personal_account(request)
    if personal_account is None:
        return redirect("account_system:personal_account_login")
    response = render(
        request,
        "account_system/personal_account_home.html",
        _personal_home_shell_context(personal_account),
    )
    return _no_store(response)


def _no_store(response):
    response["Cache-Control"] = "no-store"
    response["Referrer-Policy"] = "same-origin"
    return response
