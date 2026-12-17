"""Worldwide worker: due selection, per-host politeness, outcomes and backoff (live news map plan Task 10)."""
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.collectors.polite import RobotsCache, polite_fetch
from backend.app.db.database import Base
from backend.app.db.models import CanonicalRecord, CollectionJob, RecordPlacement, Source, SourceCheckpoint, SourceHealth
from backend.app.geo.gazetteer import Gazetteer
from backend.app.security.http_client import FetchResult
from backend.app.services.object_store import ObjectStore
from backend.app.workers import worldwide
from backend.app.workers.worldwide import HostGate, PollOutcome, next_delay, poll_due
from scripts.build_gazetteer import build

ROOT = Path(__file__).resolve().parents[2]
FIX = ROOT / "tests" / "fixtures"
DATA = ROOT / "backend" / "app" / "geo" / "data"
NOW = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)
RSS = (FIX / "feeds" / "bbc_world_rss.xml").read_bytes()


@pytest.fixture(scope="module")
def gaz():
    geo = FIX / "geo"
    built = build(geo / "cities15000.txt", geo / "countryInfo.txt", geo / "shapes_simplified_low.txt", DATA / "demonyms.tsv")
    return Gazetteer.from_data(built, stoplist=Gazetteer.read_stoplist(DATA / "stoplist.txt"))


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


class Site:
    """The network below polite_fetch: url -> (status, body, headers). Records every request."""

    def __init__(self, pages=None):
        self.pages, self.calls = dict(pages or {}), []

    def __call__(self, url, allowed_domains, *, headers=None, **_):
        self.calls.append(url)
        status, body, extra = self.pages.get(url, (404, b"", {}))
        return FetchResult(url, url, status, "application/rss+xml", extra, body, [])


@pytest.fixture
def net():
    site, robots = Site(), RobotsCache(now=lambda: NOW)

    def fetch(url, allowed_domains, *, headers=None):
        return polite_fetch(url, allowed_domains, headers=headers, fetch=site, robots=robots)

    return site, robots, fetch


def source(db, name, host="feeds.example.org", path="/rss", **values):
    row = Source(name=name, source_class="NEWS", adapter_name=values.pop("adapter", "rss"),
                 scope=values.pop("scope", "WORLDWIDE"), allowed_domains=[host],
                 config={"url": f"https://{host}{path}"}, poll_interval_s=600, **values)
    db.add(row); db.commit()
    return row


def poll(db, fetch, gaz, tmp_path, now=NOW, **kwargs):
    return poll_due(db, now=now, fetch=fetch, object_store=ObjectStore(str(tmp_path / "objects")), gazetteer=gaz, **kwargs)


def fresh(db, row):
    db.expire_all()
    return db.get(Source, row.id)


def as_utc(value):
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


@pytest.mark.parametrize("status,failures,retry_after,expected", [
    ("OK", 0, None, 600),
    ("NOT_MODIFIED", 3, None, 600),
    ("FAILED", 1, None, 600),
    ("FAILED", 4, None, 600),
    ("FAILED", 5, None, 1200),
    ("FAILED", 6, None, 2400),
    ("FAILED", 8, None, 9600),
    ("FAILED", 9, None, 19200),
    ("FAILED", 10, None, 21600),  # capped
    ("FAILED", 40, None, 21600),
    ("RATE_LIMITED", 1, 120, 600),  # never sooner than the poll interval
    ("RATE_LIMITED", 1, 3600, 3600),
    ("ROBOTS_BLOCKED", 1, None, 86400),
])
def test_next_delay_table(status, failures, retry_after, expected):
    row = Source(name="x", source_class="NEWS", adapter_name="rss", poll_interval_s=600, consecutive_failures=failures)
    assert next_delay(row, status, retry_after) == timedelta(seconds=expected)


