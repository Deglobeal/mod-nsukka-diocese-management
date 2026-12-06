from django.core.paginator import Paginator
from django.db.models import Count, OuterRef, Q, Subquery

from apps.chairman.selectors.activity import get_recent_audit_activity
from apps.chairman.services.diocesan_event_authorization import (
    get_active_diocesan_chairman_appointment,
)
from apps.accounts.models import OfficeAssignment
from apps.identity_cards.models import (
    MembershipCard,
    MembershipIdentity,
    OfficeAppointment,
    ReservedOffice,
)
from apps.identity_cards.selectors.membership_card_dashboard import (
    eligible_members_for_card_issuance,
)
from apps.members.models import Member
from apps.organizations.models import Deanery, Diocese, Parish, Station
from apps.verification.models import MembershipApplication


PAGE_SIZE = 25


def _page(queryset, *, page_number):
    return Paginator(queryset, PAGE_SIZE).get_page(page_number)


def _search(queryset, query, *fields):
    if not query:
        return queryset

    condition = Q()
    for field in fields:
        condition |= Q(**{f"{field}__icontains": query})
    return queryset.filter(condition).distinct()


def _search_members(queryset, query):
    if not query:
        return queryset
    return queryset.filter(
        Q(first_name__icontains=query)
        | Q(middle_name__icontains=query)
        | Q(last_name__icontains=query)
        | Q(membership_identity__official_membership_id__icontains=query)
        | Q(
            office_appointments__ended_at__isnull=True,
            office_appointments__reserved_office__is_active=True,
            office_appointments__reserved_office__official_identifier__icontains=query,
        )
    ).distinct()


def get_chairman_shell_data(*, diocese_ids, user=None):
    """Return labels and a scoped, expandable organizational navigation tree."""
    deaneries = (
        Deanery.objects.filter(diocese_id__in=diocese_ids)
        .select_related("diocese")
        .prefetch_related("parishes__stations")
        .order_by("diocese__name", "name", "pk")
    )
    has_identity_assignment = False
    can_manage_membership_cards = False
    can_manage_diocesan_events = False
    if user is not None:
        can_manage_diocesan_events = (
            get_active_diocesan_chairman_appointment(user) is not None
        )
    if user is not None:
        assignments = OfficeAssignment.objects.filter(
            user=user,
            role=OfficeAssignment.Role.DIOCESE_ADMIN,
            is_active=True,
            deanery__isnull=True,
            parish__isnull=True,
        )
        has_identity_assignment = assignments.count() == 1

        if not user.is_superuser:
            appointments = list(
                OfficeAppointment.objects.filter(
                    reserved_office__office_type=(
                        ReservedOffice.OfficeType.DIOCESAN_CHAIRMAN
                    ),
                    reserved_office__is_active=True,
                    ended_at__isnull=True,
                    member__status=Member.Status.ACTIVE,
                    member__account_link__user=user,
                    member__account_link__is_active=True,
                )
                .select_related("reserved_office")
                .order_by("-appointed_at", "-pk")[:2]
            )
            if len(appointments) == 1:
                can_manage_membership_cards = assignments.filter(
                    diocese=appointments[0].reserved_office.diocese,
                ).count() == 1

    return {
        "has_single_diocese_assignment": has_identity_assignment,
        "can_manage_membership_cards": can_manage_membership_cards,
        "can_manage_diocesan_events": can_manage_diocesan_events,
        "dashboard_scopes": list(
            Diocese.objects.filter(pk__in=diocese_ids)
            .order_by("name")
            .values_list("name", flat=True)
        ),
        "navigation_deaneries": deaneries,
    }


