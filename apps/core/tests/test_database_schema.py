import json
import os
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.core.exceptions import ImproperlyConfigured
from django.db import DatabaseError, connections, migrations, models
from django.db.migrations.recorder import MigrationRecorder
from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase, TransactionTestCase
from types import SimpleNamespace

from apps.core.middleware import DatabaseSchemaReadinessMiddleware
from apps.core.services import database_schema
from apps.core.views.database_readiness_view import database_readiness


class DatabaseSchemaVerificationTests(TransactionTestCase):
    databases = {"default"}

    def setUp(self):
        if connections["default"].vendor != "postgresql":
            self.skipTest("Schema verification tests require isolated PostgreSQL.")

    def test_all_expected_tables_and_migrations_are_present(self):
        report = database_schema.inspect_database_schema()

        self.assertTrue(report.is_valid, report)
        self.assertFalse(report.missing_tables)
        self.assertFalse(report.unapplied_migrations)
        self.assertFalse(report.migration_conflicts)

    def test_reports_missing_members_table_and_applied_create_migration(self):
        with patch.object(
            database_schema,
            "_database_table_names",
            return_value=self._table_names_without("members_member"),
            create=True,
        ):
            report = database_schema.inspect_database_schema()

        self.assertIn("members_member", report.missing_tables)
        self.assertIn(
            ("members.0001_initial", "members_member"),
            report.applied_migrations_with_missing_tables,
        )

    def test_reports_missing_other_managed_application_table(self):
        table = "organizations_station"
        with patch.object(
            database_schema,
            "_database_table_names",
            return_value=self._table_names_without(table),
            create=True,
        ):
            report = database_schema.inspect_database_schema()

        self.assertIn(table, report.missing_tables)

    def test_reports_unapplied_migration(self):
        recorder = MigrationRecorder(connections["default"])
        key = ("members", "0012_memberaccountsetup")
        self.assertIn(key, recorder.applied_migrations())
        try:
            recorder.record_unapplied(*key)
            report = database_schema.inspect_database_schema()
        finally:
            recorder.record_applied(*key)

        self.assertIn("members.0012_memberaccountsetup", report.unapplied_migrations)

    def test_reports_inconsistent_migration_history(self):
        recorder = MigrationRecorder(connections["default"])
        key = ("members", "0011_member_revoked_status")
        self.assertIn(key, recorder.applied_migrations())
        try:
            recorder.record_unapplied(*key)
            report = database_schema.inspect_database_schema()
        finally:
            recorder.record_applied(*key)

        self.assertTrue(report.migration_history_errors)

    def test_database_connection_failure_has_sanitized_command_output(self):
        secret_error = "postgresql://private-user:top-secret@private.host/db"
        with patch(
            "apps.core.management.commands.verify_database_schema.inspect_database_schema",
            side_effect=DatabaseError(secret_error),
        ):
            with self.assertRaises(CommandError):
                call_command("verify_database_schema", verbosity=0)

    def test_command_does_not_print_database_credentials(self):
        with patch(
            "apps.core.management.commands.verify_database_schema.inspect_database_schema",
            side_effect=DatabaseError(
                "postgresql://private-user:top-secret@private.host/db"
            ),
        ):
            from io import StringIO

            output = StringIO()
            with self.assertRaises(CommandError):
                call_command("verify_database_schema", stdout=output, stderr=output)

        self.assertNotIn("top-secret", output.getvalue())
        self.assertNotIn("private.host", output.getvalue())

    def _table_names_without(self, table):
        return set(connections["default"].introspection.table_names()) - {table}


