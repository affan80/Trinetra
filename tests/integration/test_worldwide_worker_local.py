"""End to end, offline: the worldwide worker against a local HTTP server (plan Task 10, Step 2).

Everything below the address check is real: http_client (with its pinned connection), polite_fetch with a fresh
robots.txt cache, the RSS and Hacker News adapters, ingest, dedup and the placer. The only test seam is
``http_client.vet``, patched to pin every hostname to 127.0.0.1, so several "hosts" share one local server.
"""
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.collectors.polite import RobotsCache, polite_fetch
from backend.app.db.database import Base
from backend.app.db.models import CanonicalRecord, RawObject, RecordPlacement, Source
from backend.app.geo.gazetteer import Gazetteer
from backend.app.security import http_client
from backend.app.services.object_store import ObjectStore
from backend.app.workers.worldwide import poll_due
from scripts.build_gazetteer import build

ROOT = Path(__file__).resolve().parents[2]
FIX = ROOT / "tests" / "fixtures"
RSS = (FIX / "feeds" / "bbc_world_rss.xml").read_bytes()
HN = (FIX / "feeds" / "hn_search.json").read_bytes()
NOW = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)


class Handler(BaseHTTPRequestHandler):
    requests: list[tuple[str, str]] = []

    def do_GET(self):
        host = self.headers["Host"].split(":")[0]
        Handler.requests.append((host, self.path))
        if self.path == "/robots.txt":
            return self._send(200, b"User-agent: *\nDisallow: /private/\n", "text/plain")
        if host == "rss.test" and self.path == "/rss":
            if self.headers.get("If-None-Match") == '"v1"':
                return self._send(304, b"", "application/rss+xml")
            return self._send(200, RSS, "application/rss+xml", {"ETag": '"v1"'})
        if host == "hn.test" and self.path.startswith("/api/v1/search_by_date"):
            return self._send(200, HN, "application/json")
        if host == "limited.test":
            return self._send(429, b"slow down", "text/plain", {"Retry-After": "120"})
        return self._send(404, b"", "text/plain")

    def _send(self, status, body, content_type, headers=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def port(monkeypatch):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(http_client, "vet", lambda url, domains=None: "127.0.0.1")
    Handler.requests = []
    yield server.server_address[1]
    server.shutdown()


def test_worker_end_to_end_local(port, tmp_path):
    geo = FIX / "geo"
    data = ROOT / "backend" / "app" / "geo" / "data"
    built = build(geo / "cities15000.txt", geo / "countryInfo.txt", geo / "shapes_simplified_low.txt", data / "demonyms.tsv")
    gaz = Gazetteer.from_data(built, stoplist=Gazetteer.read_stoplist(data / "stoplist.txt"))
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    robots = RobotsCache(now=lambda: NOW)

    def fetch(url, allowed_domains, *, headers=None):
        return polite_fetch(url, allowed_domains, headers=headers, robots=robots)

    with Session(engine) as db:
        for name, host, adapter, path in [
            ("Local RSS", "rss.test", "rss", "/rss"),
            ("Local HN", "hn.test", "hackernews", "/api/v1/search_by_date?tags=story&hitsPerPage=50"),
            ("Local limited", "limited.test", "rss", "/feed"),
        ]:
            db.add(Source(name=name, source_class="NEWS", adapter_name=adapter, scope="WORLDWIDE",
                          allowed_domains=[host], config={"url": f"http://{host}:{port}{path}"}, poll_interval_s=600))
        db.commit()
        store = ObjectStore(str(tmp_path / "objects"))

        first = {db.get(Source, o.source_id).name: o for o in poll_due(db, now=NOW, fetch=fetch, object_store=store, gazetteer=gaz)}
        assert {name: o.status for name, o in first.items()} == {
            "Local RSS": "OK", "Local HN": "OK", "Local limited": "RATE_LIMITED"}
        assert first["Local RSS"].new_records == 3 and first["Local HN"].new_records > 0
        records = db.scalar(select(func.count()).select_from(CanonicalRecord))
        assert records > 0
        assert db.scalar(select(func.count()).select_from(RecordPlacement)) == records
        assert {host for host, path in Handler.requests if path == "/robots.txt"} == {"rss.test", "hn.test", "limited.test"}
        limited = db.scalar(select(Source).where(Source.name == "Local limited"))
        next_poll = limited.next_poll_at if limited.next_poll_at.tzinfo else limited.next_poll_at.replace(tzinfo=timezone.utc)
        assert next_poll == NOW + timedelta(seconds=600)  # Retry-After 120 is shorter than the poll interval

        raw_before = db.scalar(select(func.count()).select_from(RawObject))
        second = poll_due(db, now=NOW + timedelta(seconds=601), fetch=fetch, object_store=store, gazetteer=gaz)
        by_name = {db.get(Source, o.source_id).name: o for o in second}
        assert by_name["Local RSS"].status == "NOT_MODIFIED"
        assert by_name["Local HN"].status == "OK" and by_name["Local HN"].new_records == 0
        assert db.scalar(select(func.count()).select_from(CanonicalRecord)) == records
        assert db.scalar(select(func.count()).select_from(RawObject)) == raw_before + 1  # only HN's 200 body is kept
