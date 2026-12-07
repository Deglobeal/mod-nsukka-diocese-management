from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("verification", "0018_parishleadershipestablishment")]

    operations = [
        migrations.AlterField(
            model_name="parishleadershipestablishment",
            name="status",
            field=models.CharField(
                choices=[
                    ("awaiting_diocese", "Awaiting Diocese final decision"),
                    ("ready_for_appointment", "Ready for appointment"),
                    ("appointed", "Parish Commander appointed"),
                    ("rejected", "Membership application rejected"),
                ],
                default="awaiting_diocese",
                max_length=30,
            ),
        ),
        migrations.AlterField(
            model_name="profilechangereview",
            name="review_level",
            field=models.CharField(
                choices=[("parish", "Parish Commander"), ("diocese", "Diocese")],
                max_length=10,
            ),
        ),
    ]
