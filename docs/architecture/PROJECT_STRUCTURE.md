# Project structure and application boundaries

The repository is a single Django project configured by `config/`. Its domain code is divided into installed Django apps under `apps/`.

## Runtime request flow

1. `config/urls.py` dispatches public pages, dashboards, admin, web/API endpoints and cron routes.
2. A view checks authentication, role/appointment scope and request method, then obtains data through selectors or invokes a service.
3. Services own state transitions, validation that spans models and transactional writes; selectors build reusable read queries.
4. Views prepare a context or serialized response. Django templates render HTML; static CSS/JS adds presentation behavior.
5. Models represent persisted state and constraints. Migrations in each app evolve PostgreSQL schema.

The `frontend/` package contains page-specific presentation models consumed by views/templates. A presentation model may shape display data, but must not duplicate ORM queries or backend business rules.

## Installed applications

| App | Main responsibility |
| --- | --- |
| `core` | Homepage, branding/context, admin navigation and safe CSRF diagnostics |
| `organizations` | Diocese, deanery, parish and station records and scoped organization management |
| `members` | Member records/accounts, registration pages, PDF documents and member portal |
| `verification` | Applications, evidence, staged membership review, corrections, profile changes and review dashboards |
| `identity_cards` | Membership identity and card lifecycle, office appointment/activation, QR and public identity page |
| `medical` | Restricted medical profiles, staff assignments, emergency token access and access history |
| `accounts` | Login, office assignments and account recovery/security |
| `chairman` | Chairman command dashboard, leadership actions and diocesan event management |
| `complaints` | Installed placeholder app; no current domain implementation |
| `recognition` | Installed placeholder app; no current domain implementation |
| `transfers` | Parish transfer submission and scoped review API |
| `audit` | Append-only audit events used by business workflows |
| `notifications` | In-app and outbound email/SMS/WhatsApp notifications and outbox processing |

Dependencies are intentionally cross-app: membership review creates/updates member and identity records; organizations scope office assignments and reviews; chairman services manage appointments/events; medical profiles are linked to members and originate from approved application data; notifications dispatch workflow messages; audit records capture selected state changes. See each app README for specifics.

## Main directories

- `config/settings/`: common settings plus development, production and PostgreSQL test settings.
- `apps/<app>/models/`: one model per file; app model exports live in `models/__init__.py`.
- `apps/<app>/services/`: domain actions, authorization-sensitive operations and transactions.
- `apps/<app>/selectors/`: read/query composition.
- `apps/<app>/views/`, `forms/`, `urls.py`: HTTP adapters and route definitions.
- `apps/<app>/tests/`: app-owned tests; `tests/js/` contains JavaScript tests.
- `templates/`: project-level Django templates by feature; app-owned templates also exist (for example notification and identity-card email templates).
- `static/`: CSS, JavaScript, images, fonts/icons and data.
- `frontend/cards/`: typed Python presentation-model packages for selected views.
- `models/signature/`: local object-detection model artifact used by optional signature-like mark detection; it does not verify signature authenticity.
- `neon.ts`: Neon CLI branch policy configuration.
- `backups/` and `private_media/` may exist locally as ignored data/artifacts; they are not source inputs for runtime setup and must not be committed.
- `docs/`: contributor, domain and operations documentation.
- There is no top-level `scripts/` directory at present; recurring and operational tasks are Django management commands and configured scheduled workflows.

## Templates and presentation

Django templates should render supplied context and handle markup/escaping. Views prepare context and select the right response. Keep business decisions and ORM access in backend code. CSS is split into tokens, base styles, components and page styles; page scripts live under `static/js/pages/`, registration interaction scripts under `static/js/registration/`.

## Settings and database

`config.settings.base` loads the root `.env`, installs apps/middleware and configures templates and PostgreSQL. Development, production and test modules override environment-specific behavior. Database configuration is centralized in `config/settings/database.py` and rejects non-PostgreSQL URLs. Test settings use a separate `TEST_DB_*` configuration.

## Routes

Root public route and include prefixes are listed in [API and URL map](../api/README.md). Some app route modules are empty because routes are mounted in another app, at project root, or not implemented. Consult `config/urls.py` and app URL files as the source of truth.
