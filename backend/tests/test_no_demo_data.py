"""No demo data in product paths unless TRINETRA_DEMO_SEED=true (live news map spec, 'No demo data by default')."""

import asyncio
import uuid

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app import main as main_module
from backend.app.db.database import Base
from backend.app.db.models import (
    CanonicalRecord, CollectionJob, CollectionPlan, MonitoringProfile, RawObject,
    Role, Source, User, Watchlist,
)
from backend.app.services.overview import build_incident, build_lineage, build_overview


@pytest.fixture
def engine():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return engine


@pytest.fixture(autouse=True)
def _no_seed_flags(monkeypatch):
    for name in ("TESTING", "TRINETRA_DEMO_SEED", "TRINETRA_AUTO_SEED"):
        monkeypatch.delenv(name, raising=False)


def _run_lifespan(engine, monkeypatch):
    monkeypatch.setattr(main_module, "engine", engine)
    monkeypatch.setattr(main_module, "SessionLocal", sessionmaker(bind=engine))

    async def go():
        async with main_module.lifespan(main_module.app):
            pass

    asyncio.run(go())


def _count(db, model):
    return db.scalar(select(func.count()).select_from(model))


def _user(db, role=Role.ANALYST):
    user = User(id=uuid.uuid4(), email=f"{uuid.uuid4().hex[:8]}@example.com", password_hash="x", role=role)
    db.add(user)
    db.commit()
    return user


def _record(db, user, object_uri, record_id):
    source = Source(name=f"Feed {record_id}", source_class="NEWS", adapter_name="rss")
    watchlist = Watchlist(name="Region", objective="Observe", created_by=user.id)
    db.add_all([source, watchlist])
    db.flush()
    profile = MonitoringProfile(watchlist_id=watchlist.id, version=1, status="ACTIVE", payload={})
    db.add(profile)
    db.flush()
    plan = CollectionPlan(profile_id=profile.id, source_id=source.id, created_by=user.id)
    db.add(plan)
    db.flush()
    job = CollectionJob(plan_id=plan.id, profile_id=profile.id, source_id=source.id,
                        fingerprint=uuid.uuid4().hex * 2, query="q", language="en", status="QUEUED")
    db.add(job)
    db.flush()
    raw = RawObject(evidence_id=f"raw-{record_id}", job_id=job.id, source_id=source.id, watchlist_id=watchlist.id,
                    source_url="https://example.com/a", final_url="https://example.com/a", adapter_type="rss",
                    object_uri=object_uri, sha256=uuid.uuid4().hex * 2, content_type="text/html",
                    content_length=10, http_status=200, collector_version="v1")
    db.add(raw)
    db.flush()
    db.add(CanonicalRecord(record_id=record_id, evidence_id=raw.evidence_id, source_id=source.id,
                           watchlist_id=watchlist.id, record_type="text", title=f"Title {record_id}",
                           canonical_url="https://example.com/a"))
    db.commit()
    return watchlist


def test_demo_seed_disabled_by_default():
    from backend.app.db.seed import demo_seed_enabled
    assert demo_seed_enabled() is False


def test_startup_does_not_seed_by_default(engine, monkeypatch):
    _run_lifespan(engine, monkeypatch)
    with Session(engine) as db:
        assert _count(db, Source) == 0
        assert _count(db, CanonicalRecord) == 0
        assert _count(db, Watchlist) == 0


def test_startup_does_not_touch_existing_watchlists(engine, monkeypatch):
    with Session(engine) as db:
        user = _user(db)
        db.add(Watchlist(name="Real watchlist", objective="Real", created_by=user.id))
        db.commit()
    _run_lifespan(engine, monkeypatch)
    with Session(engine) as db:
        assert _count(db, CanonicalRecord) == 0
        assert _count(db, RawObject) == 0


def test_startup_seeds_when_opted_in(engine, monkeypatch):
    monkeypatch.setenv("TRINETRA_DEMO_SEED", "true")
    _run_lifespan(engine, monkeypatch)
    with Session(engine) as db:
        assert _count(db, Source) >= 1


def test_overview_does_not_create_watchlist_for_new_user(engine):
    with Session(engine) as db:
        user = _user(db)
        build_overview(db, user)
        assert _count(db, Watchlist) == 0
        assert _count(db, CanonicalRecord) == 0


def test_demo_records_hidden_from_overview(engine):
    with Session(engine) as db:
        user = _user(db)
        _record(db, user, "test://x", "rec-demo")
        _record(db, user, "file:///store/real", "rec-real")
        overview = build_overview(db, user)
        ids = [r["id"] for r in overview["records"]]
        assert ids == ["rec-real"]
        assert overview["metrics"]["canonical_records"] == 1
        assert overview["metrics"]["raw_evidence"] == 1
        assert db.scalar(select(CanonicalRecord).where(CanonicalRecord.record_id == "rec-demo")) is not None


def test_demo_records_hidden_from_incident_and_lineage(engine):
    with Session(engine) as db:
        user = _user(db)
        watchlist = _record(db, user, "test://x", "rec-demo")
        assert build_incident(db, watchlist)["records"] == []
        assert build_lineage(db, "rec-demo", user) is None


def test_demo_records_visible_when_opted_in(engine, monkeypatch):
    monkeypatch.setenv("TRINETRA_DEMO_SEED", "true")
    with Session(engine) as db:
        user = _user(db)
        _record(db, user, "test://x", "rec-demo")
        records = build_overview(db, user)["records"]
        demo = [r for r in records if r["id"] == "rec-demo"]
        assert demo and demo[0]["demo"] is True and demo[0]["url"] is None


def test_overview_api_writes_nothing_for_new_user(engine):
    """Integration: through the HTTP API, a first GET /overview by a new analyst creates no watchlist or evidence."""
    from fastapi.testclient import TestClient
    from backend.app.db.database import get_db

    def test_db():
        with Session(engine) as db:
            yield db

    main_module.app.dependency_overrides[get_db] = test_db
    try:
        client = TestClient(main_module.app)
        token = client.post("/api/v1/auth/register",
                            json={"email": "fresh-analyst@example.com", "password": "test-password-123"}).json()["access_token"]
        response = client.get("/api/v1/overview", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 200
        body = response.json()
        assert body["watchlists"] == [] and body["records"] == []
        with Session(engine) as db:
            assert _count(db, Watchlist) == 0
            assert _count(db, RawObject) == 0
    finally:
        main_module.app.dependency_overrides.pop(get_db, None)
