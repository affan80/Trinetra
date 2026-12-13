"""Each spider's own start logic runs in a real Scrapy 2.16 crawl (#89).

Scrapy 2.13+ starts crawls from ``Spider.start()``; a spider that only defines ``start_requests()`` silently skips its
own start logic. Unit tests that call spider methods directly cannot see that, so every test here runs a real
``CrawlerProcess`` in a subprocess against a local HTTP server on 127.0.0.1. No test reaches the internet.
"""
import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

ARTICLE = """<html><head><title>Story one</title><meta property="og:title" content="Story one"></head><body><article>
<p>This paragraph has enough article content for extraction and validation by the spider under test.</p>
<p>This second paragraph has enough article content for extraction and validation by the spider under test.</p>
</article></body></html>"""
PAGES = {
    "/": "<html><head><title>Home</title></head><body><p>No links here.</p></body></html>",
    "/news/story": ARTICLE,
    "/world/story-one": ARTICLE,
}


class Site:
    def __init__(self):
        self.requested: list[str] = []
        site = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                path = self.path.split("?")[0]
                if path != "/robots.txt":
                    site.requested.append(path)
                body = PAGES.get(path)
                self.send_response(200 if body else 404)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                if body:
                    self.wfile.write(body.encode())

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture
def site():
    s = Site()
    yield s
    s.server.shutdown()
    s.server.server_close()


def run_crawl(script: str, port: int) -> dict:
    env = {**os.environ, "SITE_PORT": str(port), "PYTHONPATH": str(ROOT)}
    result = subprocess.run([sys.executable, "-c", script], cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr[-2000:]
    return json.loads(result.stdout.strip().splitlines()[-1])


CRAWL_PRELUDE = r'''
import json, os
from scrapy import signals
from scrapy.crawler import CrawlerProcess
PORT = int(os.environ["SITE_PORT"])
BASE = f"http://127.0.0.1:{PORT}"
items = []
def on_item(item, **_):  # a named function: Scrapy keeps only weak references to signal handlers
    items.append(item)
process = CrawlerProcess(settings={"LOG_LEVEL": "ERROR", "TELNETCONSOLE_ENABLED": False})
'''

FRONTIER_SCRIPT = CRAWL_PRELUDE + r'''
from services.ingestion.crawlers.spiders.frontier_spider import FrontierSpider
from services.ingestion.scraper.discovery.candidate import UrlCandidate
from services.ingestion.scraper.policy.source_policy import SourcePolicy
from tests.scraper.test_scrapers import FakeFrontier
candidates = [UrlCandidate(url=url, discovered_from="test", source_type="news").to_dict()
              for url in json.loads(os.environ["CANDIDATES"].replace("BASE", BASE))]
frontier = FakeFrontier(candidates)
crawler = process.create_crawler(FrontierSpider)
crawler.signals.connect(on_item, signal=signals.item_scraped)
process.crawl(crawler, frontier=frontier, source_policy=SourcePolicy(allow_domains=[f"127.0.0.1:{PORT}"]))
process.start()
print(json.dumps({"dead_letters": [d["reason"] for d in frontier.dead_letters], "items": len(items)}))
'''


def test_frontier_spider_dequeues_and_dead_letters_in_a_real_crawl(site, monkeypatch):
    monkeypatch.setenv("CANDIDATES", json.dumps(["BASE/news/story", "http://blocked.example/x"]))
    report = run_crawl(FRONTIER_SCRIPT, site.port)
    assert site.requested == ["/news/story"]
    assert report["dead_letters"] == ["source_policy_rejected"]
    assert report["items"] == 1


def test_frontier_spider_with_empty_queue_finishes_cleanly(site, monkeypatch):
    monkeypatch.setenv("CANDIDATES", "[]")
    report = run_crawl(FRONTIER_SCRIPT, site.port)
    assert site.requested == []
    assert report == {"dead_letters": [], "items": 0}
