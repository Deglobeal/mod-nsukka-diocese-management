import mimetypes
from pathlib import Path

from django.contrib import messages
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from apps.audit.models import AuditEvent
from apps.chairman.forms import (
    DiocesanEventForm,
    DiocesanEventImagesForm,
)
from apps.chairman.models import DiocesanEvent, DiocesanEventImage
from apps.chairman.selectors.diocesan_events import (
    ongoing_public_events,
    past_public_events,
    public_events,
    upcoming_public_events,
)
from apps.chairman.services.diocesan_event_authorization import (
    active_diocesan_chairman_required,
)
from apps.chairman.services.diocesan_events import (
    add_diocesan_event_images,
    change_diocesan_event_status,
    remove_diocesan_event_image,
    save_diocesan_event,
)
from apps.chairman.views.command_dashboard_view import _render_chairman_page


MANAGEMENT_PAGE_SIZE = 20
PUBLIC_PREVIEW_SIZE = 6


def _management_events(diocese_id):
    return DiocesanEvent.objects.filter(diocese_id=diocese_id)


@active_diocesan_chairman_required
def diocesan_event_dashboard(request):
    diocese_id = request.diocesan_chairman_appointment.reserved_office.diocese_id
    counts = _management_events(diocese_id).aggregate(
        total=Count("pk"),
        drafts=Count("pk", filter=Q(status=DiocesanEvent.Status.DRAFT)),
        scheduled=Count("pk", filter=Q(status=DiocesanEvent.Status.SCHEDULED)),
        published=Count("pk", filter=Q(status=DiocesanEvent.Status.PUBLISHED)),
        completed=Count("pk", filter=Q(status=DiocesanEvent.Status.COMPLETED)),
        cancelled=Count("pk", filter=Q(status=DiocesanEvent.Status.CANCELLED)),
    )
    upcoming = _management_events(diocese_id).filter(
        starts_at__gte=timezone.now(),
        status__in=(DiocesanEvent.Status.PUBLISHED, DiocesanEvent.Status.SCHEDULED),
    ).order_by("starts_at")[:8]
    return _render_chairman_page(
        request,
        diocese_ids=(diocese_id,),
        section="events",
        template="chairman/events/dashboard.html",
        data={"event_counts": counts, "upcoming_events": upcoming},
    )


@active_diocesan_chairman_required
def diocesan_event_list(request):
    diocese_id = request.diocesan_chairman_appointment.reserved_office.diocese_id
    queryset = _management_events(diocese_id).order_by("-updated_at", "-pk")
    query = request.GET.get("q", "").strip()[:100]
    status_filter = request.GET.get("status", "").strip()
    if query:
        queryset = queryset.filter(
            Q(title__icontains=query)
            | Q(venue_name__icontains=query)
            | Q(organizing_department__icontains=query)
        )
    if status_filter in DiocesanEvent.Status.values:
        queryset = queryset.filter(status=status_filter)
    page_obj = Paginator(queryset, MANAGEMENT_PAGE_SIZE).get_page(
        request.GET.get("page", 1)
    )
    return _render_chairman_page(
        request,
        diocese_ids=(diocese_id,),
        section="events",
        template="chairman/events/list.html",
        data={
            "events_page": page_obj,
            "search_query": query,
            "status_filter": status_filter,
            "event_statuses": DiocesanEvent.Status.choices,
        },
    )


def _add_validation_error(form, error):
    if hasattr(error, "message_dict"):
        for field, errors in error.message_dict.items():
            form_field = field if field in form.fields else None
            for message in errors:
                form.add_error(form_field, message)
        return
    for message in error.messages:
        form.add_error(None, message)


@active_diocesan_chairman_required
@require_http_methods(["GET", "POST"])
def diocesan_event_form(request, event_id=None):
    appointment = request.diocesan_chairman_appointment
    diocese = appointment.reserved_office.diocese
    event = None
    if event_id is not None:
        queryset = _management_events(diocese.pk)
        if request.method == "POST":
            queryset = queryset.select_for_update()
        event = get_object_or_404(queryset, pk=event_id)

    if request.method == "POST":
        event_form = DiocesanEventForm(
            request.POST,
            request.FILES,
            instance=event,
        )
        images_form = DiocesanEventImagesForm(request.POST, request.FILES)
        if event_form.is_valid() and images_form.is_valid():
            try:
                event = save_diocesan_event(
                    form=event_form,
                    actor=request.user,
                    diocese=diocese,
                    intent=request.POST.get("intent", "save"),
                )
                add_diocesan_event_images(
                    event=event,
                    uploaded_images=images_form.cleaned_data["images"],
                    actor=request.user,
                )
            except ValidationError as error:
                _add_validation_error(event_form, error)
            else:
                messages.success(request, "Event changes have been saved.")
                return redirect("chairman:event-detail", event_id=event.pk)
    else:
        event_form = DiocesanEventForm(instance=event)
        images_form = DiocesanEventImagesForm()

    poster_url = (
        reverse("chairman:event-poster", kwargs={"event_id": event.pk})
        if event and event.poster
        else ""
    )
    gallery = (
        event.images.all()
        if event
        else DiocesanEventImage.objects.none()
    )
    return _render_chairman_page(
        request,
        diocese_ids=(diocese.pk,),
        section="events",
        template="chairman/events/form.html",
        data={
            "event": event,
            "event_form": event_form,
            "images_form": images_form,
            "poster_url": poster_url,
            "event_gallery": gallery,
            "is_new_event": event is None,
        },
    )


