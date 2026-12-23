"""Continuous worldwide collection (live news map plan Task 10).

Every tick, poll up to ``max_polls`` due WORLDWIDE sources: enabled, served by a contract adapter, and with
``next_poll_at`` unset or past. At most one poll per host per tick, and never sooner than the host's robots.txt
Crawl-delay after the previous poll to that host. Each poll is a plan-less ``CollectionJob`` whose result is
ingested as evidence, records and placements; the source's health, failure count, checkpoint and next poll time are
updated whatever happens. One source failing, even with an unexpected error, never stops the others.

Run: ``python -m backend.app.workers.worldwide`` (SIGTERM or SIGINT stops it after the current poll).
"""
from __future__ import annotations

import argparse
import hashlib
import logging
import signal
import sys
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Literal
from urllib.parse import urlsplit

import httpx
from sqlalchemy import select

from backend.app.collectors import polite
from backend.app.collectors.registry import ADAPTERS, POST_INGEST, configured
from backend.app.collectors.types import CollectorError, RateLimited, RobotsDisallowed, SourceSpec
from backend.app.db.models import CollectionJob, Source
from backend.app.geo.gazetteer import DEFAULT_PATH, Gazetteer, load_gazetteer
from backend.app.services import checkpoint_service
from backend.app.services.feed_ingest import ingest
from backend.app.services.source_health_service import record as record_health

logger = logging.getLogger("trinetra.worldwide")

BACKOFF_AFTER_FAILURES = 5
MAX_BACKOFF_S = 21_600
ROBOTS_BLOCKED_S = 86_400
DEFAULT_INTERVAL_S = 600
EXPECTED_ERRORS = (CollectorError, ValueError, httpx.HTTPError, OSError)  # logged without a traceback

Status = Literal["OK", "NOT_MODIFIED", "FAILED", "RATE_LIMITED", "ROBOTS_BLOCKED"]


@dataclass(frozen=True)
class PollOutcome:
    source_id: object
    status: Status
    new_records: int
    error: str | None
    next_poll_at: datetime


def next_delay(source: Source, status: str, retry_after_s: int | None) -> timedelta:
    """How long until the source is polled again. ``consecutive_failures`` already counts this poll."""
    interval = source.poll_interval_s or DEFAULT_INTERVAL_S
    if status in ("OK", "NOT_MODIFIED"):
        seconds = interval
    elif status == "RATE_LIMITED":
        seconds = max(retry_after_s or 0, interval)
    elif status == "ROBOTS_BLOCKED":
        seconds = ROBOTS_BLOCKED_S
    else:
        failures = source.consecutive_failures or 0
        seconds = interval if failures < BACKOFF_AFTER_FAILURES else min(interval * 2 ** (failures - 4), MAX_BACKOFF_S)
    return timedelta(seconds=seconds)


class HostGate:
    """Remembers, across ticks, when each host may next be polled (robots.txt Crawl-delay)."""

    def __init__(self):
        self._next: dict[str, datetime] = {}

    def ready(self, host: str, now: datetime) -> bool:
        allowed = self._next.get(host)
        return allowed is None or allowed <= now

    def mark(self, host: str, now: datetime, crawl_delay_s: float | None) -> None:
        self._next[host] = now + timedelta(seconds=crawl_delay_s or 0)


def _host(source: Source) -> str:
    config = source.config or {}
    return (urlsplit(config.get("url") or config.get("rss_url") or "").hostname or f"source:{source.id}").lower()


def due_sources(db, now: datetime) -> list[Source]:
    """Enabled worldwide sources due now whose adapter exists and is configured (e.g. FIRMS needs FIRMS_MAP_KEY)."""
    adapters = sorted(name for name in ADAPTERS if configured(name))
    return list(db.scalars(
        select(Source)
        .where(Source.enabled.is_(True), Source.scope == "WORLDWIDE", Source.adapter_name.in_(adapters),
               (Source.next_poll_at.is_(None)) | (Source.next_poll_at <= now))
        .order_by(Source.next_poll_at.is_(None).desc(), Source.next_poll_at, Source.name)
    ))


