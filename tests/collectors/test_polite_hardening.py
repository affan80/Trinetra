"""#116: robots.txt on every redirect hop, bounded Retry-After, oversized robots.txt, bad dates, empty allowlist."""

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from backend.app.collectors.adapters import rss
from backend.app.collectors.polite import RobotsCache, parse_retry_after, polite_fetch
from backend.app.collectors.types import RateLimited, RobotsDisallowed, SourceSpec
from backend.app.db.models import Source
from backend.app.security import http_client
from backend.app.security.http_client import FetchResult
from datetime import datetime, timezone

NOW = datetime(2026, 12, 17, tzinfo=timezone.utc)


class Site:
    """Stub fetch: a dict of url -> (status, body, headers); records calls and their follow_redirects flag."""

    def __init__(self, pages):
        self.pages, self.calls = pages, []

    def __call__(self, url, allowed_domains, *, headers=None, follow_redirects=True, **kwargs):
        self.calls.append((url, follow_redirects, kwargs))
        status, body, extra = self.pages.get(url, (404, b"", {}))
        return FetchResult(url, url, status, "text/plain", extra, body, [])


ROBOTS_OK = (200, b"User-agent: *\nDisallow: /private/\n", {})


def test_robots_checked_on_every_redirect_hop():
    site = Site({
        "https://www.example.org/robots.txt": ROBOTS_OK,
        "https://feeds.example.org/robots.txt": (200, b"User-agent: *\nDisallow: /blocked/\n", {}),
        "https://www.example.org/feed": (301, b"", {"location": "https://feeds.example.org/blocked/rss"}),
        "https://feeds.example.org/blocked/rss": (200, b"<rss/>", {}),
    })
    with pytest.raises(RobotsDisallowed):
        polite_fetch("https://www.example.org/feed", ["www.example.org", "feeds.example.org"], fetch=site, robots=RobotsCache())
    assert "https://feeds.example.org/blocked/rss" not in [url for url, _, _ in site.calls]


def test_redirects_followed_by_polite_fetch_with_chain():
    site = Site({
        "https://www.example.org/robots.txt": ROBOTS_OK,
        "https://www.example.org/feed": (302, b"", {"location": "/feed/rss.xml"}),
        "https://www.example.org/feed/rss.xml": (200, b"<rss/>", {}),
    })
    result = polite_fetch("https://www.example.org/feed", ["www.example.org"], fetch=site, robots=RobotsCache())
    assert result.status_code == 200 and result.body == b"<rss/>"
    assert result.requested_url == "https://www.example.org/feed"
    assert result.final_url == "https://www.example.org/feed/rss.xml"
    assert result.redirect_chain == ["https://www.example.org/feed"]
    assert all(follow is False for url, follow, _ in site.calls if not url.endswith("robots.txt"))


def test_redirect_loop_is_bounded():
    site = Site({"https://www.example.org/robots.txt": ROBOTS_OK,
                 "https://www.example.org/a": (301, b"", {"location": "/b"}),
                 "https://www.example.org/b": (301, b"", {"location": "/a"})})
    with pytest.raises(ValueError, match="redirect limit"):
        polite_fetch("https://www.example.org/a", ["www.example.org"], fetch=site, robots=RobotsCache())


@pytest.mark.parametrize("value,expected", [("120", 120), ("0", 60), ("5", 60), ("99999999999", 86400),
                                            ("²", 600), ("١٢٠", 600), ("-5", 600), (" 300 ", 300),
                                            ("Fri, 31 Dec 9999 23:59:59 GMT", 86400),
                                            ("Thu, 17 Dec 2026 00:00:30 GMT", 60)])
def test_retry_after_is_ascii_and_bounded(value, expected):
    assert parse_retry_after(value, NOW) == expected


def test_oversized_robots_is_truncated_not_fatal():
    site = Site({"https://www.example.org/feed": (200, b"<rss/>", {})})
    big = b"User-agent: *\nDisallow: /private/\n" + b"# padding\n" * 60_000
    site.pages["https://www.example.org/robots.txt"] = (200, big, {})
    assert polite_fetch("https://www.example.org/feed", ["www.example.org"], fetch=site, robots=RobotsCache()).status_code == 200
    robots_call = next(kwargs for url, _, kwargs in site.calls if url.endswith("robots.txt"))
    assert robots_call.get("truncate") is True


def test_bad_entry_date_does_not_abort_feed():
    import time
    assert rss._utc(time.struct_time((99999, 1, 1, 0, 0, 0, 0, 1, 0))) is None


def test_source_spec_requires_allowlist():
    source = Source(name="Open", source_class="NEWS", adapter_name="rss", allowed_domains=[], config={"url": "https://x.org/rss"})
    with pytest.raises(ValueError, match="allowed_domains"):
        SourceSpec.from_source(source)


# --- http_client: integration against a real local server (address guard patched out for 127.0.0.1 only) --------

class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/redirect":
            self.send_response(301); self.send_header("Location", "/target"); self.end_headers()
        elif self.path == "/big":
            self.send_response(200); self.send_header("Content-Type", "text/plain"); self.end_headers()
            self.wfile.write(b"x" * 2048)
        else:
            self.send_response(200); self.end_headers(); self.wfile.write(b"target")

    def log_message(self, *args):
        pass


@pytest.fixture
def local_server(monkeypatch):
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(http_client, "vet", lambda url, domains=None: "127.0.0.1")  # pins the connection to the local server
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def test_http_client_can_return_redirect_unfollowed(local_server):
    result = http_client.fetch(f"{local_server}/redirect", [], follow_redirects=False)
    assert result.status_code == 301 and result.headers["location"] == "/target"
    assert http_client.fetch(f"{local_server}/redirect", []).body == b"target"


def test_http_client_truncate(local_server):
    with pytest.raises(ValueError, match="size limit"):
        http_client.fetch(f"{local_server}/big", [], max_bytes=1024)
    assert len(http_client.fetch(f"{local_server}/big", [], max_bytes=1024, truncate=True).body) == 1024
