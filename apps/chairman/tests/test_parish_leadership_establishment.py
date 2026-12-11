import hashlib
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import OfficeAssignment
from apps.audit.models import AuditEvent
from apps.chairman.services.parish_leadership_establishment import (
    appoint_established_parish_chairman,
    establish_first_parish_chairman,
)
from apps.chairman.services.parish_chairman_appointment import (
    appoint_parish_chairman,
)
from apps.identity_cards.models import (
    MembershipIdentity,
    OfficeAppointment,
    ParishChaplainAppointment,
    ReservedOffice,
)
from apps.members.models import Member, MemberAccount, MemberAccountSetup
from apps.notifications.models import EmailNotification
from apps.notifications.services.email_outbox import process_email_outbox
from apps.notifications.services.gmail_api import (
    GmailConfigurationError,
    GmailTransientError,
    build_mime_message,
)
from apps.organizations.models import Deanery, Diocese, Parish
from apps.verification.models import (
    MembershipApplication,
    MembershipApplicationAdminDecision,
    MembershipReview,
    ParishLeadershipEstablishment,
)
from apps.verification.selectors.membership_review_queue import (
    get_membership_review_queue,
)
from apps.verification.services.membership_approval import (
    record_membership_review,
    record_superuser_application_decision,
)


User = get_user_model()


class ParishLeadershipEstablishmentTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.diocese = Diocese.objects.get(code="036")
        cls.deanery = Deanery.objects.create(
            diocese=cls.diocese,
            name="First Leadership Deanery",
            code="FLD01",
        )
        cls.parish = Parish.objects.create(
            deanery=cls.deanery,
            name="First Leadership Parish",
            code="FLP01",
        )
        cls.chairman_member = Member.objects.create(
            first_name="Diocese",
            last_name="Chairman",
            parish=cls.parish,
            status=Member.Status.ACTIVE,
        )
        MembershipIdentity.objects.create(
            member=cls.chairman_member,
            official_membership_id="MOD036/FLD01/FLP01/000001",
            uniform_id="FLP23456",
        )
        cls.chairman = User.objects.create_user(
            username="first-parish-chairman",
            password="test-only-password",
            email="chairman@example.test",
        )
        MemberAccount.objects.create(
            user=cls.chairman,
            member=cls.chairman_member,
            linked_by=cls.chairman,
        )
        OfficeAssignment.objects.create(
            user=cls.chairman,
            role=OfficeAssignment.Role.DIOCESE_ADMIN,
            diocese=cls.diocese,
        )
        chairman_office = ReservedOffice.objects.get(
            diocese=cls.diocese,
            office_type=ReservedOffice.OfficeType.DIOCESAN_COMMANDER,
        )
        OfficeAppointment.objects.create(
            reserved_office=chairman_office,
            member=cls.chairman_member,
            appointed_by=cls.chairman,
        )

    def create_application(self, *, first_name="Applicant", stage=None, parish=None):
        parish = parish or self.parish
        return MembershipApplication.objects.create(
            first_name=first_name,
            last_name="For Leadership",
            email=f"{first_name.lower()}@example.test",
            phone_number=f"+2348012345{len(first_name):04d}",
            category=MembershipApplication.Category.REGULAR_MEMBER,
            parish=parish,
            deanery=parish.deanery,
            stage=stage or MembershipApplication.Stage.PARISH_REVIEW,
        )

    def establish(self, application, *, actor=None, reason="First leadership needed"):
        return establish_first_parish_chairman(
            actor=actor or self.chairman,
            application_id=application.pk,
            reason=reason,
            confirmed=True,
        )

    def test_exception_advances_only_to_diocese_and_creates_auditable_request(self):
        application = self.create_application()
        member_count = Member.objects.count()

        establishment = self.establish(application)

        application.refresh_from_db()
        self.assertEqual(
            application.stage,
            MembershipApplication.Stage.DIOCESE_REVIEW,
        )
        self.assertIsNone(application.member_id)
        self.assertEqual(Member.objects.count(), member_count)
        self.assertFalse(MembershipReview.objects.filter(application=application).exists())
        self.assertEqual(
            establishment.bypassed_stages,
            [
                MembershipApplication.Stage.PARISH_REVIEW,
                MembershipApplication.Stage.DEANERY_REVIEW,
            ],
        )
        self.assertEqual(
            establishment.status,
            ParishLeadershipEstablishment.Status.AWAITING_DIOCESE,
        )
        self.assertFalse(
            OfficeAssignment.objects.filter(
                parish=self.parish,
                role=OfficeAssignment.Role.PARISH_ADMIN,
                is_active=True,
            ).exists()
        )
        self.assertFalse(ParishChaplainAppointment.objects.filter(parish=self.parish).exists())

        event = AuditEvent.objects.get(
            action=AuditEvent.Action.PARISH_LEADERSHIP_ESTABLISHMENT_STARTED,
            object_id=application.pk,
        )
        self.assertEqual(event.actor, self.chairman)
        self.assertEqual(event.parish, self.parish)
        self.assertEqual(event.deanery, self.deanery)
        self.assertEqual(event.metadata["reason"], "First leadership needed")
        self.assertEqual(event.metadata["bypassed_stages"], establishment.bypassed_stages)
        self.assertEqual(
            event.metadata["decision"],
            "advanced_for_diocesan_final_review",
        )

    def test_only_active_diocesan_chairman_can_use_exception(self):
        application = self.create_application()
        unauthorized = User.objects.create_user(
            username="not-current-chairman",
            password="test-only-password",
        )
        with self.assertRaises(PermissionDenied):
            self.establish(application, actor=unauthorized)
        with self.assertRaises(ValidationError):
            establish_first_parish_chairman(
                actor=self.chairman,
                application_id=application.pk,
                reason=" ",
                confirmed=True,
            )
        with self.assertRaises(ValidationError):
            establish_first_parish_chairman(
                actor=self.chairman,
                application_id=application.pk,
                reason="Reason provided",
                confirmed=False,
            )
        application.refresh_from_db()
        self.assertEqual(application.stage, MembershipApplication.Stage.PARISH_REVIEW)
        self.assertFalse(
            ParishLeadershipEstablishment.objects.filter(
                application=application
            ).exists()
        )

    def test_existing_active_parish_chairman_blocks_exception(self):
        application = self.create_application()
        OfficeAssignment.objects.create(
            user=self.chairman,
            role=OfficeAssignment.Role.PARISH_ADMIN,
            diocese=self.diocese,
            parish=self.parish,
        )

        with self.assertRaisesMessage(
            ValidationError,
            "This Parish already has an active Parish Commander.",
        ):
            self.establish(application)
        application.refresh_from_db()
        self.assertEqual(application.stage, MembershipApplication.Stage.PARISH_REVIEW)

    def test_deanery_stage_bypasses_only_deanery_review(self):
        application = self.create_application(
            stage=MembershipApplication.Stage.DEANERY_REVIEW
        )
        establishment = self.establish(application)
        self.assertEqual(
            establishment.bypassed_stages,
            [MembershipApplication.Stage.DEANERY_REVIEW],
        )
        application.refresh_from_db()
        self.assertEqual(
            application.stage,
            MembershipApplication.Stage.DIOCESE_REVIEW,
        )

    def test_chairman_dashboard_exposes_only_eligible_pending_applications(self):
        application = self.create_application()
        self.client.force_login(self.chairman)
        response = self.client.get(
            reverse("chairman:parish-leadership"),
            {"parish": self.parish.pk},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Establish Parish Leadership")
        self.assertContains(response, application.applicant_name)
        self.assertContains(response, "no active Parish Commander")

        unauthorized = User.objects.create_user(
            username="parish-leadership-page-unauthorized",
            password="test-only-password",
        )
        self.client.force_login(unauthorized)
        response = self.client.get(reverse("chairman:parish-leadership"))
        self.assertEqual(response.status_code, 403)
        account_count = User.objects.count()
        response = self.client.post(reverse("chairman:parish-leadership"), {
            "action": "appoint_parish_chairman",
            "parish": self.parish.pk,
            "member": self.chairman_member.pk,
        })
        self.assertEqual(response.status_code, 403)
        self.assertEqual(User.objects.count(), account_count)

    def test_diocese_final_approval_is_required_before_appointment(self):
        application = self.create_application()
        establishment = self.establish(application)
        with self.assertRaisesMessage(
            ValidationError,
            "The applicant must receive Diocese final approval before appointment.",
        ):
            appoint_established_parish_chairman(
                actor=self.chairman,
                establishment_id=establishment.pk,
                confirmed=True,
            )
        self.assertIsNone(establishment.appointment_id)

        member_count = Member.objects.count()
        record_membership_review(
            application_id=application.pk,
            reviewer=self.chairman,
            review_level=MembershipReview.ReviewLevel.DIOCESE,
            decision=MembershipReview.Decision.APPROVED,
            comments="Approved after diocesan review.",
        )
        application.refresh_from_db()
        establishment.refresh_from_db()
        self.assertEqual(application.stage, MembershipApplication.Stage.APPROVED)
        self.assertEqual(Member.objects.count(), member_count + 1)
        self.assertEqual(
            establishment.status,
            ParishLeadershipEstablishment.Status.READY_FOR_APPOINTMENT,
        )
        self.assertTrue(application.member.membership_identity)

        member_account = MemberAccount.objects.get(member=application.member)
        self.assertFalse(member_account.is_active)
        self.assertFalse(member_account.user.is_active)
        self.assertFalse(member_account.user.has_usable_password())

        member_setup = MemberAccountSetup.objects.get(
            member_account=member_account,
            application=application,
        )
        self.assertTrue(member_setup.is_pending)
        self.assertIsNone(member_setup.notification_sent_at)

        member_setup_email = EmailNotification.objects.get(
            member_account_setup=member_setup,
            kind=EmailNotification.Kind.MEMBER_ACCOUNT_SETUP,
        )
        self.assertEqual(
            member_setup_email.status,
            EmailNotification.Status.QUEUED,
        )

        assignment, account_created = appoint_established_parish_chairman(
            actor=self.chairman,
            establishment_id=establishment.pk,
            confirmed=True,
        )
        establishment.refresh_from_db()
        self.assertFalse(account_created)
        self.assertEqual(assignment.role, OfficeAssignment.Role.PARISH_ADMIN)
        self.assertEqual(assignment.parish, self.parish)
        self.assertEqual(establishment.appointment, assignment)
        self.assertEqual(
            establishment.status,
            ParishLeadershipEstablishment.Status.APPOINTED,
        )
        self.assertEqual(
            application.member.membership_identity.official_membership_id,
            assignment.user.member_account.member.membership_identity.official_membership_id,
        )
        self.assertFalse(ParishChaplainAppointment.objects.filter(parish=self.parish).exists())
        email = EmailNotification.objects.get(
            parish_chairman_assignment=assignment,
            kind=EmailNotification.Kind.PARISH_CHAIRMAN_APPOINTMENT,
        )
        self.assertIsNone(email.application_id)
        self.assertEqual(email.recipient_email, application.email)
        self.assertEqual(email.status, EmailNotification.Status.QUEUED)
        self.assertEqual(
            MemberAccount.objects.filter(member=application.member).count(),
            1,
        )

        event = AuditEvent.objects.get(
            action=AuditEvent.Action.PARISH_CHAIRMAN_APPOINTED,
            object_id=assignment.pk,
        )
        self.assertEqual(event.actor, self.chairman)
        self.assertEqual(event.metadata["reason"], establishment.reason)
        self.assertEqual(event.metadata["appointment_id"], assignment.pk)

        with self.assertRaises(ValidationError):
            appoint_established_parish_chairman(
                actor=self.chairman,
                establishment_id=establishment.pk,
                confirmed=True,
            )
        self.assertEqual(
            OfficeAssignment.objects.filter(
                parish=self.parish,
                role=OfficeAssignment.Role.PARISH_ADMIN,
                is_active=True,
            ).count(),
            1,
        )

    def test_superuser_approval_cannot_replace_diocese_final_review(self):
        application = self.create_application()
        self.establish(application)
        administrator = User.objects.create_superuser(
            username="parish-leadership-superuser",
            email="superuser@example.test",
            password="test-only-password",
        )
        with self.assertRaisesMessage(
            ValidationError,
            "a superuser decision cannot replace it",
        ):
            record_superuser_application_decision(
                application_id=application.pk,
                administrator=administrator,
                decision=MembershipApplicationAdminDecision.Decision.APPROVED,
                reason="Exceptional approval should not replace Diocese review.",
            )
        application.refresh_from_db()
        self.assertEqual(
            application.stage,
            MembershipApplication.Stage.DIOCESE_REVIEW,
        )
        self.assertIsNone(application.member_id)

    def test_new_parish_chairman_has_only_own_parish_review_scope(self):
        application = self.create_application(first_name="Leader")
        establishment = self.establish(application)
        record_membership_review(
            application_id=application.pk,
            reviewer=self.chairman,
            review_level=MembershipReview.ReviewLevel.DIOCESE,
            decision=MembershipReview.Decision.APPROVED,
            comments="Approved.",
        )
        assignment, _created = appoint_established_parish_chairman(
            actor=self.chairman,
            establishment_id=establishment.pk,
            confirmed=True,
        )
        parish_chairman = assignment.user
        parish_chairman.is_active = True
        parish_chairman.save(update_fields=("is_active",))
        account = parish_chairman.member_account
        account.is_active = True
        account.save(update_fields=("is_active",))
        with self.assertRaises(PermissionDenied):
            appoint_parish_chairman(
                actor=parish_chairman,
                parish_id=self.parish.pk,
                member_id=application.member_id,
            )

        own_application = self.create_application(first_name="Own")
        other_deanery = Deanery.objects.create(
            diocese=self.diocese,
            name="Another Leadership Deanery",
            code="ALD01",
        )
        other_parish = Parish.objects.create(
            deanery=other_deanery,
            name="Another Leadership Parish",
            code="ALP01",
        )
        other_application = self.create_application(
            first_name="Other",
            parish=other_parish,
        )
        self.assertEqual(
            own_application.stage,
            MembershipApplication.Stage.PARISH_REVIEW,
        )
        visible_ids = set(
            get_membership_review_queue(user=parish_chairman).values_list(
                "pk", flat=True
            )
        )
        self.assertIn(own_application.pk, visible_ids)
        self.assertNotIn(other_application.pk, visible_ids)

        record_membership_review(
            application_id=own_application.pk,
            reviewer=parish_chairman,
            review_level=MembershipReview.ReviewLevel.PARISH,
            decision=MembershipReview.Decision.APPROVED,
            comments="Approved by the Parish Commander.",
        )
        own_application.refresh_from_db()
        self.assertEqual(
            own_application.stage,
            MembershipApplication.Stage.DEANERY_REVIEW,
        )
        with self.assertRaises(PermissionDenied):
            record_membership_review(
                application_id=own_application.pk,
                reviewer=parish_chairman,
                review_level=MembershipReview.ReviewLevel.DEANERY,
                decision=MembershipReview.Decision.APPROVED,
                comments="Parish Commander cannot perform Deanery review.",
            )

        with self.assertRaises(PermissionDenied):
            record_membership_review(
                application_id=other_application.pk,
                reviewer=parish_chairman,
                review_level=MembershipReview.ReviewLevel.PARISH,
                decision=MembershipReview.Decision.APPROVED,
                comments="Parish Commander cannot review another Parish.",
            )

        deanery_reviewer = User.objects.create_user(
            username="leadership-deanery-reviewer",
            password="test-only-password",
        )
        OfficeAssignment.objects.create(
            user=deanery_reviewer,
            role=OfficeAssignment.Role.DEANERY_ADMIN,
            diocese=self.diocese,
            deanery=self.deanery,
        )
        record_membership_review(
            application_id=own_application.pk,
            reviewer=deanery_reviewer,
            review_level=MembershipReview.ReviewLevel.DEANERY,
            decision=MembershipReview.Decision.APPROVED,
            comments="Approved by the Deanery reviewer.",
        )
        own_application.refresh_from_db()
        self.assertEqual(
            own_application.stage,
            MembershipApplication.Stage.DIOCESE_REVIEW,
        )
        with self.assertRaises(PermissionDenied):
            record_membership_review(
                application_id=own_application.pk,
                reviewer=parish_chairman,
                review_level=MembershipReview.ReviewLevel.DIOCESE,
                decision=MembershipReview.Decision.APPROVED,
                comments="Parish Commander cannot perform Diocese review.",
            )

    @override_settings(
        GMAIL_API_ENABLED=True,
        PUBLIC_BASE_URL="https://modnsukkadiocese.vercel.app",
        DEBUG=False,
    )
    def test_gmail_acceptance_renders_retry_stable_link_without_storing_token(self):
        application, assignment, notification = self.create_appointed_applicant()
        from apps.chairman.services.parish_chairman_appointment import (
            parish_chairman_setup_token,
        )

        setup = assignment.user.parish_chairman_account_setup
        raw_token = parish_chairman_setup_token(setup)
        captured_messages = []

        def send(*, notification, attachments):
            captured_messages.append(
                build_mime_message(
                    notification=notification,
                    attachments=attachments,
                )
            )
            return "gmail-message-id"

        with patch(
            "apps.notifications.services.email_outbox.send_gmail_message",
            side_effect=send,
        ):
            result = process_email_outbox(
                simulate=False,
                notification_ids=[notification.pk],
            )

        notification.refresh_from_db()
        setup.refresh_from_db()
        self.assertEqual(result["accepted_by_gmail"], 1)
        self.assertEqual(notification.status, EmailNotification.Status.ACCEPTED)
        self.assertEqual(notification.gmail_message_id, "gmail-message-id")
        self.assertEqual(
            setup.token_hash,
            hashlib.sha256(raw_token.encode("utf-8")).hexdigest(),
        )
        self.assertNotIn(raw_token, str(notification.template_context))
        self.assertIn(raw_token, captured_messages[0].get_body(preferencelist=("plain",)).get_content())
        self.assertEqual(list(captured_messages[0].iter_attachments()), [])
        self.assertNotIn("medical", str(notification.template_context).lower())
        self.assertGreater(setup.expires_at, timezone.now())

    @override_settings(
        GMAIL_API_ENABLED=True,
        PUBLIC_BASE_URL="https://modnsukkadiocese.vercel.app",
        DEBUG=False,
    )
    def test_inactive_parish_chairman_appointment_email_is_not_sent(self):
        _application, assignment, notification = self.create_appointed_applicant()
        user = assignment.user
        user.is_active = True
        user.save(update_fields=("is_active",))
        account = user.member_account
        account.is_active = True
        account.save(update_fields=("is_active",))
        assignment.is_active = False
        assignment.save(update_fields=("is_active", "updated_at"))
        notification.processing_started_at = timezone.now()
        notification.save(update_fields=("processing_started_at",))

        with self.assertRaises(GmailConfigurationError):
            build_mime_message(notification=notification)

        with patch(
            "apps.notifications.services.email_outbox.send_gmail_message"
        ) as send:
            result = process_email_outbox(
                simulate=False,
                notification_ids=[notification.pk],
            )

        send.assert_not_called()
        notification.refresh_from_db()
        self.assertEqual(result["failed"], 1)
        self.assertEqual(notification.status, EmailNotification.Status.FAILED)

    @override_settings(
        GMAIL_API_ENABLED=True,
        PUBLIC_BASE_URL="https://modnsukkadiocese.vercel.app",
        DEBUG=False,
    )
    def test_current_active_appointment_email_is_sent_for_active_account(self):
        _application, assignment, notification = self.create_appointed_applicant()
        user = assignment.user
        user.is_active = True
        user.save(update_fields=("is_active",))
        account = user.member_account
        account.is_active = True
        account.save(update_fields=("is_active",))
        captured_messages = []

        def send(*, notification, attachments):
            captured_messages.append(
                build_mime_message(
                    notification=notification,
                    attachments=attachments,
                )
            )
            return "active-parish-chairman-message-id"

        with patch(
            "apps.notifications.services.email_outbox.send_gmail_message",
            side_effect=send,
        ):
            result = process_email_outbox(
                simulate=False,
                notification_ids=[notification.pk],
            )

        notification.refresh_from_db()
        self.assertEqual(result["accepted_by_gmail"], 1)
        self.assertEqual(notification.status, EmailNotification.Status.ACCEPTED)
        self.assertEqual(len(captured_messages), 1)

    @override_settings(
        GMAIL_API_ENABLED=True,
        PUBLIC_BASE_URL="https://modnsukkadiocese.vercel.app",
        DEBUG=False,
    )
    def test_expired_setup_is_renewed_before_appointment_email_rendering(self):
        _application, assignment, notification = self.create_appointed_applicant()
        from apps.chairman.services.parish_chairman_appointment import (
            parish_chairman_setup_token,
        )

        setup = assignment.user.parish_chairman_account_setup
        original_expiry = timezone.now() - timedelta(minutes=1)
        setup.expires_at = original_expiry
        setup.save(update_fields=("expires_at",))
        raw_token = parish_chairman_setup_token(setup)
        captured_messages = []

        def send(*, notification, attachments):
            captured_messages.append(
                build_mime_message(
                    notification=notification,
                    attachments=attachments,
                )
            )
            return "renewed-parish-chairman-message-id"

        with patch(
            "apps.notifications.services.email_outbox.send_gmail_message",
            side_effect=send,
        ):
            result = process_email_outbox(
                simulate=False,
                notification_ids=[notification.pk],
            )

        setup.refresh_from_db()
        self.assertEqual(result["accepted_by_gmail"], 1)
        self.assertGreater(setup.expires_at, original_expiry)
        body = captured_messages[0].get_body(
            preferencelist=("plain",)
        ).get_content()
        self.assertIn(raw_token, body)
        self.assertIn(
            timezone.localtime(setup.expires_at).strftime(
                "%d %B %Y at %H:%M %Z"
            ),
            body,
        )

    @override_settings(GMAIL_API_ENABLED=True, DEBUG=False)
    def test_gmail_configuration_failure_is_safe_and_temporary_failure_retries(self):
        _application, _assignment, notification = self.create_appointed_applicant()
        from apps.chairman.services.parish_chairman_appointment import (
            parish_chairman_setup_token,
        )

        raw_token = parish_chairman_setup_token(
            notification.parish_chairman_assignment.user.parish_chairman_account_setup
        )
        notification.processing_started_at = timezone.now()
        notification.save(update_fields=("processing_started_at",))
        with override_settings(PUBLIC_BASE_URL=""):
            with self.assertRaises(GmailConfigurationError):
                build_mime_message(notification=notification)

        with patch(
            "apps.notifications.services.email_outbox.send_gmail_message",
            side_effect=GmailConfigurationError(
                "PUBLIC_BASE_URL is invalid for secure account setup."
            ),
        ):
            with self.assertLogs(
                "apps.notifications.services.email_outbox",
                level="WARNING",
            ) as captured_logs:
                result = process_email_outbox(
                    simulate=False,
                    notification_ids=[notification.pk],
                )
        notification.refresh_from_db()
        self.assertEqual(result["failed"], 1)
        self.assertEqual(notification.status, EmailNotification.Status.FAILED)
        self.assertIn("PUBLIC_BASE_URL", notification.last_error)
        self.assertNotIn(raw_token, "\n".join(captured_logs.output))

        notification.status = EmailNotification.Status.QUEUED
        notification.attempt_count = 0
        notification.next_attempt_at = timezone.now()
        notification.save(
            update_fields=("status", "attempt_count", "next_attempt_at")
        )
        with patch(
            "apps.notifications.services.email_outbox.send_gmail_message",
            side_effect=GmailTransientError(
                "Gmail temporarily unavailable.", retryable=True
            ),
        ):
            result = process_email_outbox(
                simulate=False,
                notification_ids=[notification.pk],
            )
        notification.refresh_from_db()
        self.assertEqual(result["retry_scheduled"], 1)
        self.assertEqual(notification.status, EmailNotification.Status.QUEUED)
        self.assertEqual(notification.attempt_count, 1)

    def create_appointed_applicant(self):
        application = self.create_application(first_name="Outbox")
        establishment = self.establish(application)
        # Preserve this fixture for tests of the legacy Parish Commander
        # setup-link lifecycle. Stage 4 provisioning is tested separately.
        with patch(
            "apps.verification.services.membership_approval."
            "_provision_approved_member_account"
        ):
            record_membership_review(
                application_id=application.pk,
                reviewer=self.chairman,
                review_level=MembershipReview.ReviewLevel.DIOCESE,
                decision=MembershipReview.Decision.APPROVED,
                comments="Approved.",
            )
        assignment, _created = appoint_established_parish_chairman(
            actor=self.chairman,
            establishment_id=establishment.pk,
            confirmed=True,
        )
        notification = EmailNotification.objects.get(
            parish_chairman_assignment=assignment
        )
        return application, assignment, notification

    def test_parish_setup_activates_once_and_audits_without_granting_new_scope(self):
        _application, assignment, _notification = self.create_appointed_applicant()
        from apps.chairman.services.parish_chairman_appointment import (
            accept_parish_chairman_account_setup,
            parish_chairman_setup_token,
        )
        setup = assignment.user.parish_chairman_account_setup
        token = parish_chairman_setup_token(setup)
        accept_parish_chairman_account_setup(
            raw_token=token,
            username="parish-chairman-choice",
            password="Chairman-own-Strong-Pass-901!",
        )
        assignment.refresh_from_db()
        user = assignment.user
        user.refresh_from_db()
        self.assertTrue(user.is_active)
        self.assertTrue(user.check_password("Chairman-own-Strong-Pass-901!"))
        self.assertEqual(
            list(user.office_assignments.filter(is_active=True).values_list("role", flat=True)),
            [OfficeAssignment.Role.PARISH_ADMIN],
        )
        self.assertTrue(AuditEvent.objects.filter(
            action=AuditEvent.Action.ACCOUNT_SETUP_ACTIVATED,
            object_id=assignment.pk,
        ).exists())
        with self.assertRaises(ValidationError):
            accept_parish_chairman_account_setup(
                raw_token=token,
                username="parish-chairman-choice",
                password="Chairman-own-Strong-Pass-901!",
            )
