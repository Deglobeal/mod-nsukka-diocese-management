from django.urls import path

from apps.chairman.views.diocesan_event_view import (
    public_event_detail,
    public_event_image,
    public_event_poster,
    public_events_index,
)


app_name = "public_events"

urlpatterns = [
    path("", public_events_index, name="event-list"),
    path("<slug:slug>/poster/", public_event_poster, name="event-poster"),
    path(
        "<slug:slug>/images/<int:image_id>/",
        public_event_image,
        name="event-image",
    ),
    path("<slug:slug>/", public_event_detail, name="event-detail"),
]
