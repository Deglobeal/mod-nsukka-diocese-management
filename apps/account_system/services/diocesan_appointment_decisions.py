from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.account_system.models import (
    DiocesanAppointmentDecision,
    OfficeAccount,
    OfficeAppointment,
    OfficeDefinition,
    OrganizationalUnit,
    PersonIdentity,
)
from apps.account_system.services.office_appointments import (
    _registered_diocese,
    _validate_ordinary_appointment_eligibility,
)
from apps.account_system.services.organizational_units import (
    validate_office_assignment,
)
from apps.account_system.services.verification import (
    _require_office_capability,
)


APPOINTMENT_DECISION_CAPABILITY = "account_system.appointments.decide"


def _target_diocese(unit):
    if unit.unit_type == OrganizationalUnit.UnitType.DIOCESE:
        return unit
    if unit.unit_type == OrganizationalUnit.UnitType.DEANERY:
        return unit.parent
    if unit.unit_type == OrganizationalUnit.UnitType.PARISH:
        deanery = unit.parent
        return deanery.parent if deanery else None
    return None


@transaction.atomic
def decide_ordinary_office_appointment(
    *,
    person,
    office,
    organizational_unit,
    deciding_office_account,
    method,
    outcome,
    decision_reason,
    verification_review=None,
    effective_at=None,
    ends_at=None,
    replaced_appointment=None,
    supporting_evidence="",
    remarks="",
):
    """Record a Diocesan decision on an ordinary office appointment.

    Only an approved decision creates a pending OfficeAppointment.
    The verification review remains its sole eligibility basis.
    """
    if not isinstance(person, PersonIdentity):
        raise ValidationError({"person": "Select a valid member."})

    if not isinstance(office, OfficeDefinition):
        raise ValidationError({"office": "Select a valid office."})

    if not isinstance(organizational_unit, OrganizationalUnit):
        raise ValidationError({
            "organizational_unit": "Select a valid organizational unit."
        })

    if not isinstance(deciding_office_account, OfficeAccount):
        raise ValidationError({
            "deciding_office_account": "A Diocesan Office Account is required."
        })

    valid_outcomes = DiocesanAppointmentDecision.Outcome.values
    if outcome not in valid_outcomes:
        raise ValidationError({"outcome": "Select a valid decision outcome."})

    try:
        person = (
            PersonIdentity.objects.select_for_update(of=("self",))
            .select_related(
                "registered_parish__parent__parent",
                "registered_diocese",
            )
            .get(pk=person.pk)
        )
        office = OfficeDefinition.objects.select_for_update().get(pk=office.pk)
        organizational_unit = (
            OrganizationalUnit.objects.select_for_update(of=("self",))
            .select_related("parent__parent")
            .get(pk=organizational_unit.pk)
        )
    except (
        PersonIdentity.DoesNotExist,
        OfficeDefinition.DoesNotExist,
        OrganizationalUnit.DoesNotExist,
    ):
        raise ValidationError(
            "The selected member, office or organizational unit no longer exists."
        )

    validate_office_assignment(office, organizational_unit)

    registered_diocese = _registered_diocese(person)
    target_diocese = _target_diocese(organizational_unit)

    if (
        not target_diocese
        or target_diocese.pk != registered_diocese.pk
    ):
        raise ValidationError({
            "organizational_unit": (
                "The appointment's organizational unit must belong to "
                "the candidate's registered Diocese."
            )
        })

    if not office.is_active or not organizational_unit.is_active:
        raise ValidationError(
            "The selected office and organizational unit must be active."
        )

    authority = _require_office_capability(
        deciding_office_account,
        APPOINTMENT_DECISION_CAPABILITY,
        registered_diocese,
    )

    authority_appointment = authority.appointment

    if (
        authority_appointment.office.code != "diocesan-commander"
        or authority_appointment.office.organizational_level
        != OfficeDefinition.OrganizationalLevel.DIOCESAN
        or authority_appointment.organizational_unit.unit_type
        != OrganizationalUnit.UnitType.DIOCESE
    ):
        raise ValidationError({
            "deciding_office_account": (
                "Only the active Diocesan Commander Office Account may "
                "approve and make office appointments."
            )
        })

    if authority_appointment.person_id == person.pk:
        raise ValidationError({
            "person": "The Diocesan Commander cannot appoint themselves."
        })

    if not (decision_reason or "").strip():
        raise ValidationError({
            "decision_reason": "A reason for the decision is required."
        })

    appointment = None

    if outcome == DiocesanAppointmentDecision.Outcome.APPROVED:
        if effective_at is None:
            raise ValidationError({
                "effective_at": "An effective commencement date is required."
            })

        if verification_review is None:
            raise ValidationError({
                "verification_review": (
                    "An approved Diocese verification review is required."
                )
            })

        (
            person,
            office,
            organizational_unit,
            verification_review,
        ) = _validate_ordinary_appointment_eligibility(
            person=person,
            office=office,
            organizational_unit=organizational_unit,
            starts_at=effective_at,
            verification_review=verification_review,
            ends_at=ends_at,
        )

        if replaced_appointment is not None:
            if not isinstance(replaced_appointment, OfficeAppointment):
                raise ValidationError({
                    "replaced_appointment": (
                        "Select a valid outgoing appointment."
                    )
                })

            try:
                outgoing = (
                    OfficeAppointment.objects.select_for_update()
                    .get(pk=replaced_appointment.pk)
                )
            except OfficeAppointment.DoesNotExist:
                raise ValidationError({
                    "replaced_appointment": (
                        "The outgoing appointment no longer exists."
                    )
                })

            if (
                outgoing.status != OfficeAppointment.Status.ACTIVE
                or outgoing.office_id != office.pk
                or outgoing.organizational_unit_id != organizational_unit.pk
            ):
                raise ValidationError({
                    "replaced_appointment": (
                        "The outgoing appointment must be active in the "
                        "same office and organizational unit."
                    )
                })

            if outgoing.person_id == person.pk:
                raise ValidationError({
                    "replaced_appointment": (
                        "A replacement must identify a different incumbent."
                    )
                })

            if effective_at < outgoing.starts_at:
                raise ValidationError({
                    "effective_at": (
                        "The successor cannot commence before the outgoing "
                        "appointment began."
                    )
                })

            if DiocesanAppointmentDecision.objects.filter(
                replaced_appointment=outgoing,
                outcome=DiocesanAppointmentDecision.Outcome.APPROVED,
                appointment__status=OfficeAppointment.Status.PENDING,
            ).exists():
                raise ValidationError({
                    "replaced_appointment": (
                        "A successor is already pending for this incumbent."
                    )
                })

    else:
        if replaced_appointment is not None:
            raise ValidationError({
                "replaced_appointment": (
                    "Only an approved replacement decision may identify "
                    "an outgoing appointment."
                )
            })

        if effective_at is not None:
            raise ValidationError({
                "effective_at": (
                    "Only an approved decision may have an effective date."
                )
            })

    decision = DiocesanAppointmentDecision(
        person=person,
        office=office,
        organizational_unit=organizational_unit,
        method=method,
        outcome=outcome,
        decision_maker_type=(
            DiocesanAppointmentDecision.DecisionMakerType.OFFICE_ACCOUNT
        ),
        deciding_office_account=authority,
        decision_reason=decision_reason,
        supporting_evidence=supporting_evidence,
        remarks=remarks,
        decided_at=timezone.now(),
        effective_at=effective_at,
        replaced_appointment=replaced_appointment,
    )
    decision.full_clean()
    decision.save()

    if outcome == DiocesanAppointmentDecision.Outcome.APPROVED:
        appointment = OfficeAppointment(
            person=person,
            office=office,
            organizational_unit=organizational_unit,
            verification_review=verification_review,
            starts_at=effective_at,
            ends_at=ends_at,
            status=OfficeAppointment.Status.PENDING,
        )
        appointment.full_clean()
        appointment.save()

        decision.appointment = appointment
        decision.save(update_fields=["appointment"])

        from apps.account_system.services.office_account_invitations import (
            create_office_account_invitation,
        )

        create_office_account_invitation(appointment=appointment)

    return decision

