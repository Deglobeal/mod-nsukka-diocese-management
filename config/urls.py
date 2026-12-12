from apps.core.views.favicon_view import favicon_view
from apps.core.views.database_readiness_view import database_readiness
from django.contrib import admin
from django.urls import include, path
from apps.core.views.home_view import HomeView
from apps.core.views.about_view import AboutView
from apps.core.views.contact_page_view import contact_page
from apps.core.views.membership_verification_page_view import membership_verification_page
from apps.members.views.first_member_registration_admin import first_member_registration_ids
from apps.identity_cards.views.first_chairman_appointment_admin import first_diocesan_chairman_appointment
from apps.identity_cards.views.chairman_activation_admin import chairman_activation_admin
from apps.chairman.views.diocesan_event_cron_view import (
    publish_due_diocesan_events_cron,
)

admin.site.index_template = "admin/index_with_first_member_registration.html"

urlpatterns = [
    path("health/ready/", database_readiness, name="database-readiness"),
    path("favicon.ico", favicon_view, name="favicon"),
    path("admin/first-member-registration-ids/", first_member_registration_ids, name="first_member_registration_ids"),
    path("admin/first-diocesan-chairman-appointment/", first_diocesan_chairman_appointment, name="first_diocesan_chairman_appointment"),
    path("admin/first-diocesan-chairman-activation/", chairman_activation_admin, name="chairman_activation_admin"),
    path("admin/", admin.site.urls),
    path("", HomeView.as_view(), name="public_home"),
    path("about/", AboutView.as_view(), name="public_about"),
    path("contact/", contact_page, name="public_contact"),
    path("verify/", membership_verification_page, name="public_membership_verification"),
    path("updates/", include("apps.announcements.public_urls")),
    path("members/", include("apps.members.urls")),
    path("notifications/", include("apps.notifications.urls")),
    path(
        "cron/diocesan-events/",
        publish_due_diocesan_events_cron,
        name="diocesan-event-publish-cron",
    ),
    path("events/", include("apps.chairman.public_urls")),
    path("organizations/", include("apps.organizations.urls")),
    path("accounts/", include("apps.accounts.urls")),
    path("independent-accounts/", include("apps.account_system.urls")),
    path("chairman/", include("apps.chairman.urls")),
    path("attendance/", include("apps.attendance.urls")),
    path("medical/", include("apps.medical.urls")),
    path("identity-cards/", include("apps.identity_cards.web_urls")),
    path("leadership/chairman/", include("apps.identity_cards.activation_urls")),
    path("verification/", include("apps.verification.web_urls")),
    path("api/", include("apps.core.api_urls")),
]
