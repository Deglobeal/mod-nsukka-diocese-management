from django.core.exceptions import ValidationError
from django.db import transaction

from apps.account_system.models import (
    OfficeAppointment,
    OfficeDefinition,
    OrganizationalUnit,
    PersonIdentity,
    PersonVerificationReview,
    RegistrationApplication,
)
from apps.account_system.services.organizational_units import (
    validate_office_assignment,
)
from apps.account_system.services.verification import (
    _application_levels,
    _person_verification_units,
    _validate_application_person,
)


def _registered_diocese(person):
    diocese = person.registered_diocese_unit

    if (
        not diocese
        or diocese.unit_type != OrganizationalUnit.UnitType.DIOCESE
    ):
        raise ValidationError(
            "The person's Parish or direct Diocese registration does not "
            "resolve to a valid Diocese."
        )

    return diocese


@transaction.atomic
def _validate_ordinary_appointment_eligibility(
    *,
    person,
    office,
    organizational_unit,
    starts_at,
    verification_review,
    ends_at=None,
):
    if not isinstance(verification_review, PersonVerificationReview):
        raise ValidationError({
            "verification_review": (
                "An approved Diocese verification review is required."
            )
        })

    try:
        person = (
            PersonIdentity.objects.select_for_update(of=("self",))
            .select_related(
                "registered_parish__parent__parent",
                "registered_diocese",
            )
            .get(pk=person.pk)
        )
    except (PersonIdentity.DoesNotExist, AttributeError):
        raise ValidationError({"person": "The selected person does not exist."})

    try:
        office = OfficeDefinition.objects.select_for_update().get(
            pk=office.pk
        )
    except (OfficeDefinition.DoesNotExist, AttributeError):
        raise ValidationError({"office": "The selected office does not exist."})

    try:
        organizational_unit = (
            OrganizationalUnit.objects.select_for_update(of=("self",))
            .select_related("parent__parent")
            .get(pk=organizational_unit.pk)
        )
    except (OrganizationalUnit.DoesNotExist, AttributeError):
        raise ValidationError({
            "organizational_unit": (
                "The selected organizational unit does not exist."
            )
        })

    validate_office_assignment(office, organizational_unit)

    try:
        verification_review = (
            PersonVerificationReview.objects.select_for_update()
            .select_related("organizational_unit")
            .get(pk=verification_review.pk)
        )
    except PersonVerificationReview.DoesNotExist:
        raise ValidationError({
            "verification_review": "The verification review does not exist."
        })

    registered_diocese = _registered_diocese(person)

    if (
        verification_review.person_id != person.pk
        or verification_review.level != PersonVerificationReview.Level.DIOCESE
        or verification_review.organizational_unit_id != registered_diocese.pk
        or verification_review.status != PersonVerificationReview.Status.APPROVED
        or verification_review.reviewer_type not in (
            PersonVerificationReview.ReviewerType.OFFICE_ACCOUNT,
            PersonVerificationReview.ReviewerType.SYSTEM_SUPERUSER,
        )
        or not verification_review.decided_at
        or (
            verification_review.reviewer_type
            == PersonVerificationReview.ReviewerType.OFFICE_ACCOUNT
            and not verification_review.reviewing_office_account_id
        )
        or (
            verification_review.reviewer_type
            == PersonVerificationReview.ReviewerType.SYSTEM_SUPERUSER
            and not (
                verification_review.bootstrap_actor_identifier
                and verification_review.bootstrap_actor_label
            )
        )
    ):
        raise ValidationError({
            "verification_review": (
                "Appointment eligibility requires this person's final "
                "approved Diocese verification record, with its responsible "
                "reviewing authority and decision date recorded."
            )
        })

    if not verification_review.application_id:
        raise ValidationError({
            "verification_review": (
                "Ordinary appointment eligibility requires a Diocese review "
                "linked to the person's registration application."
            )
        })

    try:
        application = (
            RegistrationApplication.objects.select_for_update()
            .get(pk=verification_review.application_id)
        )
    except RegistrationApplication.DoesNotExist:
        raise ValidationError({
            "verification_review": (
                "The review's registration application does not exist."
            )
        })

    if application.person_id != person.pk:
        raise ValidationError({
            "verification_review": (
                "The registration application does not belong to this person."
            )
        })

    route_levels = _validate_application_person(application, person)

    if (
        not route_levels
        or route_levels[-1] != PersonVerificationReview.Level.DIOCESE
    ):
        raise ValidationError({
            "verification_review": (
                "Ordinary appointment eligibility requires a completed "
                "verification route ending at the Diocese."
            )
        })

    units = _person_verification_units(person)

    for required_level in route_levels:
        required_unit = units.get(required_level)

        if required_unit is None:
            raise ValidationError({
                "verification_review": (
                    "The organizational scope for the registration "
                    "verification route is incomplete."
                )
            })

        approved_stage_exists = PersonVerificationReview.objects.filter(
            person=person,
            application=application,
            level=required_level,
            organizational_unit=required_unit,
            status=PersonVerificationReview.Status.APPROVED,
        ).exists()

        if not approved_stage_exists:
            raise ValidationError({
                "verification_review": (
                    f"{required_level.title()} verification must be approved "
                    "for this person and registration application before "
                    "an ordinary appointment can be created."
                )
            })

    appointment = OfficeAppointment(
        person=person,
        office=office,
        organizational_unit=organizational_unit,
        verification_review=verification_review,
        starts_at=starts_at,
        ends_at=ends_at,
        status=OfficeAppointment.Status.PENDING,
    )
    appointment.full_clean()

    return person, office, organizational_unit, verification_review


def create_office_appointment(*args, **kwargs):
    raise ValidationError(
        "Ordinary appointments must be created through the Diocesan "
        "appointment decision service."
    )
