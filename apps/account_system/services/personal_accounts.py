"""Controlled PersonalAccount linking for verified Account System identities."""

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from apps.account_system.models import (
    Account,
    AccountEvent,
    PersonIdentity,
    PersonalAccount,
)
from apps.account_system.authentication.personal_accounts import (
    has_approved_membership_identity,
)


@transaction.atomic
def link_verified_personal_account(*, person, account):
    """Link a provisioned PERSONAL Account to one approved PersonIdentity.

    This service deliberately does not create credentials or choose a username.
    Those member credential-provisioning rules are not defined by the current
    Account System workflow and remain a separate lifecycle step.
    """
    if not isinstance(person, PersonIdentity):
        raise ValidationError({"person": "A valid PersonIdentity is required."})
    if not isinstance(account, Account):
        raise ValidationError({"account": "A valid Account is required."})

    try:
        person = PersonIdentity.objects.select_for_update().get(pk=person.pk)
        account = Account.objects.select_for_update().get(pk=account.pk)
    except (PersonIdentity.DoesNotExist, Account.DoesNotExist):
        raise ValidationError("The person or account no longer exists.")

    if account.account_type != Account.AccountType.PERSONAL:
        raise ValidationError("Only a Personal Account can be linked to a member.")
    if not has_approved_membership_identity(person):
        raise ValidationError(
            "A permanent membership identity and completed approved "
            "verification route are required."
        )
    if PersonalAccount.objects.filter(person=person).exists():
        raise ValidationError("This person already has a Personal Account.")
    if PersonalAccount.objects.filter(account=account).exists():
        raise ValidationError("This Account is already linked to a person.")

    try:
        personal_account = PersonalAccount.objects.create(
            person=person,
            account=account,
        )
    except IntegrityError as error:
        raise ValidationError(
            "This Personal Account or member identity has already been linked."
        ) from error

    AccountEvent.objects.create(
        account=account,
        actor_type=AccountEvent.ActorType.SERVICE,
        event_type=AccountEvent.EventType.ACCOUNT_CREATED,
        description="Personal Account linked to an approved PersonIdentity.",
        metadata={"person_identity_id": str(person.pk)},
    )
    return personal_account
