from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("notifications", "0012_merge_office_and_member_account_setup"),
    ]

    operations = [
        migrations.AddField(
            model_name="emailnotification",
            name="delivery_provider",
            field=models.CharField(
                blank=True,
                choices=[("gmail_api", "Gmail API"), ("gmail_smtp", "Gmail SMTP")],
                default="",
                max_length=20,
            ),
        ),
    ]
