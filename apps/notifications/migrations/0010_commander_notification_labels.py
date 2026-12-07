from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("notifications", "0009_remove_emailnotification_uniq_account_security_email")]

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
                ],
                max_length=40,
            ),
        ),
    ]
