"""Destination URL validation and SSRF/abuse protection."""

import ipaddress
import re
from urllib.parse import urlparse

from app.config import get_settings

CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")
SUSPICIOUS_SCHEMES = {"javascript", "data", "vbscript", "file", "about", "blob"}
ALLOWED_SCHEMES = {"http", "https"}
LOCALHOST_HOSTS = {"localhost", "localhost.localdomain", "ip6-localhost", "ip6-loopback"}


class URLValidationError(ValueError):
    """Raised when a destination URL fails safety or format validation."""


def _is_disallowed_ip(hostname: str) -> bool:
    cleaned = hostname.strip("[]")
    try:
        ip = ipaddress.ip_address(cleaned)
    except ValueError:
        return False
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validate_destination_url(raw_url: str) -> str:
    """Validate and normalize a destination URL.

    Enforces http/https schemes, blocks embedded credentials, control characters,
    private/loopback literal IPs (unless explicitly allowed), blocked domains,
    and self-referential redirect loops.
    """
    settings = get_settings()

    if not raw_url or not isinstance(raw_url, str):
        raise URLValidationError("Destination URL is required")

    url = raw_url.strip()
    if len(url) > settings.MAX_URL_LENGTH:
        raise URLValidationError(f"URL exceeds maximum length of {settings.MAX_URL_LENGTH} characters")

    if CONTROL_CHARS_RE.search(url) or any(ch.isspace() for ch in url):
        raise URLValidationError("URL contains invalid whitespace or control characters")

    parsed = urlparse(url)
    scheme = (parsed.scheme or "").lower()
    if scheme in SUSPICIOUS_SCHEMES or scheme not in ALLOWED_SCHEMES:
        raise URLValidationError("Only http:// and https:// URLs are permitted")

    if parsed.username or parsed.password:
        raise URLValidationError("URLs containing embedded credentials are not permitted")

    hostname = (parsed.hostname or "").lower()
    if not hostname:
        raise URLValidationError("Destination URL must include a valid hostname")

    if len(hostname) > 253 or ".." in hostname:
        raise URLValidationError("Destination URL hostname is malformed")

    if not settings.ALLOW_PRIVATE_NETWORK_URLS:
        if hostname in LOCALHOST_HOSTS or hostname.endswith(".local") or hostname.endswith(".internal"):
            raise URLValidationError("Destination hostname is not permitted")
        if _is_disallowed_ip(hostname):
            raise URLValidationError("Private, loopback, or reserved IP destinations are not permitted")

    # Require a dot in non-IP hostnames unless private network URLs are explicitly allowed
    try:
        ipaddress.ip_address(hostname.strip("[]"))
        is_ip = True
    except ValueError:
        is_ip = False

    if not is_ip and "." not in hostname and not settings.ALLOW_PRIVATE_NETWORK_URLS:
        raise URLValidationError("Destination URL must have a valid domain name")

    # Check domain blocklist
    blocked = settings.blocked_domains_set
    if any(hostname == b or hostname.endswith(f".{b}") for b in blocked):
        raise URLValidationError("Destination domain is blocked by policy")

    # Prevent self-shortening loops against configured BASE_URL
    base_host = (urlparse(settings.BASE_URL).hostname or "").lower()
    if base_host and hostname == base_host and not settings.ALLOW_PRIVATE_NETWORK_URLS:
        raise URLValidationError("Cannot shorten URLs pointing to this shortener domain")

    return url
