from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.account_system.models import (
    Account,
    OfficeAccount,
    OfficeAppointment,
    OrganizationalUnit,
    PersonIdentity,
    PersonVerificationReview,
    RegistrationApplication,
)
from apps.account_system.services.initial_registration import (
    _superuser_snapshot,
)


REVIEW_CAPABILITY = "account_system.verification.review"

VERIFICATION_LEVEL_ORDER = [
    PersonVerificationReview.Level.PARISH,
    PersonVerificationReview.Level.DEANERY,
    PersonVerificationReview.Level.DIOCESE,
]


def _person_verification_units(person):
    if person.membership_type == PersonIdentity.MembershipType.DIRECT_DIOCESE:
        diocese = person.registered_diocese

        if (
            not diocese
            or diocese.unit_type != OrganizationalUnit.UnitType.DIOCESE
        ):
            raise ValidationError(
                "The person's registered Diocese is invalid."
            )

        return {
            PersonVerificationReview.Level.PARISH: None,
            PersonVerificationReview.Level.DEANERY: None,
            PersonVerificationReview.Level.DIOCESE: diocese,
        }

    parish = person.registered_parish
    deanery = parish.parent if parish else None
    diocese = deanery.parent if deanery else None

    if (
        not parish
        or parish.unit_type != OrganizationalUnit.UnitType.PARISH
        or not deanery
        or deanery.unit_type != OrganizationalUnit.UnitType.DEANERY
        or not diocese
        or diocese.unit_type != OrganizationalUnit.UnitType.DIOCESE
    ):
        raise ValidationError(
            "The person's registered Parish does not have a valid "
            "Parish → Deanery → Diocese hierarchy."
        )

    return {
        PersonVerificationReview.Level.PARISH: parish,
        PersonVerificationReview.Level.DEANERY: deanery,
        PersonVerificationReview.Level.DIOCESE: diocese,
    }


def _application_levels(application):
    if not isinstance(application, RegistrationApplication):
        raise ValidationError({
            "application": "A valid registration application is required."
        })

    if application.verification_route == (
        RegistrationApplication.VerificationRoute.PARISH_DEANERY_DIOCESE
    ):
        return [
            PersonVerificationReview.Level.PARISH,
            PersonVerificationReview.Level.DEANERY,
            PersonVerificationReview.Level.DIOCESE,
        ]

    if application.verification_route == (
        RegistrationApplication.VerificationRoute.DIOCESE_ONLY
    ):
        return [PersonVerificationReview.Level.DIOCESE]

    if application.verification_route == (
        RegistrationApplication.VerificationRoute.BOOTSTRAP_THREE_LEVEL
    ):
        return [
            PersonVerificationReview.Level.PARISH,
            PersonVerificationReview.Level.DEANERY,
            PersonVerificationReview.Level.DIOCESE,
        ]

    raise ValidationError({
        "application": "The registration application has an invalid verification route."
    })


def _validate_application_person(application, person):
    if application.person_id != person.pk:
        raise ValidationError(
            "The registration application does not belong to this person."
        )

    application.full_clean()
    return _application_levels(application)


def _require_office_capability(office_account, capability, required_unit):
    if not isinstance(office_account, OfficeAccount):
        raise ValidationError("A valid Office Account is required.")

    try:
        office_account = (
            OfficeAccount.objects.select_for_update()
            .select_related(
                "account",
                "appointment__office",
                "appointment__organizational_unit",
            )
            .get(pk=office_account.pk)
        )
    except OfficeAccount.DoesNotExist:
        raise ValidationError("A valid Office Account is required.")

    appointment = office_account.appointment
    account = office_account.account
    now = timezone.now()

    if (
        account.account_type != Account.AccountType.OFFICE
        or account.status != Account.Status.ACTIVE
        or appointment.status != OfficeAppointment.Status.ACTIVE
        or appointment.starts_at > now
        or (appointment.ends_at and appointment.ends_at < now)
        or not appointment.office.is_active
        or not appointment.organizational_unit.is_active
    ):
        raise ValidationError(
            "The Office Account must belong to a currently active appointment."
        )

    capabilities = appointment.office.permission_config.get(
        "capabilities", []
    )
    if not isinstance(capabilities, list) or capability not in capabilities:
        raise ValidationError(
            "This Office Account does not have the required capability."
        )

    if appointment.organizational_unit_id != required_unit.pk:
        raise ValidationError(
            "This Office Account is not authorized for the required "
            "organizational scope."
        )

    return office_account


def _require_previous_level_approved(
    *,
    person,
    application,
    level,
    units,
    route_levels,
):
    if level not in route_levels:
        raise ValidationError(
            {"level": "This verification level is not part of the application's route."}
        )

    current_index = route_levels.index(level)

    if current_index == 0:
        return

    previous_level = route_levels[current_index - 1]
    previous_unit = units[previous_level]

    previous_approved = PersonVerificationReview.objects.filter(
        person=person,
        application=application,
        level=previous_level,
        organizational_unit=previous_unit,
        status=PersonVerificationReview.Status.APPROVED,
    ).exists()

    if not previous_approved:
        raise ValidationError(
            f"{previous_level.title()} verification must be approved "
            "for this registration application before this level can proceed."
        )


def _lock_review_person(review):
    try:
        return (
            PersonIdentity.objects.select_for_update(of=("self",))
            .select_related("registered_parish__parent__parent", "registered_diocese")
            .get(pk=review.person_id)
        )
    except (PersonIdentity.DoesNotExist, AttributeError):
        raise ValidationError({"review": "The review's person no longer exists."})