@transaction.atomic
def commence_ordinary_office_appointment(*, appointment, now=None):
    """Atomically commence an ordinary Diocesan-approved appointment.

    An explicitly identified outgoing incumbent is ended at the successor's
    effective start. Other appointments in the same office remain untouched.
    """
    if not isinstance(appointment, OfficeAppointment):
        raise ValidationError({
            "appointment": "Select a valid ordinary office appointment."
        })

    now = now or timezone.now()

    try:
        initial = OfficeAppointment.objects.get(pk=appointment.pk)
    except OfficeAppointment.DoesNotExist:
        raise ValidationError({
            "appointment": "The appointment no longer exists."
        })

    if (
        not initial.verification_review_id
        or initial.leadership_authorization_id
    ):
        raise ValidationError({
            "appointment": (
                "This service only commences ordinary appointments "
                "based on an approved verification review."
            )
        })

    try:
        person = (
            PersonIdentity.objects.select_for_update(of=("self",))
            .select_related(
                "registered_parish__parent__parent",
                "registered_diocese",
            )
            .get(pk=initial.person_id)
        )
        office = OfficeDefinition.objects.select_for_update().get(
            pk=initial.office_id
        )
        organizational_unit = (
            OrganizationalUnit.objects.select_for_update(of=("self",))
            .select_related("parent__parent")
            .get(pk=initial.organizational_unit_id)
        )
    except (
        PersonIdentity.DoesNotExist,
        OfficeDefinition.DoesNotExist,
        OrganizationalUnit.DoesNotExist,
    ):
        raise ValidationError(
            "The member, office or organizational unit no longer exists."
        )

    target_diocese = _target_diocese(organizational_unit)
    registered_diocese = _registered_diocese(person)

    if (
        not target_diocese
        or not registered_diocese
        or target_diocese.pk != registered_diocese.pk
    ):
        raise ValidationError({
            "organizational_unit": (
                "The appointment must belong to the member's registered Diocese."
            )
        })

    if not office.is_active or not organizational_unit.is_active:
        raise ValidationError(
            "The office and organizational unit must remain active."
        )

    validate_office_assignment(office, organizational_unit)

    history = list(
        OfficeAppointment.objects.select_for_update()
        .filter(
            office_id=office.pk,
            organizational_unit_id=organizational_unit.pk,
        )
        .order_by("created_at", "pk")
    )

    locked_appointment = next(
        (item for item in history if item.pk == initial.pk),
        None,
    )

    if locked_appointment is None:
        raise ValidationError({
            "appointment": "The appointment no longer exists."
        })

    if locked_appointment.status != OfficeAppointment.Status.PENDING:
        raise ValidationError({
            "appointment": "Only a pending ordinary appointment can commence."
        })

    if locked_appointment.starts_at > now:
        raise ValidationError({
            "appointment": "The effective commencement time has not arrived."
        })

    if (
        not locked_appointment.verification_review_id
        or locked_appointment.leadership_authorization_id
    ):
        raise ValidationError({
            "appointment": "The ordinary appointment eligibility basis has changed."
        })

    try:
        decision = (
            DiocesanAppointmentDecision.objects.select_for_update()
            .get(appointment_id=locked_appointment.pk)
        )
    except DiocesanAppointmentDecision.DoesNotExist:
        raise ValidationError({
            "appointment": (
                "A linked approved Diocesan appointment decision is required."
            )
        })

    if (
        decision.outcome != DiocesanAppointmentDecision.Outcome.APPROVED
        or decision.person_id != locked_appointment.person_id
        or decision.office_id != locked_appointment.office_id
        or decision.organizational_unit_id
        != locked_appointment.organizational_unit_id
        or decision.effective_at != locked_appointment.starts_at
    ):
        raise ValidationError({
            "appointment": (
                "The Diocesan decision does not match this appointment."
            )
        })

    review = locked_appointment.verification_review

    (
        person,
        office,
        organizational_unit,
        review,
    ) = _validate_ordinary_appointment_eligibility(
        person=person,
        office=office,
        organizational_unit=organizational_unit,
        starts_at=locked_appointment.starts_at,
        verification_review=review,
        ends_at=locked_appointment.ends_at,
    )

    outgoing = None

    if decision.replaced_appointment_id:
        outgoing = next(
            (
                item for item in history
                if item.pk == decision.replaced_appointment_id
            ),
            None,
        )

        if (
            outgoing is None
            or outgoing.status != OfficeAppointment.Status.ACTIVE
            or outgoing.office_id != locked_appointment.office_id
            or outgoing.organizational_unit_id
            != locked_appointment.organizational_unit_id
            or outgoing.person_id == locked_appointment.person_id
        ):
            raise ValidationError({
                "appointment": (
                    "The specifically identified outgoing incumbent must "
                    "still be active in the same office and organizational unit."
                )
            })

        if locked_appointment.starts_at < outgoing.starts_at:
            raise ValidationError({
                "appointment": (
                    "The successor cannot commence before the outgoing "
                    "appointment began."
                )
            })

        outgoing.status = OfficeAppointment.Status.ENDED
        outgoing.ends_at = locked_appointment.starts_at
        outgoing.termination_reason = (
            decision.remarks.strip()
            or decision.decision_reason.strip()
            or "Ended when the Diocesan-approved successor commenced."
        )
        outgoing.save(update_fields=[
            "status",
            "ends_at",
            "termination_reason",
            "updated_at",
        ])

    locked_appointment.status = OfficeAppointment.Status.ACTIVE
    locked_appointment.appointed_at = now
    locked_appointment.save(update_fields=[
        "status",
        "appointed_at",
        "updated_at",
    ])

    return locked_appointment
