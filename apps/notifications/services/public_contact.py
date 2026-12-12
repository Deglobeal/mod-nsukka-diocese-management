"""Queue public contact messages using the established email outbox."""

from django.core.validators import validate_email
from django.utils import timezone

from apps.core.services.institutional_branding import INSTITUTIONAL_BRANDING
from apps.notifications.models import EmailNotification


def queue_public_contact_message(*, form, submission_key):
    data = form.cleaned_data
    recipient = INSTITUTIONAL_BRANDING["email"]
    validate_email(recipient)
    return EmailNotification.objects.get_or_create(
        idempotency_key=f"public-contact:{submission_key}",
        defaults={
            "kind": EmailNotification.Kind.PUBLIC_CONTACT,
            "recipient_email": recipient,
            "subject": f"Public website enquiry: {data['subject']}",
            "template_context": {
                "contact_name": data["name"],
                "contact_email": data["email"],
                "contact_phone": data["phone"],
                "contact_subject": data["subject"],
                "contact_message": data["message"],
                "submitted_at": timezone.now().isoformat(),
            },
            "status": EmailNotification.Status.QUEUED,
            "next_attempt_at": timezone.now(),
        },
    )
