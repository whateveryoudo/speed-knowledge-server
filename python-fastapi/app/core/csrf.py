"""Cookie helpers, Origin validation, and Double Submit Cookie CSRF protection."""

import re
import secrets
from urllib.parse import urlparse
from fastapi import Request
from app.core.config import settings

_MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
_ORIGIN_PATTERN = re.compile(settings.ALLOWED_ORIGIN_REGEX)
_CSRF_EXEMPT_SUFFIXES = (
    "/auth/login",
    "/auth/logout",
    "/users/",
)


def resolve_cookie_domain(request: Request | None = None) -> str | None:
    """
    Resolve cookie domain from settings, falling back to host-only (None)
    when the request host (e.g. localhost) does not match COOKIE_DOMAIN.
    """
    configured = (settings.COOKIE_DOMAIN or "").strip()
    if not configured:
        return None
    if request is None:
        return configured

    origin = _extract_request_origin(request)
    raw_host = (
        urlparse(origin).hostname
        if origin
        else (request.headers.get("x-forwarded-host") or request.headers.get("host") or "")
        .split(":")[0]
    )
    host = (raw_host or "").lower()
    domain_suffix = configured.lstrip(".").lower()
    if host == domain_suffix or host.endswith(f".{domain_suffix}"):
        return configured
    return None


def is_secure_cookie(request: Request) -> bool:
    """Determine whether cookies should be marked Secure."""
    if settings.COOKIE_SECURE is not None:
        return settings.COOKIE_SECURE
    forwarded_proto = (request.headers.get("x-forwarded-proto") or "").lower()
    return forwarded_proto == "https" or request.url.scheme == "https"


def _extract_request_origin(request: Request) -> str | None:
    origin = request.headers.get("origin")
    if origin:
        return origin
    referer = request.headers.get("referer")
    if not referer:
        return None
    parsed = urlparse(referer)
    if parsed.scheme and parsed.netloc:
        return f"{parsed.scheme}://{parsed.netloc}"
    return None


def validate_origin_and_csrf(request: Request) -> str | None:
    """
    Validate Origin/Referer and Double Submit Cookie CSRF token on write requests.
    Returns an error detail string if rejected, or None if valid.
    """
    if request.method.upper() not in _MUTATING_METHODS:
        return None

    # Allow internal service-to-service calls authenticated with INTERNAL_SERVICE_TOKEN
    internal_token = request.headers.get("X-Internal-Token")
    if internal_token and secrets.compare_digest(
        internal_token, settings.INTERNAL_SERVICE_TOKEN
    ):
        return None

    # Layer 1: Origin / Referer check for all mutating browser requests
    origin = _extract_request_origin(request)
    if origin and not _ORIGIN_PATTERN.match(origin):
        return "非法的请求来源 (Origin)"

    path = request.url.path
    if any(path.endswith(suffix) for suffix in _CSRF_EXEMPT_SUFFIXES):
        return None

    # Layer 2: Double Submit Cookie CSRF check when a session cookie is present
    if settings.SESSION_COOKIE_NAME not in request.cookies:
        return None

    cookie_csrf = request.cookies.get(settings.CSRF_COOKIE_NAME) or ""
    header_csrf = request.headers.get(settings.CSRF_HEADER_NAME) or ""
    if not cookie_csrf or not header_csrf or not secrets.compare_digest(
        cookie_csrf, header_csrf
    ):
        return "CSRF 校验失败"

    return None
