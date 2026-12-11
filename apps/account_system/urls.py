from django.urls import path

from apps.account_system.views.office_account_invitation_acceptance import (
    accept_office_account_invitation_view,
)
from apps.account_system.views.office_account_authentication import (
    office_account_home_view,
    office_account_login_view,
    office_account_logout_view,
)
from apps.account_system.views.personal_account_authentication import (
    personal_account_home_view,
    personal_account_login_view,
    personal_account_logout_view,
)


app_name = "account_system"

urlpatterns = [
    path("personal/login/", personal_account_login_view, name="personal_account_login"),
    path("personal/logout/", personal_account_logout_view, name="personal_account_logout"),
    path("personal/", personal_account_home_view, name="personal_account_home"),
    path("office/login/", office_account_login_view, name="office_account_login"),
    path("office/logout/", office_account_logout_view, name="office_account_logout"),
    path("office/", office_account_home_view, name="office_account_home"),
    path(
        "office/invitations/<str:token>/",
        accept_office_account_invitation_view,
        name="accept_office_account_invitation",
    ),
]
