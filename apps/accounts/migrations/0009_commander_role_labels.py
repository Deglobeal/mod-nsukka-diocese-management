from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("accounts", "0008_alter_accountsecuritytoken_purpose")]

    operations = [
        migrations.AlterField(
            model_name="officeassignment",
            name="role",
            field=models.CharField(
                choices=[
                    ("diocese_admin", "Diocesan Commander"),
                    ("deanery_admin", "Deanery Commander"),
                    ("parish_admin", "Parish Commander"),
                ],
                max_length=30,
            ),
        ),
    ]
