"""Production middleware helpers that keep secrets out of request logs."""

import logging
import re
from urllib.parse import urlsplit

from django.conf import settings
from django.core.exceptions import DisallowedHost
from django.middleware.csrf import CsrfViewMiddleware
from django.utils.module_loading import import_string


logger = logging.getLogger("django.security.csrf")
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
