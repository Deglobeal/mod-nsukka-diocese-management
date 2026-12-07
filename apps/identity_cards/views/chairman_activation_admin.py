from django.contrib import admin, messages
from django.contrib.admin.models import ADDITION, LogEntry
from django.contrib.admin.views.decorators import staff_member_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Q
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from apps.identity_cards.models import (
    ChairmanActivation,
    ChairmanActivationDelivery,
    OfficeAppointment,
    ReservedOffice,
)
from apps.identity_cards.services.chairman_activation import (
    OFFICE_IDENTIFIER,
    issue_chairman_activation,
    retry_chairman_activation_email,
)
from apps.members.models import Member
from apps.notifications.models import (
    EmailNotification,
    SMSNotification,
    WhatsAppNotification,
)


def _sync_outbox_status(delivery):
    if delivery.channel == ChairmanActivationDelivery.Channel.EMAIL:
        notification = EmailNotification.objects.filter(
            chairman_activation_id=delivery.activation_id,
        ).first()
        if notification is None:
            return
        delivery.status = {
            EmailNotification.Status.QUEUED: ChairmanActivationDelivery.Status.QUEUED,
            EmailNotification.Status.PROCESSING: ChairmanActivationDelivery.Status.PENDING,
            EmailNotification.Status.SIMULATED: ChairmanActivationDelivery.Status.SIMULATED,
            EmailNotification.Status.ACCEPTED: ChairmanActivationDelivery.Status.ACCEPTED,
            EmailNotification.Status.FAILED: ChairmanActivationDelivery.Status.FAILED,
            EmailNotification.Status.NEEDS_REVIEW: ChairmanActivationDelivery.Status.NEEDS_REVIEW,
        }[notification.status]
        delivery.attempt_count = notification.attempt_count
        delivery.provider_message_id = notification.gmail_message_id[:150]
        delivery.last_error = notification.last_error[:500]
        delivery.save(update_fields=(
            "status", "attempt_count", "provider_message_id", "last_error", "updated_at"
        ))
        return
    model = {
        ChairmanActivationDelivery.Channel.SMS: SMSNotification,
        ChairmanActivationDelivery.Channel.WHATSAPP: WhatsAppNotification,
    }.get(delivery.channel)
    if model is None:
        return
    notification = model.objects.filter(idempotency_key=delivery.idempotency_key).first()
    if notification is None:
        return
    delivery.status = notification.status
    delivery.attempt_count = notification.attempt_count
    delivery.provider_message_id = notification.provider_message_id
    delivery.last_error = notification.last_error[:500]
    delivery.save(update_fields=(
        "status", "attempt_count", "provider_message_id", "last_error", "updated_at"
    ))


@staff_member_required
@require_http_methods(["GET", "POST"])
def chairman_activation_admin(request):
    if not request.user.is_active or not request.user.is_superuser:
        raise PermissionDenied

    appointment = OfficeAppointment.objects.filter(
        reserved_office__official_identifier=OFFICE_IDENTIFIER,
        reserved_office__office_type=ReservedOffice.OfficeType.DIOCESAN_COMMANDER,
        reserved_office__is_active=True,
        appointed_at__lte=timezone.now(),
        ended_at__isnull=True,
        member__status=Member.Status.ACTIVE,
    ).filter(
        Q(expires_at__isnull=True)
        | Q(expires_at__gt=timezone.now())
    ).select_related(
        "member__membership_identity", "reserved_office", "appointed_by"
    ).first()
    error_message = ""
    if request.method == "POST":
        if not appointment:
            error_message = "There is no current first Commander appointment to activate."
        elif request.POST.get("action") == "retry_email":
            try:
                notification = retry_chairman_activation_email(
                    appointment_id=appointment.pk,
                    activation_id=request.POST.get("activation_id"),
                    actor=request.user,
                )
            except (ValidationError, PermissionDenied) as error:
                error_message = "; ".join(getattr(error, "messages", [str(error)]))
            else:
                messages.success(
                    request,
                    "The failed activation email was queued for retry. Check its current status below; queued does not mean delivered.",
                )
                return redirect(reverse("chairman_activation_admin"))
        elif request.POST.get("action") == "issue_or_resend":
            previous = ChairmanActivation.objects.filter(
                appointment=appointment,
            ).order_by("-created_at", "-pk").first()
            try:
                activation, user = issue_chairman_activation(
                    appointment_id=appointment.pk,
                    actor=request.user,
                )
            except (ValidationError, PermissionDenied) as error:
                error_message = "; ".join(getattr(error, "messages", [str(error)]))
            else:
                if not previous or previous.pk != activation.pk:
                    LogEntry.objects.log_actions(
                        user_id=request.user.pk,
                        queryset=OfficeAppointment.objects.filter(pk=appointment.pk),
                        action_flag=ADDITION,
                        change_message=(
                            f"Issued Commander activation for linked account "
                            f"{user.get_username()} (activation record {activation.pk})."
                        ),
                    )
                    success_message = (
                        "Activation processing completed. Check the email status below. "
                        "Gmail acceptance confirms API acceptance, not inbox delivery."
                    )
                else:
                    success_message = (
                        "The existing activation was retained; no duplicate account or "
                        "activation token was created."
                    )
                messages.success(request, success_message)
                return redirect(reverse("chairman_activation_admin"))
        else:
            error_message = "Choose a valid activation action."

    activations = []
    if appointment:
        activations = list(
            ChairmanActivation.objects.filter(appointment=appointment)
            .select_related("user", "created_by")
            .prefetch_related("deliveries", "audit_events")
        )
        for activation in activations:
            for delivery in activation.deliveries.all():
                _sync_outbox_status(delivery)
        activations.reverse()
    latest = activations[-1] if activations else None
    latest_email_delivery = None
    latest_email_outbox = None
    if latest:
        latest_email_delivery = next(
            (
                delivery for delivery in latest.deliveries.all()
                if delivery.channel == ChairmanActivationDelivery.Channel.EMAIL
            ),
            None,
        )
        latest_email_outbox = EmailNotification.objects.filter(
            chairman_activation=latest,
            kind=EmailNotification.Kind.CHAIRMAN_ACTIVATION,
        ).first()
    context = {
        **admin.site.each_context(request),
        "title": "First Commander Account Activation",
        "appointment": appointment,
        "activations": activations,
        "latest_activation": latest,
        "latest_email_delivery": latest_email_delivery,
        "latest_email_outbox": latest_email_outbox,
        "error_message": error_message,
    }
    return render(request, "admin/chairman_activation_admin.html", context)
