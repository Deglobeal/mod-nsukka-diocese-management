from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import OfficeAssignment
from apps.accounts.services.office_authorization import authorize_diocese_chairman
from apps.organizations.models import Diocese
from apps.verification.models import MembershipApplication


REVIEW_STAGES = (
    MembershipApplication.Stage.PARISH_REVIEW,
    MembershipApplication.Stage.DEANERY_REVIEW,
    MembershipApplication.Stage.DIOCESE_REVIEW,
)


def get_diocese_applications_in_review(*, diocese_ids):
    """Return all active review-stage applications within diocesan scope."""
    applications = MembershipApplication.objects.filter(stage__in=REVIEW_STAGES)
    applications = applications.exclude(
        correction_requests__submitted_at__isnull=True,
        correction_requests__revoked_at__isnull=True,
        correction_requests__expires_at__gt=timezone.now(),
    )
    scope = (
        Q(parish__deanery__diocese_id__in=diocese_ids)
        | Q(deanery__diocese_id__in=diocese_ids)
        | Q(member__parish__deanery__diocese_id__in=diocese_ids)
        | Q(member__deanery__diocese_id__in=diocese_ids)
    )
    if Diocese.objects.filter(pk__in=diocese_ids, code="036").exists():
        scope |= Q(
            parish__isnull=True,
            deanery__isnull=True,
            member__parish__isnull=True,
            member__deanery__isnull=True,
            category__in=(
                MembershipApplication.CATEGORIES_WITH_OPTIONAL_ORGANIZATION
            ),
        )
    return (
        applications.filter(scope)
        .select_related(
            "member",
            "parish",
            "parish__deanery",
            "deanery",
            "member__parish",
            "member__parish__deanery",
            "member__deanery",
        )
        .prefetch_related("reviews")
        .distinct()
        .order_by("-submitted_at")
    )


def get_membership_review_queue(*, user):
    """Return applications awaiting review within the user's active scope."""
    empty_queryset = MembershipApplication.objects.none()

    if user is None or not getattr(user, "is_authenticated", False):
        return empty_queryset

    assignments = OfficeAssignment.objects.filter(
        user=user,
        is_active=True,
    )

    queryset = MembershipApplication.objects.filter(stage__in=REVIEW_STAGES)
    queryset = queryset.exclude(
        correction_requests__submitted_at__isnull=True,
        correction_requests__revoked_at__isnull=True,
        correction_requests__expires_at__gt=timezone.now(),
    )

    scoped_querysets = []
    try:
        authorized_dioceses = authorize_diocese_chairman(user=user)
    except PermissionDenied:
        authorized_dioceses = ()

    for assignment in assignments:
        if assignment.role == OfficeAssignment.Role.PARISH_ADMIN:
            if assignment.parish_id:
                scoped_querysets.append(
                    queryset.filter(
                        Q(stage=MembershipApplication.Stage.PARISH_REVIEW),
                        Q(parish_id=assignment.parish_id)
                        | Q(
                            parish__isnull=True,
                            member__parish_id=assignment.parish_id,
                        ),
                    )
                )

        elif assignment.role == OfficeAssignment.Role.DEANERY_ADMIN:
            if assignment.deanery_id:
                scoped_querysets.append(
                    queryset.filter(
                        Q(stage=MembershipApplication.Stage.DEANERY_REVIEW),
                        Q(parish__deanery_id=assignment.deanery_id)
                        | Q(
                            parish__isnull=True,
                            member__parish__deanery_id=assignment.deanery_id,
                        ),
                    )
                )

    for diocese_id in authorized_dioceses:
        unassigned_category_applications = Q(pk__in=[])
        if Diocese.objects.filter(pk=diocese_id, code="036").exists():
            unassigned_category_applications = Q(
                parish__isnull=True,
                deanery__isnull=True,
                member__parish__isnull=True,
                member__deanery__isnull=True,
                category__in=(
                    MembershipApplication.CATEGORIES_WITH_OPTIONAL_ORGANIZATION
                ),
            )
        scoped_querysets.append(
            queryset.filter(
                Q(stage=MembershipApplication.Stage.DIOCESE_REVIEW)
                & (
                    Q(parish__deanery__diocese_id=diocese_id)
                    | Q(deanery__diocese_id=diocese_id)
                    | Q(
                        parish__isnull=True,
                        member__parish__deanery__diocese_id=diocese_id,
                    )
                    | Q(
                        member__parish__isnull=True,
                        member__deanery__diocese_id=diocese_id,
                    )
                    | unassigned_category_applications
                ),
            )
        )

    if not scoped_querysets:
        return empty_queryset

    result = scoped_querysets[0]
    for scoped_queryset in scoped_querysets[1:]:
        result = result | scoped_queryset

    return (
        result.select_related(
            "member",
            "parish",
            "parish__deanery",
            "parish__deanery__diocese",
            "member__parish",
            "member__parish__deanery",
            "member__parish__deanery__diocese",
            "deanery__diocese",
            "member__deanery__diocese",
        )
        .distinct()
        .order_by("-submitted_at")
    )