@active_diocesan_chairman_required
def diocesan_event_detail(request, event_id):
    diocese_id = request.diocesan_chairman_appointment.reserved_office.diocese_id
    event = get_object_or_404(
        _management_events(diocese_id).select_related(
            "created_by",
            "updated_by",
            "published_by",
        ),
        pk=event_id,
    )
    content_type = ContentType.objects.get_for_model(DiocesanEvent)
    history = AuditEvent.objects.filter(
        diocese_id=diocese_id,
        content_type=content_type,
        object_id=event.pk,
    ).select_related("actor")
    return _render_chairman_page(
        request,
        diocese_ids=(diocese_id,),
        section="events",
        template="chairman/events/detail.html",
        data={
            "event": event,
            "event_history": history,
            "poster_url": (
                reverse("chairman:event-poster", kwargs={"event_id": event.pk})
                if event.poster
                else ""
            ),
            "event_gallery": event.images.all(),
            "gallery_media_url_name": "chairman:event-image",
            "can_publish_event": event.status not in {
                DiocesanEvent.Status.CANCELLED,
                DiocesanEvent.Status.COMPLETED,
                DiocesanEvent.Status.PUBLISHED,
            },
            "can_complete_event": (
                event.status == DiocesanEvent.Status.PUBLISHED
                and event.ends_at <= timezone.now()
            ),
        },
    )


@active_diocesan_chairman_required
@require_POST
def diocesan_event_status_action(request, event_id, action):
    diocese_id = request.diocesan_chairman_appointment.reserved_office.diocese_id
    event = get_object_or_404(
        _management_events(diocese_id).select_for_update(),
        pk=event_id,
    )
    try:
        change_diocesan_event_status(
            event=event,
            actor=request.user,
            action=action,
            reason=request.POST.get("reason", ""),
        )
    except ValidationError as error:
        messages.error(request, "; ".join(error.messages))
    else:
        messages.success(request, f"Event status changed to {event.get_status_display()}.")
    return redirect("chairman:event-detail", event_id=event.pk)


@active_diocesan_chairman_required
@require_POST
def diocesan_event_image_remove(request, event_id, image_id):
    diocese_id = request.diocesan_chairman_appointment.reserved_office.diocese_id
    image = get_object_or_404(
        DiocesanEventImage.objects.select_related("event").filter(
            event_id=event_id,
            event__diocese_id=diocese_id,
        ),
        pk=image_id,
    )
    remove_diocesan_event_image(image=image, actor=request.user)
    messages.success(request, "Event photograph removed.")
    return redirect("chairman:event-edit", event_id=event_id)


def _private_image_response(image_field, *, filename):
    file_object = image_field.open("rb")
    extension = Path(image_field.name).suffix.lower()
    filename = f"{filename}{extension}"
    content_type = (
        mimetypes.guess_type(image_field.name)[0] or "application/octet-stream"
    )
    response = FileResponse(
        file_object,
        as_attachment=False,
        filename=filename,
        content_type=content_type,
    )
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@active_diocesan_chairman_required
def diocesan_event_poster(request, event_id):
    diocese_id = request.diocesan_chairman_appointment.reserved_office.diocese_id
    event = get_object_or_404(
        _management_events(diocese_id).only("pk", "poster"),
        pk=event_id,
    )
    if not event.poster:
        raise Http404
    return _private_image_response(
        event.poster,
        filename=f"event-{event.pk}-poster",
    )


@active_diocesan_chairman_required
def diocesan_event_image(request, event_id, image_id):
    diocese_id = request.diocesan_chairman_appointment.reserved_office.diocese_id
    image = get_object_or_404(
        DiocesanEventImage.objects.filter(
            event_id=event_id,
            event__diocese_id=diocese_id,
        ),
        pk=image_id,
    )
    return _private_image_response(
        image.image,
        filename=f"event-{event_id}-image-{image.pk}",
    )


def public_events_index(request):
    section_querysets = {
        "ongoing": ongoing_public_events(),
        "upcoming": upcoming_public_events(),
        "past": past_public_events(),
    }
    selected_section = request.GET.get("section", "")
    if selected_section not in section_querysets:
        selected_section = ""
    event_page = (
        Paginator(section_querysets[selected_section], 12).get_page(
            request.GET.get("page", 1)
        )
        if selected_section
        else None
    )
    upcoming = list(upcoming_public_events()[:PUBLIC_PREVIEW_SIZE])
    ongoing = list(ongoing_public_events()[:PUBLIC_PREVIEW_SIZE])
    past = list(past_public_events()[:PUBLIC_PREVIEW_SIZE])
    return render(
        request,
        "public/events/list.html",
        {
            "event_sections": (
                ("Ongoing events", "ongoing", ongoing),
                ("Upcoming events", "upcoming", upcoming),
                ("Past events", "past", past),
            ),
            "selected_section": selected_section,
            "event_page": event_page,
        },
    )


def public_event_detail(request, slug):
    event = get_object_or_404(
        public_events().select_related("diocese"),
        slug=slug,
    )
    related_events = (
        public_events()
        .filter(category=event.category)
        .exclude(pk=event.pk)
        .order_by("-published_at", "starts_at", "pk")[:3]
    )
    return render(
        request,
        "public/events/detail.html",
        {
            "event": event,
            "event_gallery": event.images.all(),
            "related_events": related_events,
        },
    )


def public_event_poster(_request, slug):
    event = get_object_or_404(
        public_events().only("pk", "slug", "poster"),
        slug=slug,
    )
    if not event.poster:
        raise Http404
    return _private_image_response(
        event.poster,
        filename=f"event-{event.pk}-poster",
    )


def public_event_image(_request, slug, image_id):
    image = get_object_or_404(
        DiocesanEventImage.objects.select_related("event").filter(
            event__in=public_events(),
            event__slug=slug,
        ),
        pk=image_id,
    )
    return _private_image_response(
        image.image,
        filename=f"event-{image.event_id}-image-{image.pk}",
    )
