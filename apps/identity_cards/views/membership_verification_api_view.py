from uuid import UUID

from django.shortcuts import render
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.identity_cards.models import MembershipCard, MembershipIdentity
from apps.identity_cards.services.official_identity import (
    resolve_active_official_identity,
    resolve_card_identity,
    resolve_office_appointment,
    resolve_reserved_office,
    reserved_office_identifiers,
)
from apps.members.models import Member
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

        identity = None
        office_member = None
        office = None
        if card is None:
            office = resolve_reserved_office(identifier)
            if office is not None:
                office_appointment = resolve_office_appointment(office=office)
                office_member = office_appointment.member if office_appointment else None
            if office_member is not None:
                card = (
                    MembershipCard.objects
                    .select_related(
                        "member__parish__deanery__diocese",
                        "member__deanery__diocese",
                        "member__station",
                    )
                    .filter(
                        member=office_member,
                        official_membership_id__in=reserved_office_identifiers(office),
                    )
                    .order_by("-issued_at", "-pk")
                    .first()
                )
            if office is None:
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
        if permanent_identity is None and office_member is None:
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
        card_identity = resolve_card_identity(card) if card else None
        if active_identity is None and card is None and office_member is None:
            if wants_html:
                return self._render_profile(request, member)
            return Response(
                {"detail": "No current official membership identity was found."},
                status=status.HTTP_404_NOT_FOUND,
            )
        if wants_html:
            return self._render_profile(
                request,
                member,
                card,
                office_identity=office is not None,
                allow_photo=verified_by_card_token,
            )

        official_id = permanent_identity.official_membership_id if permanent_identity else ""
        uniform_id = permanent_identity.uniform_id if permanent_identity else ""
        card_matches_current_identity = bool(
            card_identity and card_identity.identity_is_current
        )
        membership_active = bool(
            member.status == Member.Status.ACTIVE
            and permanent_identity is not None
        )
        card_status = None
        card_active = None
        if card is not None:
            card_status = card_identity.card_status
            card_active = bool(
                card.is_valid_credential
                and card_matches_current_identity
                and membership_active
            )
        if member.parish_id:
            diocese_name = member.parish.deanery.diocese.name
        elif member.deanery_id:
            diocese_name = member.deanery.diocese.name
        else:
            diocese_name = Diocese.objects.filter(code="036").values_list(
                "name", flat=True
            ).first()

        office_credential = bool(
            (card_identity and card_identity.is_office_credential) or office is not None
        )
        response_data = {
                "verified": True,
                "official_membership_id": (
                    card_identity.display_official_id
                    if office_credential and card_identity
                    else office.official_identifier
                    if office_credential and office
                    else official_id
                ),
                "effective_official_membership_id": (
                    card_identity.display_official_id
                    if office_credential and card_identity
                    else office.official_identifier
                    if office_credential and office
                    else active_identity.official_membership_id
                    if active_identity
                    else ""
                ),
                "current_office_title": (
                    card_identity.office_title
                    if office_credential and card_identity and card_identity.appointment
                    else active_identity.office_title
                    if active_identity and active_identity.appointment
                    else ""
                ),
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
                "membership_status": member.status,
                "membership_active": membership_active,
                "card_status": card_status,
                "card_active": card_active,
                "card_valid": card_active,
                "office_credential": office_credential,
                "office_identity_is_current": (
                    card_matches_current_identity if office_credential else None
                ),
                "active": bool(
                    membership_active and (card is None or card_active)
                ),
            }
        if office_credential:
            response_data["office_title"] = (
                card_identity.office_title if card_identity else
                "Diocesan Commander" if office and "COMMANDER" in office.office_type.upper()
                else office.name if office else ""
            )
        else:
            response_data.update({
                "permanent_membership_id": official_id,
                "uniform_id": uniform_id,
            })
        return Response(
            response_data,
            status=status.HTTP_200_OK,
        )

    @staticmethod
    def _render_profile(
        request, member, card=None, *, office_identity=False, allow_photo=False
    ):
        context = build_public_membership_profile_context(
            member=member,
            card=card,
            verification_token=(
                card.verification_token if allow_photo and card else None
            ),
        )
        if office_identity and not card:
            office_identity_result = resolve_active_official_identity(member)
            context.update({
                "office_card": True,
                "effective_membership_id": (
                    office_identity_result.official_membership_id
                    if office_identity_result else ""
                ),
                "office_title": (
                    office_identity_result.office_title
                    if office_identity_result else ""
                ),
                "membership_id": "",
                "uniform_id": "",
            })
        return render(
            request,
            "identity_cards/public_membership_profile.html",
            context,
        )

    @staticmethod
    def _render_unavailable(request, title, message, response_status):
        return render(
            request,
            "identity_cards/public_membership_unavailable.html",
            {"title": title, "message": message},
            status=response_status,
        )
