from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.chairman.models import DiocesanNewsImage, DiocesanNewsItem
from apps.verification.storage import private_evidence_storage


def _actor_name(actor):
    return actor.get_full_name().strip() or actor.get_username()


def record_news_audit(*, item, actor, action, metadata=None):
    return AuditEvent.objects.create(
        actor=actor,
        actor_name_snapshot=_actor_name(actor) if actor else "Scheduled publication service",
        action=action,
        content_type=ContentType.objects.get_for_model(item),
        object_id=item.pk,
        diocese=item.diocese,
        metadata=metadata or {},
    )


@transaction.atomic
def save_diocesan_news_item(*, form, actor, diocese, intent, now=None):
    now = now or timezone.now()
    is_new = form.instance.pk is None
    item = form.save(commit=False)
    if is_new:
        item.diocese = diocese
        item.created_by = actor
        item.status = DiocesanNewsItem.Status.DRAFT
        item.slug = DiocesanNewsItem.new_slug(item.title)
        previous_event_id = None
        previous_cover_name = None
        previous_status = DiocesanNewsItem.Status.DRAFT
    else:
        if item.diocese_id != diocese.pk:
            raise ValidationError("This content belongs to another diocese.")
        previous = DiocesanNewsItem.objects.select_for_update().get(pk=item.pk)
        previous_event_id = previous.linked_event_id
        previous_cover_name = previous.cover_image.name
        previous_status = previous.status
        item.slug = previous.slug

    cover_uploaded = "cover_image" in form.changed_data and bool(
        form.cleaned_data.get("cover_image")
    )
    cover_removed = form.cleaned_data.get("clear_cover_image", False)
    if cover_removed:
        item.cover_image = None

    if previous_status == DiocesanNewsItem.Status.ARCHIVED:
        raise ValidationError("Archived content cannot be edited.")
    if intent == "draft":
        if not is_new and previous_status != DiocesanNewsItem.Status.DRAFT:
            raise ValidationError("Only draft content can be saved as a draft.")
        item.status = DiocesanNewsItem.Status.DRAFT
        item.scheduled_publish_at = None
        item.published_at = None
        item.published_by = None
    elif intent == "schedule":
        if previous_status == DiocesanNewsItem.Status.PUBLISHED:
            raise ValidationError("Unpublish this content before scheduling it again.")
        publish_at = item.scheduled_publish_at
        if not publish_at or publish_at <= now:
            raise ValidationError(
                {"scheduled_publish_at": "Choose a future publication date and time."}
            )
        if item.expires_at and item.expires_at <= publish_at:
            raise ValidationError(
                {"expires_at": "Expiry must be after the scheduled publication time."}
            )
        item.status = DiocesanNewsItem.Status.SCHEDULED
        item.published_at = None
        item.published_by = None
    elif intent == "publish":
        if item.expires_at and item.expires_at <= now:
            raise ValidationError(
                {"expires_at": "Expiry must be later than the publication time."}
            )
        item.status = DiocesanNewsItem.Status.PUBLISHED
        item.scheduled_publish_at = None
        item.published_at = now
        item.published_by = actor
    elif intent == "save":
        if is_new:
            item.status = DiocesanNewsItem.Status.DRAFT
        elif previous_status == DiocesanNewsItem.Status.SCHEDULED:
            if not item.scheduled_publish_at or item.scheduled_publish_at <= now:
                raise ValidationError(
                    {"scheduled_publish_at": "Use Publish now or choose a future time."}
                )
            if item.expires_at and item.expires_at <= item.scheduled_publish_at:
                raise ValidationError(
                    {"expires_at": "Expiry must be after scheduled publication."}
                )
            item.status = DiocesanNewsItem.Status.SCHEDULED
        else:
            item.status = previous_status
    else:
        raise ValidationError("Choose a valid content action.")

    item.updated_by = actor
    item.full_clean()
    item.save()
    form.save_m2m()

    changed_fields = sorted(
        field
        for field in form.changed_data
        if field not in {"cover_image", "clear_cover_image", "images"}
    )
    record_news_audit(
        item=item,
        actor=actor,
        action=(
            AuditEvent.Action.DIOCESAN_NEWS_CREATED
            if is_new
            else AuditEvent.Action.DIOCESAN_NEWS_UPDATED
        ),
        metadata={
            "changed_fields": changed_fields,
            "content_type": item.content_type,
            "visibility": item.visibility,
            "is_featured": item.is_featured,
            "is_urgent": item.is_urgent,
            "linked_event_id": item.linked_event_id,
            "status": item.status,
        },
    )
    if intent == "schedule":
        record_news_audit(
            item=item,
            actor=actor,
            action=AuditEvent.Action.DIOCESAN_NEWS_SCHEDULED,
            metadata={"scheduled_publish_at": item.scheduled_publish_at.isoformat()},
        )
    elif intent == "publish":
        record_news_audit(
            item=item,
            actor=actor,
            action=AuditEvent.Action.DIOCESAN_NEWS_PUBLISHED,
            metadata={"published_at": item.published_at.isoformat()},
        )
    if previous_event_id != item.linked_event_id:
        record_news_audit(
            item=item,
            actor=actor,
            action=AuditEvent.Action.DIOCESAN_NEWS_EVENT_LINKED,
            metadata={
                "previous_event_id": previous_event_id,
                "event_id": item.linked_event_id,
            },
        )
    if cover_uploaded or cover_removed:
        record_news_audit(
            item=item,
            actor=actor,
            action=AuditEvent.Action.DIOCESAN_NEWS_MEDIA_UPDATED,
            metadata={"operation": "removed" if cover_removed else "replaced" if previous_cover_name else "uploaded"},
        )
        if previous_cover_name:
            transaction.on_commit(
                lambda name=previous_cover_name: private_evidence_storage.delete(name)
            )
    return item


