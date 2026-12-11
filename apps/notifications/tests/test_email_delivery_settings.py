import ast
from importlib import import_module
from pathlib import Path

from django.test import SimpleTestCase


class EmailDeliverySettingsTests(SimpleTestCase):
    def test_gmail_api_is_enabled_in_base_development_and_production_settings(self):
        base = import_module("config.settings.base")
        development = import_module("config.settings.development")

        self.assertIs(base.GMAIL_API_ENABLED, True)
        self.assertIs(development.GMAIL_API_ENABLED, True)

        production_path = Path(__file__).resolve().parents[3] / "config/settings/production.py"
        production_tree = ast.parse(production_path.read_text(encoding="utf-8"))
        production_assignment = next(
            node
            for node in production_tree.body
            if isinstance(node, ast.Assign)
            and any(
                isinstance(target, ast.Name)
                and target.id == "GMAIL_API_ENABLED"
                for target in node.targets
            )
        )
        self.assertIsInstance(production_assignment.value, ast.Constant)
        self.assertIs(production_assignment.value.value, True)
