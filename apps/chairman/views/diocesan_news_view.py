import mimetypes
from pathlib import Path

from django.contrib import messages
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from apps.audit.models import AuditEvent
from apps.chairman.forms import DiocesanNewsImagesForm, DiocesanNewsItemForm
from apps.chairman.models import DiocesanNewsImage, DiocesanNewsItem
from apps.chairman.selectors.diocesan_news import (
    news_feed,
    public_news_items,
)
from apps.chairman.services.diocesan_event_authorization import (
    active_diocesan_chairman_required,
)
from apps.chairman.services.diocesan_news import (
    add_diocesan_news_images,
    change_diocesan_news_status,
    remove_diocesan_news_image,
    save_diocesan_news_item,
)
from apps.chairman.views.command_dashboard_view import _render_chairman_page


MANAGEMENT_PAGE_SIZE = 20
PUBLIC_PAGE_SIZE = 12


def _management_items(diocese_id):
    return DiocesanNewsItem.objects.filter(diocese_id=diocese_id)


def _add_validation_error(form, error):
    if hasattr(error, "message_dict"):
        for field, errors in error.message_dict.items():
            target = field if field in form.fields else None
            for message in errors:
                form.add_error(target, message)
        return
    for message in error.messages:
        form.add_error(None, message)


@active_diocesan_chairman_required
def diocesan_news_dashboard(request):
    diocese_id = request.diocesan_chairman_appointment.reserved_office.diocese_id
    counts = {
        status: _management_items(diocese_id).filter(status=status).count()
        for status, _label in DiocesanNewsItem.Status.choices
    }
    recent = _management_items(diocese_id).order_by("-updated_at", "-pk")[:8]
    return _render_chairman_page(
        request,
        diocese_ids=(diocese_id,),
        section="news",
        template="chairman/news/dashboard.html",
        data={"news_counts": counts, "recent_news_items": recent},
    )


@active_diocesan_chairman_required
def diocesan_news_list(request):
    diocese_id = request.diocesan_chairman_appointment.reserved_office.diocese_id
    queryset = _management_items(diocese_id).select_related("linked_event").order_by(
        "-updated_at", "-pk"
    )
    query = request.GET.get("q", "").strip()[:100]
    status_filter = request.GET.get("status", "").strip()
    type_filter = request.GET.get("type", "").strip()
    category_filter = request.GET.get("category", "").strip()
    if query:
        queryset = queryset.filter(
            Q(title__icontains=query)
            | Q(summary__icontains=query)
            | Q(body__icontains=query)
        )
    if status_filter in DiocesanNewsItem.Status.values:
        queryset = queryset.filter(status=status_filter)
    if type_filter in DiocesanNewsItem.ContentType.values:
        queryset = queryset.filter(content_type=type_filter)
    if category_filter in DiocesanNewsItem.Category.values:
        queryset = queryset.filter(category=category_filter)
    page_obj = Paginator(queryset, MANAGEMENT_PAGE_SIZE).get_page(
        request.GET.get("page", 1)
    )
    return _render_chairman_page(
        request,
        diocese_ids=(diocese_id,),
        section="news",
        template="chairman/news/list.html",
        data={
            "news_page": page_obj,
            "search_query": query,
            "status_filter": status_filter,
            "type_filter": type_filter,
            "category_filter": category_filter,
            "content_types": DiocesanNewsItem.ContentType.choices,
            "news_categories": DiocesanNewsItem.Category.choices,
            "news_statuses": DiocesanNewsItem.Status.choices,
        },
    )


@active_diocesan_chairman_required
@require_http_methods(["GET", "POST"])
def diocesan_news_form(request, item_id=None):
    appointment = request.diocesan_chairman_appointment
    diocese = appointment.reserved_office.diocese
    item = None
    if item_id is not None:
        queryset = _management_items(diocese.pk)
        if request.method == "POST":
            queryset = queryset.select_for_update()
        item = get_object_or_404(queryset, pk=item_id)

    if request.method == "POST":
        item_form = DiocesanNewsItemForm(
            request.POST,
            request.FILES,
            instance=item,
            diocese_id=diocese.pk,
        )
        images_form = DiocesanNewsImagesForm(request.POST, request.FILES)
        if item_form.is_valid() and images_form.is_valid():
            try:
                item = save_diocesan_news_item(
                    form=item_form,
                    actor=request.user,
                    diocese=diocese,
                    intent=request.POST.get("intent", "save"),
                )
                add_diocesan_news_images(
                    item=item,
                    uploaded_images=images_form.cleaned_data["images"],
                    actor=request.user,
                )
            except ValidationError as error:
                _add_validation_error(item_form, error)
            else:
                messages.success(request, "News and announcement changes have been saved.")
                return redirect("chairman:news-detail", item_id=item.pk)
    else:
        item_form = DiocesanNewsItemForm(instance=item, diocese_id=diocese.pk)
        images_form = DiocesanNewsImagesForm()

    cover_url = (
        reverse("chairman:news-cover", kwargs={"item_id": item.pk})
        if item and item.cover_image
        else ""
    )
    return _render_chairman_page(
        request,
        diocese_ids=(diocese.pk,),
        section="news",
        template="chairman/news/form.html",
        data={
            "news_item": item,
            "news_form": item_form,
            "images_form": images_form,
            "cover_url": cover_url,
            "news_gallery": item.images.all() if item else DiocesanNewsImage.objects.none(),
            "is_new_news_item": item is None,
        },
    )


