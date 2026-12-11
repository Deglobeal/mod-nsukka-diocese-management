from django.urls import path

from apps.announcements.views import (
    announcement_action,
    announcement_create,
    announcement_edit,
    announcement_list,
)


urlpatterns = [
    path("", announcement_list, name="announcements"),
    path("new/", announcement_create, name="announcement-new"),
    path("<int:pk>/edit/", announcement_edit, name="announcement-edit"),
    path("<int:pk>/publish/", announcement_action, {"action": "publish"}, name="announcement-publish"),
    path("<int:pk>/unpublish/", announcement_action, {"action": "unpublish"}, name="announcement-unpublish"),
    path("<int:pk>/archive/", announcement_action, {"action": "archive"}, name="announcement-archive"),
]
