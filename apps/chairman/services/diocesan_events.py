import uuid

from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify

from apps.audit.models import AuditEvent
from apps.chairman.models import DiocesanEvent, DiocesanEventImage
from apps.verification.storage import private_evidence_storage


def _actor_name(actor):
    if actor is None:
        return "Scheduled publication service"
    return actor.get_full_name().strip() or actor.get_username()


def record_event_audit(*, event, actor, action, metadata=None):
    return AuditEvent.objects.create(
        actor=actor,
        actor_name_snapshot=_actor_name(actor),
        action=action,
        content_type=ContentType.objects.get_for_model(event),
        object_id=event.pk,
        diocese=event.diocese,
        metadata=metadata or {},
    )


@transaction.atomic
def save_diocesan_event(*, form, actor, diocese, intent, now=None):
    now = now or timezone.now()
    is_new = form.instance.pk is None
    event = form.save(commit=False)
    if is_new:
        event.diocese = diocese
        event.created_by = actor
        event.status = DiocesanEvent.Status.DRAFT
        event.slug = (
            f"{slugify(event.title)[:160].strip('-') or 'event'}-"
            f"{uuid.uuid4().hex[:12]}"
        )
    elif event.diocese_id != diocese.pk:
        raise ValidationError("This event belongs to another diocese.")

    previous_status = event.status
    previous_poster_name = (
        DiocesanEvent.objects.filter(pk=event.pk)
        .values_list("poster", flat=True)
        .first()
        if not is_new
        else None
    )
    poster_uploaded = (
        "poster" in form.changed_data
        and bool(form.cleaned_data.get("poster"))
    )
    poster_removed = bool(form.cleaned_data.get("clear_poster"))
    if poster_removed:
        event.poster = None

    if previous_status in {
        DiocesanEvent.Status.CANCELLED,
        DiocesanEvent.Status.COMPLETED,
    } and intent in {"draft", "schedule", "publish"}:
        raise ValidationError("Cancelled or completed events cannot be republished.")

    if intent == "draft":
        if not is_new and previous_status != DiocesanEvent.Status.DRAFT:
            raise ValidationError("Only draft events can be saved as drafts.")
        event.status = DiocesanEvent.Status.DRAFT
        event.scheduled_publish_at = None
    elif intent == "schedule":
        if previous_status == DiocesanEvent.Status.PUBLISHED:
            raise ValidationError("Unpublish this event before scheduling it again.")
        scheduled_at = event.scheduled_publish_at
        if not scheduled_at or scheduled_at <= now:
            raise ValidationError(
                {"scheduled_publish_at": "Choose a future publication date and time."}
            )
        if scheduled_at >= event.ends_at:
            raise ValidationError(
                {
                    "scheduled_publish_at": (
                        "The event must still be in progress when it is published."
                    )
                }
            )
        event.status = DiocesanEvent.Status.SCHEDULED
    elif intent == "publish":
        if event.ends_at <= now:
            raise ValidationError("An event that has ended cannot be published.")
        event.status = DiocesanEvent.Status.PUBLISHED
        event.published_at = now
        event.published_by = actor
        event.scheduled_publish_at = None
    elif intent == "save":
        if is_new:
            event.status = DiocesanEvent.Status.DRAFT
        if (
            event.status != DiocesanEvent.Status.SCHEDULED
            and event.scheduled_publish_at is not None
        ):
            raise ValidationError(
                {
                    "scheduled_publish_at": (
                        "Use Schedule publication to set an event publication time."
                    )
                }
            )
    else:
        raise ValidationError("Choose a valid event action.")

    event.updated_by = actor
    event.full_clean()
    event.save()
    form.save_m2m()

    record_event_audit(
        event=event,
        actor=actor,
        action=(
            AuditEvent.Action.DIOCESAN_EVENT_CREATED
            if is_new
            else AuditEvent.Action.DIOCESAN_EVENT_UPDATED
        ),
        metadata={
            "changed_fields": sorted(
                field
                for field in form.changed_data
                if field not in {"poster", "clear_poster"}
            ),
            "status": event.status,
        },
    )

    if poster_uploaded or poster_removed:
        record_event_audit(
            event=event,
            actor=actor,
            action=AuditEvent.Action.DIOCESAN_EVENT_POSTER_UPDATED,
            metadata={
                "operation": (
                    "removed"
                    if poster_removed
                    else "replaced"
                    if previous_poster_name
                    else "uploaded"
                ),
            },
        )
        if previous_poster_name:
            transaction.on_commit(
                lambda name=previous_poster_name: private_evidence_storage.delete(name)
            )

    if intent == "schedule":
        record_event_audit(
            event=event,
            actor=actor,
            action=AuditEvent.Action.DIOCESAN_EVENT_SCHEDULED,
            metadata={"scheduled_publish_at": event.scheduled_publish_at.isoformat()},
        )
    elif intent == "publish":
        record_event_audit(
            event=event,
            actor=actor,
            action=AuditEvent.Action.DIOCESAN_EVENT_PUBLISHED,
            metadata={"published_at": event.published_at.isoformat()},
        )
    return event


