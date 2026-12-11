from pathlib import Path

from django.test import SimpleTestCase
from django.template import Context, Template


class SharedStylesheetArchitectureTests(SimpleTestCase):
    def test_dashboard_sidebar_and_content_share_responsive_grid_tracks(self):
        project_root = Path(__file__).resolve().parents[3]
        shell_css = (project_root / "static" / "css" / "layouts" / "mod-application-shell.css").read_text(encoding="utf-8")
        layout_tokens = (project_root / "static" / "css" / "tokens" / "layout.css").read_text(encoding="utf-8")

        self.assertIn("--sidebar-width-expanded: clamp(240px, 30%, 340px)", layout_tokens)
        self.assertIn("grid-template-columns: var(--sidebar-width-expanded) minmax(0, 1fr)", shell_css)
        self.assertIn("grid-template-columns: var(--sidebar-width-collapsed) minmax(0, 1fr)", shell_css)
        self.assertIn("transition: grid-template-columns .22s ease", shell_css)
        self.assertIn("min-width: 0", shell_css)
        self.assertIn(".mod-app__workspace.is-nav-open .mod-sidebar", shell_css)
        self.assertIn(".mod-app .mod-app-header { position: sticky", shell_css)
        self.assertIn("width: 100%; min-height: var(--header-height)", shell_css)
        self.assertIn("background-color: var(--mod-shell-green); background-image: none; color: #fff", shell_css)
        self.assertIn(".mod-app-header__menu { display: inline-flex; }", shell_css)
        self.assertNotIn("left: var(--sidebar-width-expanded)", shell_css)

    def test_dashboard_shell_precedes_child_page_styles(self):
        template = Template(
            '{% extends "layouts/base_office_dashboard.html" %}'
            '{% load static %}'
            '{% block page_styles %}<link rel="stylesheet" href="/static/css/pages/example.css">{% endblock %}'
            '{% block page_css %}<link rel="stylesheet" href="/static/css/pages/late-legacy.css">{% endblock %}'
        )

        rendered = template.render(Context({}))

        shell_position = rendered.index("css/layouts/mod-application-shell.css")
        self.assertLess(shell_position, rendered.index("css/pages/example.css"))
        self.assertLess(shell_position, rendered.index("css/pages/late-legacy.css"))
        self.assertEqual(rendered.count("css/layouts/mod-application-shell.css"), 1)

    def test_public_document_layout_does_not_add_authenticated_shell(self):
        template = Template(
            '{% extends "base.html" %}'
            '{% load static %}'
            '{% block page_css %}<link rel="stylesheet" href="/static/css/pages/public.css">{% endblock %}'
        )

        rendered = template.render(Context({}))

        self.assertIn("css/pages/public.css", rendered)
        self.assertNotIn("css/layouts/mod-application-shell.css", rendered)

    def test_public_application_layout_hides_authenticated_sidebar(self):
        template = Template('{% extends "layouts/base_public_page.html" %}')

        rendered = template.render(Context({}))
        shell_css = (Path(__file__).resolve().parents[3] / "static" / "css" / "layouts" / "mod-application-shell.css").read_text(encoding="utf-8")

        self.assertIn("mod-app--public", rendered)
        self.assertIn('data-mod-sidebar', rendered)
        self.assertIn(".mod-app--public .mod-sidebar", shell_css)

    def test_page_stylesheets_do_not_redefine_shared_shell_components(self):
        css_root = Path(__file__).resolve().parents[3] / "static" / "css" / "pages"
        shell_selectors = (
            "mod-app-header",
            "mod-sidebar",
            "mod-bottom-navigation",
            "mod-app__shell",
            "mod-app__workspace",
            "mod-app-footer",
        )

        for stylesheet in css_root.glob("*.css"):
            contents = stylesheet.read_text(encoding="utf-8")
            # Print rules may hide shell chrome while printing review records;
            # that is not a competing visual implementation of the shell.
            if stylesheet.name == "membership-review-dashboard.css":
                contents = contents.replace(
                    ".mod-app:has(.review-dashboard) > .mod-app-header,", ""
                ).replace(
                    ".mod-app:has(.review-dashboard) .mod-sidebar,", ""
                ).replace(
                    ".mod-app:has(.review-dashboard) .mod-bottom-navigation,", ""
                ).replace(
                    ".mod-app:has(.review-dashboard) > .mod-app-footer,", ""
                )
            for selector in shell_selectors:
                with self.subTest(stylesheet=stylesheet.name, selector=selector):
                    self.assertNotIn(selector, contents)

    def test_office_review_header_is_owned_by_the_shared_shell(self):
        project_root = Path(__file__).resolve().parents[3]
        shell_css = (project_root / "static" / "css" / "layouts" / "mod-application-shell.css").read_text(encoding="utf-8")
        for template_name in ("parish", "deanery"):
            template = (project_root / "templates" / "verification" / "dashboards" / f"{template_name}.html").read_text(encoding="utf-8")
            self.assertNotIn("css/layouts/office-review-shell.css", template)
        self.assertIn(".mod-app.office-review-app > .mod-app-header.office-review-topbar", shell_css)
