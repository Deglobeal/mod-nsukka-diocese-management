# Environment configuration

The root `.env.example` contains placeholder values only. The settings in `config/settings/base.py`, `database.py`, and `production.py` are authoritative. Set secrets in a local ignored `.env` or the hosting provider's encrypted environment configuration. Never paste secret values into documentation.

## Django and database

| Variable | Purpose |
| --- | --- |
| `DJANGO_SETTINGS_MODULE` | Settings module; normally `config.settings.development` locally, test module in CI/test runs |
| `DJANGO_SECRET_KEY` | Django signing secret; use a private random value |
| `DJANGO_DEBUG` | Development debug mode; production forces debug off |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated hostnames accepted by Django |
| `PUBLIC_BASE_URL` | Canonical public origin used to build absolute links |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` | PostgreSQL connection settings |
| `DB_SSLMODE` | PostgreSQL TLS mode |
| `DB_CONN_MAX_AGE` | Persistent connection lifetime; production defaults are short-lived |
| `DATABASE_URL_UNPOOLED`, `POSTGRES_URL_NON_POOLING`, `DATABASE_URL`, `POSTGRES_URL` | Hosted PostgreSQL URLs; settings prefer the first available URL in this order |
| `TEST_DB_NAME`, `TEST_DB_USER`, `TEST_DB_PASSWORD`, `TEST_DB_HOST`, `TEST_DB_PORT`, `TEST_DB_SSLMODE` | Isolated PostgreSQL test database connection; database name must begin with `test_` |
| `TEST_DB_MAINTENANCE_DATABASE` | Separate database Django uses to create/manage the test DB |

Tests select the `TEST_DB_*` values and do not use hosted URL variables.

## Email and notification delivery

| Variable | Purpose |
| --- | --- |
| `EMAIL_BACKEND`, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`, `EMAIL_USE_SSL`, `EMAIL_TIMEOUT`, `DEFAULT_FROM_EMAIL` | Django SMTP configuration |
| `CHAIRMAN_ACTIVATION_EMAIL_ENABLED` | Explicit switch for chairman activation SMTP flow |
| `GMAIL_API_ENABLED`, `GMAIL_API_SENDER` | Gmail API notification delivery configuration |
| `GMAIL_OAUTH_CREDENTIALS_FILE`, `GMAIL_OAUTH_TOKEN_FILE` | Local credential/token file locations |
| `GMAIL_OAUTH_CREDENTIALS_JSON`, `GMAIL_OAUTH_TOKEN_JSON` | Credential/token JSON for hosts without persistent files |
| `CRON_SECRET` | Bearer secret for protected cron endpoints |
| `SENDAR_API_KEY`, `SENDAR_API_BASE_URL`, `SENDAR_SENDER_ID`, `SENDAR_ROUTE`, `SENDAR_TIMEOUT_SECONDS`, `SENDAR_ENVIRONMENT`, `SENDAR_ENABLED` | Sendar SMS gateway configuration |

Gmail workers require their explicit enable/send controls. SMS and other outboxes have simulation/delivery flags; read the notification app guide before enabling an external provider.

## Storage and hosting

| Variable | Purpose |
| --- | --- |
| `PRIVATE_MEDIA_BACKEND` | Production private media backend selector; production defaults to Vercel Blob |
| `VERCEL`, `VERCEL_ENV`, `VERCEL_URL` | Platform-provided Vercel runtime/build context |
| `ACCOUNT_RECOVERY_TOKEN_TTL_MINUTES` | Account recovery token lifetime; constrained by settings to 5–120 minutes |

Some storage backends also require provider-managed credentials; do not invent variable names. Inspect the configured backend and its official deployment configuration before changing storage settings.