@transaction.atomic
def change_diocesan_event_status(*, event, actor, action, now=None, reason=""):
    now = now or timezone.now()
    if action == "unpublish":
        if event.status not in {
            DiocesanEvent.Status.PUBLISHED,
            DiocesanEvent.Status.SCHEDULED,
        }:
            raise ValidationError("Only published or scheduled events can be unpublished.")
        event.status = DiocesanEvent.Status.UNPUBLISHED
        event.scheduled_publish_at = None
        audit_action = AuditEvent.Action.DIOCESAN_EVENT_UNPUBLISHED
        metadata = {}
    elif action == "cancel":
        if event.status in {
            DiocesanEvent.Status.CANCELLED,
            DiocesanEvent.Status.COMPLETED,
        }:
            raise ValidationError("This event is already closed.")
        event.status = DiocesanEvent.Status.CANCELLED
        event.cancelled_at = now
        event.cancellation_reason = reason.strip()[:500]
        event.scheduled_publish_at = None
        audit_action = AuditEvent.Action.DIOCESAN_EVENT_CANCELLED
        metadata = {"reason": event.cancellation_reason}
    elif action == "complete":
        if event.status != DiocesanEvent.Status.PUBLISHED:
            raise ValidationError("Only a published event can be completed.")
        if event.ends_at > now:
            raise ValidationError("An event cannot be completed before it has ended.")
        event.status = DiocesanEvent.Status.COMPLETED
        event.completed_at = now
        audit_action = AuditEvent.Action.DIOCESAN_EVENT_COMPLETED
        metadata = {"completed_at": now.isoformat()}
    elif action == "publish":
        if event.status in {
            DiocesanEvent.Status.CANCELLED,
            DiocesanEvent.Status.COMPLETED,
        }:
            raise ValidationError("Cancelled or completed events cannot be published.")
        if event.ends_at <= now:
            raise ValidationError("An event that has ended cannot be published.")
        if event.visibility != DiocesanEvent.Visibility.PUBLIC:
            raise ValidationError("Change this event to public before publishing.")
        event.status = DiocesanEvent.Status.PUBLISHED
        event.published_at = now
        event.published_by = actor
        event.scheduled_publish_at = None
        audit_action = AuditEvent.Action.DIOCESAN_EVENT_PUBLISHED
        metadata = {"published_at": now.isoformat()}
    else:
        raise ValidationError("Choose a valid event action.")

    event.updated_by = actor
    event.full_clean()
    event.save()
    record_event_audit(
        event=event,
        actor=actor,
        action=audit_action,
        metadata=metadata,
    )
    return event


@transaction.atomic
def add_diocesan_event_images(*, event, uploaded_images, actor):
    images = [
        DiocesanEventImage(
            event=event,
            image=uploaded_image,
            uploaded_by=actor,
        )
        for uploaded_image in uploaded_images
    ]
    for image in images:
        image.full_clean()
        image.save()
    if images:
        record_event_audit(
            event=event,
            actor=actor,
            action=AuditEvent.Action.DIOCESAN_EVENT_GALLERY_UPDATED,
            metadata={"images_added": len(images)},
        )
    return images


@transaction.atomic
def remove_diocesan_event_image(*, image, actor):
    event = image.event
    image_name = image.image.name
    image.delete()
    transaction.on_commit(
        lambda: private_evidence_storage.delete(image_name)
    )
    record_event_audit(
        event=event,
        actor=actor,
        action=AuditEvent.Action.DIOCESAN_EVENT_GALLERY_UPDATED,
        metadata={"images_removed": 1},
    )


@transaction.atomic
def publish_due_diocesan_events(*, now=None):
    now = now or timezone.now()
    due_events = list(
        DiocesanEvent.objects.select_for_update(skip_locked=True)
        .filter(
            status=DiocesanEvent.Status.SCHEDULED,
            scheduled_publish_at__lte=now,
        )
        .order_by("scheduled_publish_at", "pk")
    )
    published_count = 0
    expired_count = 0
    for event in due_events:
        if event.ends_at <= now:
            event.status = DiocesanEvent.Status.UNPUBLISHED
            event.scheduled_publish_at = None
            event.updated_by = None
            event.save(update_fields=("status", "scheduled_publish_at", "updated_by", "updated_at"))
            record_event_audit(
                event=event,
                actor=None,
                action=AuditEvent.Action.DIOCESAN_EVENT_UNPUBLISHED,
                metadata={"reason": "Event ended before scheduled publication."},
            )
            expired_count += 1
            continue
        event.status = DiocesanEvent.Status.PUBLISHED
        event.published_at = now
        event.published_by = None
        event.scheduled_publish_at = None
        event.updated_by = None
        event.save(
            update_fields=(
                "status",
                "published_at",
                "published_by",
                "scheduled_publish_at",
                "updated_by",
                "updated_at",
            )
        )
        record_event_audit(
            event=event,
            actor=None,
            action=AuditEvent.Action.DIOCESAN_EVENT_PUBLISHED,
            metadata={"published_at": now.isoformat(), "scheduled": True},
        )
        published_count += 1
    return {"published": published_count, "expired": expired_count}


@transaction.atomic
def complete_ended_diocesan_events(*, now=None):
    now = now or timezone.now()
    events = list(
        DiocesanEvent.objects.select_for_update(skip_locked=True)
        .filter(
            status=DiocesanEvent.Status.PUBLISHED,
            ends_at__lte=now,
        )
        .order_by("ends_at", "pk")
    )
    for event in events:
        event.status = DiocesanEvent.Status.COMPLETED
        event.completed_at = now
        event.updated_by = None
        event.save(update_fields=("status", "completed_at", "updated_by", "updated_at"))
        record_event_audit(
            event=event,
            actor=None,
            action=AuditEvent.Action.DIOCESAN_EVENT_COMPLETED,
            metadata={"completed_at": now.isoformat(), "automatic": True},
        )
    return len(events)
