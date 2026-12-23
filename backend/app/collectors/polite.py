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
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

from backend.app.collectors.types import HttpError, RateLimited, RobotsDisallowed
from backend.app.security import http_client
from backend.app.security.http_client import FetchResult

USER_AGENT = "TRINETRA-OSINT-Collector/0.1"  # the User-Agent http_client sends
DEFAULT_RETRY_AFTER_S = 600
MIN_RETRY_AFTER_S = 60  # never a hot loop, whatever the server says
MAX_RETRY_AFTER_S = 86_400  # never longer than a day: the scheduler can always represent it
MAX_REDIRECTS = 5
ROBOTS_TTL = timedelta(hours=24)
ROBOTS_MAX_BYTES = 512 * 1024  # RFC 9309: parse at least the first 500 KiB; anything after is ignored


def parse_retry_after(value: str | None, now: datetime) -> int:
    """Seconds to wait from a Retry-After header (ASCII delta-seconds or HTTP-date), clamped to [60, 86400].
    Absent or unreadable values give the 600 s default."""
    seconds = DEFAULT_RETRY_AFTER_S
    value = (value or "").strip()
    if value.isascii() and value.isdigit():
        seconds = int(value)
    elif value:
        try:
            when = parsedate_to_datetime(value)
        except (TypeError, ValueError, OverflowError, IndexError):
            when = None
        if when is not None:
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
            seconds = int((when - now).total_seconds())
    return min(max(seconds, MIN_RETRY_AFTER_S), MAX_RETRY_AFTER_S)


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

    def crawl_delay(self, url: str) -> float | None:
        """The robots.txt Crawl-delay for our agent at this URL's origin, from the cache only (None if unknown)."""
        parts = urlsplit(url)
        cached = self._entries.get(f"{parts.scheme}://{parts.netloc}")
        if cached is None or cached[1] is None:
            return None
        delay = cached[1].crawl_delay(USER_AGENT)
        return float(delay) if delay is not None else None

    def _load(self, origin: str, allowed_domains: list[str], fetch: Callable) -> RobotFileParser | None:
        response = fetch(f"{origin}/robots.txt", allowed_domains, max_bytes=ROBOTS_MAX_BYTES, truncate=True)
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
                 fetch: Callable | None = None, robots: RobotsCache | None = None,
                 max_bytes: int | None = None) -> FetchResult:
    """GET ``url`` politely. ``max_bytes`` raises or lowers the client's response cap for the target (not robots.txt)."""
    fetch = fetch or http_client.fetch  # looked up per call, so the hardened client can be swapped in tests
    robots = robots or DEFAULT_ROBOTS
    current, chain = url, []
    for _ in range(MAX_REDIRECTS + 1):  # redirects are followed here so robots.txt is checked on every hop
        if not robots.allowed(current, allowed_domains, fetch):
            raise RobotsDisallowed(current)
        limit = {} if max_bytes is None else {"max_bytes": max_bytes}
        response = fetch(current, allowed_domains, headers=headers, follow_redirects=False, **limit)
        location = _header(response, "location")
        if response.status_code in (301, 302, 303, 307, 308) and location:
            chain.append(current)
            current = urljoin(current, location)
            continue
        break
    else:
        raise ValueError("redirect limit exceeded")
    if chain:
        response = FetchResult(url, response.final_url, response.status_code, response.content_type,
                               response.headers, response.body, chain)
    status = response.status_code
    retry_after = _header(response, "retry-after")
    if status == 429 or (status == 503 and retry_after):
        raise RateLimited(parse_retry_after(retry_after, datetime.now(timezone.utc)))
    if status >= 400:
        raise HttpError(status)
    return response
