from django.contrib.auth import views as auth_views
from apps.accounts.views.login_view import RoleAwareLoginView
from apps.accounts.views.parish_chairman_account_setup_view import (
    parish_chairman_account_setup,
)
from apps.accounts.views.account_security_view import (
    account_recovery_request, authorized_email_recovery, password_reset,
    username_change,
)
from django.urls import path

app_name = "accounts"

urlpatterns = [
    path("recover/", account_recovery_request, name="account-recovery"),
    path("password-reset/<int:token_id>/<str:token>/", password_reset, name="password-reset"),
    path("security/username/", username_change, name="username-change"),
    path("security/recover-email/", authorized_email_recovery, name="account-email-recovery"),
    path(
        "parish-chairman/setup/<str:token>/",
        parish_chairman_account_setup,
        name="parish-chairman-account-setup",
    ),
    path(
        "login/",
        RoleAwareLoginView.as_view(
            template_name="registration/login.html",
            redirect_authenticated_user=True,
        ),
        name="login",
    ),
    path(
        "logout/",
        auth_views.LogoutView.as_view(),
        name="logout",
    ),
]
