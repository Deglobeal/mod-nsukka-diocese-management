# M.O.D. Nsukka Diocese Management System

The M.O.D. Nsukka Diocese Management System is a Django platform for administering membership, organizational records, leadership, verification, identity cards, member services and diocesan events for the **Man of Order and Discipline Movement of Nigeria (M.O.D.)** in the Catholic Diocese of Nsukka. The application supports the Diocese → Deaneries → Parishes → Stations hierarchy and is built around scoped office appointments and review workflows.

## What the platform currently supports

- Membership registration, evidence handling, staged review, corrections, approval and member accounts. Signature uploads can use optional local detection of signature-like marks; this does not verify authorship.
- Diocese, deanery, parish and station records, with scoped administration.
- Office assignments, chairman appointment and account activation workflows.
- Membership identity allocation, card issuance, card lifecycle and public membership verification.
- Restricted medical profiles and time-limited emergency access links.
- Public diocesan event listings and event management by an active Diocesan Chairman.
- Audit history, in-app notifications and email/SMS/WhatsApp outboxes.
- Parish transfer requests and review workflow.

The `complaints` and `recognition` Django apps are present but currently contain no implemented domain models, routes or workflows. Dues collection/payment processing is not implemented as a payment workflow; do not assume the application accepts or reconciles dues online.

## Technology and architecture

| Area | Implementation |
| --- | --- |
| Web framework | Django 5.2, Python 3.12+ |
| Database | PostgreSQL only; Neon PostgreSQL can be used for hosted development |
| API | Django REST Framework, mounted under `/api/` |
| Web UI | Django templates, frontend presentation-model packages, CSS and JavaScript |
| Media | Local development storage; private evidence/media storage abstraction and Vercel Blob support |
| Hosting | Vercel configuration in `vercel.json`; PostgreSQL/Neon database integration |
| Static files | Django static files; WhiteNoise in production |

Views authorize requests and prepare context, services implement business operations, selectors encapsulate read queries, and templates render HTML. The `frontend/` Python packages provide presentation models for selected pages; they must not duplicate ORM queries or backend business rules. See [architecture](docs/architecture/PROJECT_STRUCTURE.md).

## Requirements

- Python 3.12 or later.
- PostgreSQL 15 or later for local development and tests. Neon PostgreSQL is supported through a PostgreSQL connection URL.
- Git and a virtual environment.
- Node.js is only needed when working with JavaScript tests; the project `package.json` does not define application build scripts.

SQLite is not supported in any runtime or test environment.

## Local development

1. Clone the repository and enter its root directory.
2. Create and activate a virtual environment, install development requirements, then create a local environment file:

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements/development.txt
   cp .env.example .env
   ```

3. Create a PostgreSQL development database and role, then fill in the `DB_*` values in `.env`. For Neon, use its PostgreSQL host, database, username, password and SSL mode. See [PostgreSQL and Neon configuration](docs/deployment/POSTGRESQL.md).
4. Run checks and apply migrations to the **development database only**:

   ```bash
   python manage.py check
   python manage.py migrate
   ```

5. Create a local administrator and start Django:

   ```bash
   python manage.py createsuperuser
   python manage.py runserver
   ```

The public site is served at `http://127.0.0.1:8000/`; Django admin is at `/admin/`. Some scoped dashboards require a corresponding active office appointment in the database. A superuser account alone does not satisfy every appointment-based authorization check.

## Configuration

Copy `.env.example` and configure only what your local workflow needs. Variable names and purposes are documented in [environment configuration](docs/deployment/ENVIRONMENT.md). Never put real credentials into documentation, issue comments, commits or screenshots.

Database variables are `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`, `DB_SSLMODE`, `DB_CONN_MAX_AGE`; tests use a separate `TEST_DB_*` set. Hosted settings can read PostgreSQL URLs such as `DATABASE_URL_UNPOOLED`, `POSTGRES_URL_NON_POOLING`, `DATABASE_URL` or `POSTGRES_URL` (in that preference order). Tests intentionally use `TEST_DB_*`, not hosted URLs.

## Tests and checks

Run Django tests against a dedicated PostgreSQL test database:

```bash
python manage.py test
python manage.py check
python manage.py makemigrations --check --dry-run
```

The test PostgreSQL role must be able to create the test database, or a separate test database must be provisioned and configured as documented in the PostgreSQL guide. JavaScript tests use Node's test runner:

```bash
node --test tests/js/*.test.mjs
```

CI configuration is in `.github/workflows/django-tests.yml`. Do not run tests against production data.

## Repository map

```text
apps/                 13 installed Django applications (each app has its own README.md)
config/               URL configuration and shared/development/test/production settings
docs/                 Architecture, workflows, database, deployment and operational guides
frontend/             Python presentation models used by selected Django pages
static/               CSS, JavaScript, images, icons and JSON data
templates/            Django HTML templates, grouped by feature
tests/                Cross-app JavaScript tests
requirements/         Base, development and production Python dependency sets
models/signature/     Local signature-like mark detection model artifact
neon.ts               Neon branch configuration
manage.py             Django management entry point
vercel.json           Vercel build and daily email-outbox cron configuration
```

See the [documentation index](docs/README.md) for app guides and workflow details.

## Contributing

Read [CONTRIBUTING.md](CONTRIBUTING.md) before changing code, schema, workflows or deployment configuration. Inspect and preserve the current working tree, use a focused branch and pull request, add/adjust tests for behavior changes, and document workflow changes. Never silently change approval authority or other business rules.

## Deployment overview

Production settings are `config.settings.production`. Vercel runs production migrations as part of its production build command and schedules the email-outbox endpoint daily. The diocesan event publisher is scheduled through GitHub Actions every five minutes and calls the protected application cron endpoint; configure the Actions `CRON_SECRET` secret to match the Vercel environment value. Deployment detail and safe migration notes are in [deployment docs](docs/deployment/README.md).

## Security and data handling

This system can contain identity documents, member contact details and sensitive medical data. Use least-privilege accounts, keep private media private, do not use production member data in development, and do not expose secret-bearing URLs or QR tokens. Public membership verification intentionally returns limited information. Medical access is a separate restricted workflow. Read [security and data handling](docs/security/README.md) before touching authentication, evidence, medical data, QR access or storage.

Never run destructive database operations or apply migrations to production without explicit authorization. Production data changes and deployments require explicit approval.
