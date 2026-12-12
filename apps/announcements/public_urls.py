from django.urls import path

from apps.announcements.public_views import public_update_detail, public_update_list

app_name = "public_updates"

urlpatterns = [
    path("", public_update_list, name="list"),
    path("<int:pk>/", public_update_detail, name="detail"),
]
