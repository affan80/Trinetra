"""Worldwide public records are visible to every signed-in user (plan Task 11); private ones stay private."""
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.core.security import decode_access_token
from backend.app.db.database import Base, get_db
from backend.app.db.models import (CanonicalRecord, CollectionJob, RawObject, RecordQuality, Role, Source, User,
                                   Watchlist)
from backend.app.dedup.services.dedup_pipeline import process
from backend.app.main import app

T0 = datetime(2026, 12, 1, tzinfo=timezone.utc)
ROLES = [Role.ADMIN, Role.ANALYST, Role.VIEWER]


@pytest.fixture
def env(monkeypatch):
    monkeypatch.delenv("TRINETRA_DEMO_SEED", raising=False)
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)

    def test_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = test_db
    client = TestClient(app)

    def user(role):
        token = client.post("/api/v1/auth/register", json={"email": f"{uuid.uuid4().hex[:8]}@example.com",
                                                           "password": "test-password-123"}).json()["access_token"]
        user_id = uuid.UUID(decode_access_token(token)["sub"])
        with Session(engine) as db:
            db.execute(User.__table__.update().where(User.id == user_id).values(role=role)); db.commit()
        return user_id, {"Authorization": f"Bearer {token}"}

    def record(record_id, *, scope="WORLDWIDE", watchlist_owner=None, created=T0, with_source=True):
        """A record with raw evidence, quality and a cluster. Returns (record_id, evidence_id, source_id)."""
        with Session(engine) as db:
            source_id = None
            if with_source:
                source = Source(name=f"S-{record_id}", source_class="NEWS", adapter_name="rss", scope=scope)
                db.add(source); db.flush()
                source_id = source.id
            watchlist_id = None
            if watchlist_owner:
                watchlist = Watchlist(name=f"W-{record_id}", created_by=watchlist_owner)
                db.add(watchlist); db.flush()
                watchlist_id = watchlist.id
            job = CollectionJob(source_id=source_id or uuid.uuid4(), fingerprint=uuid.uuid4().hex * 2, query="", language="")
            db.add(job); db.flush()
            evidence = f"EV-{record_id}"
            db.add(RawObject(evidence_id=evidence, job_id=job.id, source_id=source_id or job.source_id,
                             watchlist_id=watchlist_id, source_url="https://example.org/a", final_url="https://example.org/a",
                             adapter_type="RSS", object_uri=f"file:///x/{record_id}", sha256=uuid.uuid4().hex * 2,
                             content_type="text/xml", content_length=1, http_status=200, collector_version="t"))
            db.add(CanonicalRecord(record_id=record_id, evidence_id=evidence, source_id=source_id, watchlist_id=watchlist_id,
                                   record_type="feed_item", title=f"Title {record_id}", plain_text=f"Body of {record_id}",
                                   canonical_url=f"https://example.org/{record_id}", sha256=uuid.uuid4().hex * 2,
                                   created_at=created))
            db.commit()
            process(db, record_id)
            return record_id, evidence, source_id

    def flip(source_id, scope):
        with Session(engine) as db:
            db.get(Source, source_id).scope = scope
            db.commit()

    def count_quality():
        with Session(engine) as db:
            return db.scalar(select(func.count()).select_from(RecordQuality))

    yield client, user, record, flip, count_quality
    app.dependency_overrides.pop(get_db, None)


def _record_endpoints(record_id):
    return [f"/api/v1/records/{record_id}/quality", f"/api/v1/records/{record_id}/duplicates",
            f"/api/v1/overview/lineage/{record_id}"]


@pytest.mark.parametrize("role", ROLES)
def test_worldwide_record_visible(env, role):
    client, user, record, _, _ = env
    record_id, _, _ = record("ww-1")
    _, headers = user(role)
    for path in _record_endpoints(record_id):
        assert client.get(path, headers=headers).status_code == 200, path
    overview = client.get("/api/v1/overview", headers=headers).json()
    assert record_id in [r["id"] for r in overview["records"]]


@pytest.mark.parametrize("role", ROLES)
def test_worldwide_raw_visible(env, role):
    client, user, record, _, _ = env
    _, evidence_id, _ = record("ww-raw")
    _, headers = user(role)
    assert client.get(f"/api/v1/evidence/{evidence_id}", headers=headers).status_code == 200
    lineage = client.get("/api/v1/overview/lineage/ww-raw", headers=headers).json()
    assert lineage["raw"] is not None


