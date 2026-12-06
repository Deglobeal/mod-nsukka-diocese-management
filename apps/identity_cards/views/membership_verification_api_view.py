from uuid import UUID

from django.db import models
from django.shortcuts import render
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.identity_cards.models import MembershipCard, MembershipIdentity, OfficeAppointment
from apps.identity_cards.services.official_identity import resolve_active_official_identity
from apps.identity_cards.views.public_membership_profile_view import (
    build_public_membership_profile_context,
)
from apps.organizations.models import Diocese


class MembershipVerificationAPIView(APIView):
    """
    Public, read-only lookup of a membership identity.

    Only explicitly approved public fields are returned.
    Private contact, address, medical, complaint, and investigation
    information must never be included in this response.
    """

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "public_membership_verification"

    def get(self, request):
        identifier = request.query_params.get("identifier", "")
        wants_html = "text/html" in request.headers.get("Accept", "").lower()

        if not isinstance(identifier, str) or not identifier.strip():
            if wants_html:
                return self._render_unavailable(
                    request,
                    "Membership identifier required",
                    "Enter a Membership ID, Uniform ID, or card verification reference.",
                    status.HTTP_400_BAD_REQUEST,
                )
            return Response(
                {"detail": "The identifier query parameter is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        identifier = identifier.strip()

        card = None
        verified_by_card_token = False
        try:
            card_token = UUID(identifier)
        except (ValueError, AttributeError):
            card_token = None
        if card_token is not None:
            card = (
                MembershipCard.objects
                .select_related(
                    "member__parish__deanery__diocese",
                    "member__deanery__diocese",
                    "member__station",
                )
                .filter(verification_token=card_token)
                .first()
            )
            verified_by_card_token = card is not None
            if card is not None and card.status == MembershipCard.Status.REVOKED:
                if wants_html:
                    return self._render_profile(request, card.member, card)
                return Response(
                    {"detail": "This card has been revoked or replaced."},
                    status=status.HTTP_404_NOT_FOUND,
                )

        if card is None:
            card = (
                MembershipCard.objects
                .select_related(
                    "member__parish__deanery__diocese",
                    "member__deanery__diocese",
                    "member__station",
                )
                .filter(
                    official_membership_id=identifier,
                    status=MembershipCard.Status.ACTIVE,
                )
                .first()
            )

        if card is None:
            card = (
                MembershipCard.objects
                .select_related(
                    "member__parish__deanery__diocese",
                    "member__deanery__diocese",
                    "member__station",
                )
                .filter(
                    uniform_id=identifier.upper(),
                    status=MembershipCard.Status.ACTIVE,
                )
                .first()
            )

        identity = None
        office_member = None
        if card is None:
            identity = (
                MembershipIdentity.objects
                .select_related(
                    "member__parish__deanery__diocese",
                    "member__deanery__diocese",
                    "member__station",
                )
                .filter(official_membership_id=identifier)
                .first()
            )
            if identity is None:
                identity = (
                    MembershipIdentity.objects
                    .select_related(
                        "member__parish__deanery__diocese",
                        "member__deanery__diocese",
                        "member__station",
                    )
                    .filter(uniform_id=identifier.upper())
                    .first()
                )

            if identity is not None and wants_html:
                card = (
                    MembershipCard.objects
                    .select_related(
                        "member__parish__deanery__diocese",
                        "member__deanery__diocese",
                        "member__station",
                    )
                    .filter(
                        member=identity.member,
                        official_membership_id=identifier,
                    )
                    .exclude(status=MembershipCard.Status.ACTIVE)
                    .order_by("-issued_at", "-pk")
                    .first()
                )
                if card is None:
                    card = (
                        MembershipCard.objects
                        .select_related(
                            "member__parish__deanery__diocese",
                            "member__deanery__diocese",
                            "member__station",
                        )
                        .filter(
                            member=identity.member,
                            uniform_id=identifier.upper(),
                        )
                        .exclude(status=MembershipCard.Status.ACTIVE)
                        .order_by("-issued_at", "-pk")
                        .first()
                    )

            if identity is None:
                office_appointment = (
                    OfficeAppointment.objects.select_related("member")
                    .filter(
                        reserved_office__official_identifier=identifier,
                        reserved_office__is_active=True,
                        ended_at__isnull=True,
                        member__status="active",
                    )
                    .filter(
                        models.Q(expires_at__isnull=True)
                        | models.Q(expires_at__gt=timezone.now())
                    )
                    .order_by("-appointed_at", "-pk")
                    .first()
                )
                office_member = office_appointment.member if office_appointment else None

        if card is None and identity is None and office_member is None:
            if wants_html:
                return self._render_unavailable(
                    request,
                    "Member not verified",
                    "This membership identity could not be verified. "
                    "Check the identifier or contact the Diocese.",
                    status.HTTP_404_NOT_FOUND,
                )
            return Response(
                {"detail": "No recognized membership identity was found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        member = card.member if card is not None else identity.member if identity is not None else office_member
        permanent_identity = (
            identity
            if identity is not None
            else MembershipIdentity.objects.filter(member=member).first()
        )
        if permanent_identity is None:
            if wants_html:
                return self._render_unavailable(
                    request,
                    "Member not verified",
                    "No current permanent Membership ID is available for this record.",
                    status.HTTP_404_NOT_FOUND,
                )
            return Response(
                {"detail": "No current official membership identity was found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        active_identity = resolve_active_official_identity(member)
        if active_identity is None and card is None:
            if wants_html:
                return self._render_profile(request, member)
            return Response(
                {"detail": "No current official membership identity was found."},
                status=status.HTTP_404_NOT_FOUND,
            )
        if (
            card is not None
            and active_identity is not None
            and card.official_membership_id
            != active_identity.official_membership_id
        ):
            if wants_html:
                return self._render_profile(request, member, card)
            return Response(
                {"detail": "This card is no longer the member's current official identity."},
                status=status.HTTP_404_NOT_FOUND,
            )
        if wants_html:
            return self._render_profile(
                request,
                member,
                card,
                allow_photo=verified_by_card_token,
            )

        official_id = permanent_identity.official_membership_id
        uniform_id = permanent_identity.uniform_id
        if member.parish_id:
            diocese_name = member.parish.deanery.diocese.name
        elif member.deanery_id:
            diocese_name = member.deanery.diocese.name
        else:
            diocese_name = Diocese.objects.filter(code="036").values_list(
                "name", flat=True
            ).first()

        return Response(
            {
                "verified": True,
                "official_membership_id": official_id,
                "uniform_id": uniform_id,
                "name": member.full_name,
                "diocese": diocese_name,
                "parish": member.parish.name if member.parish_id else None,
                "deanery": (
                    member.parish.deanery.name
                    if member.parish_id
                    else member.deanery.name
                    if member.deanery_id
                    else None
                ),
                "station": (
                    member.station.name if member.station_id else None
                ),
                "status": member.status,
                "status_label": member.get_status_display(),
                "active": (
                    member.status == member.Status.ACTIVE
                    and (
                        card is None
                        or card.status == MembershipCard.Status.ACTIVE
                    )
                ),
            },
            status=status.HTTP_200_OK,
        )

    @staticmethod
    def _render_profile(request, member, card=None, *, allow_photo=False):
        return render(
            request,
            "identity_cards/public_membership_profile.html",
            build_public_membership_profile_context(
                member=member,
                card=card,
                verification_token=(
                    card.verification_token
                    if allow_photo and card
                    else None
                ),
            ),
        )

    @staticmethod
    def _render_unavailable(request, title, message, response_status):
        return render(
            request,
            "identity_cards/public_membership_unavailable.html",
            {"title": title, "message": message},
            status=response_status,
        )
