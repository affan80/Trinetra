"""News collection end to end against local servers (no internet).

One local server plays a listed news site (feed + article pages) and the GDELT
API. Discovery must send the site's feed articles and on-site GDELT hits to the
frontier, keep the off-list GDELT hit as a lead, and the crawl must never
request anything off the list.
"""
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
import yaml

from services.ingestion.scraper.discovery.run_discovery import DiscoveryRunner
from services.ingestion.scraper.policy import SourceRegistry
from tests.scraper.test_discovery_split import FakeLeadSink, RecordingFrontier
from tests.scraper.test_spider_start import ARTICLE, CRAWL_PRELUDE, run_crawl


class NewsSite:
    def __init__(self, gdelt_status=200):
        self.requested = []
        site = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                path = self.path.split("?")[0]
                if path != "/robots.txt":
                    site.requested.append(path)
                base = f"http://127.0.0.1:{site.port}"
                if path == "/feed.xml":
                    body = (f"<rss version='2.0'><channel><title>Local</title>"
                            f"<item><title>A</title><link>{base}/news/a</link></item>"
                            f"<item><title>B</title><link>{base}/news/b</link></item></channel></rss>")
                    return self.reply(200, "application/rss+xml", body)
                if path == "/gdelt":
                    if gdelt_status != 200:
                        return self.reply(gdelt_status, "text/plain", "slow down")
                    body = json.dumps({"articles": [
                        {"url": f"{base}/news/c", "title": "C", "domain": "127.0.0.1"},
                        {"url": "http://unlisted.invalid/x", "title": "X", "domain": "unlisted.invalid",
                         "seendate": "20261214T010000Z", "language": "English", "sourcecountry": "India"}]})
                    return self.reply(200, "application/json", body)
                if path.startswith("/news/"):
                    return self.reply(200, "text/html; charset=utf-8", ARTICLE)
                return self.reply(404, "text/plain", "")

            def reply(self, status, content_type, body):
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.end_headers()
                self.wfile.write(body.encode())

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def registry_file(tmp_path, port):
    host = f"127.0.0.1:{port}"
    path = tmp_path / "registry.yaml"
    path.write_text(yaml.safe_dump({"sources": [{
        "id": "SRC-LOCAL", "name": "Local News", "sector": ["NEWS"], "source_class": "NEWS",
        "base_url": f"http://{host}/", "allowed_domains": [host], "enabled": True, "priority": "HIGH",
        "rss_urls": [f"http://{host}/feed.xml"], "robots_policy": "CHECK"}]}))
    return path


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("GDELT_RATE_LIMIT_SECONDS", "0")
    monkeypatch.setenv("DISCOVERY_RETRIES", "0")


def discover(site, tmp_path, monkeypatch):
    monkeypatch.setenv("GDELT_ENDPOINT", f"http://127.0.0.1:{site.port}/gdelt")
    runner = DiscoveryRunner(registry=SourceRegistry.from_file(str(registry_file(tmp_path, site.port))),
                             frontier=RecordingFrontier(), lead_sink=FakeLeadSink(),
                             query_source=lambda: ['"navy"'])
    summary = runner.run(connector_names=["rss", "gdelt"])
    return runner, summary


def test_discovery_end_to_end(tmp_path, monkeypatch, env):
    site = NewsSite()
    try:
        runner, summary = discover(site, tmp_path, monkeypatch)
    finally:
        site.close()
    base = f"http://127.0.0.1:{site.port}"
    assert runner.frontier.urls == [f"{base}/news/a", f"{base}/news/b", f"{base}/news/c"]
    assert [lead["url"] for lead in runner.lead_sink.leads] == ["http://unlisted.invalid/x"]
    assert runner.lead_sink.leads[0]["source_country"] == "India"
    assert summary["errors"] == []
    assert site.requested == ["/feed.xml", "/gdelt"]  # discovery fetches no article and no lead


def test_gdelt_429_does_not_stop_rss(tmp_path, monkeypatch, env):
    site = NewsSite(gdelt_status=429)
    try:
        runner, summary = discover(site, tmp_path, monkeypatch)
    finally:
        site.close()
    assert len(runner.frontier.urls) == 2 and runner.lead_sink.leads == []
    assert [e["code"] for e in summary["errors"]] == ["http_429"]


CRAWL_SCRIPT = CRAWL_PRELUDE + r'''
from services.ingestion.crawlers.spiders.frontier_spider import FrontierSpider
from services.ingestion.scraper.discovery.candidate import UrlCandidate
from tests.scraper.test_scrapers import FakeFrontier
candidates = [UrlCandidate(url=url, discovered_from="rss", source_type="news").to_dict()
              for url in [f"{BASE}/news/a", f"{BASE}/news/b", "http://unlisted.invalid/x"]]
frontier = FakeFrontier(candidates)
crawler = process.create_crawler(FrontierSpider)
crawler.signals.connect(on_item, signal=signals.item_scraped)
process.crawl(crawler, frontier=frontier)  # default policy: the registry at SOURCE_REGISTRY_PATH
process.start()
print(json.dumps({"dead_letters": [d["reason"] for d in frontier.dead_letters], "items": len(items)}))
'''


def test_crawl_from_frontier_never_requests_unlisted(tmp_path, monkeypatch):
    site = NewsSite()
    try:
        monkeypatch.setenv("SOURCE_REGISTRY_PATH", str(registry_file(tmp_path, site.port)))
        report = run_crawl(CRAWL_SCRIPT, site.port)
    finally:
        site.close()
    assert sorted(site.requested) == ["/news/a", "/news/b"]
    assert report == {"dead_letters": ["source_policy_rejected"], "items": 2}
