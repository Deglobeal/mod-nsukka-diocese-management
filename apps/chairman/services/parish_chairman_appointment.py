import hashlib
import hmac
import secrets
from datetime import timedelta
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ObjectDoesNotExist, PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import OfficeAssignment, ParishChairmanAccountSetup
from apps.accounts.services.office_authorization import (
    authorize_diocese_chairman,
    get_active_diocesan_commander_appointments,
)
from apps.members.models import Member, MemberAccount, MemberProfile
from apps.organizations.models import Parish
from apps.verification.models import (
    MembershipApplication,
    ParishLeadershipEstablishment,
)


ACCOUNT_SETUP_WINDOW = timedelta(hours=48)


def _account_email(member):
    application = (
        MembershipApplication.objects.filter(
            member=member,
            stage=MembershipApplication.Stage.APPROVED,
        )
        .order_by("-final_decision_at", "-pk")
        .first()
    )
    email = (application.email or "").strip() if application else ""
    if not email:
        profile = MemberProfile.objects.filter(member=member).first()
        email = (profile.email or "").strip() if profile else ""
    if not email:
        raise ValidationError(
            "An approved email address is required to create the Commander's login."
        )
    return email


def _new_login(*, member, actor):
    User = get_user_model()
    email = _account_email(member)
    user = User.objects.create_user(
        username=f"mod-parish-{member.pk}-{secrets.token_hex(5)}",
        email=email,
        password=None,
        is_active=False,
        is_staff=False,
        is_superuser=False,
    )
    user.set_unusable_password()
    user.save(update_fields=("password",))
    account = MemberAccount.objects.create(
        user=user,
        member=member,
        linked_by=actor,
        is_active=False,
    )
    return user, account


def _setup_url(*, raw_token):
    base_url = getattr(settings, "PUBLIC_BASE_URL", "").strip().rstrip("/")
    parsed = urlsplit(base_url)
    if (
        not parsed.netloc
        or parsed.username
        or parsed.password
        or parsed.path
        or parsed.query
        or parsed.fragment
    ):
        raise ValidationError(
            "Set a valid PUBLIC_BASE_URL before appointing a member without a login."
        )
    if settings.DEBUG:
        if parsed.hostname not in {"localhost", "127.0.0.1"} or parsed.scheme not in {"http", "https"}:
            raise ValidationError(
                "Local account setup links must use localhost or 127.0.0.1."
            )
    elif parsed.scheme != "https":
        raise ValidationError("PUBLIC_BASE_URL must use HTTPS for account setup links.")
    return f"{base_url}{reverse('accounts:parish-chairman-account-setup', args=(raw_token,))}"


def _issue_setup(*, user, assignment):
    placeholder_token = secrets.token_urlsafe(32)
    expires_at = timezone.now() + ACCOUNT_SETUP_WINDOW
    setup, _created = ParishChairmanAccountSetup.objects.update_or_create(
        user=user,
        defaults={
            "assignment": assignment,
            "token_hash": hashlib.sha256(
                placeholder_token.encode("utf-8")
            ).hexdigest(),
            "expires_at": expires_at,
            "accepted_at": None,
        },
    )
    setup.token_hash = hashlib.sha256(
        parish_chairman_setup_token(setup).encode("utf-8")
    ).hexdigest()
    setup.save(update_fields=("token_hash",))
    return setup


def parish_chairman_setup_token(setup):
    message = (
        f"parish-chairman-account-setup:{setup.pk}:"
        f"{setup.assignment_id}:{setup.created_at.isoformat()}"
    ).encode("utf-8")
    return hmac.new(
        settings.SECRET_KEY.encode("utf-8"),
        message,
        hashlib.sha256,
    ).hexdigest()


def _approved_member_account_setup(*, account):
    """Return the current valid setup invitation for this approved member."""
    from apps.members.models import MemberAccountSetup

    return (
        MemberAccountSetup.objects.filter(
            member_account=account,
            application__member=account.member,
            application__stage=MembershipApplication.Stage.APPROVED,
            accepted_at__isnull=True,
            revoked_at__isnull=True,
            attention_required_at__isnull=True,
        )
        .filter(
            Q(expires_at__isnull=True)
            | Q(expires_at__gt=timezone.now())
        )
        .order_by("-created_at", "-pk")
        .first()
    )


