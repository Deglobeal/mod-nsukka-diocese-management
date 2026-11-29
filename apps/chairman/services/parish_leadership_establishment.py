from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import OfficeAssignment
from apps.audit.models import AuditEvent
from apps.chairman.services.parish_chairman_appointment import (
    appoint_parish_chairman,
)
from apps.identity_cards.models import OfficeAppointment, ReservedOffice
from apps.members.models import Member
from apps.notifications.models import SponsorVerification
from apps.organizations.models import Parish
from apps.verification.models import (
    MembershipApplication,
    MembershipApplicationCorrectionRequest,
    ParishLeadershipEstablishment,
)


_REVIEW_STAGES = {
    MembershipApplication.Stage.PARISH_REVIEW,
    MembershipApplication.Stage.DEANERY_REVIEW,
}


def _lock_current_diocesan_chairman(*, actor, diocese_id):
    if not (
        actor
        and getattr(actor, "is_authenticated", False)
        and getattr(actor, "is_active", False)
    ):
        raise PermissionDenied("An active authenticated account is required.")

    appointment = OfficeAppointment.objects.select_for_update().filter(
        reserved_office__diocese_id=diocese_id,
        reserved_office__office_type=ReservedOffice.OfficeType.DIOCESAN_CHAIRMAN,
        reserved_office__is_active=True,
        ended_at__isnull=True,
        member__status=Member.Status.ACTIVE,
        member__account_link__user=actor,
        member__account_link__is_active=True,
        member__account_link__user__is_active=True,
    ).filter(
        Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now())
    ).first()
    if appointment is None:
        raise PermissionDenied(
            "Only the active Diocesan Chairman can establish first Parish leadership."
        )
    return appointment


def _audit_scope(parish):
    return {
        "parish": parish,
        "deanery": parish.deanery,
        "diocese": parish.deanery.diocese,
    }


@transaction.atomic
def establish_first_parish_chairman(*, actor, application_id, reason, confirmed):
    """Advance one pending application to Diocese review for first-Chairman consideration."""
    if not confirmed:
        raise ValidationError("Confirm the exceptional first-Chairman review before continuing.")
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError("An explicit reason is required.")
    if len(reason) > 2000:
        raise ValidationError("The reason must not exceed 2,000 characters.")

    parish_id = (
        MembershipApplication.objects.filter(pk=application_id)
        .values_list("parish_id", flat=True)
        .first()
    )
    if parish_id is None:
        raise ValidationError("The application must belong to a Parish.")

    try:
        parish = Parish.objects.select_for_update().select_related(
            "deanery__diocese"
        ).get(pk=parish_id, is_active=True, deanery__is_active=True)
    except Parish.DoesNotExist as error:
        raise ValidationError("The application must belong to an active Parish.") from error

    _lock_current_diocesan_chairman(
        actor=actor,
        diocese_id=parish.deanery.diocese_id,
    )
    application = MembershipApplication.objects.select_for_update().get(
        pk=application_id
    )
    if application.parish_id != parish.pk or application.stage not in _REVIEW_STAGES:
        raise ValidationError(
            "Choose a pending Parish or Deanery review application for this Parish."
        )
    if application.member_id:
        raise ValidationError(
            "This exception is only available to applicants who are not already Members."
        )
    if MembershipApplicationCorrectionRequest.objects.filter(
        application=application,
        submitted_at__isnull=True,
        revoked_at__isnull=True,
        expires_at__gt=timezone.now(),
    ).exists():
        raise ValidationError(
            "This application is waiting for the applicant to resubmit requested corrections."
        )
    if SponsorVerification.objects.filter(
        application=application,
        status=SponsorVerification.Status.DISPUTED,
    ).exists():
        raise ValidationError(
            "This application cannot be advanced because its sponsor disputed it."
        )
    if OfficeAssignment.objects.select_for_update().filter(
        parish=parish,
        role=OfficeAssignment.Role.PARISH_ADMIN,
        is_active=True,
    ).exists():
        raise ValidationError(
            "This Parish already has an active Parish Chairman."
        )
    if ParishLeadershipEstablishment.objects.select_for_update().filter(
        parish=parish,
        status__in=(
            ParishLeadershipEstablishment.Status.AWAITING_DIOCESE,
            ParishLeadershipEstablishment.Status.READY_FOR_APPOINTMENT,
        ),
    ).exists():
        raise ValidationError(
            "Another first Parish Chairman establishment is already in progress."
        )

    original_stage = application.stage
    bypassed_stages = (
        [
            MembershipApplication.Stage.PARISH_REVIEW,
            MembershipApplication.Stage.DEANERY_REVIEW,
        ]
        if original_stage == MembershipApplication.Stage.PARISH_REVIEW
        else [MembershipApplication.Stage.DEANERY_REVIEW]
    )
    try:
        with transaction.atomic():
            establishment = ParishLeadershipEstablishment.objects.create(
                application=application,
                parish=parish,
                requested_by=actor,
                reason=reason,
                bypassed_stages=bypassed_stages,
            )
    except IntegrityError as error:
        raise ValidationError(
            "Another first Parish Chairman establishment is already in progress."
        ) from error

    application.stage = MembershipApplication.Stage.DIOCESE_REVIEW
    application.save(update_fields=("stage", "updated_at"))
    AuditEvent.objects.create(
        actor=actor,
        actor_name_snapshot=actor.get_full_name().strip() or actor.get_username(),
        action=AuditEvent.Action.PARISH_LEADERSHIP_ESTABLISHMENT_STARTED,
        content_type=ContentType.objects.get_for_model(MembershipApplication),
        object_id=application.pk,
        **_audit_scope(parish),
        metadata={
            "application_id": application.pk,
            "application_reference": application.public_reference,
            "applicant_name": application.applicant_name,
            "reason": reason,
            "from_stage": original_stage,
            "to_stage": MembershipApplication.Stage.DIOCESE_REVIEW,
            "bypassed_stages": bypassed_stages,
            "decision": "advanced_for_diocesan_final_review",
            "establishment_id": establishment.pk,
        },
    )
    return establishment


