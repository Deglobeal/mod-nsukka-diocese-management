from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from apps.accounts.services.office_authorization import (
    authorize_diocese_chairman,
    get_active_diocesan_commander_appointments,
)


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

    appointments = get_active_diocesan_commander_appointments(
        user=user,
        now=timezone.now(),
    ).filter(reserved_office__diocese_id__in=assigned_dioceses)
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

    return appointments[0]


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
                    "An active Diocesan Commander appointment is required."
                )
            request.diocesan_chairman_appointment = appointment
            return view_func(request, *args, **kwargs)

    return wrapped