def parish_chairman_appointment_email_context(*, assignment, expires_at):
    if not assignment.is_active:
        raise ValidationError("The Parish Commander appointment is no longer active.")

    account = assignment.user.member_account
    deanery_role = assignment.role == OfficeAssignment.Role.DEANERY_ADMIN
    context = {
        "applicant_name": account.member.full_name,
        "parish_name": assignment.parish.name if assignment.parish_id else "",
        "deanery_name": assignment.deanery.name if deanery_role else "",
        "office_title": "Deanery Commander" if deanery_role else "Parish Commander",
        "office_location": assignment.deanery.name if deanery_role else assignment.parish.name,
        "account_setup_required": not (
            assignment.user.is_active and account.is_active
        ),
        "member_account_setup_pending": False,
        "expires_at": timezone.localtime(expires_at).strftime(
            "%d %B %Y at %H:%M %Z"
        ) if expires_at else "",
    }
    if not context["account_setup_required"]:
        return context

    member_setup = _approved_member_account_setup(account=account)
    if member_setup is not None:
        # The ordinary member invitation is separate. Never create or expose
        # a second Parish Commander activation link here.
        context["member_account_setup_pending"] = True
        context["expires_at"] = ""
        return context

    try:
        setup = assignment.user.parish_chairman_account_setup
    except ObjectDoesNotExist:
        raise ValidationError(
            "The Parish Commander account setup record is unavailable."
        )

    if not setup.is_pending:
        raise ValidationError(
            "The Parish Commander account setup link is no longer valid."
        )
    raw_token = parish_chairman_setup_token(setup)
    if not hmac.compare_digest(
        setup.token_hash,
        hashlib.sha256(raw_token.encode("utf-8")).hexdigest(),
    ):
        raise ValidationError(
            "The Parish Commander account setup link is unavailable."
        )
    context.update({
        "account_setup_required": True,
        "setup_url": _setup_url(raw_token=raw_token),
        "expires_at": timezone.localtime(
            expires_at or setup.expires_at
        ).strftime("%d %B %Y at %H:%M %Z"),
    })
    return context


@transaction.atomic
def appoint_parish_chairman(
    *, actor, parish_id, member_id, establishment_id=None
):
    """Appoint an active parish member and provision a secure login if needed."""
    try:
        parish = Parish.objects.select_for_update().select_related(
            "deanery__diocese"
        ).get(pk=parish_id, is_active=True, deanery__is_active=True)
    except Parish.DoesNotExist as error:
        raise ValidationError("Select an active Parish in your Diocese.") from error

    authorized_dioceses = authorize_diocese_chairman(user=actor)
    commander_appointment = (
        get_active_diocesan_commander_appointments(user=actor)
        .filter(reserved_office__diocese_id=parish.deanery.diocese_id)
        .select_for_update(of=("self",))
        .first()
        if parish.deanery.diocese_id in authorized_dioceses
        else None
    )
    if commander_appointment is None:
        raise PermissionDenied(
            "Only the currently appointed Diocesan Commander can appoint Parish Commanders."
        )

    pending_establishment = ParishLeadershipEstablishment.objects.select_for_update().filter(
        parish=parish,
        status__in=(
            ParishLeadershipEstablishment.Status.AWAITING_DIOCESE,
            ParishLeadershipEstablishment.Status.READY_FOR_APPOINTMENT,
        ),
    ).first()
    if establishment_id is None and pending_establishment is not None:
        raise ValidationError(
            "A first Parish Commander establishment is awaiting Diocese review."
        )
    if establishment_id is not None:
        establishment = ParishLeadershipEstablishment.objects.select_for_update().filter(
            pk=establishment_id,
            parish=parish,
        ).select_related("application").first()
        if (
            establishment is None
            or pending_establishment is None
            or pending_establishment.pk != establishment.pk
            or establishment.status
            != ParishLeadershipEstablishment.Status.READY_FOR_APPOINTMENT
            or establishment.application.stage
            != MembershipApplication.Stage.APPROVED
            or establishment.application.member_id != member_id
        ):
            raise ValidationError(
                "Only the approved applicant in the current establishment may be appointed."
            )

    try:
        member = (
            Member.objects.select_for_update(of=("self",))
            .select_related("membership_identity")
            .get(pk=member_id, parish=parish, status=Member.Status.ACTIVE)
        )
    except Member.DoesNotExist as error:
        raise ValidationError(
            "Choose an active member belonging to this exact Parish."
        ) from error
    if not hasattr(member, "membership_identity"):
        raise ValidationError("The appointee must have a permanent Membership ID.")

    account = (
        MemberAccount.objects.select_for_update()
        .select_related("user")
        .filter(member=member)
        .first()
    )
    created_account = account is None
    member_setup = None
    if account is None:
        user, account = _new_login(member=member, actor=actor)
    else:
        user = get_user_model().objects.select_for_update().get(pk=account.user_id)
        if user.is_staff or user.is_superuser:
            raise ValidationError(
                "An administrative account cannot be appointed Parish Commander."
            )
        if account.is_active != user.is_active:
            raise ValidationError(
                "The member already has an inactive login account. Ask an administrator to review it."
            )
        if not account.is_active:
            member_setup = _approved_member_account_setup(account=account)
            pending_setup = ParishChairmanAccountSetup.objects.select_for_update().filter(
                user=user,
                accepted_at__isnull=True,
            ).first()
            if (not member_setup and not pending_setup) or user.is_active:
                raise ValidationError(
                    "The member already has an inactive login account. Ask an administrator to review it."
                )

    assignments = list(
        OfficeAssignment.objects.select_for_update()
        .filter(
            role=OfficeAssignment.Role.PARISH_ADMIN,
            is_active=True,
        )
        .filter(
            Q(parish=parish)
            | Q(user=user, diocese_id=parish.deanery.diocese_id)
        )
        .select_related("user")
    )
    current_for_member = next(
        (
            item for item in assignments
            if item.user_id == user.pk and item.parish_id == parish.pk
        ),
        None,
    )
    if current_for_member and account.is_active and user.is_active:
        raise ValidationError("This member is already the current Parish Commander.")

    if establishment_id is not None and assignments:
        raise ValidationError(
            "The Parish or applicant already has an active Parish Commander appointment."
        )

    for assignment in assignments:
        assignment.is_active = False
        assignment.save(update_fields=("is_active", "updated_at"))

    assignment = OfficeAssignment.objects.create(
        user=user,
        role=OfficeAssignment.Role.PARISH_ADMIN,
        diocese=parish.deanery.diocese,
        deanery=parish.deanery,
        parish=parish,
        assigned_by=actor,
    )

    if not account.is_active and member_setup is None:
        _issue_setup(user=user, assignment=assignment)
    from apps.notifications.services.email_notifications import (
        queue_parish_chairman_appointment_email,
    )

    queue_parish_chairman_appointment_email(assignment=assignment)
    return assignment, created_account


