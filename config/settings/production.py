import os

from .base import *  # noqa: F403

DEBUG = False

# Production registration and cron dispatch must use the configured Gmail API
# credentials instead of silently leaving notifications queued.
GMAIL_API_ENABLED = True

PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "").strip().rstrip("/")

# Vercel's deployed filesystem is read-only; sensitive uploads use a private,
# project-connected Blob store with access limited to authenticated app views.
PRIVATE_MEDIA_BACKEND = os.getenv("PRIVATE_MEDIA_BACKEND", "vercel_blob").strip()

# Serve collected static assets through WhiteNoise in production.
MIDDLEWARE = [
    MIDDLEWARE[0],
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "apps.core.middleware.DatabaseSchemaReadinessMiddleware",
    *MIDDLEWARE[1:],
]
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
SECURE_REFERRER_POLICY = "same-origin"
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = True
# Vercel terminates TLS, but its public header documentation does not guarantee
# that a client-supplied X-Forwarded-Proto is replaced before the function.
# Keep Django from trusting that unverified header or redirecting every request
# when the platform-to-function connection uses HTTP.
SECURE_SSL_REDIRECT = False
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
CSRF_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SAMESITE = "Lax"


# Allow the permanent Vercel domain and deployment-specific hostnames.
VERCEL_URL = os.getenv("VERCEL_URL", "").strip()
VERCEL_BRANCH_URL = os.getenv("VERCEL_BRANCH_URL", "").strip()

PRODUCTION_HOSTS = ["modnsukkadiocese.vercel.app"]
VERCEL_HOSTS = [
    host for host in (VERCEL_URL, VERCEL_BRANCH_URL) if host
]

ALLOWED_HOSTS = list(dict.fromkeys([
    *ALLOWED_HOSTS,
    *PRODUCTION_HOSTS,
    *VERCEL_HOSTS,
]))

CSRF_TRUSTED_ORIGINS = list(dict.fromkeys([
    "https://modnsukkadiocese.vercel.app",
    *(f"https://{host}" for host in VERCEL_HOSTS),
]))

# CSRF checking remains enabled. This middleware logs a redacted diagnostic
# instead of Django's default request-path log, which would include the
# single-use activation token embedded in the URL.
MIDDLEWARE = [
    "apps.core.middleware.SafeCsrfViewMiddleware"
    if middleware == "django.middleware.csrf.CsrfViewMiddleware"
    else middleware
    for middleware in MIDDLEWARE
]
# Serverless deployment environments should use short-lived connections.
DATABASES["default"]["CONN_MAX_AGE"] = int(
    os.getenv("DB_CONN_MAX_AGE", "0")
)
