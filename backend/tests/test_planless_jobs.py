"""Plan-less collection jobs (worldwide sources, live news map Task 2): the model accepts them and the job API
handles them without crashing or leaking them to non-admins."""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app import main
from backend.app.core.security import decode_access_token
from backend.app.db.database import Base, get_db
from backend.app.db.models import CollectionJob, Role, Source, User


@pytest.fixture
def engine():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return engine


def _worldwide_job(db):
    source = Source(name="Worldwide feed", source_class="NEWS", adapter_name="rss", scope="WORLDWIDE",
                    registry_id="example-world")
    db.add(source)
    db.flush()
    job = CollectionJob(plan_id=None, profile_id=None, source_id=source.id, fingerprint=uuid.uuid4().hex * 2,
                        query="", language="", status="SUCCEEDED", payload={"scope": "WORLDWIDE"})
    db.add(job)
    db.commit()
    return source.id, job.id


def test_source_defaults(engine):
    with Session(engine) as db:
        source = Source(name="Plain", source_class="NEWS", adapter_name="rss")
        db.add(source)
        db.commit()
        assert (source.scope, source.registry_id, source.poll_interval_s, source.next_poll_at,
                source.consecutive_failures) == ("WATCHLIST", None, 600, None, 0)


def test_job_without_plan(engine):
    with Session(engine) as db:
        _, job_id = _worldwide_job(db)
        stored = db.scalar(select(CollectionJob).where(CollectionJob.id == job_id))
        assert stored.plan_id is None and stored.profile_id is None


@pytest.fixture
def api(engine):
    def test_db():
        with Session(engine) as db:
            yield db

    main.app.dependency_overrides[get_db] = test_db
    client = TestClient(main.app)

    def token(email, role):
        value = client.post("/api/v1/auth/register", json={"email": email, "password": "test-password-123"}).json()["access_token"]
        with Session(engine) as db:
            db.execute(User.__table__.update().where(User.id == uuid.UUID(decode_access_token(value)["sub"])).values(role=role))
            db.commit()
        return {"Authorization": f"Bearer {value}"}

    yield client, token
    main.app.dependency_overrides.pop(get_db, None)


def test_admin_lists_planless_job_with_null_plan(engine, api):
    client, token = api
    with Session(engine) as db:
        _, job_id = _worldwide_job(db)
    response = client.get("/api/v1/collection-jobs", headers=token("admin-jobs@example.com", Role.ADMIN))
    assert response.status_code == 200
    row = next(r for r in response.json() if r["id"] == str(job_id))
    assert row["plan_id"] is None


def test_analyst_does_not_see_planless_job(engine, api):
    client, token = api
    with Session(engine) as db:
        _worldwide_job(db)
    response = client.get("/api/v1/collection-jobs", headers=token("analyst-jobs@example.com", Role.ANALYST))
    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.parametrize("action", ["dispatch", "collect/rss"])
def test_analyst_cannot_act_on_planless_job(engine, api, action):
    client, token = api
    with Session(engine) as db:
        _, job_id = _worldwide_job(db)
    response = client.post(f"/api/v1/collection-jobs/{job_id}/{action}", headers=token(f"a-{action[:4]}@example.com", Role.ANALYST))
    assert response.status_code == 404
