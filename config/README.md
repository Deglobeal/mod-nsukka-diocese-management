# Django project configuration

- settings/base.py: shared apps, middleware, templates, auth, locale, static/media and PostgreSQL configuration.
- settings/database.py: strict PostgreSQL URL parsing and test database safeguards.
- settings/development.py: local debug behavior.
- settings/test.py: isolated PostgreSQL test DB and fast test password hasher.
- settings/production.py: Vercel, WhiteNoise, private media and secure-cookie behavior.
- urls.py: root routing for web, admin, API and cron endpoints.
- asgi.py and wsgi.py: Django entry points.

The root .env is loaded by shared settings for local development. See the [environment variable guide](../docs/deployment/ENVIRONMENT.md). Never add credentials to settings source. PostgreSQL is required in every environment; SQLite is unsupported.
