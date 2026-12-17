"""#118: overview and incident cost a bounded number of queries; incident records are capped with a total."""
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.core.security import decode_access_token
from backend.app.db.database import Base, get_db
from backend.app.db.models import (CanonicalRecord, CollectionJob, CollectionProvenance, DuplicateCluster,
                                   DuplicateClusterMember, Location, RawObject, Source, Watchlist, WatchlistLocation)
from backend.app.main import app
from backend.app.services import overview
from backend.app.services.object_store import sha256

T0 = datetime(2026, 12, 1, tzinfo=timezone.utc)


@pytest.fixture
def env(monkeypatch):
    monkeypatch.delenv("TRINETRA_DEMO_SEED", raising=False)
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    statements = []
    event.listen(engine, "before_cursor_execute", lambda *args: statements.append(args[2]))

    def test_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = test_db
    client = TestClient(app)
    token = client.post("/api/v1/auth/register", json={"email": f"{uuid.uuid4().hex[:8]}@example.com",
                                                       "password": "test-password-123"}).json()["access_token"]
    owner = uuid.UUID(decode_access_token(token)["sub"])
    with Session(engine) as db:
        source = Source(name="Feed", source_class="NEWS", adapter_name="rss")
        watchlist = Watchlist(name="Region", objective="Observe", created_by=owner)
        db.add_all([source, watchlist]); db.flush()
        for n in range(3):
            location = Location(name=f"Site {n}", latitude=10.0 + n, longitude=20.0, location_type="REGION")
            db.add(location); db.flush()
            db.add(WatchlistLocation(watchlist_id=watchlist.id, location_id=location.id))
        job = CollectionJob(source_id=source.id, fingerprint="f" * 64, query="q", language="en")
        db.add(job); db.commit()
        ids = {"source": source.id, "watchlist": watchlist.id, "job": job.id}

    def seed(count, start=0):
        with Session(engine) as db:
            for n in range(start, start + count):
                evidence = f"EV-{n:05d}"
                raw = RawObject(evidence_id=evidence, job_id=ids["job"], source_id=ids["source"],
                                watchlist_id=ids["watchlist"], source_url=f"https://example.org/{n}",
                                final_url=f"https://example.org/{n}", adapter_type="RSS", object_uri=f"file:///x/{n}",
                                sha256=sha256(evidence.encode()), content_type="text/html", content_length=1,
                                http_status=200, collector_version="t", retrieved_at=T0 + timedelta(minutes=n))
                db.add(raw); db.flush()
                db.add(CollectionProvenance(raw_object_id=raw.id, job_id=ids["job"], source_id=ids["source"],
                                            collector_id="c", collector_version="t", collection_method="RSS",
                                            requested_url=f"https://example.org/{n}", final_url=f"https://example.org/{n}",
                                            redirect_chain=[], observed_at=T0, adapter_type="RSS"))
                db.add(CanonicalRecord(record_id=f"rec-{n:05d}", evidence_id=evidence, source_id=ids["source"],
                                       watchlist_id=ids["watchlist"], record_type="text", title=f"Report {n}",
                                       canonical_url=f"https://example.org/{n}", created_at=T0 + timedelta(minutes=n)))
            db.flush()
            cluster = DuplicateCluster(cluster_type="EXACT_TEXT", representative_record_id=f"rec-{start:05d}", member_count=count)
            db.add(cluster); db.flush()
            db.add_all([DuplicateClusterMember(cluster_id=cluster.id, record_id=f"rec-{n:05d}", relationship_type="DUPLICATE",
                                               similarity_score=0.5, detection_method="t", decision_version="t")
                        for n in range(start, start + count)])
            db.commit()

    def get(path):
        statements.clear()
        response = client.get(path, headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 200, response.text
        return response.json(), len(statements)

    yield seed, get, ids
    app.dependency_overrides.pop(get_db, None)


def test_incident_query_count_does_not_grow_with_records(env):
    seed, get, ids = env
    seed(5)
    _, few = get(f"/api/v1/incidents/{ids['watchlist']}")
    seed(55, start=5)
    body, many = get(f"/api/v1/incidents/{ids['watchlist']}")
    assert len(body["records"]) == 60
    assert many == few, (few, many)


def test_overview_query_count_does_not_grow_with_records(env):
    seed, get, _ = env
    seed(5)
    _, few = get("/api/v1/overview")
    seed(55, start=5)
    body, many = get("/api/v1/overview")
    assert len(body["records"]) == 40
    assert many == few, (few, many)


def test_incident_records_capped_newest_first_with_total(env):
    seed, get, ids = env
    seed(205)
    body, _ = get(f"/api/v1/incidents/{ids['watchlist']}")
    assert len(body["records"]) == overview.INCIDENT_RECORD_LIMIT == 200
    assert body["records_total"] == 205
    assert body["records"][0]["id"] == "rec-00204" and body["records"][-1]["id"] == "rec-00005"


def test_batched_provenance_and_clusters_belong_to_their_record(env):
    seed, get, ids = env
    seed(3)
    body, _ = get(f"/api/v1/incidents/{ids['watchlist']}")
    assert body["records_total"] == 3 and len(body["locations"]) == 3
    for record in body["records"]:
        n = int(record["id"].split("-")[1])
        assert record["raw"]["id"] == f"EV-{n:05d}"
        assert record["raw"]["provenance"]["requested_url"] == f"https://example.org/{n}"
        assert [c["relationship"] for c in record["clusters"]] == ["DUPLICATE"]