@transaction.atomic
def record_parish_leadership_final_decision(*, application, approved):
    """Keep the exception workflow in step with the normal Diocese decision."""
    establishment = ParishLeadershipEstablishment.objects.select_for_update().filter(
        application=application,
        status=ParishLeadershipEstablishment.Status.AWAITING_DIOCESE,
    ).first()
    if establishment is None:
        return None

    establishment.status = (
        ParishLeadershipEstablishment.Status.READY_FOR_APPOINTMENT
        if approved
        else ParishLeadershipEstablishment.Status.REJECTED
    )
    establishment.save(update_fields=("status", "updated_at"))
    return establishment


@transaction.atomic
def appoint_established_parish_chairman(*, actor, establishment_id, confirmed):
    """Create the office assignment after normal diocesan membership approval."""
    if not confirmed:
        raise ValidationError("Confirm the Parish Chairman appointment before continuing.")

    parish_id = ParishLeadershipEstablishment.objects.filter(
        pk=establishment_id
    ).values_list("parish_id", flat=True).first()
    if parish_id is None:
        raise ValidationError("The first Parish Chairman establishment was not found.")

    parish = Parish.objects.select_for_update().select_related(
        "deanery__diocese"
    ).get(pk=parish_id)
    establishment = ParishLeadershipEstablishment.objects.select_for_update(
        of=("self",)
    ).get(pk=establishment_id)
    application = MembershipApplication.objects.select_for_update(
        of=("self",)
    ).get(pk=establishment.application_id)
    member = (
        Member.objects.select_for_update(of=("self",))
        .filter(pk=application.member_id)
        .first()
        if application.member_id
        else None
    )
    _lock_current_diocesan_chairman(
        actor=actor,
        diocese_id=parish.deanery.diocese_id,
    )
    if (
        establishment.status
        != ParishLeadershipEstablishment.Status.READY_FOR_APPOINTMENT
        or application.stage != MembershipApplication.Stage.APPROVED
        or member is None
        or member.status != Member.Status.ACTIVE
        or member.parish_id != parish.pk
    ):
        raise ValidationError(
            "The applicant must receive Diocese final approval before appointment."
        )

    assignment, account_created = appoint_parish_chairman(
        actor=actor,
        parish_id=parish.pk,
        member_id=application.member_id,
        establishment_id=establishment.pk,
    )
    establishment.appointment = assignment
    establishment.status = ParishLeadershipEstablishment.Status.APPOINTED
    establishment.appointed_at = timezone.now()
    establishment.save(
        update_fields=("appointment", "status", "appointed_at", "updated_at")
    )
    AuditEvent.objects.create(
        actor=actor,
        actor_name_snapshot=actor.get_full_name().strip() or actor.get_username(),
        action=AuditEvent.Action.PARISH_CHAIRMAN_APPOINTED,
        content_type=ContentType.objects.get_for_model(OfficeAssignment),
        object_id=assignment.pk,
        **_audit_scope(parish),
        metadata={
            "application_id": application.pk,
            "application_reference": application.public_reference,
            "member_id": application.member_id,
            "reason": establishment.reason,
            "bypassed_stages": establishment.bypassed_stages,
            "decision": "appointed",
            "appointment_id": assignment.pk,
            "establishment_id": establishment.pk,
        },
    )
    return assignment, account_created
