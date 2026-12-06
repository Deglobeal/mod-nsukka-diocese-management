from django.urls import path

from apps.chairman.views.command_dashboard_view import (
    chairman_audit_history,
    chairman_membership_applications,
    chairman_notifications,
    mark_notification_read,
    command_dashboard,
    create_organization,
    deanery_detail,
    deanery_directory,
    member_directory,
    chairman_global_search,
    parish_detail,
    parish_directory,
    station_detail,
    station_directory,
    manage_ranks,
    manage_parish_chaplain_appointments,
)
from apps.chairman.views.deanery_leadership_view import manage_deanery_chairmen
from apps.chairman.views.parish_leadership_view import manage_parish_chairmen
from apps.verification.views.membership_application_detail_view import (
    membership_application_detail,
)
from apps.chairman.views.diocesan_news_view import (
    diocesan_news_cover,
    diocesan_news_dashboard,
    diocesan_news_detail,
    diocesan_news_form,
    diocesan_news_image,
    diocesan_news_image_remove,
    diocesan_news_list,
    diocesan_news_status_action,
)
from apps.chairman.views.transition_view import complete_chairman_transition_task
from apps.chairman.views.diocesan_event_view import (
    diocesan_event_dashboard,
    diocesan_event_detail,
    diocesan_event_form,
    diocesan_event_image,
    diocesan_event_image_remove,
    diocesan_event_list,
    diocesan_event_poster,
    diocesan_event_status_action,
)

app_name = "chairman"

urlpatterns = [
    path("", command_dashboard, name="dashboard"),
    path("transition/<int:task_id>/complete/", complete_chairman_transition_task, name="transition-task-complete"),
    path("ranks/", manage_ranks, name="manage-ranks"),
    path("parish-chaplains/", manage_parish_chaplain_appointments, name="parish-chaplains"),
    path("deanery-leadership/", manage_deanery_chairmen, name="deanery-leadership"),
    path("parish-leadership/", manage_parish_chairmen, name="parish-leadership"),
    path("events/", diocesan_event_dashboard, name="event-dashboard"),
    path("news/", diocesan_news_dashboard, name="news-dashboard"),
    path("news/all/", diocesan_news_list, name="news-list"),
    path("news/create/", diocesan_news_form, name="news-create"),
    path("news/<int:item_id>/", diocesan_news_detail, name="news-detail"),
    path("news/<int:item_id>/edit/", diocesan_news_form, name="news-edit"),
    path(
        "news/<int:item_id>/status/<str:action>/",
        diocesan_news_status_action,
        name="news-status-action",
    ),
    path("news/<int:item_id>/media/cover/", diocesan_news_cover, name="news-cover"),
    path(
        "news/<int:item_id>/media/<int:image_id>/",
        diocesan_news_image,
        name="news-image",
    ),
    path(
        "news/<int:item_id>/images/<int:image_id>/remove/",
        diocesan_news_image_remove,
        name="news-image-remove",
    ),
    path("events/all/", diocesan_event_list, name="event-list"),
    path("events/create/", diocesan_event_form, name="event-create"),
    path(
        "events/<int:event_id>/",
        diocesan_event_detail,
        name="event-detail",
    ),
    path(
        "events/<int:event_id>/edit/",
        diocesan_event_form,
        name="event-edit",
    ),
    path(
        "events/<int:event_id>/status/<str:action>/",
        diocesan_event_status_action,
        name="event-status-action",
    ),
    path(
        "events/<int:event_id>/media/poster/",
        diocesan_event_poster,
        name="event-poster",
    ),
    path(
        "events/<int:event_id>/media/<int:image_id>/",
        diocesan_event_image,
        name="event-image",
    ),
    path(
        "events/<int:event_id>/images/<int:image_id>/remove/",
        diocesan_event_image_remove,
        name="event-image-remove",
    ),
    path(
        "applications/<int:application_id>/",
        membership_application_detail,
        name="membership-application-detail",
    ),
    path("notifications/", chairman_notifications, name="notifications"),
    path(
        "notifications/<int:notification_id>/read/",
        mark_notification_read,
        name="notification-read",
    ),
    path("audit-history/", chairman_audit_history, name="audit-history"),
    path("members/", member_directory, name="members"),
    path("search/", chairman_global_search, name="search"),
    path(
        "deaneries/create/",
        create_organization,
        {"organization_type": "deanery"},
        name="deanery-create",
    ),
    path(
        "parishes/create/",
        create_organization,
        {"organization_type": "parish"},
        name="parish-create",
    ),
    path(
        "stations/create/",
        create_organization,
        {"organization_type": "station"},
        name="station-create",
    ),
    path(
        "membership-applications/",
        chairman_membership_applications,
        name="membership-applications",
    ),
    path("deaneries/", deanery_directory, name="deaneries"),
    path(
        "deaneries/<int:deanery_id>/",
        deanery_detail,
        name="deanery-detail",
    ),
    path("parishes/", parish_directory, name="parishes"),
    path(
        "parishes/<int:parish_id>/",
        parish_detail,
        name="parish-detail",
    ),
    path("stations/", station_directory, name="stations"),
    path(
        "stations/<int:station_id>/",
        station_detail,
        name="station-detail",
    ),
]
