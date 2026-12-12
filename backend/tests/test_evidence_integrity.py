"""Integrity verification and the evidence read API (issue #45)."""
import uuid
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.core.security import decode_access_token
from backend.app.db.database import Base, get_db
from backend.app.db.models import CollectionJob, RawObject, Source, Watchlist
from backend.app.main import app, get_object_store
from backend.app.services.evidence_service import derive, preserve
from backend.app.services.object_store import ObjectStore
from scripts.verify_evidence import exit_code, verify_all

BODY = b"collected public report"


def collect(db, store, name, watchlist_id=None, body=BODY):
    source = Source(name=name, source_class="NEWS", adapter_name="rss")
    db.add(source)
    db.flush()
    job = CollectionJob(plan_id=uuid.uuid4(), profile_id=uuid.uuid4(), source_id=source.id,
                        fingerprint=uuid.uuid4().hex, query="q", language="en")
    db.add(job)
    db.flush()
    saved = preserve(db, job, source, {
        "body": body, "requested_url": f"https://{name}.example/feed", "final_url": f"https://{name}.example/feed",
        "content_type": "text/plain", "status_code": 200, "headers": {}, "redirect_chain": [],
        "checkpoint_before": {}, "checkpoint_after": {},
    }, object_store=store)
    raw = db.scalar(select(RawObject).where(RawObject.evidence_id == saved["evidence_id"]))
    if watchlist_id:  # preserve() takes the watchlist from the job's profile; these tests set it directly
        db.execute(RawObject.__table__.update().where(RawObject.id == raw.id).values(watchlist_id=watchlist_id))
        db.commit()
        db.refresh(raw)
    return raw


@pytest.fixture
def engine():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return engine


@pytest.fixture
def store(tmp_path):
    return ObjectStore(str(tmp_path))


def tamper(store, raw):
    path = store.root / raw.sha256[:2] / raw.sha256
    path.write_bytes(b"tampered")
    return path


# --- verification service / operator script ----------------------------------------------------

def test_verify_all_reports_ok_mismatch_and_missing(engine, store):
    with Session(engine) as db:
        ok = collect(db, store, "a", body=b"one")
        bad = collect(db, store, "b", body=b"two")
        gone = collect(db, store, "c", body=b"three")
        artefact = derive(db, ok, b"parsed", kind="PARSED_TEXT", processor="p", processor_version="1",
                          content_type="text/plain", object_store=store)
        tamper(store, bad)
        (store.root / gone.sha256[:2] / gone.sha256).unlink()
        report = verify_all(db, store)
    assert report["checked"] == 4
    assert report["ok"] == 2
    assert report["mismatch"] == [bad.evidence_id]
    assert report["missing"] == [gone.evidence_id]
    assert artefact.artefact_id not in report["mismatch"] + report["missing"]
    assert exit_code(report) == 1


def test_clean_store_exits_zero(engine, store):
    with Session(engine) as db:
        collect(db, store, "a")
        report = verify_all(db, store)
    assert report == {"checked": 1, "ok": 1, "mismatch": [], "missing": [], "unreadable": []}
    assert exit_code(report) == 0


def test_objects_from_another_backend_are_reported_unreadable(engine, store, tmp_path):
    with Session(engine) as db:
        raw = collect(db, ObjectStore(str(tmp_path / "other-volume")), "a")
        report = verify_all(db, store)
    assert report["unreadable"] == [raw.evidence_id]
    assert exit_code(report) == 1


# --- API ---------------------------------------------------------------------------------------

@pytest.fixture
def client(engine, store):
    def test_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = test_db
    app.dependency_overrides[get_object_store] = lambda: store
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


def register(client, name):
    token = client.post("/api/v1/auth/register", json={"email": f"{name}-{uuid.uuid4().hex[:6]}@example.com",
                                                        "password": "test-password-123"}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}, UUID(decode_access_token(token)["sub"])


def test_evidence_lineage_api_respects_watchlist_ownership(client, engine, store):
    owner, owner_id = register(client, "owner")
    other, other_id = register(client, "other")
    with Session(engine) as db:
        mine = Watchlist(name="Mine", created_by=owner_id)
        theirs = Watchlist(name="Theirs", created_by=other_id)
        db.add_all([mine, theirs])
        db.commit()
        raw = collect(db, store, "a", watchlist_id=mine.id)
        hidden = collect(db, store, "b", watchlist_id=theirs.id)  # same bytes, other user's source
        derive(db, raw, b"parsed", kind="PARSED_TEXT", processor="p", processor_version="1",
               content_type="text/plain", object_store=store)
        evidence_id, hidden_source = raw.evidence_id, str(hidden.source_id)

    response = client.get(f"/api/v1/evidence/{evidence_id}", headers=owner)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["evidence"]["evidence_id"] == evidence_id
    assert "object_uri" not in body["evidence"]
    assert [p["evidence_id"] for p in body["provenance"]] == [evidence_id]
    assert hidden_source not in response.text
    assert [d["kind"] for d in body["derivatives"]] == ["PARSED_TEXT"]
    assert client.get(f"/api/v1/evidence/{evidence_id}", headers=other).status_code == 404
    assert client.get("/api/v1/evidence/EV-DOESNOTEXIST", headers=owner).status_code == 404


def test_evidence_without_watchlist_is_admin_only(client, engine, store):
    analyst, _ = register(client, "analyst")
    with Session(engine) as db:
        evidence_id = collect(db, store, "a").evidence_id
    assert client.get(f"/api/v1/evidence/{evidence_id}", headers=analyst).status_code == 404
    assert client.get(f"/api/v1/evidence/{evidence_id}/integrity", headers=analyst).status_code == 404


def test_integrity_api_detects_tampering(client, engine, store):
    owner, owner_id = register(client, "owner")
    with Session(engine) as db:
        watchlist = Watchlist(name="Mine", created_by=owner_id)
        db.add(watchlist)
        db.commit()
        raw = collect(db, store, "a", watchlist_id=watchlist.id)
        artefact = derive(db, raw, b"parsed", kind="PARSED_TEXT", processor="p", processor_version="1",
                          content_type="text/plain", object_store=store)
        evidence_id, artefact_id = raw.evidence_id, artefact.artefact_id
        clean = client.get(f"/api/v1/evidence/{evidence_id}/integrity", headers=owner)
        tamper(store, raw)
    assert clean.status_code == 200, clean.text
    assert clean.json() == {"evidence_id": evidence_id, "status": "ok",
                            "derivatives": [{"artefact_id": artefact_id, "status": "ok"}]}
    assert client.get(f"/api/v1/evidence/{evidence_id}/integrity", headers=owner).json()["status"] == "mismatch"