def get_overview_data(*, diocese_ids):
    member_scope_filter = (
        Q(parish__deanery__diocese_id__in=diocese_ids)
        | Q(deanery__diocese_id__in=diocese_ids)
    )
    if Diocese.objects.filter(pk__in=diocese_ids, code="036").exists():
        unassigned_category_members = MembershipApplication.objects.filter(
            stage=MembershipApplication.Stage.APPROVED,
            category__in=MembershipApplication.CATEGORIES_WITH_OPTIONAL_ORGANIZATION,
            member__parish__isnull=True,
            member__deanery__isnull=True,
            member_id__isnull=False,
        ).values("member_id")
        member_scope_filter |= Q(pk__in=unassigned_category_members)
    member_scope = Member.objects.filter(member_scope_filter)
    active_members = member_scope.filter(status=Member.Status.ACTIVE)
    status_totals = {
        row["status"]: row["total"]
        for row in member_scope.values("status").annotate(total=Count("pk"))
    }
    latest_approved_category = (
        MembershipApplication.objects.filter(
            member_id=OuterRef("pk"),
            stage=MembershipApplication.Stage.APPROVED,
        )
        .order_by("-final_decision_at", "-submitted_at", "-pk")
        .values("category")[:1]
    )
    category_totals = {
        row["approved_category"]: row["total"]
        for row in (
            active_members.annotate(
                approved_category=Subquery(latest_approved_category),
            )
            .values("approved_category")
            .annotate(total=Count("pk"))
        )
    }
    dioceses = Diocese.objects.filter(pk__in=diocese_ids)
    return {
        "member_count": member_scope.count(),
        "member_status_counts": [
            {
                "value": status,
                "label": label,
                "count": status_totals.get(status, 0),
            }
            for status, label in Member.Status.choices
        ],
        "active_member_count": status_totals.get(Member.Status.ACTIVE, 0),
        "active_deanery_count": Deanery.objects.filter(
            diocese_id__in=diocese_ids,
            is_active=True,
        ).count(),
        "active_parish_count": Parish.objects.filter(
            deanery__diocese_id__in=diocese_ids,
            is_active=True,
        ).count(),
        "active_station_count": Station.objects.filter(
            parish__deanery__diocese_id__in=diocese_ids,
            is_active=True,
        ).count(),
        "diocese_count": Diocese.objects.filter(pk__in=diocese_ids).count(),
        "membership_categories": [
            {
                "key": category,
                "label": label,
                "count": category_totals.get(category, 0),
            }
            for category, label in MembershipApplication.Category.choices
            if category_totals.get(category, 0) > 0
        ],
        "identity_record_count": MembershipIdentity.objects.filter(
            Q(member__parish__deanery__diocese_id__in=diocese_ids)
            | Q(member__deanery__diocese_id__in=diocese_ids)
        ).count(),
        "issued_card_count": MembershipCard.objects.filter(
            Q(member__parish__deanery__diocese_id__in=diocese_ids)
            | Q(member__deanery__diocese_id__in=diocese_ids)
        ).count(),
        "eligible_card_count": sum(
            eligible_members_for_card_issuance(diocese=diocese).count()
            for diocese in dioceses
        ),
        "recent_audit_activity": get_recent_audit_activity(
            diocese_ids=diocese_ids,
        ),
    }


def get_member_directory(
    *, diocese_ids, search_query="", page_number=1,
    deanery_id="", parish_id="", station_id="", category="", status="",
):
    member_scope_filter = (
        Q(parish__deanery__diocese_id__in=diocese_ids)
        | Q(deanery__diocese_id__in=diocese_ids)
    )
    if Diocese.objects.filter(pk__in=diocese_ids, code="036").exists():
        unassigned_category_members = MembershipApplication.objects.filter(
            stage=MembershipApplication.Stage.APPROVED,
            category__in=MembershipApplication.CATEGORIES_WITH_OPTIONAL_ORGANIZATION,
            member__parish__isnull=True,
            member__deanery__isnull=True,
            member_id__isnull=False,
        ).values("member_id")
        member_scope_filter |= Q(pk__in=unassigned_category_members)
    deaneries = Deanery.objects.filter(diocese_id__in=diocese_ids).order_by("name")
    if deanery_id:
        deaneries = deaneries.filter(pk=deanery_id)
        member_scope_filter &= Q(parish__deanery_id=deanery_id) | Q(deanery_id=deanery_id)
    parishes = Parish.objects.filter(deanery__diocese_id__in=diocese_ids)
    if deanery_id:
        parishes = parishes.filter(deanery_id=deanery_id)
    if parish_id:
        parishes = parishes.filter(pk=parish_id)
        member_scope_filter &= Q(parish_id=parish_id)
    stations = Station.objects.filter(parish__deanery__diocese_id__in=diocese_ids)
    if parish_id:
        stations = stations.filter(parish_id=parish_id)
    if station_id:
        stations = stations.filter(pk=station_id)
        member_scope_filter &= Q(station_id=station_id)
    members = (
        Member.objects.filter(member_scope_filter)
        .select_related(
            "parish__deanery__diocese",
            "deanery__diocese",
            "station",
            "membership_identity",
        )
        .order_by("last_name", "first_name", "pk")
    )
    if status in dict(Member.Status.choices):
        members = members.filter(status=status)
    latest_category = MembershipApplication.objects.filter(
        member_id=OuterRef("pk"), stage=MembershipApplication.Stage.APPROVED,
    ).order_by("-final_decision_at", "-submitted_at", "-pk").values("category")[:1]
    members = members.annotate(directory_category=Subquery(latest_category))
    if category in dict(MembershipApplication.Category.choices):
        members = members.filter(directory_category=category)
    members = _search_members(members, search_query)
    return {
        "member_page": _page(members, page_number=page_number),
        "search_query": search_query,
        "selected_deanery": str(deanery_id or ""),
        "selected_parish": str(parish_id or ""),
        "selected_station": str(station_id or ""),
        "selected_category": category if category in dict(MembershipApplication.Category.choices) else "",
        "selected_status": status if status in dict(Member.Status.choices) else "",
        "directory_deaneries": deaneries,
        "directory_parishes": parishes,
        "directory_stations": stations,
        "directory_categories": MembershipApplication.Category.choices,
        "directory_statuses": Member.Status.choices,
    }