def test_only_due_worldwide_sources_polled(db, net, gaz, tmp_path):
    site, _, fetch = net
    due = source(db, "Due", host="a.example")
    source(db, "Later", host="b.example", next_poll_at=NOW + timedelta(minutes=5))
    source(db, "Past due", host="c.example", next_poll_at=NOW - timedelta(minutes=5))
    source(db, "Watchlist", host="d.example", scope="WATCHLIST")
    source(db, "Disabled", host="e.example", enabled=False)
    source(db, "Legacy adapter", host="f.example", adapter="web")
    outcomes = poll(db, fetch, gaz, tmp_path)
    assert sorted(o.source_id for o in outcomes) == sorted([due.id, db.scalar(select(Source.id).where(Source.name == "Past due"))])
    assert {url.split("/")[2] for url in site.calls} == {"a.example", "c.example"}


def test_max_polls_per_tick(db, net, gaz, tmp_path):
    _, _, fetch = net
    for n in range(6):
        source(db, f"S{n}", host=f"h{n}.example")
    assert len(poll(db, fetch, gaz, tmp_path, max_polls=4)) == 4
    assert len(poll(db, fetch, gaz, tmp_path, max_polls=4)) == 2  # the rest are still due


def test_one_poll_per_host(db, net, gaz, tmp_path):
    _, _, fetch = net
    source(db, "Community A", host="lemmy.example", path="/a")
    source(db, "Community B", host="lemmy.example", path="/b")
    assert len(poll(db, fetch, gaz, tmp_path)) == 1


def test_crawl_delay_spaces_polls_to_a_host(db, net, gaz, tmp_path):
    site, _, fetch = net
    site.pages["https://lemmy.example/robots.txt"] = (200, b"User-agent: *\nCrawl-delay: 60\n", {})
    first = source(db, "Community A", host="lemmy.example", path="/a")
    source(db, "Community B", host="lemmy.example", path="/b")
    gate = HostGate()
    assert [o.source_id for o in poll(db, fetch, gaz, tmp_path, hosts=gate, robots=net[1])] == [first.id]
    assert poll(db, fetch, gaz, tmp_path, now=NOW + timedelta(seconds=15), hosts=gate, robots=net[1]) == []
    later = poll(db, fetch, gaz, tmp_path, now=NOW + timedelta(seconds=61), hosts=gate, robots=net[1])
    assert len(later) == 1 and later[0].source_id != first.id


def test_ok_poll_creates_records_resets_failures_and_saves_checkpoint(db, net, gaz, tmp_path):
    site, _, fetch = net
    site.pages["https://feeds.example.org/rss"] = (200, RSS, {"etag": '"v1"'})
    row = source(db, "World", consecutive_failures=3)
    [outcome] = poll(db, fetch, gaz, tmp_path)
    assert outcome.status == "OK" and outcome.new_records == 3 and outcome.error is None
    assert outcome.next_poll_at == NOW + timedelta(seconds=600)
    row = fresh(db, row)
    assert row.consecutive_failures == 0 and as_utc(row.next_poll_at) == NOW + timedelta(seconds=600)
    assert db.scalar(select(func.count()).select_from(RecordPlacement)) == 3
    assert db.scalar(select(SourceCheckpoint.cursor).where(SourceCheckpoint.source_id == row.id))["etag"] == '"v1"'
    job = db.scalar(select(CollectionJob))
    assert (job.status, job.plan_id, job.profile_id, job.payload) == ("SUCCEEDED", None, None, {"scope": "WORLDWIDE"})
    assert db.scalar(select(SourceHealth.state).where(SourceHealth.source_id == row.id)) == "HEALTHY"


def test_not_modified_poll(db, net, gaz, tmp_path):
    site, _, fetch = net
    site.pages["https://feeds.example.org/rss"] = (304, b"", {})
    source(db, "World")
    [outcome] = poll(db, fetch, gaz, tmp_path)
    assert (outcome.status, outcome.new_records) == ("NOT_MODIFIED", 0)
    assert db.scalar(select(func.count()).select_from(CanonicalRecord)) == 0


