from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import OfficeAssignment
from apps.accounts.services.office_authorization import (
    authorize_diocese_chairman,
)
from apps.identity_cards.models import OfficeAppointment, ReservedOffice
from apps.members.models import Member


def get_active_diocesan_chairman_appointment(user, *, lock=False):
    if (
        user is None
        or not getattr(user, "is_authenticated", False)
        or not getattr(user, "is_active", False)
        or getattr(user, "is_superuser", False)
    ):
        return None

    try:
        assigned_dioceses = authorize_diocese_chairman(user=user)
    except PermissionDenied:
        return None

    now = timezone.now()
    appointments = OfficeAppointment.objects.filter(
        reserved_office__office_type=ReservedOffice.OfficeType.DIOCESAN_CHAIRMAN,
        reserved_office__is_active=True,
        reserved_office__diocese_id__in=assigned_dioceses,
        member__status=Member.Status.ACTIVE,
        member__account_link__user=user,
        member__account_link__is_active=True,
        ended_at__isnull=True,
    ).filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))
    if lock:
        appointments = appointments.select_for_update(of=("self",))

    appointments = list(
        appointments.select_related(
            "reserved_office",
            "reserved_office__diocese",
            "member",
        ).order_by("-appointed_at", "-pk")[:2]
    )
    if len(appointments) != 1:
        return None

    appointment = appointments[0]
    has_diocesan_assignment = OfficeAssignment.objects.filter(
        user=user,
        role=OfficeAssignment.Role.DIOCESE_ADMIN,
        diocese_id=appointment.reserved_office.diocese_id,
        is_active=True,
        deanery__isnull=True,
        parish__isnull=True,
    ).exists()
    return appointment if has_diocesan_assignment else None


def active_diocesan_chairman_required(view_func):
    @login_required
    @wraps(view_func)
    def wrapped(request, *args, **kwargs):
        with transaction.atomic():
            appointment = get_active_diocesan_chairman_appointment(
                request.user,
                lock=request.method == "POST",
            )
            if appointment is None:
                raise PermissionDenied(
                    "An active Diocesan Chairman appointment is required."
                )
            request.diocesan_chairman_appointment = appointment
            return view_func(request, *args, **kwargs)

    return wrapped