@transaction.atomic
def accept_parish_chairman_account_setup(*, raw_token, username, password):
    digest = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    setup = (
        ParishChairmanAccountSetup.objects.select_for_update(of=("self",))
        .select_related("user", "assignment", "assignment__parish")
        .filter(token_hash=digest, accepted_at__isnull=True)
        .first()
    )
    if setup is None or not setup.is_pending:
        raise ValidationError("This account setup link is invalid, expired, or no longer current.")

    user = get_user_model().objects.select_for_update().get(pk=setup.user_id)
    assignment = OfficeAssignment.objects.select_for_update().get(pk=setup.assignment_id)
    setup.assignment = assignment
    if not setup.is_pending:
        raise ValidationError("This account setup link is invalid, expired, or no longer current.")
    if type(user)._default_manager.exclude(pk=user.pk).filter(
        **{f"{user.USERNAME_FIELD}__iexact": username}
    ).exists():
        raise ValidationError("That username is already in use.")
    validate_password(password, user=user)

    account = MemberAccount.objects.select_for_update().get(user=user)
    account.member = Member.objects.select_for_update(of=("self",)).get(
        pk=account.member_id,
    )
    member_scope_valid = (
        account.member.parish_id == assignment.parish_id
        if assignment.role == OfficeAssignment.Role.PARISH_ADMIN
        else (
            assignment.role == OfficeAssignment.Role.DEANERY_ADMIN
            and (account.member.parish.deanery_id if account.member.parish_id else account.member.deanery_id)
            == assignment.deanery_id
        )
    )
    if account.member.status != Member.Status.ACTIVE or not member_scope_valid:
        raise ValidationError("This appointment is no longer eligible for account setup.")
    user.username = username
    user.set_password(password)
    user.is_active = True
    user.save(update_fields=("username", "password", "is_active"))
    account.is_active = True
    account.save(update_fields=("is_active",))
    setup.accepted_at = timezone.now()
    setup.save(update_fields=("accepted_at",))
    from django.contrib.contenttypes.models import ContentType
    from apps.audit.models import AuditEvent
    AuditEvent.objects.create(
        actor=user,
        actor_name_snapshot=user.get_full_name() or user.get_username(),
        action=AuditEvent.Action.ACCOUNT_SETUP_ACTIVATED,
        content_type=ContentType.objects.get_for_model(OfficeAssignment),
        object_id=assignment.pk,
        diocese=assignment.diocese,
        deanery=assignment.deanery,
        parish=assignment.parish,
        metadata={"role": assignment.role},
    )
    from apps.accounts.services.account_security import queue_account_setup_completed
    queue_account_setup_completed(user)
    return setup