@active_diocesan_chairman_required
def diocesan_news_detail(request, item_id):
    diocese_id = request.diocesan_chairman_appointment.reserved_office.diocese_id
    item = get_object_or_404(
        _management_items(diocese_id).select_related(
            "created_by", "updated_by", "published_by", "linked_event"
        ),
        pk=item_id,
    )
    content_type = ContentType.objects.get_for_model(DiocesanNewsItem)
    history = AuditEvent.objects.filter(
        diocese_id=diocese_id,
        content_type=content_type,
        object_id=item.pk,
    ).select_related("actor")
    return _render_chairman_page(
        request,
        diocese_ids=(diocese_id,),
        section="news",
        template="chairman/news/detail.html",
        data={
            "news_item": item,
            "news_history": history,
            "cover_url": (
                reverse("chairman:news-cover", kwargs={"item_id": item.pk})
                if item.cover_image
                else ""
            ),
            "news_gallery": item.images.all(),
            "can_publish_news": item.status != DiocesanNewsItem.Status.ARCHIVED,
            "linked_event_url": (
                reverse("public_events:event-detail", kwargs={"slug": item.linked_event.slug})
                if item.linked_event_id
                and item.linked_event.visibility == "public"
                and item.linked_event.status in {
                    "published",
                    "completed",
                }
                else ""
            ),
        },
    )


@active_diocesan_chairman_required
@require_POST
def diocesan_news_status_action(request, item_id, action):
    diocese_id = request.diocesan_chairman_appointment.reserved_office.diocese_id
    item = get_object_or_404(
        _management_items(diocese_id).select_for_update(),
        pk=item_id,
    )
    try:
        change_diocesan_news_status(
            item=item,
            actor=request.user,
            action=action,
        )
    except ValidationError as error:
        messages.error(request, "; ".join(error.messages))
    else:
        messages.success(request, f"Content status changed to {item.get_status_display()}.")
    return redirect("chairman:news-detail", item_id=item.pk)


def _private_media_response(image_field, *, filename):
    file_object = image_field.open("rb")
    extension = Path(image_field.name).suffix.lower()
    content_type = mimetypes.guess_type(image_field.name)[0] or "application/octet-stream"
    response = FileResponse(
        file_object,
        as_attachment=False,
        filename=f"{filename}{extension}",
        content_type=content_type,
    )
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@active_diocesan_chairman_required
def diocesan_news_cover(request, item_id):
    diocese_id = request.diocesan_chairman_appointment.reserved_office.diocese_id
    item = get_object_or_404(
        _management_items(diocese_id).only("pk", "cover_image"),
        pk=item_id,
    )
    if not item.cover_image:
        raise Http404
    return _private_media_response(item.cover_image, filename=f"news-{item.pk}-cover")


@active_diocesan_chairman_required
def diocesan_news_image(request, item_id, image_id):
    diocese_id = request.diocesan_chairman_appointment.reserved_office.diocese_id
    image = get_object_or_404(
        DiocesanNewsImage.objects.filter(
            news_item_id=item_id,
            news_item__diocese_id=diocese_id,
        ),
        pk=image_id,
    )
    return _private_media_response(image.image, filename=f"news-{item_id}-image-{image.pk}")


@active_diocesan_chairman_required
@require_POST
def diocesan_news_image_remove(request, item_id, image_id):
    diocese_id = request.diocesan_chairman_appointment.reserved_office.diocese_id
    image = get_object_or_404(
        DiocesanNewsImage.objects.select_related("news_item").filter(
            news_item_id=item_id,
            news_item__diocese_id=diocese_id,
        ),
        pk=image_id,
    )
    remove_diocesan_news_image(image=image, actor=request.user)
    messages.success(request, "Photograph removed.")
    return redirect("chairman:news-edit", item_id=item_id)


def public_news_index(request):
    content_type = request.GET.get("type", "").strip()
    category = request.GET.get("category", "").strip()
    if category not in DiocesanNewsItem.Category.values:
        category = ""
    query = request.GET.get("q", "").strip()[:100]
    entries = news_feed(
        content_type=content_type,
        category=category,
        query=query,
    )
    page_obj = Paginator(entries, PUBLIC_PAGE_SIZE).get_page(request.GET.get("page", 1))
    return render(
        request,
        "public/news/list.html",
        {
            "news_page": page_obj,
            "content_type_filter": content_type,
            "category_filter": category,
            "search_query": query,
            "content_types": (
                ("", "All updates"),
                ("news", "News"),
                ("announcement", "Official Notices"),
                ("event", "Events"),
            ),
            "news_categories": DiocesanNewsItem.Category.choices,
        },
    )


def public_news_detail(request, slug):
    item = get_object_or_404(
        public_news_items().select_related("linked_event"),
        slug=slug,
    )
    return render(
        request,
        "public/news/detail.html",
        {
            "news_item": item,
            "news_gallery": item.images.all(),
            "cover_url": (
                reverse("public_news:cover", kwargs={"slug": item.slug})
                if item.cover_image
                else ""
            ),
            "linked_event_url": (
                reverse("public_events:event-detail", kwargs={"slug": item.linked_event.slug})
                if item.linked_event_id
                and item.linked_event.visibility == "public"
                and item.linked_event.status in {"published", "completed"}
                else ""
            ),
        },
    )


def public_news_cover(request, slug):
    item = get_object_or_404(
        public_news_items().only("pk", "slug", "cover_image"),
        slug=slug,
    )
    if not item.cover_image:
        raise Http404
    return _private_media_response(item.cover_image, filename=f"news-{item.pk}-cover")


def public_news_image(request, slug, image_id):
    image = get_object_or_404(
        DiocesanNewsImage.objects.select_related("news_item").filter(
            news_item__in=public_news_items(),
            news_item__slug=slug,
        ),
        pk=image_id,
    )
    return _private_media_response(
        image.image,
        filename=f"news-{image.news_item_id}-image-{image.pk}",
    )