@transaction.atomic
def change_diocesan_news_status(*, item, actor, action, now=None):
    now = now or timezone.now()
    if action == "publish":
        if item.status == DiocesanNewsItem.Status.PUBLISHED:
            raise ValidationError("This content is already published.")
        if item.status == DiocesanNewsItem.Status.ARCHIVED:
            raise ValidationError("Archived content cannot be published.")
        if item.expires_at and item.expires_at <= now:
            raise ValidationError("Expired content cannot be published.")
        item.status = DiocesanNewsItem.Status.PUBLISHED
        item.published_at = now
        item.published_by = actor
        item.scheduled_publish_at = None
        audit_action = AuditEvent.Action.DIOCESAN_NEWS_PUBLISHED
        metadata = {"published_at": now.isoformat()}
    elif action == "unpublish":
        if item.status not in {
            DiocesanNewsItem.Status.PUBLISHED,
            DiocesanNewsItem.Status.SCHEDULED,
        }:
            raise ValidationError("Only published or scheduled content can be unpublished.")
        item.status = DiocesanNewsItem.Status.UNPUBLISHED
        item.scheduled_publish_at = None
        audit_action = AuditEvent.Action.DIOCESAN_NEWS_UNPUBLISHED
        metadata = {}
    elif action == "archive":
        if item.status == DiocesanNewsItem.Status.ARCHIVED:
            raise ValidationError("This content is already archived.")
        item.status = DiocesanNewsItem.Status.ARCHIVED
        item.scheduled_publish_at = None
        audit_action = AuditEvent.Action.DIOCESAN_NEWS_ARCHIVED
        metadata = {}
    else:
        raise ValidationError("Choose a valid content action.")

    item.updated_by = actor
    item.full_clean()
    item.save()
    record_news_audit(
        item=item,
        actor=actor,
        action=audit_action,
        metadata=metadata,
    )
    return item


@transaction.atomic
def add_diocesan_news_images(*, item, uploaded_images, actor):
    images = [
        DiocesanNewsImage(
            news_item=item,
            image=uploaded_image,
            uploaded_by=actor,
        )
        for uploaded_image in uploaded_images
    ]
    for image in images:
        image.full_clean()
        image.save()
    if images:
        record_news_audit(
            item=item,
            actor=actor,
            action=AuditEvent.Action.DIOCESAN_NEWS_MEDIA_UPDATED,
            metadata={"images_added": len(images)},
        )
    return images


@transaction.atomic
def remove_diocesan_news_image(*, image, actor):
    item = image.news_item
    image_name = image.image.name
    image.delete()
    transaction.on_commit(lambda: private_evidence_storage.delete(image_name))
    record_news_audit(
        item=item,
        actor=actor,
        action=AuditEvent.Action.DIOCESAN_NEWS_MEDIA_UPDATED,
        metadata={"images_removed": 1},
    )


@transaction.atomic
def publish_due_diocesan_news(*, now=None):
    now = now or timezone.now()
    due_items = list(
        DiocesanNewsItem.objects.select_for_update(skip_locked=True)
        .filter(
            status=DiocesanNewsItem.Status.SCHEDULED,
            scheduled_publish_at__lte=now,
        )
        .order_by("scheduled_publish_at", "pk")
    )
    published = 0
    archived = 0
    for item in due_items:
        item.scheduled_publish_at = None
        if item.expires_at and item.expires_at <= now:
            item.status = DiocesanNewsItem.Status.ARCHIVED
            action = AuditEvent.Action.DIOCESAN_NEWS_ARCHIVED
            metadata = {"reason": "Expired before scheduled publication."}
            archived += 1
        else:
            item.status = DiocesanNewsItem.Status.PUBLISHED
            item.published_at = now
            item.published_by = None
            action = AuditEvent.Action.DIOCESAN_NEWS_PUBLISHED
            metadata = {"published_at": now.isoformat(), "scheduled": True}
            published += 1
        item.updated_by = None
        item.save(
            update_fields=(
                "status",
                "scheduled_publish_at",
                "published_at",
                "published_by",
                "updated_by",
                "updated_at",
            )
        )
        record_news_audit(item=item, actor=None, action=action, metadata=metadata)
    return {"published": published, "archived": archived}