class DatabaseReadinessTests(SimpleTestCase):
    def setUp(self):
        self.request_factory = RequestFactory()

    def test_missing_essential_table_returns_503_without_calling_view(self):
        def view(request):
            self.fail("Application view should not run")
        middleware = DatabaseSchemaReadinessMiddleware(view)
        request = self.request_factory.get("/chairman/")

        with patch(
            "apps.core.middleware.essential_database_tables",
            return_value=("members_member",),
        ):
            response = middleware(request)

        self.assertEqual(response.status_code, 503)
        self.assertEqual(json.loads(response.content), {"status": "not_ready"})

    def test_ready_path_does_not_cache_a_readiness_result(self):
        view = lambda request: HttpResponse(request.path)
        middleware = DatabaseSchemaReadinessMiddleware(view)

        with patch("apps.core.middleware.essential_database_tables") as check:
            response = middleware(RequestFactory().get("/health/ready/"))

        self.assertEqual(response.content, b"/health/ready/")
        check.assert_not_called()

    def test_database_connection_failure_returns_generic_503_for_application_route(self):
        secret_error = "postgresql://private-user:top-secret@private.host/database"
        middleware = DatabaseSchemaReadinessMiddleware(
            lambda request: HttpResponse("application response")
        )
        with patch(
            "apps.core.middleware.essential_database_tables",
            side_effect=DatabaseError(secret_error),
        ):
            response = middleware(self.request_factory.get("/chairman/"))

        self.assertEqual(response.status_code, 503)
        self.assertEqual(json.loads(response.content), {"status": "not_ready"})
        self.assertNotIn("top-secret", response.content.decode())
        self.assertNotIn("private.host", response.content.decode())

    def test_known_file_backed_favicon_bypasses_database_readiness(self):
        middleware = DatabaseSchemaReadinessMiddleware(
            lambda request: HttpResponse("favicon")
        )
        with patch(
            "apps.core.middleware.essential_database_tables",
            side_effect=DatabaseError("database unavailable"),
        ) as check:
            response = middleware(self.request_factory.get("/favicon.ico"))

        self.assertEqual(response.status_code, 200)
        check.assert_not_called()

    def test_successful_readiness_is_cached_for_known_application_routes(self):
        middleware = DatabaseSchemaReadinessMiddleware(
            lambda request: HttpResponse("application response")
        )
        with patch(
            "apps.core.middleware.essential_database_tables", return_value=()
        ) as check:
            first = middleware(self.request_factory.get("/chairman/"))
            second = middleware(self.request_factory.get("/chairman/members/"))

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        check.assert_called_once_with()

    def test_failed_readiness_is_briefly_cached(self):
        middleware = DatabaseSchemaReadinessMiddleware(
            lambda request: HttpResponse("application response")
        )
        with (
            patch("apps.core.middleware.monotonic", return_value=100),
            patch(
                "apps.core.middleware.essential_database_tables",
                side_effect=DatabaseError("database unavailable"),
            ) as check,
        ):
            first = middleware(self.request_factory.get("/chairman/"))
            second = middleware(self.request_factory.get("/chairman/members/"))

        self.assertEqual(first.status_code, 503)
        self.assertEqual(second.status_code, 503)
        check.assert_called_once_with()

    def test_readiness_endpoint_reports_current_schema_state(self):
        request = RequestFactory().get("/health/ready/")
        with patch(
            "apps.core.views.database_readiness_view.essential_database_tables",
            return_value=("members_member",),
        ):
            response = database_readiness(request)

        self.assertEqual(response.status_code, 503)
        self.assertEqual(json.loads(response.content), {"status": "not_ready"})

    def test_readiness_endpoint_returns_generic_503_on_database_outage(self):
        request = self.request_factory.get("/health/ready/")
        secret_error = "postgresql://private-user:top-secret@private.host/database"
        with patch(
            "apps.core.views.database_readiness_view.essential_database_tables",
            side_effect=DatabaseError(secret_error),
        ):
            response = database_readiness(request)

        self.assertEqual(response.status_code, 503)
        self.assertEqual(json.loads(response.content), {"status": "not_ready"})
        self.assertNotIn("top-secret", response.content.decode())
        self.assertNotIn("private.host", response.content.decode())

    def test_readiness_route_remains_reachable_through_middleware_during_outage(self):
        middleware = DatabaseSchemaReadinessMiddleware(database_readiness)
        request = self.request_factory.get("/health/ready/")
        with (
            patch(
                "apps.core.middleware.essential_database_tables",
                side_effect=AssertionError("Middleware must bypass its own probe"),
            ) as middleware_check,
            patch(
                "apps.core.views.database_readiness_view.essential_database_tables",
                side_effect=DatabaseError("database unavailable"),
            ),
        ):
            response = middleware(request)

        self.assertEqual(response.status_code, 503)
        self.assertEqual(json.loads(response.content), {"status": "not_ready"})
        middleware_check.assert_not_called()

    def test_readiness_endpoint_converts_inspection_configuration_errors(self):
        request = self.request_factory.get("/health/ready/")
        with patch(
            "apps.core.views.database_readiness_view.essential_database_tables",
            side_effect=ImproperlyConfigured("internal database configuration"),
        ):
            response = database_readiness(request)

        self.assertEqual(response.status_code, 503)
        self.assertEqual(json.loads(response.content), {"status": "not_ready"})


