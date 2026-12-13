"""Fixes from the final review: redirects off the list, crafted hosts, GDELT after 429."""
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
import requests

from services.ingestion.scraper.discovery import run_discovery
from services.ingestion.scraper.discovery.connectors import GdeltConnector
from services.ingestion.scraper.discovery.run_discovery import DiscoveryRunner
from services.ingestion.scraper.policy import SourcePolicy, SourceRegistry
from tests.scraper.test_discovery_split import FakeLeadSink, RecordingFrontier
from tests.scraper.test_registry_yaml import yaml_source
from tests.scraper.test_scrapers import FakeResponse, FakeSession


# --- Important 2: host check -------------------------------------------------

def policy():
    return SourcePolicy.from_registry(SourceRegistry.from_yaml_dicts([yaml_source(allowed_domains=["example.com"])]))


@pytest.mark.parametrize("url", [
    "https://evil.com\\.example.com/x",
    "https://example.www.com/",
    "https://user@evil.com/",
    "https://example.com@evil.com/",
])
def test_crafted_hosts_are_refused(url):
    assert not policy().is_allowed(url)


def test_real_hosts_still_allowed():
    p = policy()
    assert p.is_allowed("https://www.example.com/a") and p.is_allowed("https://news.example.com/a")
    assert p.is_allowed("https://EXAMPLE.com:443/a")


def test_registry_match_refuses_crafted_host():
    entry = SourceRegistry.from_yaml_dicts([yaml_source(allowed_domains=["example.com"])]).entries[0]
    assert not entry.matches_url("https://evil.com\\.example.com/x")
    assert not entry.matches_url("https://example.www.com/")


# --- Important 1: redirects off the list -----------------------------------

class Server:
    def __init__(self, redirect_to=None):
        self.requested = []
        server = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                server.requested.append(self.path)
                if redirect_to:
                    self.send_response(302)
                    self.send_header("Location", redirect_to())
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/rss+xml")
                self.end_headers()
                self.wfile.write(b"<rss version='2.0'><channel><item><title>A</title>"
                                 b"<link>http://elsewhere.invalid/a</link></item></channel></rss>")

            def log_message(self, *args):
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def test_feed_redirect_to_unlisted_host_is_not_followed(monkeypatch):
    monkeypatch.setenv("DISCOVERY_RETRIES", "0")
    unlisted = Server()
    listed = Server(redirect_to=lambda: f"http://127.0.0.1:{unlisted.port}/feed.xml")
    try:
        host = f"127.0.0.1:{listed.port}"
        registry = SourceRegistry.from_yaml_dicts([yaml_source(
            base_url=f"http://{host}/", allowed_domains=[host], rss_urls=[f"http://{host}/feed.xml"])])
        summary = DiscoveryRunner(registry=registry, frontier=RecordingFrontier(),
                                  lead_sink=FakeLeadSink()).run(connector_names=["rss"])
    finally:
        listed.close()
        unlisted.close()
    assert unlisted.requested == []
    assert [e["code"] for e in summary["errors"]] == ["off_domain_redirect"]


def test_feed_redirect_within_listed_host_is_followed(monkeypatch):
    monkeypatch.setenv("DISCOVERY_RETRIES", "0")
    holder = {}
    site = Server(redirect_to=lambda: holder["target"])
    try:
        host = f"127.0.0.1:{site.port}"
        # second hop on the same listed host, served by a non-redirecting path
        target = Server()
        holder["target"] = f"http://127.0.0.1:{target.port}/feed.xml"
        registry = SourceRegistry.from_yaml_dicts([yaml_source(
            base_url=f"http://{host}/", allowed_domains=[host, f"127.0.0.1:{target.port}"],
            rss_urls=[f"http://{host}/feed.xml"])])
        frontier = RecordingFrontier()
        summary = DiscoveryRunner(registry=registry, frontier=frontier,
                                  lead_sink=FakeLeadSink()).run(connector_names=["rss"])
    finally:
        site.close()
        target.close()
    assert summary["errors"] == [] and frontier.urls == ["http://elsewhere.invalid/a"]


# --- Important 3: GDELT after 429 -------------------------------------------

def test_gdelt_does_not_retry_by_default(monkeypatch):
    monkeypatch.delenv("GDELT_RETRIES", raising=False)
    assert GdeltConnector(rate_limit_seconds=0).retries == 0


def test_gdelt_stops_for_the_run_after_429(monkeypatch):
    calls = []

    def factory(**kwargs):
        session = FakeSession([FakeResponse(status_code=429) for _ in range(5)])
        calls.append(session)
        return GdeltConnector(session=session, rate_limit_seconds=0, **kwargs)

    monkeypatch.setattr(run_discovery, "GdeltConnector", factory)
    registry = SourceRegistry.from_yaml_dicts([yaml_source()])
    summary = DiscoveryRunner(registry=registry, frontier=RecordingFrontier(), lead_sink=FakeLeadSink(),
                              query_source=lambda: ['"a"', '"b"', '"c"']).run(connector_names=["gdelt"])
    assert len(calls[0].calls) == 1
    assert [e["code"] for e in summary["errors"]] == ["http_429"]


def test_spacing_also_applies_after_connection_errors(monkeypatch):
    sleeps = []
    monkeypatch.setattr("services.ingestion.scraper.discovery.connectors.base.time.sleep", sleeps.append)

    class Failing:
        def get(self, *a, **k):
            raise requests.ConnectionError("down")

    GdeltConnector(session=Failing(), rate_limit_seconds=5.0, retries=1).discover("q")
    assert sleeps.count(5.0) == 2  # after each attempt, not only after answers
