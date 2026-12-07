from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import OfficeAssignment
from apps.identity_cards.models import OfficeAppointment, ReservedOffice
from apps.members.models import Member
from apps.organizations.models import Diocese
from apps.verification.models import MembershipApplication


ROLE_FOR_STAGE = {
    MembershipApplication.Stage.PARISH_REVIEW:
        OfficeAssignment.Role.PARISH_ADMIN,
    MembershipApplication.Stage.DEANERY_REVIEW:
        OfficeAssignment.Role.DEANERY_ADMIN,
    MembershipApplication.Stage.DIOCESE_REVIEW:
        OfficeAssignment.Role.DIOCESE_ADMIN,
}

LEGACY_DIOCESAN_CHAIRMAN_OFFICE_TYPE = "diocesan_chairman"
DIOCESAN_COMMANDER_OFFICE_TYPES = (
    ReservedOffice.OfficeType.DIOCESAN_COMMANDER,
    LEGACY_DIOCESAN_CHAIRMAN_OFFICE_TYPE,
)


def get_active_diocesan_commander_appointments(*, user, now=None):
    """Return active new or legacy Diocesan Commander appointments for a user."""
    if (
        user is None
        or not getattr(user, "is_authenticated", False)
        or not getattr(user, "is_active", False)
    ):
        return OfficeAppointment.objects.none()

    now = now or timezone.now()
    return (
        OfficeAppointment.objects.filter(
            reserved_office__office_type__in=DIOCESAN_COMMANDER_OFFICE_TYPES,
            reserved_office__is_active=True,
            member__status=Member.Status.ACTIVE,
            member__account_link__user=user,
            member__account_link__is_active=True,
            appointed_at__lte=now,
            ended_at__isnull=True,
        )
        .filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))
    )


def authorize_diocese_chairman(*, user):
    """Return the Dioceses covered by a current Commander appointment."""
    if (
        user is None
        or not getattr(user, "is_authenticated", False)
        or not getattr(user, "is_active", False)
    ):
        raise PermissionDenied("An authenticated Diocesan Commander is required.")

    diocese_ids = tuple(
        get_active_diocesan_commander_appointments(user=user)
        .order_by()
        .values_list("reserved_office__diocese_id", flat=True)
        .distinct()
    )
    if not diocese_ids:
        raise PermissionDenied(
            "An active Diocesan Commander appointment is required to access "
            "this dashboard."
        )

    return diocese_ids


def authorize_membership_reviewer(*, user, application, review_level):
    """Require valid authority at the application's review level."""
    if user is None or not getattr(user, "is_authenticated", False):
        raise PermissionDenied("An authenticated reviewer is required.")

    expected_role = ROLE_FOR_STAGE.get(application.stage)
    if expected_role is None:
        raise PermissionDenied(
            "This application is not awaiting an organizational review."
        )

    expected_level = {
        MembershipApplication.Stage.PARISH_REVIEW: "parish",
        MembershipApplication.Stage.DEANERY_REVIEW: "deanery",
        MembershipApplication.Stage.DIOCESE_REVIEW: "diocese",
    }[application.stage]

    if review_level != expected_level:
        raise PermissionDenied(
            "The review level does not match the application's current stage."
        )

    parish = application.parish
    if parish is None and application.member_id:
        parish = application.member.parish

    if parish is None:
        if (
            application.stage != MembershipApplication.Stage.DIOCESE_REVIEW
            or application.category
            not in MembershipApplication.CATEGORIES_WITH_OPTIONAL_ORGANIZATION
            or review_level != "diocese"
        ):
            raise PermissionDenied(
                "This application has no Parish for local review."
            )
        deanery = application.deanery
        if deanery is None and application.member_id:
            deanery = application.member.deanery
        diocese = (
            deanery.diocese
            if deanery
            else Diocese.objects.filter(code="036").first()
        )
        if diocese is None:
            raise PermissionDenied(
                "The Nsukka Diocese is not available for this review."
            )
        try:
            authorized_dioceses = authorize_diocese_chairman(user=user)
        except PermissionDenied:
            authorized_dioceses = ()
        if diocese.pk not in authorized_dioceses:
            raise PermissionDenied(
                "An active Diocesan Commander appointment is required."
            )
        return True

    if application.stage == MembershipApplication.Stage.DIOCESE_REVIEW:
        try:
            authorized_dioceses = authorize_diocese_chairman(user=user)
        except PermissionDenied:
            authorized_dioceses = ()
        if parish.deanery.diocese_id not in authorized_dioceses:
            raise PermissionDenied(
                "An active Diocesan Commander appointment is required to "
                "review this application."
            )
        return True

    assignments = OfficeAssignment.objects.filter(
        user=user,
        role=expected_role,
        diocese_id=parish.deanery.diocese_id,
        is_active=True,
    )

    if application.stage == MembershipApplication.Stage.PARISH_REVIEW:
        assignments = assignments.filter(parish_id=parish.pk)
    elif application.stage == MembershipApplication.Stage.DEANERY_REVIEW:
        assignments = assignments.filter(deanery_id=parish.deanery_id)

    if not assignments.exists():
        raise PermissionDenied(
            "You do not have an active assignment authorized to review "
            "this application."
        )

    return True
