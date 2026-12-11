"""Runtime database readiness endpoint."""

import logging

from django.core.exceptions import ImproperlyConfigured
from django.db import DatabaseError
from django.http import JsonResponse

from apps.core.services.database_schema import essential_database_tables


logger = logging.getLogger("apps.core.readiness")


def database_readiness(request):
    """Check critical model tables on demand without modifying the schema."""
    try:
        missing_tables = essential_database_tables()
    except (DatabaseError, ImproperlyConfigured):
        # Do not echo driver/configuration exceptions; they can contain internal
        # hosts or credentials. The response intentionally stays generic too.
        logger.warning("Database readiness inspection failed.")
        return JsonResponse({"status": "not_ready"}, status=503)
    if missing_tables:
        return JsonResponse({"status": "not_ready"}, status=503)
    return JsonResponse({"status": "ready"})