def _lock_pending_review(review, person):
    try:
        locked_review = (
            PersonVerificationReview.objects.select_for_update(of=("self",))
            .select_related("application")
            .get(pk=review.pk, person=person)
        )
    except PersonVerificationReview.DoesNotExist:
        raise ValidationError({"review": "The verification review does not exist."})

    if locked_review.status != PersonVerificationReview.Status.PENDING:
        raise ValidationError("This verification review has already been decided.")

    if not locked_review.application_id:
        raise ValidationError(
            {"review": "This review is not linked to a registration application."}
        )

    return locked_review


@transaction.atomic
def submit_person_verification_review(*, person, application, level):
    if not isinstance(person, PersonIdentity):
        raise ValidationError({"person": "A valid person is required."})

    try:
        person = (
            PersonIdentity.objects.select_for_update(of=("self",))
            .select_related("registered_parish__parent__parent", "registered_diocese")
            .get(pk=person.pk)
        )
    except PersonIdentity.DoesNotExist:
        raise ValidationError({"person": "The selected person does not exist."})

    if not isinstance(application, RegistrationApplication):
        raise ValidationError({
            "application": "A valid registration application is required."
        })

    try:
        application = RegistrationApplication.objects.select_for_update().get(
            pk=application.pk
        )
    except RegistrationApplication.DoesNotExist:
        raise ValidationError({
            "application": "The selected registration application does not exist."
        })

    route_levels = _validate_application_person(application, person)

    if level not in PersonVerificationReview.Level.values:
        raise ValidationError({"level": "Invalid verification level."})

    if level not in route_levels:
        raise ValidationError({
            "level": "This verification level is not part of the application's route."
        })

    units = _person_verification_units(person)
    unit = units[level]

    if unit is None:
        raise ValidationError(
            "The organizational unit for this verification level is unavailable."
        )

    _require_previous_level_approved(
        person=person,
        application=application,
        level=level,
        units=units,
        route_levels=route_levels,
    )

    if not unit.is_active:
        raise ValidationError(
            "The organizational unit for this verification level is inactive."
        )

    if PersonVerificationReview.objects.filter(
        person=person,
        application=application,
        level=level,
        organizational_unit=unit,
        status=PersonVerificationReview.Status.PENDING,
    ).exists():
        raise ValidationError(
            "A pending review already exists for this application and verification level."
        )

    review = PersonVerificationReview(
        person=person,
        application=application,
        level=level,
        organizational_unit=unit,
    )
    review.full_clean()
    review.save()
    return review


def _prepare_review_decision(*, review, allowed_route):
    if not isinstance(review, PersonVerificationReview):
        raise ValidationError({"review": "A valid verification review is required."})

    person = _lock_review_person(review)
    review = _lock_pending_review(review, person)

    application = review.application
    route_levels = _validate_application_person(application, person)

    if application.verification_route not in allowed_route:
        raise ValidationError(
            "This decision method is not permitted for the application's verification route."
        )

    units = _person_verification_units(person)
    expected_unit = units.get(review.level)

    if (
        review.level not in route_levels
        or not expected_unit
        or expected_unit.pk != review.organizational_unit_id
    ):
        raise ValidationError(
            "The review does not match the person's current verification scope."
        )

    _require_previous_level_approved(
        person=person,
        application=application,
        level=review.level,
        units=units,
        route_levels=route_levels,
    )

    if not expected_unit.is_active:
        raise ValidationError(
            "The organizational unit for this verification level is inactive."
        )

    return person, review, expected_unit


def _save_review_decision(
    *,
    review,
    approved,
    remarks,
    reviewer_type,
    reviewing_office_account=None,
    actor_identifier="",
    actor_label="",
):
    review.status = (
        PersonVerificationReview.Status.APPROVED
        if approved
        else PersonVerificationReview.Status.REJECTED
    )
    review.reviewer_type = reviewer_type
    review.reviewing_office_account = reviewing_office_account
    review.bootstrap_actor_identifier = actor_identifier
    review.bootstrap_actor_label = actor_label
    review.remarks = (remarks or "").strip()
    review.decided_at = timezone.now()
    review.full_clean()
    review.save(
        update_fields=[
            "status",
            "reviewer_type",
            "reviewing_office_account",
            "bootstrap_actor_identifier",
            "bootstrap_actor_label",
            "remarks",
            "decided_at",
        ]
    )
    return review


@transaction.atomic
def decide_person_verification_review(
    *,
    review,
    reviewing_office_account,
    approved,
    remarks="",
):
    _, review, expected_unit = _prepare_review_decision(
        review=review,
        allowed_route={
            RegistrationApplication.VerificationRoute.PARISH_DEANERY_DIOCESE,
            RegistrationApplication.VerificationRoute.DIOCESE_ONLY,
        },
    )

    reviewer = _require_office_capability(
        reviewing_office_account,
        REVIEW_CAPABILITY,
        expected_unit,
    )

    return _save_review_decision(
        review=review,
        approved=approved,
        remarks=remarks,
        reviewer_type=PersonVerificationReview.ReviewerType.OFFICE_ACCOUNT,
        reviewing_office_account=reviewer,
    )


@transaction.atomic
def decide_bootstrap_person_verification_review(
    *,
    review,
    actor,
    approved,
    remarks="",
):
    actor_identifier, actor_label = _superuser_snapshot(actor)

    _, review, _ = _prepare_review_decision(
        review=review,
        allowed_route={
            RegistrationApplication.VerificationRoute.BOOTSTRAP_THREE_LEVEL,
        },
    )

    return _save_review_decision(
        review=review,
        approved=approved,
        remarks=remarks,
        reviewer_type=PersonVerificationReview.ReviewerType.SYSTEM_SUPERUSER,
        actor_identifier=actor_identifier,
        actor_label=actor_label,
    )
