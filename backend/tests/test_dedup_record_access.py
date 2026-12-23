"""POST /records/{id}/deduplicate checks record access first (#132) and succeeds for permitted callers."""
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.core.security import decode_access_token
from backend.app.db.database import Base, get_db
from backend.app.db.models import (AuditLog, CanonicalRecord, CollectionJob, DuplicateCluster, RawObject,
                                   RecordQuality, Role, Source, User, Watchlist)
from backend.app.main import app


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

    def private_record(owner_id):
        """A record on owner_id's watchlist, not yet deduplicated."""
        with Session(engine) as db:
            source = Source(name="S", source_class="NEWS", adapter_name="rss")
            watchlist = Watchlist(name="W", created_by=owner_id)
            db.add_all([source, watchlist]); db.flush()
            job = CollectionJob(source_id=source.id, fingerprint=uuid.uuid4().hex * 2, query="", language="")
            db.add(job); db.flush()
            db.add(RawObject(evidence_id="EV-1", job_id=job.id, source_id=source.id, watchlist_id=watchlist.id,
                             source_url="https://example.org/a", final_url="https://example.org/a", adapter_type="RSS",
                             object_uri="file:///x/1", sha256="a" * 64, content_type="text/xml", content_length=1,
                             http_status=200, collector_version="t"))
            db.add(CanonicalRecord(record_id="rec-1", evidence_id="EV-1", source_id=source.id, watchlist_id=watchlist.id,
                                   record_type="feed_item", title="Title", plain_text="Body",
                                   canonical_url="https://example.org/1", sha256="b" * 64))
            db.commit()
        return "rec-1"

    def counts():
        with Session(engine) as db:
            return tuple(db.scalar(select(func.count()).select_from(model))
                         for model in (RecordQuality, DuplicateCluster, AuditLog))

    yield client, user, private_record, counts
    app.dependency_overrides.pop(get_db, None)


def test_other_analyst_gets_404_and_nothing_is_processed(env):
    client, user, private_record, counts = env
    owner, _ = user(Role.ANALYST)
    record_id = private_record(owner)
    _, intruder = user(Role.ANALYST)
    before = counts()
    response = client.post(f"/api/v1/records/{record_id}/deduplicate", headers=intruder)
    assert response.status_code == 404
    assert "cluster" not in response.text
    assert counts() == before


@pytest.mark.parametrize("who", ["owner", "admin"])
def test_owner_and_admin_get_200(env, who):
    client, user, private_record, _ = env
    owner, owner_headers = user(Role.ANALYST)
    record_id = private_record(owner)
    headers = owner_headers if who == "owner" else user(Role.ADMIN)[1]
    response = client.post(f"/api/v1/records/{record_id}/deduplicate", headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["duplicate_relationship"] == "ORIGINAL"


def test_unknown_record_is_404(env):
    client, user, _, _ = env
    _, headers = user(Role.ANALYST)
    assert client.post("/api/v1/records/nope/deduplicate", headers=headers).status_code == 404
