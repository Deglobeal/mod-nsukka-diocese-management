import hashlib

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.account_system.models import (
    InitialRegistrationAuthorization,
    OrganizationalUnit,
    PersonIdentity,
    PersonVerificationReview,
    RegistrationApplication,
)
from apps.account_system.services.membership_identity_allocation import (
    allocate_membership_identity,
)


def _hash_authorization_token(token):
    if not isinstance(token, str) or not token.strip():
        raise ValidationError(
            "A valid registration authorization token is required."
        )
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _get_registration_scope(
    *,
    membership_type,
    registered_parish_id=None,
    registered_diocese_id=None,
):
    if membership_type == PersonIdentity.MembershipType.PARISH:
        if not registered_parish_id or registered_diocese_id:
            raise ValidationError(
                "Parish Membership requires one Parish and no direct Diocese."
            )

        try:
            parish = (
                OrganizationalUnit.objects
                .select_related("parent__parent")
                .get(
                    pk=registered_parish_id,
                    unit_type=OrganizationalUnit.UnitType.PARISH,
                )
            )
        except OrganizationalUnit.DoesNotExist:
            raise ValidationError("The selected Parish does not exist.")

        return {
            "parish": parish,
            "diocese": None,
        }

    if membership_type == PersonIdentity.MembershipType.DIRECT_DIOCESE:
        if not registered_diocese_id or registered_parish_id:
            raise ValidationError(
                "Direct Diocese Membership requires one Diocese and no Parish."
            )

        try:
            diocese = OrganizationalUnit.objects.get(
                pk=registered_diocese_id,
                unit_type=OrganizationalUnit.UnitType.DIOCESE,
            )
        except OrganizationalUnit.DoesNotExist:
            raise ValidationError("The selected Diocese does not exist.")

        return {
            "parish": None,
            "diocese": diocese,
        }

    raise ValidationError("Select a valid membership type.")


def _resolve_verification_route(*, membership_type, applicant_category):
    special_categories = RegistrationApplication.DIRECT_DIOCESE_CATEGORIES

    if (
        membership_type == PersonIdentity.MembershipType.DIRECT_DIOCESE
        or applicant_category in special_categories
    ):
        return RegistrationApplication.VerificationRoute.DIOCESE_ONLY

    return RegistrationApplication.VerificationRoute.PARISH_DEANERY_DIOCESE


def _create_person_and_application(
    *,
    first_name,
    middle_name,
    last_name,
    membership_type,
    registered_parish_id,
    registered_diocese_id,
    applicant_category,
    email,
    phone_number,
    bootstrap,
):
    scope = _get_registration_scope(
        membership_type=membership_type,
        registered_parish_id=registered_parish_id,
        registered_diocese_id=registered_diocese_id,
    )

    person = PersonIdentity(
        first_name=(first_name or "").strip(),
        middle_name=(middle_name or "").strip(),
        last_name=(last_name or "").strip(),
        membership_type=membership_type,
        registered_parish=scope["parish"],
        registered_diocese=scope["diocese"],
        email=(email or "").strip(),
        phone_number=(phone_number or "").strip(),
    )
    person.full_clean()
    person.save()

    if bootstrap:
        route = RegistrationApplication.VerificationRoute.BOOTSTRAP_THREE_LEVEL
    else:
        route = _resolve_verification_route(
            membership_type=membership_type,
            applicant_category=applicant_category,
        )

    application = RegistrationApplication(
        person=person,
        applicant_category=applicant_category,
        verification_route=route,
    )
    application.full_clean()
    application.save()

    # The allocator is the sole owner of permanent membership ID allocation.
    membership_identity = allocate_membership_identity(person_id=person.pk)

    if route == RegistrationApplication.VerificationRoute.DIOCESE_ONLY:
        first_level = PersonVerificationReview.Level.DIOCESE
        organizational_unit = person.registered_diocese_unit
    else:
        first_level = PersonVerificationReview.Level.PARISH
        organizational_unit = person.registered_parish

    if organizational_unit is None:
        raise ValidationError(
            "The organizational unit required for the first verification "
            "review could not be resolved."
        )

    first_review = PersonVerificationReview(
        person=person,
        application=application,
        level=first_level,
        organizational_unit=organizational_unit,
    )
    first_review.full_clean()
    first_review.save()

    return {
        "person": person,
        "application": application,
        "membership_identity": membership_identity,
        "first_review": first_review,
    }


@transaction.atomic
def register_person(
    *,
    first_name,
    last_name,
    membership_type,
    applicant_category=RegistrationApplication.ApplicantCategory.GENERAL,
    registered_parish_id=None,
    registered_diocese_id=None,
    middle_name="",
    email="",
    phone_number="",
):
    """Register a person and submit the first pending review atomically."""

    return _create_person_and_application(
        first_name=first_name,
        middle_name=middle_name,
        last_name=last_name,
        membership_type=membership_type,
        registered_parish_id=registered_parish_id,
        registered_diocese_id=registered_diocese_id,
        applicant_category=applicant_category,
        email=email,
        phone_number=phone_number,
        bootstrap=False,
    )


def register_initial_person(
    *,
    token,
    first_name,
    last_name,
    registered_parish_id,
    applicant_category=RegistrationApplication.ApplicantCategory.GENERAL,
    middle_name="",
    email="",
    phone_number="",
):
    """
    Register the first Parish member using the one-time authorization.

    Successful token validation, member creation, membership ID allocation,
    first review, and authorization consumption are atomic. An expired
    authorization is marked expired before the validation error is raised.
    """

    token_hash = _hash_authorization_token(token)
    expired = False
    result = None

    with transaction.atomic():
        authorization = (
            InitialRegistrationAuthorization.objects
            .select_for_update()
            .filter(token_hash=token_hash)
            .first()
        )

        if authorization is None:
            raise ValidationError(
                "This registration authorization is invalid or no longer available."
            )

        if authorization.status != InitialRegistrationAuthorization.Status.ISSUED:
            raise ValidationError(
                "This registration authorization is invalid or no longer available."
            )

        now = timezone.now()

        if authorization.expires_at <= now:
            authorization.status = InitialRegistrationAuthorization.Status.EXPIRED
            authorization.save(update_fields=["status"])
            expired = True
        else:
            result = _create_person_and_application(
                first_name=first_name,
                middle_name=middle_name,
                last_name=last_name,
                membership_type=PersonIdentity.MembershipType.PARISH,
                registered_parish_id=registered_parish_id,
                registered_diocese_id=None,
                applicant_category=applicant_category,
                email=email,
                phone_number=phone_number,
                bootstrap=True,
            )

            authorization.status = InitialRegistrationAuthorization.Status.USED
            authorization.used_at = now
            authorization.used_by_person = result["person"]
            authorization.save(
                update_fields=["status", "used_at", "used_by_person"]
            )

            result["authorization"] = authorization

    if expired:
        raise ValidationError("This registration authorization has expired.")

    return result
