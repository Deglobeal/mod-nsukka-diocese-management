from django.conf import settings
from django.db import migrations


def add_lowercase_username_index(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        raise RuntimeError("Chairman account security requires PostgreSQL.")
    app_label, model_name = settings.AUTH_USER_MODEL.split(".")
    user_model = apps.get_model(app_label, model_name)
    table = schema_editor.quote_name(user_model._meta.db_table)
    username = schema_editor.quote_name(user_model._meta.get_field("username").column)
    schema_editor.execute(
        f"CREATE UNIQUE INDEX account_user_username_lower_uniq "
        f"ON {table} (LOWER({username}))"
    )


def drop_lowercase_username_index(apps, schema_editor):
    schema_editor.execute("DROP INDEX IF EXISTS account_user_username_lower_uniq")


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0004_accountrecoverythrottle_accountsecuritytoken"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RunPython(add_lowercase_username_index, drop_lowercase_username_index),
    ]
