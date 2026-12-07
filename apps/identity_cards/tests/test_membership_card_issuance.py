from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, close_old_connections, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase
from datetime import timedelta
from importlib import import_module
import uuid
import threading

from django.utils import timezone

from apps.accounts.models import OfficeAssignment
from apps.identity_cards.models import MembershipCard, MembershipIdentity, OfficeAppointment, ReservedOffice
from apps.identity_cards.services.membership_card_issuance import (
    issue_membership_card,
    replace_membership_card,
    update_membership_card_status,
)
from apps.members.models import Member, MemberAccount
from apps.organizations.models import Diocese, Deanery, Parish
from apps.verification.models import MembershipApplication


class MembershipCardIssuanceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.diocese = Diocese.objects.get(code="036")
        cls.deanery = Deanery.objects.create(
            name="Test Deanery",
            diocese=cls.diocese,
            code="TD2663FC6",
        )
        cls.parish = Parish.objects.create(
            name="Test Parish",
            deanery=cls.deanery,
        )

        cls.diocese_admin = User.objects.create_user(
            username="diocese-admin",
            password="test-password",
        )
        cls.unassigned_user = User.objects.create_user(
            username="unassigned-user",
            password="test-password",
        )
        cls.parish_admin = User.objects.create_user(
            username="parish-admin",
            password="test-password",
        )

        OfficeAssignment.objects.create(
            user=cls.diocese_admin,
            role=OfficeAssignment.Role.DIOCESE_ADMIN,
            diocese=cls.diocese,
        )
        cls.chairman_member = Member.objects.create(
            first_name="Card", last_name="Chairman", parish=cls.parish,
            status=Member.Status.ACTIVE,
        )
        MemberAccount.objects.create(
            user=cls.diocese_admin, member=cls.chairman_member,
            linked_by=cls.diocese_admin,
        )
        OfficeAppointment.objects.create(
            reserved_office=ReservedOffice.objects.get(
                diocese=cls.diocese,
                office_type=ReservedOffice.OfficeType.DIOCESAN_COMMANDER,
            ),
            member=cls.chairman_member,
            appointed_by=cls.diocese_admin,
        )
        OfficeAssignment.objects.create(
            user=cls.parish_admin,
            role=OfficeAssignment.Role.PARISH_ADMIN,
            diocese=cls.diocese,
            deanery=cls.deanery,
            parish=cls.parish,
        )

    def create_member(self, *, parish=None, status=Member.Status.ACTIVE):
        return Member.objects.create(
            first_name="Ada",
            last_name="Okafor",
            parish=parish or self.parish,
            status=status,
        )

    def approve_member(self, member):
        return MembershipApplication.objects.create(
            member=member,
            stage=MembershipApplication.Stage.APPROVED,
            final_decision_at=timezone.now(),
        )

    def issue(self, member, *, issuer=None, official_id="MOD-TEST-0001", expires_at=None):
        if not MembershipIdentity.objects.filter(member=member).exists() and not MembershipIdentity.objects.filter(
            official_membership_id=official_id
        ).exists():
            MembershipIdentity.objects.create(
                member=member,
                official_membership_id=official_id,
                uniform_id=f"AB{member.pk:06d}",
            )
        return issue_membership_card(
            member_id=member.pk,
            issuer=issuer or self.diocese_admin,
            official_membership_id=official_id,
            expires_at=expires_at,
        )

    def test_approved_active_member_can_receive_identifiers(self):
        member = self.create_member()
        self.approve_member(member)

        card = self.issue(member)

        self.assertEqual(card.member, member)
        self.assertEqual(card.official_membership_id, "MOD-TEST-0001")
        self.assertEqual(card.uniform_id, member.membership_identity.uniform_id)
        self.assertEqual(card.issued_by, self.diocese_admin)
        event = card.status_events.get(action="issued")
        self.assertEqual(event.actor, self.diocese_admin)
        self.assertEqual(event.chairman_appointment.member, self.chairman_member)
        self.assertEqual(MembershipCard.objects.count(), 1)

    def test_non_chairman_diocese_officer_cannot_issue_cards(self):
        other_officer = get_user_model().objects.create_user(username="other-officer")
        OfficeAssignment.objects.create(
            user=other_officer,
            role=OfficeAssignment.Role.DIOCESE_ADMIN,
            diocese=self.diocese,
        )
        member = self.create_member()
        self.approve_member(member)
        with self.assertRaises(PermissionDenied):
            self.issue(member, issuer=other_officer)

    def test_former_chairman_cannot_issue_cards(self):
        appointment = OfficeAppointment.objects.get(member=self.chairman_member)
        appointment.ended_at = timezone.now()
        appointment.save(update_fields=("ended_at",))
        member = self.create_member()
        self.approve_member(member)
        with self.assertRaises(PermissionDenied):
            self.issue(member)

    def test_pending_member_cannot_receive_identifiers(self):
        member = self.create_member(status=Member.Status.PENDING_REVIEW)
        self.approve_member(member)

        with self.assertRaises(ValidationError):
            self.issue(member)

        self.assertFalse(MembershipCard.objects.exists())

    def test_member_without_approved_application_cannot_receive_id(self):
        member = self.create_member()

        with self.assertRaises(ValidationError):
            self.issue(member)

        self.assertFalse(MembershipCard.objects.exists())

    def test_member_without_permanent_identity_cannot_receive_card(self):
        member = self.create_member()
        self.approve_member(member)
        with self.assertRaisesMessage(ValidationError, "permanent membership identity"):
            issue_membership_card(
                member_id=member.pk,
                issuer=self.diocese_admin,
                official_membership_id="MOD-TEST-0001",
            )
        self.assertFalse(MembershipCard.objects.exists())

    def test_revocation_requires_reason_and_is_attributed_to_chairman(self):
        member = self.create_member()
        self.approve_member(member)
        card = self.issue(member)
        from apps.identity_cards.services.membership_card_issuance import update_membership_card_status
        with self.assertRaisesMessage(ValidationError, "reason is required"):
            update_membership_card_status(
                card_id=card.pk, issuer=self.diocese_admin,
                status=MembershipCard.Status.REVOKED,
            )
        update_membership_card_status(
            card_id=card.pk, issuer=self.diocese_admin,
            status=MembershipCard.Status.REVOKED, reason="Member requested revocation",
        )
        event = card.status_events.get(action="revoked")
        self.assertEqual(event.actor, self.diocese_admin)
        self.assertEqual(event.chairman_appointment.member, self.chairman_member)
        self.assertEqual(event.reason, "Member requested revocation")

    def test_replacement_creates_a_new_card_and_preserves_previous_history(self):
        member = self.create_member()
        self.approve_member(member)
        old_card = self.issue(member)
        new_card = replace_membership_card(
            card_id=old_card.pk,
            issuer=self.diocese_admin,
            reason="Original card damaged",
        )
        old_card.refresh_from_db()
        self.assertNotEqual(new_card.pk, old_card.pk)
        self.assertNotEqual(new_card.card_number, old_card.card_number)
        self.assertEqual(new_card.replaces_card, old_card)
        self.assertEqual(old_card.status, MembershipCard.Status.SUPERSEDED)
        self.assertEqual(new_card.uniform_id, old_card.uniform_id)
        event = new_card.status_events.get(action="replaced")
        self.assertEqual(event.actor, self.diocese_admin)
        self.assertEqual(event.reason, "Original card damaged")
        self.assertEqual(event.previous_status, "")
        self.assertEqual(event.new_status, MembershipCard.Status.ACTIVE)
        old_event = old_card.status_events.get(action="superseded")
        self.assertEqual(old_event.previous_status, MembershipCard.Status.ACTIVE)
        self.assertEqual(old_event.new_status, MembershipCard.Status.SUPERSEDED)

    def test_replacement_preserves_configured_expiry(self):
        member = self.create_member()
        self.approve_member(member)
        expiry = timezone.now() + timedelta(days=30)
        old_card = self.issue(member, expires_at=expiry)

        replacement = replace_membership_card(
            card_id=old_card.pk,
            issuer=self.diocese_admin,
            reason="Card damaged",
        )

        self.assertEqual(replacement.expires_at, expiry)

    def test_reactivation_requires_an_active_approved_member(self):
        member = self.create_member()
        self.approve_member(member)
        card = self.issue(member)
        update_membership_card_status(
            card_id=card.pk,
            issuer=self.diocese_admin,
            status=MembershipCard.Status.SUSPENDED,
            reason="Temporary card hold",
        )
        member.status = Member.Status.SUSPENDED
        member.save(update_fields=("status", "updated_at"))

        with self.assertRaisesMessage(ValidationError, "Only an active member"):
            update_membership_card_status(
                card_id=card.pk,
                issuer=self.diocese_admin,
                status=MembershipCard.Status.ACTIVE,
                reason="Attempted reactivation",
            )

        card.refresh_from_db()
        self.assertEqual(card.status, MembershipCard.Status.SUSPENDED)
        member.status = Member.Status.ACTIVE
        member.save(update_fields=("status", "updated_at"))
        update_membership_card_status(
            card_id=card.pk,
            issuer=self.diocese_admin,
            status=MembershipCard.Status.ACTIVE,
            reason="Eligibility restored",
        )
        card.refresh_from_db()
        self.assertEqual(card.status, MembershipCard.Status.ACTIVE)

        update_membership_card_status(
            card_id=card.pk,
            issuer=self.diocese_admin,
            status=MembershipCard.Status.SUSPENDED,
            reason="Second eligibility check",
        )
        member.status = Member.Status.REVOKED
        member.save(update_fields=("status", "updated_at"))
        with self.assertRaisesMessage(ValidationError, "Only an active member"):
            update_membership_card_status(
                card_id=card.pk,
                issuer=self.diocese_admin,
                status=MembershipCard.Status.ACTIVE,
                reason="Attempted revoked-member reactivation",
            )
        card.refresh_from_db()
        self.assertEqual(card.status, MembershipCard.Status.SUSPENDED)

    def test_initial_issuance_cannot_create_a_second_active_card(self):
        member = self.create_member()
        self.approve_member(member)
        first_card = self.issue(member)

        with self.assertRaisesMessage(ValidationError, "card history already"):
            self.issue(member)

        first_card.refresh_from_db()
        self.assertEqual(MembershipCard.objects.filter(member=member).count(), 1)
        self.assertEqual(first_card.status, MembershipCard.Status.ACTIVE)

    def test_superseded_card_cannot_be_replaced_again(self):
        member = self.create_member()
        self.approve_member(member)
        old_card = self.issue(member)
        current_card = replace_membership_card(
            card_id=old_card.pk,
            issuer=self.diocese_admin,
            reason="Original card damaged",
        )

        with self.assertRaisesMessage(ValidationError, "superseded"):
            replace_membership_card(
                card_id=old_card.pk,
                issuer=self.diocese_admin,
                reason="Attempt to replace old card",
            )

        old_card.refresh_from_db()
        current_card.refresh_from_db()
        self.assertEqual(MembershipCard.objects.filter(member=member).count(), 2)
        self.assertEqual(old_card.status, MembershipCard.Status.SUPERSEDED)
        self.assertEqual(current_card.status, MembershipCard.Status.ACTIVE)
        self.assertEqual(current_card.status_events.count(), 1)
        with self.assertRaisesMessage(ValidationError, "terminal"):
            update_membership_card_status(
                card_id=old_card.pk,
                issuer=self.diocese_admin,
                status=MembershipCard.Status.ACTIVE,
                reason="Try reactivation",
            )

    def test_replacing_a_lost_card_preserves_its_status_and_creates_a_new_active_card(self):
        member = self.create_member()
        self.approve_member(member)
        old_card = self.issue(member)
        old_token = old_card.verification_token
        update_membership_card_status(
            card_id=old_card.pk,
            issuer=self.diocese_admin,
            status=MembershipCard.Status.LOST,
            reason="Reported missing",
        )
        old_card.refresh_from_db()

        replacement = replace_membership_card(
            card_id=old_card.pk,
            issuer=self.diocese_admin,
            reason="Issue replacement for lost card",
        )

        old_card.refresh_from_db()
        self.assertEqual(old_card.status, MembershipCard.Status.LOST)
        self.assertEqual(old_card.verification_token, old_token)
        self.assertNotEqual(replacement.card_number, old_card.card_number)
        self.assertNotEqual(replacement.verification_token, old_token)
        self.assertEqual(replacement.status, MembershipCard.Status.ACTIVE)
        self.assertEqual(
            MembershipCard.objects.filter(
                member=member, status=MembershipCard.Status.ACTIVE
            ).count(),
            1,
        )
        replacement_audit = old_card.status_events.get(action="replaced")
        self.assertEqual(replacement_audit.previous_status, MembershipCard.Status.LOST)
        self.assertEqual(replacement_audit.new_status, MembershipCard.Status.LOST)

    def test_expired_card_replacement_requires_a_new_future_expiry(self):
        member = self.create_member()
        self.approve_member(member)
        identity = MembershipIdentity.objects.create(
            member=member,
            official_membership_id="MOD-EXPIRED-0001",
            uniform_id=f"EX{member.pk:06d}",
        )
        old_card = MembershipCard.objects.create(
            member=member,
            official_membership_id=identity.official_membership_id,
            uniform_id=identity.uniform_id,
            issued_by=self.diocese_admin,
            expires_at=timezone.now() - timedelta(days=1),
        )
        with self.assertRaisesMessage(ValidationError, "new future expiry date"):
            replace_membership_card(
                card_id=old_card.pk,
                issuer=self.diocese_admin,
                reason="Replace expired card",
            )

        future_expiry = timezone.now() + timedelta(days=60)
        replacement = replace_membership_card(
            card_id=old_card.pk,
            issuer=self.diocese_admin,
            reason="Replace expired card",
            expires_at=future_expiry,
        )
        old_card.refresh_from_db()
        self.assertEqual(old_card.status, MembershipCard.Status.EXPIRED)
        self.assertEqual(replacement.expires_at, future_expiry)
        self.assertEqual(replacement.status, MembershipCard.Status.ACTIVE)
        expiry_event = old_card.status_events.get(action="marked_expired")
        self.assertEqual(expiry_event.previous_status, MembershipCard.Status.ACTIVE)
        self.assertEqual(expiry_event.new_status, MembershipCard.Status.EXPIRED)

    def test_replacement_is_rejected_when_another_active_card_exists(self):
        member = self.create_member()
        self.approve_member(member)
        current_card = self.issue(member)
        lost_card = MembershipCard.objects.create(
            member=member,
            official_membership_id=current_card.official_membership_id,
            uniform_id=current_card.uniform_id,
            issued_by=self.diocese_admin,
            status=MembershipCard.Status.LOST,
        )

        with self.assertRaisesMessage(ValidationError, "newer active card"):
            replace_membership_card(
                card_id=lost_card.pk,
                issuer=self.diocese_admin,
                reason="Card replacement",
            )

        current_card.refresh_from_db()
        lost_card.refresh_from_db()
        self.assertEqual(MembershipCard.objects.filter(member=member).count(), 2)
        self.assertEqual(current_card.status, MembershipCard.Status.ACTIVE)
        self.assertEqual(lost_card.status, MembershipCard.Status.LOST)
        self.assertFalse(lost_card.status_events.exists())

    def test_database_constraint_rejects_two_active_cards_for_one_member(self):
        member = self.create_member()
        self.approve_member(member)
        first = self.issue(member)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                MembershipCard.objects.create(
                    member=member,
                    official_membership_id=first.official_membership_id,
                    uniform_id=first.uniform_id,
                    issued_by=self.diocese_admin,
                )
        self.assertEqual(
            MembershipCard.objects.filter(
                member=member, status=MembershipCard.Status.ACTIVE
            ).count(),
            1,
        )

    def test_active_card_identity_fields_cannot_be_edited(self):
        member = self.create_member()
        other_member = self.create_member()
        self.approve_member(member)
        self.approve_member(other_member)
        card = self.issue(member)
        original_id = card.official_membership_id
        card.official_membership_id = "MOD-CHANGED-ID"
        with self.assertRaisesMessage(ValidationError, "immutable"):
            card.save()
        card.refresh_from_db()
        self.assertEqual(card.official_membership_id, original_id)
        with self.assertRaisesMessage(ValidationError, "authorized lifecycle service"):
            MembershipCard.objects.filter(pk=card.pk).update(member=other_member)

    def test_terminal_cards_reject_identity_card_number_member_and_status_edits(self):
        transitions = (
            MembershipCard.Status.LOST,
            MembershipCard.Status.STOLEN,
            MembershipCard.Status.REVOKED,
        )
        for index, terminal_status in enumerate(transitions):
            with self.subTest(status=terminal_status):
                member = self.create_member()
                self.approve_member(member)
                card = self.issue(member, official_id=f"MOD-TERMINAL-{index}")
                update_membership_card_status(
                    card_id=card.pk,
                    issuer=self.diocese_admin,
                    status=terminal_status,
                    reason="Terminal status regression test",
                )
                original = MembershipCard.objects.get(pk=card.pk)
                original.status = MembershipCard.Status.ACTIVE
                with self.assertRaisesMessage(ValidationError, "terminal"):
                    original.save(update_fields=("status",))
                for field, value in (
                    ("official_membership_id", f"MOD-ALTERED-{index}"),
                    ("uniform_id", f"ZZ{index:06d}"),
                    ("card_number", uuid.uuid4()),
                    ("member", self.chairman_member),
                ):
                    with self.subTest(field=field):
                        candidate = MembershipCard.objects.get(pk=card.pk)
                        setattr(candidate, field, value)
                        with self.assertRaises(ValidationError):
                            candidate.save()
                with self.assertRaisesMessage(ValidationError, "lifecycle service"):
                    MembershipCard.objects.filter(pk=card.pk).update(status="active")
                with self.assertRaisesMessage(ValidationError, "cannot be deleted"):
                    card.delete()
                with self.assertRaisesMessage(ValidationError, "cannot be deleted"):
                    MembershipCard.objects.filter(pk=card.pk).delete()
                card.refresh_from_db()
                self.assertEqual(card.status, terminal_status)

    def test_non_chairman_cannot_replace_cards(self):
        other_officer = get_user_model().objects.create_user(username="replacement-officer")
        OfficeAssignment.objects.create(
            user=other_officer,
            role=OfficeAssignment.Role.DIOCESE_ADMIN,
            diocese=self.diocese,
        )
        member = self.create_member()
        self.approve_member(member)
        card = self.issue(member)

        with self.assertRaises(PermissionDenied):
            replace_membership_card(
                card_id=card.pk,
                issuer=other_officer,
                reason="Unauthorized replacement",
            )

        card.refresh_from_db()
        self.assertEqual(card.status, MembershipCard.Status.ACTIVE)
        self.assertEqual(MembershipCard.objects.filter(member=member).count(), 1)

    def test_latest_rejected_application_blocks_issuance(self):
        member = self.create_member()
        self.approve_member(member)
        MembershipApplication.objects.create(
            member=member,
            stage=MembershipApplication.Stage.REJECTED,
            final_decision_at=timezone.now(),
        )

        with self.assertRaises(ValidationError):
            self.issue(member)

        self.assertFalse(MembershipCard.objects.exists())

    def test_parish_admin_cannot_issue_identifiers(self):
        member = self.create_member()
        self.approve_member(member)

        with self.assertRaises(PermissionDenied):
            self.issue(member, issuer=self.parish_admin)

        self.assertFalse(MembershipCard.objects.exists())

    def test_unassigned_user_cannot_issue_identifiers(self):
        member = self.create_member()
        self.approve_member(member)

        with self.assertRaises(PermissionDenied):
            self.issue(member, issuer=self.unassigned_user)

        self.assertFalse(MembershipCard.objects.exists())

    def test_inactive_diocese_assignment_cannot_issue_identifiers(self):
        member = self.create_member()
        self.approve_member(member)
        assignment = OfficeAssignment.objects.get(user=self.diocese_admin)
        assignment.is_active = False
        assignment.save()

        with self.assertRaises(PermissionDenied):
            self.issue(member)

        self.assertFalse(MembershipCard.objects.exists())

    def test_member_cannot_receive_a_second_identity(self):
        member = self.create_member()
        self.approve_member(member)
        self.issue(member)

        with self.assertRaises(ValidationError):
            self.issue(member, official_id="MOD-TEST-0002")

        self.assertEqual(MembershipCard.objects.count(), 1)

    def test_official_id_cannot_be_reused(self):
        first_member = self.create_member()
        second_member = self.create_member()
        self.approve_member(first_member)
        self.approve_member(second_member)
        self.issue(first_member, official_id="MOD-TEST-DUPLICATE")

        with self.assertRaises(ValidationError):
            self.issue(second_member, official_id="MOD-TEST-DUPLICATE")

        self.assertEqual(MembershipCard.objects.count(), 1)

    def test_dir_identity_is_mirrored_onto_card_without_changing_uniform_id(self):
        member = Member.objects.create(
            first_name="Direct",
            last_name="Diocesan",
            status=Member.Status.ACTIVE,
        )
        MembershipApplication.objects.create(
            member=member,
            category=MembershipApplication.Category.RELIGIOUS,
            stage=MembershipApplication.Stage.APPROVED,
            final_decision_at=timezone.now(),
        )
        identity = MembershipIdentity.objects.create(
            member=member,
            official_membership_id="MOD036/DIR/000001",
            uniform_id="AB234567",
        )
        card = self.issue(member, official_id=identity.official_membership_id)
        self.assertEqual(card.official_membership_id, identity.official_membership_id)
        self.assertEqual(card.uniform_id, identity.uniform_id)

    def test_existing_identity_cannot_be_replaced_during_card_issuance(self):
        member = self.create_member()
        self.approve_member(member)
        MembershipIdentity.objects.create(
            member=member,
            official_membership_id="MOD036/002/043/000001",
            uniform_id="AB234567",
        )
        with self.assertRaisesMessage(ValidationError, "currently active official identity"):
            self.issue(member, official_id="MOD-REPLACEMENT-001")
        self.assertFalse(MembershipCard.objects.exists())

    def test_reserved_office_identifier_cannot_be_issued_to_a_member(self):
        member = self.create_member()
        self.approve_member(member)
        office = ReservedOffice.objects.get(
            diocese=self.diocese,
            office_type=ReservedOffice.OfficeType.DIOCESAN_COMMANDER,
        )
        with self.assertRaisesMessage(ValidationError, "Reserved office identifiers"):
            self.issue(member, official_id=office.official_identifier)
        self.assertFalse(MembershipCard.objects.filter(member=member).exists())

    def test_active_officeholder_card_uses_reserved_id_without_changing_personal_id(self):
        member = self.create_member()
        self.approve_member(member)
        permanent_identity = MembershipIdentity.objects.create(
            member=member,
            official_membership_id="MOD036/OFFICE/P001/000001",
            uniform_id=f"OF{member.pk:06d}",
        )
        office = ReservedOffice.objects.get(
            diocese=self.diocese,
            office_type=ReservedOffice.OfficeType.CHIEF_CHAPLAIN,
        )
        OfficeAppointment.objects.create(
            reserved_office=office,
            member=member,
            appointed_by=self.diocese_admin,
        )

        card = self.issue(member, official_id=office.official_identifier)

        self.assertEqual(card.official_membership_id, office.official_identifier)
        permanent_identity.refresh_from_db()
        self.assertEqual(
            permanent_identity.official_membership_id,
            "MOD036/OFFICE/P001/000001",
        )

    def test_blank_official_id_is_rejected(self):
        member = self.create_member()
        self.approve_member(member)

        with self.assertRaises(ValidationError):
            self.issue(member, official_id="   ")

        self.assertFalse(MembershipCard.objects.exists())

    def test_missing_member_is_rejected(self):
        with self.assertRaises(ValidationError):
            issue_membership_card(
                member_id=999999,
                issuer=self.diocese_admin,
                official_membership_id="MOD-TEST-0001",
            )


