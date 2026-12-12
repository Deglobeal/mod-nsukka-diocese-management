"""Durable, idempotent email outbox records."""

from django.db import models
from django.utils import timezone


class EmailNotification(models.Model):
    class DeliveryProvider(models.TextChoices):
        GMAIL_API = "gmail_api", "Gmail API"
        GMAIL_SMTP = "gmail_smtp", "Gmail SMTP"

    class Kind(models.TextChoices):
        REGISTRATION_RECEIVED = "registration_received", "Registration received"
        SPONSOR_VERIFICATION = "sponsor_verification", "Sponsor verification"
        PARISH_VERIFIED = "parish_verified", "Parish verified"
        DEANERY_VERIFIED = "deanery_verified", "Deanery verified"
        DIOCESE_APPROVED = "diocese_approved", "Diocese approved"
        DIOCESE_REJECTED = "diocese_rejected", "Diocese rejected"
        ADDITIONAL_INFORMATION = "additional_information_required", "Additional information required"
        CHAIRMAN_ACTIVATION = "chairman_activation", "Commander account activation"
        PARISH_CHAIRMAN_APPOINTMENT = (
            "parish_chairman_appointment",
            "Parish Commander appointment",
        )
        ACCOUNT_SECURITY = "account_security", "Account security"
        OFFICE_ACCOUNT_INVITATION = (
            "office_account_invitation",
            "Office Account invitation",
        )
        MEMBER_ACCOUNT_SETUP = "member_account_setup", "Member account setup"
        PUBLIC_CONTACT = "public_contact", "Public contact enquiry"

    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        PROCESSING = "processing", "Processing"
        SIMULATED = "simulated", "Simulated (not sent)"
        ACCEPTED = "accepted", "Accepted by Gmail"
        FAILED = "failed", "Failed"
        NEEDS_REVIEW = "needs_review", "Needs review"

    application = models.ForeignKey(
        "verification.MembershipApplication",
        on_delete=models.PROTECT,
        related_name="email_notifications",
        null=True,
        blank=True,
    )
    sponsor_verification = models.ForeignKey(
        "notifications.SponsorVerification",
        on_delete=models.PROTECT,
        related_name="email_notifications",
        null=True,
        blank=True,
    )
    chairman_activation = models.ForeignKey(
        "identity_cards.ChairmanActivation",
        on_delete=models.PROTECT,
        related_name="email_notifications",
        null=True,
        blank=True,
    )
    parish_chairman_assignment = models.ForeignKey(
        "accounts.OfficeAssignment",
        on_delete=models.PROTECT,
        related_name="email_notifications",
        null=True,
        blank=True,
    )
    account_security_token = models.ForeignKey(
        "accounts.AccountSecurityToken", on_delete=models.PROTECT,
        related_name="email_notifications", null=True, blank=True,
    )
    office_account_invitation = models.ForeignKey(
        "account_system.OfficeAccountInvitation",
        on_delete=models.PROTECT,
        related_name="email_notifications",
        null=True,
        blank=True,
    )
    member_account_setup = models.ForeignKey(
        "members.MemberAccountSetup", on_delete=models.PROTECT,
        related_name="email_notifications", null=True, blank=True,
    )
    kind = models.CharField(max_length=40, choices=Kind.choices)
    recipient_email = models.EmailField(blank=True, default="")
    subject = models.CharField(max_length=200)
    template_context = models.JSONField(default=dict, blank=True)
    idempotency_key = models.CharField(max_length=180, unique=True)
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.QUEUED,
    )
    delivery_provider = models.CharField(
        max_length=20,
        choices=DeliveryProvider.choices,
        blank=True,
        default="",
    )
    attempt_count = models.PositiveSmallIntegerField(default=0)
    max_attempts = models.PositiveSmallIntegerField(default=5)
    next_attempt_at = models.DateTimeField(default=timezone.now)
    processing_started_at = models.DateTimeField(null=True, blank=True)
    last_error = models.CharField(max_length=500, blank=True, default="")
    gmail_message_id = models.CharField(max_length=200, blank=True, default="")
    accepted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["created_at", "pk"]
        verbose_name = "Email Notification"
        verbose_name_plural = "Email Notifications"
        indexes = [models.Index(fields=["status", "next_attempt_at"])]
        constraints = [
            models.UniqueConstraint(
                fields=("chairman_activation",),
                condition=models.Q(chairman_activation__isnull=False),
                name="uniq_chairman_activation_email",
            ),
            models.UniqueConstraint(
                fields=("parish_chairman_assignment",),
                condition=models.Q(parish_chairman_assignment__isnull=False),
                name="uniq_parish_chairman_assignment_email",
            ),
            models.UniqueConstraint(
                fields=("member_account_setup",),
                condition=models.Q(member_account_setup__isnull=False),
                name="uniq_member_account_setup_email",
            ),
        ]

    def __str__(self):
        recipient = self.recipient_email or "missing recipient"
        return f"{self.get_kind_display()} to {recipient} ({self.get_status_display()})"
