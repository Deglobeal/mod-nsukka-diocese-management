"""Admin registrations for notification delivery records."""

from django.contrib import admin
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.utils import timezone

from apps.notifications.models import EmailNotification
from apps.notifications.services.email_outbox import process_email_outbox


@admin.register(EmailNotification)
class EmailNotificationAdmin(admin.ModelAdmin):
    list_display = (
        "created_at", "kind", "recipient_email", "parish_chairman_assignment",
        "status", "delivery_provider", "attempt_count", "next_attempt_at", "accepted_at",
    )
    list_filter = ("kind", "status", "created_at")
    search_fields = (
        "recipient_email",
        "application__public_reference",
        "parish_chairman_assignment__user__username",
        "parish_chairman_assignment__parish__name",
    )
    readonly_fields = (
        "application", "sponsor_verification", "kind", "recipient_email",
        "parish_chairman_assignment", "subject", "idempotency_key", "status", "attempt_count",
        "delivery_provider", "max_attempts", "next_attempt_at", "processing_started_at",
        "last_error", "gmail_message_id", "accepted_at", "created_at",
        "updated_at",
    )
    exclude = ("template_context",)
    ordering = ("-created_at",)
    actions = ("retry_failed_notifications",)

    @admin.action(
        description="Retry selected failed email notifications now",
        permissions=["retry"],
    )
    def retry_failed_notifications(self, request, queryset):
        retried = 0
        notification_ids = []
        for notification in queryset.filter(status=EmailNotification.Status.FAILED):
            if notification.sponsor_verification_id:
                profile = getattr(
                    notification.sponsor_verification.sponsor,
                    "profile", None,
                )
                recipient = (getattr(profile, "email", "") or "").strip()
            elif notification.parish_chairman_assignment_id:
                recipient = (
                    notification.parish_chairman_assignment.user.email or ""
                ).strip()
            else:
                recipient = (
                    (notification.application.email or "").strip()
                    if notification.application_id
                    else ""
                )
            try:
                validate_email(recipient)
            except ValidationError:
                continue
            notification.recipient_email = recipient
            notification.status = EmailNotification.Status.QUEUED
            notification.attempt_count = 0
            notification.next_attempt_at = timezone.now()
            notification.processing_started_at = None
            notification.last_error = ""
            notification.save(update_fields=(
                "recipient_email", "status", "attempt_count", "next_attempt_at",
                "processing_started_at", "last_error", "updated_at",
            ))
            retried += 1
            notification_ids.append(notification.pk)

        if not retried:
            self.message_user(
                request,
                "No selected failed notifications had a valid recipient email.",
                level=messages.WARNING,
            )
            return

        try:
            result = process_email_outbox(
                batch_size=min(retried, 250),
                simulate=False,
                notification_ids=notification_ids,
            )
        except RuntimeError:
            self.message_user(
                request,
                f"Requeued {retried} notification(s), but delivery could not start. They remain queued.",
                level=messages.ERROR,
            )
            return

        self.message_user(
            request,
            f"Retried {retried} notification(s): Gmail API accepted={result['accepted_by_gmail']}, "
            f"Gmail SMTP accepted={result['accepted_by_smtp']}, "
            f"retry scheduled={result['retry_scheduled']}, failed={result['failed']}.",
            level=(
                messages.SUCCESS
                if result["accepted_by_gmail"] or result["accepted_by_smtp"]
                else messages.WARNING
            ),
        )

    def has_retry_permission(self, request):
        return request.user.is_superuser

    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return False
