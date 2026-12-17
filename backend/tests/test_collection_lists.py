"""#117: /collection-jobs and /collection-plans filter access in SQL before LIMIT, with a bounded query count."""
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app import main
from backend.app.core.security import decode_access_token
from backend.app.db.database import Base, get_db
from backend.app.db.models import (CollectionJob, CollectionPlan, MonitoringProfile, Role, Source, User, Watchlist,
                                   WatchlistStatus)

T0 = datetime(2026, 12, 1, tzinfo=timezone.utc)


@pytest.fixture
def env():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    statements = []
    event.listen(engine, "before_cursor_execute", lambda *args: statements.append(args[2]))

    def test_db():
        with Session(engine) as db:
            yield db

    main.app.dependency_overrides[get_db] = test_db
    client = TestClient(main.app)

    def user(role=Role.ANALYST):
        token = client.post("/api/v1/auth/register", json={"email": f"{uuid.uuid4().hex[:8]}@example.com",
                                                           "password": "test-password-123"}).json()["access_token"]
        user_id = uuid.UUID(decode_access_token(token)["sub"])
        with Session(engine) as db:
            db.execute(User.__table__.update().where(User.id == user_id).values(role=role)); db.commit()
        return user_id, {"Authorization": f"Bearer {token}"}

    with Session(engine) as db:
        source = Source(name="Feed", source_class="NEWS", adapter_name="rss")
        db.add(source); db.commit()
        source_id = source.id

    def plan(owner, *, archived=False, created=T0):
        with Session(engine) as db:
            watchlist = Watchlist(name="W", created_by=owner,
                                  status=WatchlistStatus.ARCHIVED if archived else WatchlistStatus.ACTIVE)
            db.add(watchlist); db.flush()
            profile = MonitoringProfile(watchlist_id=watchlist.id, version=1, status="ACTIVE", payload={})
            db.add(profile); db.flush()
            row = CollectionPlan(profile_id=profile.id, source_id=source_id, created_by=owner, created_at=created)
            db.add(row); db.commit()
            return row.id, profile.id

    def job(plan_ids=(None, None), created=T0):
        with Session(engine) as db:
            row = CollectionJob(plan_id=plan_ids[0], profile_id=plan_ids[1], source_id=source_id,
                                fingerprint=uuid.uuid4().hex * 2, query="q", language="en", created_at=created)
            db.add(row); db.commit()
            return str(row.id)

    def count_statements(fn):
        statements.clear()
        result = fn()
        return result, len(statements)

    yield client, user, plan, job, count_statements
    main.app.dependency_overrides.pop(get_db, None)


def test_owned_job_visible_behind_150_newer_planless_jobs(env):
    client, user, plan, job, _ = env
    analyst, headers = user()
    mine = job(plan(analyst), created=T0)
    for n in range(150):
        job(created=T0 + timedelta(minutes=n + 1))
    ids = [row["id"] for row in client.get("/api/v1/collection-jobs", headers=headers).json()]
    assert ids == [mine]


def test_admin_sees_planless_jobs_newest_first_capped(env):
    client, user, plan, job, _ = env
    _, headers = user(Role.ADMIN)
    newest = [job(created=T0 + timedelta(minutes=n)) for n in range(105)][-1]
    rows = client.get("/api/v1/collection-jobs", headers=headers).json()
    assert len(rows) == 100 and rows[0]["id"] == newest


def test_archived_and_foreign_jobs_hidden(env):
    client, user, plan, job, _ = env
    analyst, headers = user()
    other, _ = user()
    job(plan(analyst, archived=True))
    job(plan(other))
    assert client.get("/api/v1/collection-jobs", headers=headers).json() == []


def test_owned_plan_visible_behind_120_foreign_plans(env):
    client, user, plan, job, _ = env
    analyst, headers = user()
    other, _ = user()
    mine, _ = plan(analyst, created=T0)
    for n in range(120):
        plan(other, created=T0 + timedelta(minutes=n + 1))
    ids = [row["id"] for row in client.get("/api/v1/collection-plans", headers=headers).json()]
    assert ids == [str(mine)]


def test_job_list_query_count_is_constant(env):
    client, user, plan, job, count = env
    analyst, headers = user()
    owned = plan(analyst)
    for _ in range(40):
        job(owned)
    response, statements = count(lambda: client.get("/api/v1/collection-jobs", headers=headers))
    assert len(response.json()) == 40
    assert statements <= 4, statements


def test_plan_list_query_count_is_constant(env):
    client, user, plan, job, count = env
    analyst, headers = user()
    for _ in range(30):
        plan(analyst)
    response, statements = count(lambda: client.get("/api/v1/collection-plans", headers=headers))
    assert len(response.json()) == 30
    assert statements <= 4, statements
