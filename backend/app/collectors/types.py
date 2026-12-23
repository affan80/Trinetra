"""The worldwide collector contract: what every adapter takes, returns and raises (live news map spec §7.1)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from backend.app.db.models import Source
    from backend.app.security.http_client import FetchResult


class CollectorError(Exception):
    """Base class: a poll that produced no usable items."""


class InvalidFeed(CollectorError):
    """The body is not a feed or API response of the expected shape (for example an HTML error or login page)."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class RobotsDisallowed(CollectorError):
    """robots.txt forbids the URL for our user agent. Never retried before the next robots refresh."""


class RateLimited(CollectorError):
    """HTTP 429, or 503 with Retry-After, or robots.txt temporarily unavailable. Retry no sooner than retry_after_s."""

    def __init__(self, retry_after_s: int):
        super().__init__(f"rate limited; retry after {retry_after_s}s")
        self.retry_after_s = retry_after_s


class NotConfigured(CollectorError):
    """The adapter needs configuration the deployment has not given it, such as an API key in the environment."""


class HttpError(CollectorError):
    """Any other HTTP status >= 400."""

    def __init__(self, status: int):
        super().__init__(f"HTTP {status}")
        self.status = status


@dataclass
class FeedItem:
    entry_id: str
    title: str
    url: str | None
    published: datetime | None
    summary: str
    author: str | None
    point: tuple[float, float] | None  # (lat, lon), only when the source itself supplies coordinates
    raw: dict = field(default_factory=dict)  # JSON-serialisable source fields, preserved as evidence
    # How precise the source says `point` is (EXACT, CITY or COUNTRY), and the place it names, if any. GDELT's
    # ActionGeo points are city or region centroids, not exact positions (#95).
    point_precision: str = "EXACT"
    point_name: str | None = None
    alert_level: str | None = None  # green | yellow | orange | red, from the provider (#102)


@dataclass
class SourceSpec:
    name: str
    adapter: str
    url: str
    allowed_domains: list[str]
    options: dict

    @classmethod
    def from_source(cls, source: "Source") -> "SourceSpec":
        config = dict(source.config or {})
        url = config.pop("url", None) or config.pop("rss_url", None)
        config.pop("rss_url", None)
        if not url:
            raise ValueError(f"source {source.name!r} has no url in its config")
        if not source.allowed_domains:  # an empty allowlist would let the SSRF guard accept any public host
            raise ValueError(f"source {source.name!r} has no allowed_domains")
        return cls(name=source.name, adapter=source.adapter_name, url=url,
                   allowed_domains=list(source.allowed_domains or []), options=config)


@dataclass
class AdapterResult:
    fetch: "FetchResult | None"
    items: list[FeedItem]
    checkpoint_before: dict
    checkpoint_after: dict
    not_modified: bool
