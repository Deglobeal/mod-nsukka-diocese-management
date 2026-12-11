from django.db import migrations, models
import django.db.models.deletion


def require_existing_appointments_to_have_diocese_reviews(apps, schema_editor):
    OfficeAppointment = apps.get_model(
        "account_system",
        "OfficeAppointment",
    )

    invalid = []

    appointments = OfficeAppointment.objects.select_related(
        "person__registered_parish__parent__parent",
        "verification_review__organizational_unit",
    ).all()

    for appointment in appointments:
        review = appointment.verification_review
        person = appointment.person

        if review is None:
            invalid.append(str(appointment.pk))
            continue

        parish = person.registered_parish
        deanery = parish.parent if parish else None
        diocese = deanery.parent if deanery else None

        valid_hierarchy = (
            parish is not None
            and parish.unit_type == "parish"
            and deanery is not None
            and deanery.unit_type == "deanery"
            and diocese is not None
            and diocese.unit_type == "diocese"
        )

        valid_reviewer = (
            (
                review.reviewer_type == "office_account"
                and review.reviewing_office_account_id is not None
                and not review.bootstrap_actor_identifier
                and not review.bootstrap_actor_label
            )
            or (
                review.reviewer_type == "system_superuser"
                and review.reviewing_office_account_id is None
                and bool((review.bootstrap_actor_identifier or "").strip())
                and bool((review.bootstrap_actor_label or "").strip())
            )
        )

        valid_review = (
            valid_hierarchy
            and review.person_id == appointment.person_id
            and review.level == "diocese"
            and review.organizational_unit_id == diocese.pk
            and review.status == "approved"
            and review.decided_at is not None
            and valid_reviewer
        )

        if not valid_review:
            invalid.append(str(appointment.pk))

    if invalid:
        examples = ", ".join(invalid[:10])
        raise RuntimeError(
            "Cannot remove verification exemptions: "
            f"{len(invalid)} existing appointment(s) do not have "
            "valid approved Diocese verification evidence belonging "
            "to the same person and the person's registered Diocese. "
            f"Example appointment IDs: {examples}. "
            "Resolve these records through a separately authorized "
            "data-correction process. No eligibility evidence was invented."
        )


class Migration(migrations.Migration):

    dependencies = [
        (
            "account_system",
            "0008_identifierreservation_acct_id_res_identity_type_uniq_and_more",
        ),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="officeappointment",
            name="acct_appt_one_eligibility",
        ),
        migrations.RunPython(
            require_existing_appointments_to_have_diocese_reviews,
            migrations.RunPython.noop,
        ),
        migrations.AlterField(
            model_name="officeappointment",
            name="verification_review",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="eligible_appointments",
                to="account_system.personverificationreview",
            ),
        ),
        migrations.RemoveField(
            model_name="officeappointment",
            name="verification_exemption",
        ),
        migrations.DeleteModel(
            name="VerificationExemption",
        ),
    ]