class ConcurrentMembershipCardIssuanceTests(TransactionTestCase):
    reset_sequences = True

    def _restore_migration_seeded_references(self):
        # Earlier TransactionTestCase flushes remove migration-provisioned
        # reference rows while migration history remains applied. Reapply the
        # original data migration operations against historical models in this
        # test database; this does not use the application model's creation API.
        executor = MigrationExecutor(connection)
        if not Diocese.objects.filter(code="036").exists():
            state = executor.loader.project_state(
                [("organizations", "0010_only_nsukka_diocese")]
            )
            migration = import_module(
                "apps.organizations.migrations.0011_ensure_nsukka_diocese"
            )
            with connection.schema_editor() as schema_editor:
                migration.ensure_nsukka_diocese(state.apps, schema_editor)

        if not ReservedOffice.objects.filter(diocese__code="036").exists():
            seed_state = executor.loader.project_state(
                [("identity_cards", "0004_reservedoffice_officeappointment_and_more")]
            )
            seed_migration = import_module(
                "apps.identity_cards.migrations.0005_seed_reserved_offices"
            )
            commander_state = executor.loader.project_state(
                [("identity_cards", "0017_commander_reserved_offices")]
            )
            commander_migration = import_module(
                "apps.identity_cards.migrations.0017_commander_reserved_offices"
            )
            with connection.schema_editor() as schema_editor:
                seed_migration.seed_reserved_offices(seed_state.apps, schema_editor)
                commander_migration.forwards(
                    commander_state.apps, schema_editor
                )

    def setUp(self):
        self._restore_migration_seeded_references()
        User = get_user_model()
        self.diocese = Diocese.objects.get(code="036")
        self.deanery = Deanery.objects.create(
            name="Concurrent Card Deanery",
            diocese=self.diocese,
            code="CCD000001",
        )
        self.parish = Parish.objects.create(
            name="Concurrent Card Parish",
            deanery=self.deanery,
        )
        self.issuer = User.objects.create_user(
            username="concurrent-card-issuer",
            password="test-password",
        )
        OfficeAssignment.objects.create(
            user=self.issuer,
            role=OfficeAssignment.Role.DIOCESE_ADMIN,
            diocese=self.diocese,
        )
        commander = Member.objects.create(
            first_name="Current",
            last_name="Commander",
            parish=self.parish,
            status=Member.Status.ACTIVE,
        )
        MemberAccount.objects.create(
            user=self.issuer,
            member=commander,
            linked_by=self.issuer,
        )
        OfficeAppointment.objects.create(
            reserved_office=ReservedOffice.objects.get(
                diocese=self.diocese,
                office_type=ReservedOffice.OfficeType.DIOCESAN_COMMANDER,
            ),
            member=commander,
            appointed_by=self.issuer,
        )
        self.member = Member.objects.create(
            first_name="Concurrent",
            last_name="Member",
            parish=self.parish,
            status=Member.Status.ACTIVE,
        )
        MembershipApplication.objects.create(
            member=self.member,
            stage=MembershipApplication.Stage.APPROVED,
            final_decision_at=timezone.now(),
        )
        MembershipIdentity.objects.create(
            member=self.member,
            official_membership_id="MOD036/CCD/P001/000001",
            uniform_id="CC000001",
        )

    def test_concurrent_issuance_creates_only_one_active_card(self):
        barrier = threading.Barrier(2)
        results = []
        issuer_pk = self.issuer.pk
        member_pk = self.member.pk

        def issue_in_thread():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                issuer = get_user_model().objects.get(pk=issuer_pk)
                card = issue_membership_card(
                    member_id=member_pk,
                    issuer=issuer,
                    official_membership_id="MOD036/CCD/P001/000001",
                )
                results.append(("created", card.pk))
            except Exception as error:  # both outcomes are asserted below
                results.append(("rejected", error))
            finally:
                close_old_connections()

        workers = [threading.Thread(target=issue_in_thread) for _ in range(2)]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(timeout=15)

        self.assertFalse(any(worker.is_alive() for worker in workers))
        self.assertEqual(sum(result[0] == "created" for result in results), 1)
        self.assertEqual(sum(result[0] == "rejected" for result in results), 1)
        self.assertIsInstance(
            next(result[1] for result in results if result[0] == "rejected"),
            ValidationError,
        )
        self.assertEqual(
            MembershipCard.objects.filter(
                member=self.member,
                status=MembershipCard.Status.ACTIVE,
            ).count(),
            1,
        )
