from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.account_system.models import (
    Account,
    DiocesanLeadershipAppointmentAuthorization,
    OfficeAccount,
    OfficeAppointment,
    OfficeDefinition,
    OrganizationalUnit,
    PersonIdentity,
)
from apps.account_system.services.organizational_units import (
    validate_office_assignment,
)


LEADERSHIP_AUTHORIZATION_CAPABILITY = (
    "account_system.appointments.authorize_leadership_establishment"
)

LEADERSHIP_OFFICE_CODES = {
    "parish-commander": (
        OfficeDefinition.OrganizationalLevel.PARISH,
        OrganizationalUnit.UnitType.PARISH,
    ),
    "deanery-commander": (
        OfficeDefinition.OrganizationalLevel.DEANERY,
        OrganizationalUnit.UnitType.DEANERY,
    ),
}


def _person_diocese(person):
    if person.membership_type == PersonIdentity.MembershipType.DIRECT_DIOCESE:
        diocese = person.registered_diocese
    elif person.membership_type == PersonIdentity.MembershipType.PARISH:
        parish = person.registered_parish
        deanery = parish.parent if parish else None
        diocese = deanery.parent if deanery else None
    else:
        diocese = None

    if not diocese or diocese.unit_type != OrganizationalUnit.UnitType.DIOCESE:
        raise ValidationError({
            "person": (
                "The candidate must have a valid Parish or direct Diocese "
                "membership within this Diocese."
            )
        })

    return diocese


def _target_diocese(unit):
    if unit.unit_type == OrganizationalUnit.UnitType.DIOCESE:
        return unit
    if unit.unit_type == OrganizationalUnit.UnitType.DEANERY:
        return unit.parent
    if unit.unit_type == OrganizationalUnit.UnitType.PARISH:
        deanery = unit.parent
        return deanery.parent if deanery else None
    return None


def _lock_and_validate_diocesan_authority(office_account, target_diocese, now):
    if not isinstance(office_account, OfficeAccount):
        raise ValidationError({
            "authorizing_office_account": (
                "An active Diocesan Office Account is required."
            )
        })

    try:
        office_account = (
            OfficeAccount.objects.select_for_update()
            .get(pk=office_account.pk)
        )
        account = Account.objects.select_for_update().get(
            pk=office_account.account_id
        )
        appointment = (
            OfficeAppointment.objects.select_for_update()
            .select_related("office", "organizational_unit")
            .get(pk=office_account.appointment_id)
        )
    except (
        OfficeAccount.DoesNotExist,
        Account.DoesNotExist,
        OfficeAppointment.DoesNotExist,
    ):
        raise ValidationError({
            "authorizing_office_account": (
                "The authorizing Office Account or its appointment no longer exists."
            )
        })

    if appointment.office.code != "diocesan-commander":
        raise ValidationError({
            "authorizing_office_account": (
                "Only the active Diocesan Commander Office Account may "
                "authorize leadership appointments."
            )
        })

    capabilities = (
        appointment.office.permission_config.get("capabilities", [])
        if isinstance(appointment.office.permission_config, dict)
        else []
    )

    if (
        account.account_type != Account.AccountType.OFFICE
        or account.status != Account.Status.ACTIVE
        or appointment.status != OfficeAppointment.Status.ACTIVE
        or appointment.office.organizational_level
        != OfficeDefinition.OrganizationalLevel.DIOCESAN
        or appointment.organizational_unit.unit_type
        != OrganizationalUnit.UnitType.DIOCESE
        or appointment.organizational_unit_id != target_diocese.pk
        or not appointment.office.is_active
        or not appointment.organizational_unit.is_active
        or appointment.starts_at > now
        or (appointment.ends_at and appointment.ends_at < now)
        or LEADERSHIP_AUTHORIZATION_CAPABILITY not in capabilities
    ):
        raise ValidationError({
            "authorizing_office_account": (
                "The authorizing account must be active, hold an active "
                "Diocesan appointment in the target Diocese, and have the "
                "leadership-establishment authorization capability."
            )
        })

    return office_account


