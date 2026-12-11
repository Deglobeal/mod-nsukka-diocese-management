import django.db.models
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        (
            "notifications",
            "0011_emailnotification_member_account_setup_and_more",
        ),
        (
            "notifications",
            "0011_emailnotification_office_account_invitation_and_more",
        ),
    ]

    operations = [
        migrations.AlterField(
            model_name="emailnotification",
            name="kind",
            field=django.db.models.CharField(
                choices=[
                    ("registration_received", "Registration received"),
                    ("sponsor_verification", "Sponsor verification"),
                    ("parish_verified", "Parish verified"),
                    ("deanery_verified", "Deanery verified"),
                    ("diocese_approved", "Diocese approved"),
                    ("diocese_rejected", "Diocese rejected"),
                    ("additional_information_required", "Additional information required"),
                    ("chairman_activation", "Commander account activation"),
                    ("parish_chairman_appointment", "Parish Commander appointment"),
                    ("account_security", "Account security"),
                    ("office_account_invitation", "Office Account invitation"),
                    ("member_account_setup", "Member account setup"),
                ],
                max_length=40,
            ),
        ),
    ]
