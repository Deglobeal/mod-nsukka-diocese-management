"""Read-only public views for announcements published to everyone."""

from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_GET

from apps.announcements.models import Announcement
from apps.announcements.selectors import get_public_announcements


@require_GET
def public_update_list(request):
    updates = Paginator(get_public_announcements(), 9).get_page(
        request.GET.get("page", 1)
    )
    return render(request, "public/updates/list.html", {"updates": updates})


@require_GET
def public_update_detail(request, pk):
    update = get_object_or_404(get_public_announcements(), pk=pk)
    return render(request, "public/updates/detail.html", {"update": update})