@transaction.atomic
def create_diocesan_leadership_appointment(
    *,
    person,
    office,
    organizational_unit,
    authorizing_office_account,
    reason,
    starts_at,
    ends_at=None,
    replaced_appointment=None,
    incumbent_unavailability_reason="",
    incumbent_unavailability_details="",
    remarks="",
):
    """Authorize and create a pending Parish or Deanery Commander appointment.

    The incumbent remains active until the successor's effective commencement.
    """
    if not isinstance(person, PersonIdentity):
        raise ValidationError({"person": "Select a valid member."})

    if not isinstance(office, OfficeDefinition):
        raise ValidationError({"office": "Select a valid office."})

    if not isinstance(organizational_unit, OrganizationalUnit):
        raise ValidationError({
            "organizational_unit": "Select a valid organizational unit."
        })

    try:
        person = (
            PersonIdentity.objects.select_for_update(of=("self",))
            .select_related(
                "registered_parish__parent__parent",
                "registered_diocese",
            )
            .get(pk=person.pk)
        )
        office = OfficeDefinition.objects.select_for_update().get(
            pk=office.pk
        )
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
            "The selected candidate, office, or organizational unit no longer exists."
        )

    expected = LEADERSHIP_OFFICE_CODES.get(office.code)
    if expected is None:
        raise ValidationError({
            "office": (
                "The Diocesan appointment exception applies only to the "
                "Parish Commander and Deanery Commander offices."
            )
        })

    expected_level, expected_unit_type = expected
    if (
        office.organizational_level != expected_level
        or organizational_unit.unit_type != expected_unit_type
    ):
        raise ValidationError({
            "office": (
                "The Commander office code, organizational level, and "
                "target organizational unit do not match."
            )
        })

    validate_office_assignment(office, organizational_unit)

    target_diocese = _target_diocese(organizational_unit)
    if (
        not target_diocese
        or target_diocese.unit_type != OrganizationalUnit.UnitType.DIOCESE
    ):
        raise ValidationError({
            "organizational_unit": (
                "The Commander post must belong to a valid Diocese."
            )
        })

    if _person_diocese(person).pk != target_diocese.pk:
        raise ValidationError({
            "person": (
                "The candidate must be a member of the same Diocese as "
                "the Commander post."
            )
        })

    now = timezone.now()
    authorizing_office_account = _lock_and_validate_diocesan_authority(
        authorizing_office_account,
        target_diocese,
        now,
    )

    try:
        reason = DiocesanLeadershipAppointmentAuthorization.Reason(reason)
    except ValueError:
        raise ValidationError({"reason": "Select a valid authorization reason."})

    history = list(
        OfficeAppointment.objects.select_for_update()
        .filter(
            office=office,
            organizational_unit=organizational_unit,
        )
        .order_by("created_at", "pk")
    )
    active_appointments = [
        item for item in history
        if item.status == OfficeAppointment.Status.ACTIVE
    ]
    pending_appointments = [
        item for item in history
        if item.status == OfficeAppointment.Status.PENDING
    ]

    outgoing_appointment = None

    if reason == DiocesanLeadershipAppointmentAuthorization.Reason.INITIAL_ESTABLISHMENT:
        if history:
            raise ValidationError({
                "reason": (
                    "Initial establishment is only valid when this Commander "
                    "post has no previous appointment history."
                )
            })
        if replaced_appointment is not None:
            raise ValidationError({
                "replaced_appointment": (
                    "Initial establishment cannot replace an appointment."
                )
            })

    elif reason == DiocesanLeadershipAppointmentAuthorization.Reason.VACANCY:
        if not history:
            raise ValidationError({
                "reason": (
                    "Use initial establishment when the Commander post has "
                    "never had an appointment."
                )
            })
        if active_appointments or pending_appointments:
            raise ValidationError({
                "reason": (
                    "A vacancy appointment requires no active or pending "
                    "appointment for this Commander post."
                )
            })
        if replaced_appointment is not None:
            raise ValidationError({
                "replaced_appointment": (
                    "A vacancy appointment cannot identify an outgoing incumbent."
                )
            })

    elif reason == DiocesanLeadershipAppointmentAuthorization.Reason.REPLACEMENT:
        if len(active_appointments) != 1 or pending_appointments:
            raise ValidationError({
                "reason": (
                    "Replacement requires exactly one active incumbent and "
                    "no other pending appointment."
                )
            })
        if not isinstance(replaced_appointment, OfficeAppointment):
            raise ValidationError({
                "replaced_appointment": (
                    "Select the active Commander appointment being replaced."
                )
            })

        try:
            outgoing_appointment = (
                OfficeAppointment.objects.select_for_update()
                .get(pk=replaced_appointment.pk)
            )
        except OfficeAppointment.DoesNotExist:
            raise ValidationError({
                "replaced_appointment": "The outgoing appointment does not exist."
            })

        if (
            outgoing_appointment.pk != active_appointments[0].pk
            or outgoing_appointment.office_id != office.pk
            or outgoing_appointment.organizational_unit_id
            != organizational_unit.pk
            or outgoing_appointment.status != OfficeAppointment.Status.ACTIVE
        ):
            raise ValidationError({
                "replaced_appointment": (
                    "The selected outgoing appointment is not the active "
                    "incumbent of this Commander post."
                )
            })

        if starts_at < outgoing_appointment.starts_at:
            raise ValidationError({
                "starts_at": (
                    "The successor appointment cannot start before the "
                    "outgoing appointment began."
                )
            })

    if replaced_appointment is not None and outgoing_appointment is None:
        raise ValidationError({
            "replaced_appointment": (
                "An outgoing appointment is only valid for a replacement."
            )
        })

    authorization = DiocesanLeadershipAppointmentAuthorization(
        person=person,
        office=office,
        organizational_unit=organizational_unit,
        authorizing_office_account=authorizing_office_account,
        reason=reason,
        replaced_appointment=outgoing_appointment,
        incumbent_unavailability_reason=(
            incumbent_unavailability_reason or ""
        ).strip(),
        incumbent_unavailability_details=(
            incumbent_unavailability_details or ""
        ).strip(),
        remarks=remarks.strip(),
        decided_at=now,
    )
    authorization.full_clean()
    authorization.save()

    appointment = OfficeAppointment(
        person=person,
        office=office,
        organizational_unit=organizational_unit,
        verification_review=None,
        leadership_authorization=authorization,
        starts_at=starts_at,
        ends_at=ends_at,
        status=OfficeAppointment.Status.PENDING,
    )
    appointment.full_clean()
    appointment.save()

    from apps.account_system.services.office_account_invitations import (
        create_office_account_invitation,
    )

    create_office_account_invitation(appointment=appointment)

    return appointment




