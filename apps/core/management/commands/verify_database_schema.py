"""Verify migration history and installed-model tables without schema writes."""

from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError

from apps.core.services.database_schema import inspect_database_schema


class Command(BaseCommand):
    help = (
        "Read-only verification of PostgreSQL migration history and all "
        "managed model tables for installed Django applications."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--database",
            default="default",
            help="Database alias to inspect (default: %(default)s).",
        )

    def handle(self, *args, **options):
        alias = options["database"]
        try:
            report = inspect_database_schema(using=alias)
        except DatabaseError:
            self.stderr.write(
                self.style.ERROR(
                    f"Could not inspect database alias '{alias}'. Confirm the "
                    "PostgreSQL service and configured database settings. "
                    "Connection details were omitted."
                )
            )
            raise CommandError("Database schema verification failed.") from None
        except KeyError:
            raise CommandError(f"Unknown database alias '{alias}'.") from None

        self.stdout.write(f"Schema verification for database alias '{alias}'")
        if report.missing_tables:
            self.stderr.write(self.style.ERROR("Missing managed model tables:"))
            for table, model_labels in report.missing_tables.items():
                self.stderr.write(
                    f"  {table} (models: {', '.join(model_labels)})"
                )
        else:
            self.stdout.write("All managed model tables are present.")

        if report.applied_migrations_with_missing_tables:
            self.stderr.write(
                self.style.ERROR(
                    "Applied migration records correspond to missing tables:"
                )
            )
            for migration, table in report.applied_migrations_with_missing_tables:
                self.stderr.write(f"  {migration}: expected table {table}")

        if report.unapplied_migrations:
            self.stderr.write(self.style.ERROR("Unapplied migrations:"))
            for migration in report.unapplied_migrations:
                self.stderr.write(f"  {migration}")
        else:
            self.stdout.write("No unapplied migrations.")

        if report.migration_conflicts:
            self.stderr.write(self.style.ERROR("Migration graph conflicts:"))
            for app_label, names in sorted(report.migration_conflicts.items()):
                self.stderr.write(f"  {app_label}: {', '.join(names)}")
        if report.migration_graph_errors:
            self.stderr.write(self.style.ERROR("Migration graph errors:"))
            for message in report.migration_graph_errors:
                self.stderr.write(f"  {message}")
        if report.migration_history_errors:
            self.stderr.write(self.style.ERROR("Migration history errors:"))
            for message in report.migration_history_errors:
                self.stderr.write(f"  {message}")

        if not report.is_valid:
            raise CommandError(
                "Database schema verification failed. Review the diagnostics above."
            )

        self.stdout.write(self.style.SUCCESS("Database schema is ready."))