def get_deanery_directory(*, diocese_ids, search_query="", page_number=1):
    deaneries = (
        Deanery.objects.filter(diocese_id__in=diocese_ids)
        .annotate(
            parish_count=Count(
                "parishes",
                filter=Q(parishes__is_active=True),
                distinct=True,
            ),
            member_count=Count("parishes__members", distinct=True),
        )
        .select_related("diocese")
        .order_by("diocese__name", "name", "pk")
    )
    deaneries = _search(
        deaneries,
        search_query,
        "name",
        "code",
        "diocese__name",
    )
    return {
        "organization_page": _page(deaneries, page_number=page_number),
        "search_query": search_query,
    }


def get_deanery_detail(*, diocese_ids, deanery_id):
    deanery = (
        Deanery.objects.filter(
            pk=deanery_id,
            diocese_id__in=diocese_ids,
        )
        .select_related("diocese")
        .annotate(
            parish_count=Count("parishes", distinct=True),
            member_count=Count("parishes__members", distinct=True),
        )
        .first()
    )
    if deanery is None:
        return None

    parishes = (
        Parish.objects.filter(deanery=deanery)
        .annotate(
            station_count=Count("stations", distinct=True),
            member_count=Count("members", distinct=True),
        )
        .order_by("name", "pk")
    )
    return {"organization": deanery, "parishes": parishes}


def get_parish_directory(*, diocese_ids, search_query="", page_number=1):
    parishes = (
        Parish.objects.filter(deanery__diocese_id__in=diocese_ids)
        .annotate(
            station_count=Count("stations", distinct=True),
            member_count=Count("members", distinct=True),
        )
        .select_related("deanery__diocese")
        .order_by("deanery__diocese__name", "deanery__name", "name", "pk")
    )
    parishes = _search(
        parishes,
        search_query,
        "name",
        "code",
        "deanery__name",
        "deanery__diocese__name",
    )
    return {
        "organization_page": _page(parishes, page_number=page_number),
        "search_query": search_query,
    }


def get_parish_detail(*, diocese_ids, parish_id, search_query="", page_number=1):
    parish = (
        Parish.objects.filter(
            pk=parish_id,
            deanery__diocese_id__in=diocese_ids,
        )
        .select_related("deanery__diocese")
        .annotate(
            station_count=Count("stations", distinct=True),
            member_count=Count("members", distinct=True),
        )
        .first()
    )
    if parish is None:
        return None

    stations = Station.objects.filter(parish=parish).annotate(
        member_count=Count("members", distinct=True)
    ).order_by("name", "pk")
    members = (
        Member.objects.filter(parish=parish)
        .select_related("station", "membership_identity")
        .order_by("last_name", "first_name", "pk")
    )
    members = _search_members(members, search_query)
    return {
        "organization": parish,
        "stations": stations,
        "member_page": _page(members, page_number=page_number),
        "search_query": search_query,
    }


def get_station_directory(*, diocese_ids, search_query="", page_number=1):
    stations = (
        Station.objects.filter(parish__deanery__diocese_id__in=diocese_ids)
        .annotate(member_count=Count("members", distinct=True))
        .select_related("parish__deanery__diocese")
        .order_by(
            "parish__deanery__diocese__name",
            "parish__deanery__name",
            "parish__name",
            "name",
            "pk",
        )
    )
    stations = _search(
        stations,
        search_query,
        "name",
        "code",
        "parish__name",
        "parish__deanery__name",
    )
    return {
        "organization_page": _page(stations, page_number=page_number),
        "search_query": search_query,
    }


def get_station_detail(*, diocese_ids, station_id, search_query="", page_number=1):
    station = (
        Station.objects.filter(
            pk=station_id,
            parish__deanery__diocese_id__in=diocese_ids,
        )
        .select_related("parish__deanery__diocese")
        .annotate(member_count=Count("members", distinct=True))
        .first()
    )
    if station is None:
        return None

    members = (
        Member.objects.filter(station=station)
        .select_related("parish", "station", "membership_identity")
        .order_by("last_name", "first_name", "pk")
    )
    members = _search_members(members, search_query)
    return {
        "organization": station,
        "member_page": _page(members, page_number=page_number),
        "search_query": search_query,
    }