@transaction.atomic
def commence_diocesan_leadership_appointment(*, appointment, now=None):
    """Atomically commence an authorized Commander appointment.

    Locks records in the same order as appointment creation. A replacement
    incumbent remains active until the successor successfully commences.
    """
    if not isinstance(appointment, OfficeAppointment):
        raise ValidationError({
            "appointment": "Select a valid Commander appointment."
        })

    now = now or timezone.now()

    try:
        initial = (
            OfficeAppointment.objects
            .select_related("leadership_authorization")
            .get(pk=appointment.pk)
        )
    except OfficeAppointment.DoesNotExist:
        raise ValidationError({
            "appointment": "The Commander appointment no longer exists."
        })

    if not initial.leadership_authorization_id:
        raise ValidationError({
            "appointment": "A Diocesan leadership authorization is required."
        })

    authorization_snapshot = initial.leadership_authorization

    try:
        person = PersonIdentity.objects.select_for_update(of=("self",)).get(
            pk=initial.person_id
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
            "The candidate, office, or organizational unit no longer exists."
        )

    target_diocese = _target_diocese(organizational_unit)
    if (
        not target_diocese
        or target_diocese.unit_type != OrganizationalUnit.UnitType.DIOCESE
    ):
        raise ValidationError({
            "organizational_unit": "The Commander post must belong to a valid Diocese."
        })

    if _person_diocese(person).pk != target_diocese.pk:
        raise ValidationError({
            "person": "The candidate must belong to the target Diocese."
        })

    expected = LEADERSHIP_OFFICE_CODES.get(office.code)
    if expected is None or (
        office.organizational_level != expected[0]
        or organizational_unit.unit_type != expected[1]
    ):
        raise ValidationError({
            "office": "This authorization applies only to a correctly scoped Parish or Deanery Commander office."
        })

    validate_office_assignment(office, organizational_unit)

    _lock_and_validate_diocesan_authority(
        authorization_snapshot.authorizing_office_account,
        target_diocese,
        now,
    )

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
            "appointment": "The Commander appointment no longer exists."
        })

    if locked_appointment.status != OfficeAppointment.Status.PENDING:
        raise ValidationError({
            "appointment": "Only a pending Commander appointment can commence."
        })

    if locked_appointment.starts_at > now:
        raise ValidationError({
            "appointment": "The effective commencement time has not arrived."
        })

    if (
        locked_appointment.leadership_authorization_id
        != authorization_snapshot.pk
    ):
        raise ValidationError({
            "appointment": "The appointment authorization has changed."
        })

    try:
        authorization = (
            DiocesanLeadershipAppointmentAuthorization.objects
            .select_for_update()
            .get(pk=locked_appointment.leadership_authorization_id)
        )
    except DiocesanLeadershipAppointmentAuthorization.DoesNotExist:
        raise ValidationError({
            "appointment": "The leadership authorization no longer exists."
        })

    if (
        authorization.person_id != locked_appointment.person_id
        or authorization.office_id != locked_appointment.office_id
        or authorization.organizational_unit_id
        != locked_appointment.organizational_unit_id
        or authorization.authorizing_office_account_id
        != authorization_snapshot.authorizing_office_account_id
    ):
        raise ValidationError({
            "appointment": "The leadership authorization does not match this appointment."
        })

    pending = [
        item for item in history
        if item.status == OfficeAppointment.Status.PENDING
    ]
    active = [
        item for item in history
        if item.status == OfficeAppointment.Status.ACTIVE
    ]

    if len(pending) != 1 or pending[0].pk != locked_appointment.pk:
        raise ValidationError({
            "appointment": (
                "This Commander post must have exactly one pending appointment "
                "before commencement."
            )
        })

    outgoing = None
    if authorization.replaced_appointment_id:
        outgoing = next(
            (
                item for item in active
                if item.pk == authorization.replaced_appointment_id
            ),
            None,
        )
        if len(active) != 1 or outgoing is None:
            raise ValidationError({
                "appointment": (
                    "The outgoing incumbent must still be the only active "
                    "Commander before replacement commencement."
                )
            })
    elif active:
        raise ValidationError({
            "appointment": "This Commander post already has an active appointment."
        })

    if outgoing is not None:
        outgoing.status = OfficeAppointment.Status.ENDED
        outgoing.ends_at = locked_appointment.starts_at
        outgoing.termination_reason = (
            authorization.remarks.strip()
            or "Ended when the Diocesan-authorized successor commenced."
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