class ManyToManyMigrationAttributionTests(SimpleTestCase):
    def test_create_model_migration_is_attributed_to_its_auto_m2m_table(self):
        key = ("sample", "0001_owner")
        migration = migrations.Migration(key[1], key[0])
        migration.operations = [
            migrations.CreateModel(
                name="Owner",
                fields=[("tags", models.ManyToManyField("sample.Target"))],
            )
        ]
        loader = SimpleNamespace(
            disk_migrations={key: migration},
            applied_migrations={key},
        )

        result = database_schema._applied_migration_table_attributions(
            loader,
            {"sample_owner_tags": ["sample.Owner_tags"]},
            {},
            {("sample", "owner", "tags"): "sample_owner_tags"},
        )

        self.assertEqual(result, [("sample.0001_owner", "sample_owner_tags")])

    def test_add_field_migration_requires_exact_owner_and_field_match(self):
        key = ("sample", "0002_owner_tags")
        migration = migrations.Migration(key[1], key[0])
        migration.operations = [
            migrations.AddField(
                model_name="owner",
                name="tags",
                field=models.ManyToManyField("sample.Target"),
            )
        ]
        loader = SimpleNamespace(
            disk_migrations={key: migration},
            applied_migrations={key},
        )
        missing_tables = {"sample_owner_tags": ["sample.Owner_tags"]}

        attributed = database_schema._applied_migration_table_attributions(
            loader,
            missing_tables,
            {},
            {("sample", "owner", "tags"): "sample_owner_tags"},
        )
        unrelated = database_schema._applied_migration_table_attributions(
            loader,
            missing_tables,
            {},
            {("sample", "other_owner", "tags"): "sample_owner_tags"},
        )

        self.assertEqual(attributed, [("sample.0002_owner_tags", "sample_owner_tags")])
        self.assertEqual(unrelated, [])


class DeploymentSchemaVerificationTests(SimpleTestCase):
    def _run_build(self, environment, verifier_exit_code=0, migration_exit_code=0):
        repo_root = Path(__file__).resolve().parents[3]
        temp_dir = tempfile.TemporaryDirectory()
        temp_path = Path(temp_dir.name)
        calls_file = temp_path / "calls.txt"
        fake_python = temp_path / "python"
        fake_python.write_text(
            "#!/bin/sh\n"
            f"echo \"$*\" >> '{calls_file}'\n"
            "case \"$*\" in\n"
            f"  *migrate*) exit {migration_exit_code};;\n"
            f"  *verify_database_schema*) exit {verifier_exit_code};;\n"
            "esac\n"
            "exit 0\n"
        )
        fake_python.chmod(0o755)
        env = os.environ.copy()
        env["PATH"] = f"{temp_dir.name}{os.pathsep}{env['PATH']}"
        if environment is None:
            env.pop("VERCEL_ENV", None)
        else:
            env["VERCEL_ENV"] = environment
        result = subprocess.run(
            ["sh", "scripts/vercel_build.sh"],
            cwd=repo_root,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        recorded_calls = calls_file.read_text().splitlines() if calls_file.exists() else []
        temp_dir.cleanup()
        return result, recorded_calls

    def test_vercel_build_runs_verification_and_fails_when_it_fails(self):
        repo_root = Path(__file__).resolve().parents[3]
        config = json.loads((repo_root / "vercel.json").read_text())
        self.assertEqual(config["buildCommand"], "sh scripts/vercel_build.sh")
        result, recorded_calls = self._run_build("production", verifier_exit_code=7)

        self.assertEqual(result.returncode, 7)
        self.assertEqual(
            recorded_calls,
            ["manage.py migrate --noinput", "manage.py verify_database_schema"],
        )

    def test_vercel_build_fails_closed_for_unknown_environment(self):
        result, recorded_calls = self._run_build(None)

        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(recorded_calls, [])

    def test_preview_migrates_its_database_then_runs_verification(self):
        result, recorded_calls = self._run_build("preview")

        self.assertEqual(result.returncode, 0)
        self.assertEqual(
            recorded_calls,
            ["manage.py migrate --noinput", "manage.py verify_database_schema"],
        )

    def test_preview_verification_failure_fails_build(self):
        result, recorded_calls = self._run_build("preview", verifier_exit_code=9)

        self.assertEqual(result.returncode, 9)
        self.assertEqual(
            recorded_calls,
            ["manage.py migrate --noinput", "manage.py verify_database_schema"],
        )

    def test_preview_migration_failure_stops_before_schema_verification(self):
        result, recorded_calls = self._run_build("preview", migration_exit_code=8)

        self.assertEqual(result.returncode, 8)
        self.assertEqual(recorded_calls, ["manage.py migrate --noinput"])
