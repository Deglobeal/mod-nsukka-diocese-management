from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("audit", "0013_alter_auditevent_action")]

    operations = [
        migrations.AlterField(
            model_name="auditevent",
            name="action",
            field=models.CharField(
                choices=[
                    ("membership.review_recorded", "Membership review recorded"),
                    (
                        "membership.corrections_resubmitted",
                        "Membership application corrections resubmitted",
                    ),
                    (
                        "membership.superuser_decision",
                        "Superuser membership application decision",
                    ),
                    (
                        "office.deanery_chairman_appointed",
                        "Deanery Commander appointed",
                    ),
                    (
                        "office.deanery_chairman_replaced",
                        "Deanery Commander appointment replaced",
                    ),
                    (
                        "office.parish_leadership_establishment_started",
                        "First Parish leadership establishment started",
                    ),
                    (
                        "office.parish_chairman_appointed",
                        "Parish Commander appointed",
                    ),
                    ("identity.office_activated", "Office identity activated"),
                    (
                        "identity.personal_restored",
                        "Permanent personal identity restored",
                    ),
                    ("account.recovery_requested", "Account recovery requested"),
                    ("account.password_reset", "Account password reset"),
                    ("account.username_changed", "Account username changed"),
                    (
                        "account.email_recovery_authorized",
                        "Account email recovery authorized",
                    ),
                    (
                        "account.email_recovery_rejected",
                        "Account email recovery rejected",
                    ),
                    (
                        "account.setup_activated",
                        "Parish Commander account setup activated",
                    ),
                    ("event.created", "Diocesan event created"),
                    ("event.updated", "Diocesan event updated"),
                    ("event.poster_updated", "Diocesan event poster updated"),
                    ("event.gallery_updated", "Diocesan event gallery updated"),
                    ("event.scheduled", "Diocesan event scheduled"),
                    ("event.published", "Diocesan event published"),
                    ("event.unpublished", "Diocesan event unpublished"),
                    ("event.cancelled", "Diocesan event cancelled"),
                    ("event.completed", "Diocesan event completed"),
                    ("attendance.event_created", "Attendance event created"),
                    ("attendance.event_updated", "Attendance event updated"),
                    ("attendance.officer_assigned", "Attendance officer assigned"),
                    ("attendance.checked_in", "Member checked in"),
                    ("attendance.registered", "Member registered for attendance"),
                    ("attendance.session_created", "Attendance session created"),
                    ("attendance.checked_out", "Member checked out"),
                    ("attendance.special_approved", "Special attendance approved"),
                    ("attendance.special_revoked", "Special attendance revoked"),
                    ("attendance.blocked", "Attendance attempt blocked"),
                    ("attendance.corrected", "Attendance record corrected"),
                    ("camp.accommodation_changed", "Camp accommodation changed"),
                    ("camp.exit_authorized", "Camp member exit authorized"),
                    ("camp.return_recorded", "Camp member return recorded"),
                    ("camp.roll_call_recorded", "Camp roll call response recorded"),
                    ("attendance.report_exported", "Attendance report exported"),
                    ("attendance.window_changed", "Attendance window changed"),
                    ("attendance.programme_started", "Attendance programme started"),
                    ("attendance.programme_ended", "Attendance programme ended"),
                ],
                max_length=100,
            ),
        ),
    ]
