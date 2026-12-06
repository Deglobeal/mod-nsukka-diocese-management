from django.urls import path

from apps.chairman.views.diocesan_news_view import (
    public_news_cover,
    public_news_detail,
    public_news_image,
    public_news_index,
)


app_name = "public_news"

urlpatterns = [
    path("", public_news_index, name="list"),
    path("<slug:slug>/cover/", public_news_cover, name="cover"),
    path(
        "<slug:slug>/images/<int:image_id>/",
        public_news_image,
        name="image",
    ),
    path("<slug:slug>/", public_news_detail, name="detail"),
]
