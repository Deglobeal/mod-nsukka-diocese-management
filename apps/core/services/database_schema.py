"""Read-only checks for Django's expected PostgreSQL schema."""

from dataclasses import dataclass, field

from django.apps import apps
from django.core.exceptions import ImproperlyConfigured
from django.db import connections, transaction
from django.db.migrations.exceptions import (
    CircularDependencyError,
    InconsistentMigrationHistory,
    NodeNotFoundError,
)
from django.db.migrations.executor import MigrationExecutor
from django.db.migrations.operations.fields import AddField
from django.db.migrations.operations.models import CreateModel
from django.db.models import ManyToManyField


ESSENTIAL_MODEL_LABELS = (
    ("members", "Member"),
    ("organizations", "Diocese"),
    ("organizations", "Deanery"),
    ("organizations", "Parish"),
    ("organizations", "Station"),
)


@dataclass
class DatabaseSchemaReport:
    missing_tables: dict[str, list[str]] = field(default_factory=dict)
    applied_migrations_with_missing_tables: list[tuple[str, str]] = field(
        default_factory=list
    )
    unapplied_migrations: list[str] = field(default_factory=list)
    migration_conflicts: dict[str, list[str]] = field(default_factory=dict)
    migration_history_errors: list[str] = field(default_factory=list)
    migration_graph_errors: list[str] = field(default_factory=list)

    @property
    def is_valid(self):
        return not any((
            self.missing_tables,
            self.unapplied_migrations,
            self.migration_conflicts,
            self.migration_history_errors,
            self.migration_graph_errors,
        ))


def _managed_model_tables():
    tables = set()
    model_labels_by_table = {}
    model_tables_by_label = {}
    many_to_many_tables_by_field = {}
    for model in apps.get_models(include_auto_created=True):
        options = model._meta
        if not options.managed or options.proxy or options.swapped:
            continue
        label = f"{options.app_label}.{options.object_name}"
        tables.add(options.db_table)
        model_labels_by_table.setdefault(options.db_table, []).append(label)
        model_tables_by_label.setdefault(
            (options.app_label, options.model_name), options.db_table
        )

    for model in apps.get_models():
        options = model._meta
        if not options.managed or options.proxy or options.swapped:
            continue
        for field in options.local_many_to_many:
            through_options = field.remote_field.through._meta
            if through_options.auto_created and through_options.managed:
                many_to_many_tables_by_field[
                    (options.app_label, options.model_name, field.name)
                ] = through_options.db_table

    return (
        tables,
        model_labels_by_table,
        model_tables_by_label,
        many_to_many_tables_by_field,
    )


def _applied_migration_table_attributions(
    loader,
    missing_tables,
    tables_by_model,
    many_to_many_tables_by_field,
):
    attributions = set()
    for migration_key, migration in loader.disk_migrations.items():
        if migration_key not in loader.applied_migrations:
            continue
        app_label = migration_key[0]
        for operation in migration.operations:
            if isinstance(operation, CreateModel):
                model_name = operation.name.lower()
                table = tables_by_model.get((app_label, model_name))
                model_label = f"{app_label}.{operation.name}"
                if table in missing_tables and model_label in {
                    label
                    for labels in missing_tables.values()
                    for label in labels
                }:
                    attributions.add((migration_key, table))

                many_to_many_fields = (
                    (name, field)
                    for name, field in operation.fields
                    if isinstance(field, ManyToManyField)
                )
            elif isinstance(operation, AddField) and isinstance(
                operation.field, ManyToManyField
            ):
                many_to_many_fields = ((operation.name, operation.field),)
                model_name = operation.model_name.lower()
            else:
                continue

            for field_name, _field in many_to_many_fields:
                table = many_to_many_tables_by_field.get(
                    (app_label, model_name, field_name)
                )
                if table in missing_tables:
                    attributions.add((migration_key, table))

    return [
        (f"{app_label}.{name}", table)
        for (app_label, name), table in sorted(attributions)
    ]


def _database_table_names(connection):
    return set(connection.introspection.table_names())


def essential_database_tables(using="default"):
    """Return the critical tables needed for homepage and organization reads."""
    connection = connections[using]
    if connection.vendor != "postgresql":
        raise ImproperlyConfigured(
            "Database readiness requires PostgreSQL; SQLite is not supported."
        )

    missing = []
    table_names = _database_table_names(connection)
    for app_label, model_name in ESSENTIAL_MODEL_LABELS:
        model = apps.get_model(app_label, model_name)
        if model._meta.managed and model._meta.db_table not in table_names:
            missing.append(model._meta.db_table)
    return tuple(sorted(set(missing)))


def inspect_database_schema(using="default"):
    """Compare migration state and model tables in a read-only transaction."""
    connection = connections[using]
    if connection.vendor != "postgresql":
        raise ImproperlyConfigured(
            "Database schema verification requires PostgreSQL; SQLite is not supported."
        )

    report = DatabaseSchemaReport()
    (
        expected_tables,
        labels_by_table,
        tables_by_model,
        many_to_many_tables_by_field,
    ) = _managed_model_tables()

    with transaction.atomic(using=using):
        # PostgreSQL enforces that all following catalog and migration-history
        # queries in this transaction are read-only.
        with connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION READ ONLY")

        try:
            executor = MigrationExecutor(connection)
            loader = executor.loader
            report.migration_conflicts = {
                app_label: sorted(names)
                for app_label, names in loader.detect_conflicts().items()
            }
        except (CircularDependencyError, NodeNotFoundError) as error:
            report.migration_graph_errors.append(
                f"Could not build a valid migration graph ({error.__class__.__name__})."
            )
            return report

        try:
            loader.check_consistent_history(connection)
        except InconsistentMigrationHistory as error:
            report.migration_history_errors.append(str(error))

        try:
            if report.migration_conflicts:
                pending = set(loader.disk_migrations) - set(loader.applied_migrations)
            else:
                targets = loader.graph.leaf_nodes()
                pending = {
                    (migration.app_label, migration.name)
                    for migration, backwards in executor.migration_plan(targets)
                    if not backwards
                }
            report.unapplied_migrations = [
                f"{app_label}.{name}" for app_label, name in sorted(pending)
            ]
        except InconsistentMigrationHistory as error:
            if str(error) not in report.migration_history_errors:
                report.migration_history_errors.append(str(error))

        actual_tables = _database_table_names(connection)
        report.missing_tables = {
            table: sorted(labels_by_table[table])
            for table in sorted(set(expected_tables) - actual_tables)
        }

        report.applied_migrations_with_missing_tables = (
            _applied_migration_table_attributions(
                loader,
                report.missing_tables,
                tables_by_model,
                many_to_many_tables_by_field,
            )
        )

    return report
