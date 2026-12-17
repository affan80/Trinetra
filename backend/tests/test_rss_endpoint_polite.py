"""#119: POST /collection-jobs/{id}/collect/rss goes through polite_fetch (robots.txt, Retry-After, typed errors).

Integration: the real endpoint, rss.collect_feed, polite_fetch and RobotsCache run; only the bottom HTTP layer
(http_client.fetch) is replaced by an in-memory site, so no network is used.
"""
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app import main
from backend.app.collectors import polite
from backend.app.core.security import decode_access_token
from backend.app.db.database import Base, get_db
from backend.app.db.models import (CollectionJob, CollectionPlan, MonitoringProfile, RawObject, Source, SourceHealth,
                                   User, Watchlist)
from backend.app.security import http_client
from backend.app.security.http_client import FetchResult
from backend.app.services.object_store import ObjectStore

FEED = "https://feeds.example.org/world/rss.xml"
RSS = (Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "feeds" / "bbc_world_rss.xml").read_bytes()


class Site:
    def __init__(self, pages):
        self.pages, self.calls = pages, []

    def __call__(self, url, allowed_domains, *, headers=None, **_):
        self.calls.append(url)
        status, body, extra = self.pages.get(url, (404, b"", {}))
        return FetchResult(url, url, status, "application/rss+xml", extra, body, [])


@pytest.fixture
def env(tmp_path, monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)

    def test_db():
        with Session(engine) as db:
            yield db

    main.app.dependency_overrides[get_db] = test_db
    monkeypatch.setattr(main, "ObjectStore", lambda: ObjectStore(str(tmp_path / "store")))
    monkeypatch.setattr(polite, "DEFAULT_ROBOTS", polite.RobotsCache())
    client = TestClient(main.app)
    token = client.post("/api/v1/auth/register", json={"email": f"{uuid.uuid4().hex[:6]}@example.com",
                                                       "password": "test-password-123"}).json()["access_token"]
    owner = uuid.UUID(decode_access_token(token)["sub"])

    def job(allowed=("feeds.example.org",)):
        with Session(engine) as db:
            watchlist = Watchlist(name="Mine", created_by=owner)
            source = Source(name=f"Feed {uuid.uuid4().hex[:4]}", source_class="NEWS", adapter_name="rss",
                            allowed_domains=list(allowed), config={"rss_url": FEED})
            db.add_all([watchlist, source]); db.flush()
            profile = MonitoringProfile(watchlist_id=watchlist.id, version=1, status="ACTIVE", payload={})
            db.add(profile); db.flush()
            plan = CollectionPlan(profile_id=profile.id, source_id=source.id, created_by=owner)
            db.add(plan); db.flush()
            row = CollectionJob(plan_id=plan.id, profile_id=profile.id, source_id=source.id,
                                fingerprint=uuid.uuid4().hex * 2, query="q", language="en", status="QUEUED")
            db.add(row); db.commit()
            return row.id, source.id

    def post(job_id):
        return client.post(f"/api/v1/collection-jobs/{job_id}/collect/rss", headers={"Authorization": f"Bearer {token}"})

    def state(job_id, source_id):
        with Session(engine) as db:
            health = db.scalar(select(SourceHealth).where(SourceHealth.source_id == source_id))
            return (db.get(CollectionJob, job_id).status, health.state if health else None,
                    db.scalar(select(func.count()).select_from(RawObject)))

    yield job, post, state
    main.app.dependency_overrides.pop(get_db, None)


ROBOTS = "https://feeds.example.org/robots.txt"


def test_success_preserves_evidence_after_robots(env, monkeypatch):
    job, post, state = env
    site = Site({ROBOTS: (200, b"User-agent: *\nDisallow: /private/\n", {}), FEED: (200, RSS, {"etag": '"v1"'})})
    monkeypatch.setattr(http_client, "fetch", site)
    job_id, source_id = job()
    response = post(job_id)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "SUCCEEDED" and response.json()["items_collected"] == 3
    assert site.calls == [ROBOTS, FEED]
    assert state(job_id, source_id) == ("SUCCEEDED", "HEALTHY", 1)


def test_robots_disallow_is_403_and_nothing_fetched(env, monkeypatch):
    job, post, state = env
    site = Site({ROBOTS: (200, b"User-agent: *\nDisallow: /world/\n", {}), FEED: (200, RSS, {})})
    monkeypatch.setattr(http_client, "fetch", site)
    job_id, source_id = job()
    response = post(job_id)
    assert response.status_code == 403
    assert FEED not in site.calls
    assert state(job_id, source_id) == ("FAILED", "UNHEALTHY", 0)


def test_rate_limited_is_503_with_retry_after(env, monkeypatch):
    job, post, state = env
    site = Site({ROBOTS: (404, b"", {}), FEED: (429, b"slow down", {"retry-after": "120"})})
    monkeypatch.setattr(http_client, "fetch", site)
    job_id, source_id = job()
    response = post(job_id)
    assert response.status_code == 503 and response.headers["retry-after"] == "120"
    assert state(job_id, source_id) == ("RETRY", "UNHEALTHY", 0)


def test_not_modified_stores_nothing(env, monkeypatch):
    job, post, state = env
    site = Site({ROBOTS: (404, b"", {}), FEED: (304, b"", {})})
    monkeypatch.setattr(http_client, "fetch", site)
    job_id, source_id = job()
    response = post(job_id)
    assert response.status_code == 200 and response.json()["status"] == "NOT_MODIFIED"
    assert state(job_id, source_id) == ("SUCCEEDED", "HEALTHY", 0)


def test_html_page_is_502(env, monkeypatch):
    job, post, state = env
    site = Site({ROBOTS: (404, b"", {}), FEED: (200, b"<!DOCTYPE html><title>Sign in</title>", {})})
    monkeypatch.setattr(http_client, "fetch", site)
    job_id, source_id = job()
    assert post(job_id).status_code == 502
    assert state(job_id, source_id) == ("FAILED", "UNHEALTHY", 0)


def test_empty_allowlist_is_422(env, monkeypatch):
    job, post, state = env
    monkeypatch.setattr(http_client, "fetch", Site({}))
    job_id, _ = job(allowed=())
    assert post(job_id).status_code == 422
