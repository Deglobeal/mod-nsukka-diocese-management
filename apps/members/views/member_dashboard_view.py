"""Public membership portal lookup."""

from django.shortcuts import render
from django.views.decorators.cache import never_cache

from apps.identity_cards.models import MembershipIdentity
from apps.organizations.models import Diocese
from apps.identity_cards.services.official_identity import resolve_active_office_identity


@never_cache
def member_dashboard(request):
    """Verify both issued membership identifiers and show basic identity data."""
    error_message = ""
    identity = None

    if request.method == "POST":
        official_id = request.POST.get(
            "official_membership_id", ""
        ).strip()
        uniform_id = request.POST.get("uniform_id", "").strip().upper()

        if not official_id or not uniform_id:
            error_message = (
                "Enter both your official membership ID and uniform ID."
            )
        else:
            identity = (
                MembershipIdentity.objects.select_related(
                    "member__parish__deanery__diocese",
                    "member__deanery__diocese",
                    "member__station",
                ).filter(
                    official_membership_id=official_id,
                    uniform_id=uniform_id,
                ).first()
            )
            if identity is None:
                error_message = (
                    "The Membership ID and Uniform ID could not be verified together."
                )

    context = {
        "error_message": error_message,
        "card": None,
        "identity": identity,
    }

    if identity is not None:
        member = identity.member
        parish = member.parish
        deanery = getattr(parish, "deanery", None)
        if deanery is None:
            deanery = member.deanery
        diocese = getattr(deanery, "diocese", None)
        if diocese is None:
            diocese = Diocese.objects.filter(code="036").first()

        context.update({
            "member": member,
            "identity_record": identity,
            "parish_name": str(parish) if parish else "Not assigned",
            "station_name": (
                str(member.station) if member.station_id
                else "Not assigned"
            ),
            "deanery_name": (
                str(deanery) if deanery else "Direct Diocese"
            ),
            "diocese_name": (
                str(diocese) if diocese else "Not available"
            ),
            "active_office_identity": resolve_active_office_identity(member),
            "permanent_membership_id": identity.official_membership_id,
        })

    return render(
        request,
        "members/member_dashboard.html",
        context,
    )
