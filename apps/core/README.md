# Core

**Purpose:** Project-wide web entry points and shared Django integration.

**Business functionality:** Public homepage, favicon, admin navigation context, institutional branding context and safe production CSRF diagnostic middleware.

**Important code:** `views/home_view.py`, `favicon_view.py`, `context_processors.py`, `middleware.py`, `services/institutional_branding.py`, `api_urls.py`.

**Models and relationships:** No core domain models are currently defined.

**Views/services/forms:** No domain forms are defined. Homepage view loads public page context; branding service supplies presentation configuration; context processor controls admin navigation. The safe CSRF middleware redacts sensitive URL diagnostics.

**Routes:** Root URL is homepage; favicon at `/favicon.ico`. `api_urls.py` mounts transfers, identity-card and verification APIs below `/api/`. The root config mounts other application routes directly.

**Authorization:** Homepage/favicon are public. Admin navigation follows Django permissions. API permissions are defined by DRF defaults and individual views.

**Templates/assets:** `templates/home.html`, base/hero templates and home CSS/JavaScript.

**Dependencies:** Django settings and other apps for homepage data; serves as URL integration point.

**Security:** Avoid logging token-bearing URL paths. Middleware behavior is production-specific and should be tested carefully.

**Tests:** `apps/core/tests/`; run `python manage.py test apps.core`.

**Limitations:** Core is an integration/entry-point app, not a place for unrelated domain logic.
