from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("notifications", "0013_emailnotification_delivery_provider")]

    operations = [
        migrations.AlterField(
            model_name="emailnotification",
            name="kind",
            field=models.CharField(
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
                    ("public_contact", "Public contact enquiry"),
                ],
                max_length=40,
            ),
        ),
    ]
