"""Polite fetch for worldwide collection: robots.txt first, Retry-After honoured, typed failures.

Every adapter fetches through ``polite_fetch``, which wraps the hardened ``security.http_client.fetch`` (SSRF guard,
domain allowlist, size cap). Nothing here retries or works around a refusal: a 403, 429 or robots block is reported to
the caller, which backs off.

robots.txt rules (same semantics as ``scripts/audit_source_registry.py``):
- 2xx: parsed and cached per origin for 24 h.
- 4xx other than 429: no rules, everything allowed (cached).
- 429 or 5xx: the site is unavailable; raise ``RateLimited`` and do not cache, so the next poll asks again.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Callable
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

from backend.app.collectors.types import HttpError, RateLimited, RobotsDisallowed
from backend.app.security import http_client
from backend.app.security.http_client import FetchResult

USER_AGENT = "TRINETRA-OSINT-Collector/0.1"  # the User-Agent http_client sends
DEFAULT_RETRY_AFTER_S = 600
ROBOTS_TTL = timedelta(hours=24)
ROBOTS_MAX_BYTES = 512 * 1024


def parse_retry_after(value: str | None, now: datetime) -> int:
    """Seconds to wait from a Retry-After header (delta-seconds or HTTP-date); the default when absent or unreadable."""
    if not value:
        return DEFAULT_RETRY_AFTER_S
    value = value.strip()
    if value.isdigit():
        return int(value)
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return DEFAULT_RETRY_AFTER_S
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return max(0, int((when - now).total_seconds()))


class RobotsCache:
    """robots.txt parsers per origin, each kept for 24 h."""

    def __init__(self, now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        self._now = now
        self._entries: dict[str, tuple[datetime, RobotFileParser | None]] = {}

    def allowed(self, url: str, allowed_domains: list[str], fetch: Callable) -> bool:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        cached = self._entries.get(origin)
        if cached is None or self._now() - cached[0] > ROBOTS_TTL:
            cached = (self._now(), self._load(origin, allowed_domains, fetch))
            self._entries[origin] = cached
        parser = cached[1]
        return True if parser is None else parser.can_fetch(USER_AGENT, url)

    def _load(self, origin: str, allowed_domains: list[str], fetch: Callable) -> RobotFileParser | None:
        response = fetch(f"{origin}/robots.txt", allowed_domains, max_bytes=ROBOTS_MAX_BYTES)
        if response.status_code == 429 or response.status_code >= 500:
            raise RateLimited(parse_retry_after(_header(response, "retry-after"), self._now()))
        if response.status_code >= 400:
            return None
        parser = RobotFileParser()
        parser.parse(response.body.decode("utf-8", errors="ignore").splitlines())
        return parser


DEFAULT_ROBOTS = RobotsCache()


def _header(response: FetchResult, name: str) -> str | None:
    for key, value in (response.headers or {}).items():
        if key.lower() == name:
            return value
    return None


def polite_fetch(url: str, allowed_domains: list[str], *, headers: dict | None = None,
                 fetch: Callable = http_client.fetch, robots: RobotsCache = DEFAULT_ROBOTS) -> FetchResult:
    if not robots.allowed(url, allowed_domains, fetch):
        raise RobotsDisallowed(url)
    response = fetch(url, allowed_domains, headers=headers)
    status = response.status_code
    retry_after = _header(response, "retry-after")
    if status == 429 or (status == 503 and retry_after):
        raise RateLimited(parse_retry_after(retry_after, datetime.now(timezone.utc)))
    if status >= 400:
        raise HttpError(status)
    return response
