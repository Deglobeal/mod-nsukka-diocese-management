"""Production middleware helpers that keep secrets out of request logs."""

import logging
import re
from threading import Lock
from time import monotonic
from urllib.parse import urlsplit

from django.conf import settings
from django.core.exceptions import DisallowedHost
from django.core.exceptions import ImproperlyConfigured
from django.db import DatabaseError
from django.http import JsonResponse
from django.middleware.csrf import CsrfViewMiddleware
from django.urls import Resolver404, resolve
from django.utils.module_loading import import_string

from apps.core.services.database_schema import essential_database_tables


logger = logging.getLogger("django.security.csrf")
readiness_logger = logging.getLogger("apps.core.readiness")
_SAFE_LABEL = re.compile(r"[^a-zA-Z0-9_.:-]")


def _reason_category(reason):
    if reason.startswith("Origin checking failed"):
        return "origin_mismatch"
    if reason.startswith("Referer checking failed"):
        return "referer_mismatch"
    if reason.startswith("CSRF cookie not set"):
        return "cookie_missing"
    if reason.startswith("CSRF token missing"):
        return "token_missing"
    if reason.startswith("CSRF token from"):
        return "token_invalid"
    return "other"


def _host(value):
    try:
        parsed = urlsplit(value if "://" in value else f"//{value}")
        hostname = parsed.hostname or ""
    except ValueError:
        return "invalid"
    hostname = hostname.lower()
    if not hostname or len(hostname) > 253:
        return "invalid"
    return hostname


class SafeCsrfViewMiddleware(CsrfViewMiddleware):
    """Keep CSRF enforcement while avoiding the default token-bearing path log."""

    def _reject(self, request, reason):
        failure_view = settings.CSRF_FAILURE_VIEW
        if isinstance(failure_view, str):
            failure_view = import_string(failure_view)
        response = failure_view(request, reason=reason)

        route_name = getattr(request.resolver_match, "url_name", None) or "unmatched"
        route_name = _SAFE_LABEL.sub("_", route_name)[:80]
        forwarded_proto = request.META.get("HTTP_X_FORWARDED_PROTO", "")
        forwarded_proto = forwarded_proto.split(",", 1)[0].strip().lower()
        if forwarded_proto not in {"http", "https"}:
            forwarded_proto = "missing_or_unrecognized"
        origin = request.META.get("HTTP_ORIGIN", "")
        origin_host = _host(origin) if origin else "missing"
        try:
            host = _host(request.get_host())
        except DisallowedHost:
            host = "invalid"
        method = _SAFE_LABEL.sub("_", request.method)[:20]

        logger.warning(
            "CSRF rejection category=%s method=%s route=%s host=%s "
            "secure=%s forwarded_proto=%s origin_host=%s",
            _reason_category(reason),
            method,
            route_name,
            host,
            request.is_secure(),
            forwarded_proto,
            origin_host,
        )
        return response


class DatabaseSchemaReadinessMiddleware:
    """Gate registered application routes on essential database readiness.

    Static assets are served by WhiteNoise, the favicon is file-backed, and
    unknown routes need no database. The probe itself is exempt so it can
    report readiness on every request. Successful checks are cached per worker;
    failed checks are briefly cached to avoid catalog queries on every request.
    """

    readiness_path = "/health/ready/"
    favicon_path = "/favicon.ico"
    failed_check_cache_seconds = 5

    def __init__(self, get_response):
        self.get_response = get_response
        self._ready = False
        self._unavailable_until = 0.0
        self._lock = Lock()

    def __call__(self, request):
        if not self._requires_database_readiness(request):
            return self.get_response(request)

        if self._ready:
            return self.get_response(request)

        with self._lock:
            if self._ready:
                pass
            elif monotonic() < self._unavailable_until:
                return self._unavailable_response()
            else:
                try:
                    missing_tables = essential_database_tables()
                except (DatabaseError, ImproperlyConfigured):
                    readiness_logger.warning("Application schema readiness check failed.")
                    self._cache_failed_check()
                    return self._unavailable_response()

                if missing_tables:
                    readiness_logger.error("Application schema is missing essential tables.")
                    self._cache_failed_check()
                    return self._unavailable_response()
                self._ready = True

        return self.get_response(request)

    def _requires_database_readiness(self, request):
        path = request.path_info
        if path == self.readiness_path or path == self.favicon_path:
            return False

        static_path = urlsplit(settings.STATIC_URL).path
        if static_path and path.startswith(static_path):
            return False

        try:
            resolve(path)
        except Resolver404:
            return False
        return True

    def _cache_failed_check(self):
        self._unavailable_until = monotonic() + self.failed_check_cache_seconds

    @staticmethod
    def _unavailable_response():
        return JsonResponse({"status": "not_ready"}, status=503)
