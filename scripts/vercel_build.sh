#!/bin/sh

set -eu

export DJANGO_SETTINGS_MODULE=config.settings.production

case "${VERCEL_ENV:-}" in
    production)
        echo "Applying production database migrations."
        python manage.py migrate --noinput
        ;;
    preview)
        echo "Preview migrations are not run; verifying the provisioned preview schema."
        ;;
    *)
        echo "Unsupported or missing VERCEL_ENV; refusing to skip schema verification." >&2
        exit 1
        ;;
esac

python manage.py verify_database_schema