@pytest.mark.parametrize("role", ROLES)
def test_watchlist_record_of_other_user_hidden(env, role):
    client, user, record, _, _ = env
    owner, _ = user(Role.ANALYST)
    record_id, evidence_id, _ = record("private-1", scope="WATCHLIST", watchlist_owner=owner)
    _, headers = user(role)
    expected = 200 if role == Role.ADMIN else 404
    for path in _record_endpoints(record_id) + [f"/api/v1/evidence/{evidence_id}"]:
        assert client.get(path, headers=headers).status_code == expected, path


@pytest.mark.parametrize("role", ROLES)
def test_worldwide_source_with_watchlist_record_stays_private(env, role):
    """A record tied to a watchlist is private even if its source is worldwide."""
    client, user, record, _, _ = env
    owner, _ = user(Role.ANALYST)
    record_id, _, _ = record("ww-private", scope="WORLDWIDE", watchlist_owner=owner)
    _, headers = user(role)
    assert client.get(f"/api/v1/records/{record_id}/quality", headers=headers).status_code == (200 if role == Role.ADMIN else 404)


@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize("variant", ["watchlist-scoped source", "no source"])
def test_unscoped_non_worldwide_record_admin_only(env, role, variant):
    client, user, record, _, _ = env
    record_id, evidence_id, _ = record(f"unscoped-{variant[:2]}", scope="WATCHLIST", with_source=variant != "no source")
    _, headers = user(role)
    expected = 200 if role == Role.ADMIN else 404
    assert client.get(f"/api/v1/records/{record_id}/quality", headers=headers).status_code == expected
    assert client.get(f"/api/v1/evidence/{evidence_id}", headers=headers).status_code == expected
    overview = client.get("/api/v1/overview", headers=headers).json()
    assert (record_id in [r["id"] for r in overview["records"]]) == (role == Role.ADMIN)


@pytest.mark.parametrize("role", [Role.ANALYST, Role.VIEWER])
def test_scope_flip_hides_again(env, role):
    client, user, record, flip, _ = env
    record_id, evidence_id, source_id = record("flip-1")
    _, headers = user(role)
    assert client.get(f"/api/v1/records/{record_id}/quality", headers=headers).status_code == 200
    flip(source_id, "WATCHLIST")
    assert client.get(f"/api/v1/records/{record_id}/quality", headers=headers).status_code == 404
    assert client.get(f"/api/v1/evidence/{evidence_id}", headers=headers).status_code == 404
    assert record_id not in [r["id"] for r in client.get("/api/v1/overview", headers=headers).json()["records"]]


def test_visibility_applied_before_limit(env):
    client, user, record, _, _ = env
    owner, _ = user(Role.ANALYST)
    worldwide = {record(f"ww-{n}", created=T0 + timedelta(minutes=n))[0] for n in range(5)}
    for n in range(45):  # newer, and private to someone else: must not crowd out the worldwide records
        record(f"hidden-{n}", scope="WATCHLIST", watchlist_owner=owner, created=T0 + timedelta(hours=1, minutes=n))
    _, headers = user(Role.VIEWER)
    shown = [r["id"] for r in client.get("/api/v1/overview", headers=headers).json()["records"]]
    assert set(shown) == worldwide



@pytest.mark.parametrize("role", [Role.ANALYST, Role.VIEWER])
def test_worldwide_cluster_members_visible(env, role):
    client, user, record, _, _ = env
    record_id, _, _ = record("ww-cluster")
    _, headers = user(role)
    cluster_id = client.get(f"/api/v1/records/{record_id}/duplicates", headers=headers).json()[0]["cluster_id"]
    members = client.get(f"/api/v1/duplicate-clusters/{cluster_id}/members", headers=headers)
    assert members.status_code == 200
    assert [m["record_id"] for m in members.json()["members"]] == [record_id]


@pytest.mark.parametrize("role", [Role.ANALYST, Role.VIEWER])
def test_worldwide_record_is_read_only_for_non_admins(env, role):
    """Review finding 3: reading a worldwide record does not grant deduplicate or integrity re-hashing."""
    client, user, record, _, count_quality = env
    record_id, evidence_id, _ = record("ww-write")
    _, headers = user(role)
    before = count_quality()
    assert client.post(f"/api/v1/records/{record_id}/deduplicate", headers=headers).status_code == 403
    assert count_quality() == before
    assert client.get(f"/api/v1/evidence/{evidence_id}/integrity", headers=headers).status_code == 403
    _, admin = user(Role.ADMIN)
    assert client.post(f"/api/v1/records/{record_id}/deduplicate", headers=admin).status_code == 200
    assert client.get(f"/api/v1/evidence/{evidence_id}/integrity", headers=admin).status_code == 200