def test_invalid_feed_counts_as_failure(db, net, gaz, tmp_path):
    site, _, fetch = net
    site.pages["https://feeds.example.org/rss"] = (200, b"<!DOCTYPE html><title>Sign in</title>", {})
    row = source(db, "World")
    [outcome] = poll(db, fetch, gaz, tmp_path)
    assert outcome.status == "FAILED" and outcome.new_records == 0 and "InvalidFeed" in outcome.error
    assert db.scalar(select(func.count()).select_from(CanonicalRecord)) == 0
    assert fresh(db, row).consecutive_failures == 1
    assert db.scalar(select(CollectionJob.status)) == "FAILED"
    assert db.scalar(select(SourceHealth.state).where(SourceHealth.source_id == row.id)) == "UNHEALTHY"


def test_backoff_starts_after_five_failures(db, net, gaz, tmp_path):
    _, _, fetch = net  # no page: HTTP 404
    row = source(db, "World", consecutive_failures=4)
    [outcome] = poll(db, fetch, gaz, tmp_path)
    assert outcome.status == "FAILED" and fresh(db, row).consecutive_failures == 5
    assert outcome.next_poll_at == NOW + timedelta(seconds=1200)


def test_rate_limited_uses_retry_after(db, net, gaz, tmp_path):
    site, _, fetch = net
    site.pages["https://feeds.example.org/rss"] = (429, b"", {"retry-after": "3600"})
    row = source(db, "World")
    [outcome] = poll(db, fetch, gaz, tmp_path)
    assert outcome.status == "RATE_LIMITED" and outcome.next_poll_at == NOW + timedelta(seconds=3600)
    assert as_utc(fresh(db, row).next_poll_at) == NOW + timedelta(seconds=3600)


def test_robots_blocked_marks_unhealthy(db, net, gaz, tmp_path):
    site, _, fetch = net
    site.pages["https://feeds.example.org/robots.txt"] = (200, b"User-agent: *\nDisallow: /\n", {})
    row = source(db, "World")
    [outcome] = poll(db, fetch, gaz, tmp_path)
    assert outcome.status == "ROBOTS_BLOCKED" and outcome.next_poll_at == NOW + timedelta(days=1)
    assert "https://feeds.example.org/rss" not in site.calls
    assert db.scalar(select(SourceHealth.state).where(SourceHealth.source_id == row.id)) == "UNHEALTHY"


def test_unexpected_error_does_not_stop_other_sources(db, net, gaz, tmp_path, monkeypatch):
    site, _, fetch = net
    site.pages["https://good.example/rss"] = (200, RSS, {})
    source(db, "Broken", host="bad.example")
    source(db, "Good", host="good.example")
    real = worldwide.ADAPTERS["rss"]

    def flaky(spec, checkpoint, *, fetch):
        if "bad.example" in spec.url:
            raise RuntimeError("adapter bug")
        return real(spec, checkpoint, fetch=fetch)

    monkeypatch.setitem(worldwide.ADAPTERS, "rss", flaky)
    outcomes = {o.status for o in poll(db, fetch, gaz, tmp_path)}
    assert outcomes == {"FAILED", "OK"}


def test_stop_halts_between_polls(db, net, gaz, tmp_path):
    _, _, fetch = net
    for n in range(3):
        source(db, f"S{n}", host=f"h{n}.example")
    stop = threading.Event()
    stop.set()
    assert poll(db, fetch, gaz, tmp_path, stop=stop) == []


def test_worker_refuses_to_start_without_gazetteer(tmp_path, capsys):
    assert worldwide.main(["--gazetteer", str(tmp_path / "missing.json.gz")]) == 2
    assert "gazetteer" in capsys.readouterr().err.lower()


def test_robots_cache_reports_crawl_delay():
    cache = RobotsCache(now=lambda: NOW)
    site = Site({"https://lemmy.example/robots.txt": (200, b"User-agent: *\nCrawl-delay: 60\n", {})})
    assert cache.crawl_delay("https://lemmy.example/a") is None  # not loaded yet: unknown, never guessed
    cache.allowed("https://lemmy.example/a", ["lemmy.example"], site)
    assert cache.crawl_delay("https://lemmy.example/a") == 60


def test_poll_outcome_shape():
    assert PollOutcome.__dataclass_fields__.keys() == {"source_id", "status", "new_records", "error", "next_poll_at"}
