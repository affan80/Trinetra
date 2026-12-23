"""polite_fetch: robots.txt (cached per host for 24 h), Retry-After on 429/503, typed HTTP errors (live news map Task 4)."""

from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

import pytest

from backend.app.collectors.polite import RobotsCache, polite_fetch
from backend.app.collectors.types import HttpError, RateLimited, RobotsDisallowed
from backend.app.security.http_client import FetchResult

FEED = "https://news.example.org/world/rss.xml"


def _result(url, status=200, body=b"<rss/>", headers=None, content_type="application/rss+xml"):
    return FetchResult(url, url, status, content_type, headers or {}, body, [])


class StubFetch:
    """Serves robots.txt and the target URL; records every call."""

    def __init__(self, robots=b"User-agent: *\nDisallow: /private/\n", robots_status=200, **target):
        self.robots, self.robots_status, self.target, self.calls = robots, robots_status, target, []

    def __call__(self, url, allowed_domains, *, headers=None, **_):
        self.calls.append((url, headers or {}))
        if url.endswith("/robots.txt"):
            return _result(url, self.robots_status, self.robots, content_type="text/plain")
        return _result(url, **self.target)


def test_robots_disallow_raises():
    fetch = StubFetch(robots=b"User-agent: *\nDisallow: /world/\n")
    with pytest.raises(RobotsDisallowed):
        polite_fetch(FEED, ["example.org"], fetch=fetch, robots=RobotsCache())
    assert [url for url, _ in fetch.calls] == ["https://news.example.org/robots.txt"]  # the feed itself is never requested


def test_robots_allow_returns_target():
    fetch = StubFetch(body=b"<rss>ok</rss>")
    result = polite_fetch(FEED, ["example.org"], fetch=fetch, robots=RobotsCache())
    assert result.status_code == 200 and result.body == b"<rss>ok</rss>"


def test_robots_fetched_once_per_host():
    fetch, robots = StubFetch(), RobotsCache()
    polite_fetch(FEED, ["example.org"], fetch=fetch, robots=robots)
    polite_fetch("https://news.example.org/asia/rss.xml", ["example.org"], fetch=fetch, robots=robots)
    assert [url for url, _ in fetch.calls].count("https://news.example.org/robots.txt") == 1


def test_robots_cache_expires_after_24_hours():
    clock = [datetime(2026, 12, 17, tzinfo=timezone.utc)]
    fetch, robots = StubFetch(), RobotsCache(now=lambda: clock[0])
    polite_fetch(FEED, ["example.org"], fetch=fetch, robots=robots)
    clock[0] += timedelta(hours=24, seconds=1)
    polite_fetch(FEED, ["example.org"], fetch=fetch, robots=robots)
    assert [url for url, _ in fetch.calls].count("https://news.example.org/robots.txt") == 2


def test_missing_robots_allows():
    fetch = StubFetch(robots=b"not found", robots_status=404)
    assert polite_fetch(FEED, ["example.org"], fetch=fetch, robots=RobotsCache()).status_code == 200


def test_unavailable_robots_is_rate_limited_and_not_cached():
    fetch, robots = StubFetch(robots=b"", robots_status=503), RobotsCache()
    with pytest.raises(RateLimited) as error:
        polite_fetch(FEED, ["example.org"], fetch=fetch, robots=robots)
    assert error.value.retry_after_s == 600
    fetch.robots_status, fetch.robots = 200, b""
    assert polite_fetch(FEED, ["example.org"], fetch=fetch, robots=robots).status_code == 200


def test_429_retry_after_seconds():
    fetch = StubFetch(status=429, headers={"retry-after": "120"})
    with pytest.raises(RateLimited) as error:
        polite_fetch(FEED, ["example.org"], fetch=fetch, robots=RobotsCache())
    assert error.value.retry_after_s == 120


def test_429_retry_after_http_date():
    when = datetime.now(timezone.utc) + timedelta(seconds=300)
    fetch = StubFetch(status=429, headers={"retry-after": format_datetime(when, usegmt=True)})
    with pytest.raises(RateLimited) as error:
        polite_fetch(FEED, ["example.org"], fetch=fetch, robots=RobotsCache())
    assert 290 <= error.value.retry_after_s <= 300


def test_429_without_retry_after_defaults_to_600():
    fetch = StubFetch(status=429)
    with pytest.raises(RateLimited) as error:
        polite_fetch(FEED, ["example.org"], fetch=fetch, robots=RobotsCache())
    assert error.value.retry_after_s == 600


def test_503_with_retry_after_is_rate_limited():
    fetch = StubFetch(status=503, headers={"retry-after": "90"})
    with pytest.raises(RateLimited) as error:
        polite_fetch(FEED, ["example.org"], fetch=fetch, robots=RobotsCache())
    assert error.value.retry_after_s == 90


def test_503_without_retry_after_is_http_error():
    fetch = StubFetch(status=503)
    with pytest.raises(HttpError) as error:
        polite_fetch(FEED, ["example.org"], fetch=fetch, robots=RobotsCache())
    assert error.value.status == 503


def test_403_is_http_error():
    fetch = StubFetch(status=403, body=b"<html>denied</html>")
    with pytest.raises(HttpError) as error:
        polite_fetch(FEED, ["example.org"], fetch=fetch, robots=RobotsCache())
    assert error.value.status == 403


def test_304_returned_as_is():
    fetch = StubFetch(status=304, body=b"")
    assert polite_fetch(FEED, ["example.org"], fetch=fetch, robots=RobotsCache()).status_code == 304


def test_headers_passed_to_target_only():
    fetch = StubFetch()
    polite_fetch(FEED, ["example.org"], headers={"If-None-Match": '"v1"'}, fetch=fetch, robots=RobotsCache())
    robots_call, feed_call = fetch.calls
    assert "If-None-Match" not in robots_call[1]
    assert feed_call[1]["If-None-Match"] == '"v1"'


def test_max_bytes_reaches_the_target_fetch_only():
    """#96: FIRMS' world CSV is larger than the client's 10 MB default, so the adapter raises the cap for its target."""
    fetch = StubFetch()
    seen = []

    def recording(url, allowed_domains, **kwargs):
        seen.append((url, kwargs.get("max_bytes")))
        return fetch(url, allowed_domains, **kwargs)

    polite_fetch(FEED, ["news.example.org"], fetch=recording, robots=RobotsCache(), max_bytes=50_000_000)
    from backend.app.collectors.polite import ROBOTS_MAX_BYTES
    assert seen == [("https://news.example.org/robots.txt", ROBOTS_MAX_BYTES), (FEED, 50_000_000)]
    seen.clear()
    polite_fetch(FEED, ["news.example.org"], fetch=recording, robots=RobotsCache())
    assert seen[-1] == (FEED, None)  # no cap given: the client's default applies