def poll_source(db, source: Source, *, now: datetime, fetch: Callable, object_store, gazetteer: Gazetteer) -> PollOutcome:
    source_id = source.id
    job = CollectionJob(source_id=source_id, fingerprint=hashlib.sha256(f"worldwide:{source_id}:{now.isoformat()}".encode()).hexdigest(),
                        query="", language="", status="RUNNING", attempts=1, dispatched_at=now,
                        payload={"scope": "WORLDWIDE"})
    db.add(job)
    db.commit()
    job_id = job.id

    status: Status = "OK"
    new_records, error, retry_after = 0, None, None
    try:
        spec = SourceSpec.from_source(source)
        result = ADAPTERS[source.adapter_name](spec, checkpoint_service.get(db, source_id), fetch=fetch)
        summary = ingest(db, job, source, result, object_store=object_store, gazetteer=gazetteer, now=now)
        if source.adapter_name in POST_INGEST:
            POST_INGEST[source.adapter_name](db, source, result)
        checkpoint_service.save(db, source_id, result.checkpoint_after)
        status, new_records = ("NOT_MODIFIED" if result.not_modified else "OK"), summary.new_records
    except RobotsDisallowed as exc:
        status, error = "ROBOTS_BLOCKED", f"robots.txt disallows {exc}"
    except RateLimited as exc:
        status, error, retry_after = "RATE_LIMITED", str(exc), exc.retry_after_s
    except Exception as exc:  # the error boundary of one poll: record it, never let it stop the worker
        status, error = "FAILED", f"{type(exc).__name__}: {exc}"[:500]
        if isinstance(exc, EXPECTED_ERRORS):
            logger.warning("poll failed source=%s error=%s", source_id, error)
        else:
            logger.exception("poll crashed source=%s", source_id)
    if status not in ("OK", "NOT_MODIFIED"):
        db.rollback()  # discard any half-written ingest; evidence already committed stays

    source = db.get(Source, source_id)
    ok = status in ("OK", "NOT_MODIFIED")
    source.consecutive_failures = 0 if ok else (source.consecutive_failures or 0) + 1
    next_poll_at = now + next_delay(source, status, retry_after)
    source.next_poll_at = next_poll_at
    db.get(CollectionJob, job_id).status = "SUCCEEDED" if ok else "FAILED"
    db.commit()
    record_health(db, source_id, ok, error)
    logger.info("poll source=%s status=%s new_records=%s next_poll_at=%s", source_id, status, new_records,
                next_poll_at.isoformat())
    return PollOutcome(source_id, status, new_records, error, next_poll_at)


def poll_due(db, *, now: datetime, fetch: Callable, object_store, gazetteer: Gazetteer, max_polls: int = 4,
             hosts: HostGate | None = None, robots: polite.RobotsCache | None = None,
             stop: threading.Event | None = None) -> list[PollOutcome]:
    hosts = hosts or HostGate()
    robots = robots or polite.DEFAULT_ROBOTS
    outcomes, used = [], set()
    for source in due_sources(db, now):
        if len(outcomes) >= max_polls or (stop is not None and stop.is_set()):
            break
        host = _host(source)
        if host in used or not hosts.ready(host, now):
            continue
        used.add(host)
        url = (source.config or {}).get("url") or (source.config or {}).get("rss_url") or ""
        outcomes.append(poll_source(db, source, now=now, fetch=fetch, object_store=object_store, gazetteer=gazetteer))
        hosts.mark(host, now, robots.crawl_delay(url))
    return outcomes


def run_forever(gazetteer: Gazetteer, *, tick_s: int = 15, stop: threading.Event | None = None,
                session_factory=None, object_store=None) -> None:
    from backend.app.db.database import SessionLocal
    from backend.app.services.object_store import ObjectStore

    stop = stop or threading.Event()
    session_factory = session_factory or SessionLocal
    object_store = object_store or ObjectStore()
    if threading.current_thread() is threading.main_thread():
        for sig in (signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, lambda *_: stop.set())
    hosts = HostGate()
    logger.info("worldwide worker started tick_s=%s", tick_s)
    while not stop.is_set():
        try:
            with session_factory() as db:
                poll_due(db, now=datetime.now(timezone.utc), fetch=polite.polite_fetch, object_store=object_store,
                         gazetteer=gazetteer, hosts=hosts, stop=stop)
        except Exception:  # database down and the like: log, wait, try again
            logger.exception("worldwide tick failed")
        stop.wait(tick_s)
    logger.info("worldwide worker stopped")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Poll WORLDWIDE sources continuously.")
    parser.add_argument("--gazetteer", default=str(DEFAULT_PATH))
    parser.add_argument("--tick", type=int, default=15, help="seconds between ticks")
    args = parser.parse_args(argv)
    path = Path(args.gazetteer)
    if not path.is_file():
        print(f"error: gazetteer data not found at {path}. Build it with scripts/build_gazetteer.py from the "
              "GeoNames files (python -m scripts.build_gazetteer --help); the worker will not collect without placement.",
              file=sys.stderr)
        return 2
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    run_forever(load_gazetteer(path), tick_s=args.tick)
    return 0


if __name__ == "__main__":
    sys.exit(main())
