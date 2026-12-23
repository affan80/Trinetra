"""Spike-only endpoints (#32): env-gated CORS, evidence page and report sink."""

import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.api.contract import install_contract
from backend.app.core.security import create_access_token, hash_password
from backend.app.db.database import Base, get_db
from backend.app.db.models import CanonicalRecord, QualityStatus, RecordQuality, Role, Source, User, Watchlist
from backend.app.main import app as real_app
from backend.app.spike import install_spike

ALLOWED = ["tauri://localhost", "http://tauri.localhost", "trinetra-app://localhost",
           "http://trinetra-app.localhost", "app://trinetra"]


def preflight(client, origin, path="/api/v1/spike/evidence-records"):
    return client.options(path, headers={
        "Origin": origin, "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "authorization,content-type"})


@pytest.fixture
def engine(monkeypatch):
    monkeypatch.setenv("TRINETRA_AUTO_SEED", "false")
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(eng)
    return eng


def make_app(engine):
    app = FastAPI()
    install_contract(app)

    def test_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = test_db
    install_spike(app)
    return app


def seed(engine, owner_count, other_count):
    with Session(engine) as db:
        owner = User(email="o@example.com", password_hash=hash_password("pw-123456789"), role=Role.ANALYST)
        other = User(email="x@example.com", password_hash=hash_password("pw-123456789"), role=Role.ANALYST)
        source = Source(name="Feed", source_class="NEWS", adapter_name="rss")
        db.add_all([owner, other, source])
        db.flush()
        mine = Watchlist(name="mine", created_by=owner.id)
        theirs = Watchlist(name="theirs", created_by=other.id)
        db.add_all([mine, theirs])
        db.flush()
        base = datetime(2026, 1, 1, tzinfo=timezone.utc)
        for wl, n, tag in ((mine, owner_count, "mine"), (theirs, other_count, "theirs")):
            for i in range(n):
                rid = f"{tag}-{i:04d}"
                db.add(CanonicalRecord(record_id=rid, evidence_id=f"ev-{rid}", source_id=source.id,
                                       watchlist_id=wl.id, record_type="ARTICLE", title=rid,
                                       canonical_url="https://example.com/" + rid,
                                       published_at=base + timedelta(seconds=i)))
                db.add(RecordQuality(record_id=rid, status=QualityStatus.VALID, quality_score=0.9, quality_version="v1"))
        db.commit()
        return owner.id


def token(owner_id):
    return create_access_token(str(owner_id), "ANALYST")


def test_flag_off_routes_absent_and_no_cors(monkeypatch):
    monkeypatch.delenv("TRINETRA_SPIKE", raising=False)
    client = TestClient(real_app)
    assert client.get("/api/v1/spike/evidence-records").status_code == 404
    assert client.post("/api/v1/spike/report", json={}).status_code == 404
    res = preflight(client, "tauri://localhost", "/api/v1/meta")
    assert "access-control-allow-origin" not in res.headers


@pytest.mark.parametrize("origin", ALLOWED)
def test_flag_on_allows_shell_origins(engine, origin):
    res = preflight(TestClient(make_app(engine)), origin)
    assert res.status_code == 200
    assert res.headers["access-control-allow-origin"] == origin
    assert "access-control-allow-credentials" not in res.headers


def test_flag_on_refuses_other_origins(engine):
    res = preflight(TestClient(make_app(engine)), "https://evil.example")
    assert "access-control-allow-origin" not in res.headers


def test_dev_origin_only_with_dev_flag(engine, monkeypatch):
    monkeypatch.delenv("TRINETRA_SPIKE_DEV", raising=False)
    res = preflight(TestClient(make_app(engine)), "http://localhost:3000")
    assert "access-control-allow-origin" not in res.headers
    monkeypatch.setenv("TRINETRA_SPIKE_DEV", "true")
    res = preflight(TestClient(make_app(engine)), "http://localhost:3000")
    assert res.headers["access-control-allow-origin"] == "http://localhost:3000"


def test_evidence_records_require_auth_and_bounded_limit(engine):
    owner_id = seed(engine, 1, 0)
    client = TestClient(make_app(engine))
    assert client.get("/api/v1/spike/evidence-records").status_code == 401
    h = {"Authorization": f"Bearer {token(owner_id)}"}
    assert client.get("/api/v1/spike/evidence-records?limit=101", headers=h).status_code == 422
    assert client.get("/api/v1/spike/evidence-records?limit=0", headers=h).status_code == 422


def test_evidence_records_page_is_private_and_counted(engine):
    owner_id = seed(engine, 1000, 25)
    client = TestClient(make_app(engine))
    h = {"Authorization": f"Bearer {token(owner_id)}"}
    res = client.get("/api/v1/spike/evidence-records?limit=100&offset=900", headers=h)
    assert res.status_code == 200
    assert res.headers["X-Total-Count"] == "1000"
    rows = res.json()
    assert len(rows) == 100
    assert all(r["id"].startswith("mine-") for r in rows)
    assert {"id", "evidence_id", "title", "type", "source", "watchlist_id", "timestamp",
            "quality_score", "quality_status", "demo", "url"} <= rows[0].keys()
    first = client.get("/api/v1/spike/evidence-records?limit=100&offset=0", headers=h).json()
    assert {r["id"] for r in first}.isdisjoint(r["id"] for r in rows)


def test_report_rejects_oversize_body(engine, tmp_path, monkeypatch):
    monkeypatch.setenv("SPIKE_REPORT_PATH", str(tmp_path / "r.jsonl"))
    client = TestClient(make_app(engine))
    body = json.dumps({"kind": "perf", "run_id": "r1", "payload": {"pad": "x" * 65 * 1024}})
    res = client.post("/api/v1/spike/report", content=body, headers={"Content-Type": "application/json"})
    assert res.status_code == 413
    assert not (tmp_path / "r.jsonl").exists()


def test_report_appends_json_line(engine, tmp_path, monkeypatch):
    path = tmp_path / "r.jsonl"
    monkeypatch.setenv("SPIKE_REPORT_PATH", str(path))
    client = TestClient(make_app(engine))
    for kind in ("perf", "probe"):
        res = client.post("/api/v1/spike/report", json={"kind": kind, "run_id": "r1", "payload": {"a": 1}})
        assert res.status_code == 204
    lines = path.read_text().splitlines()
    assert len(lines) == 2
    first = json.loads(lines[0])
    assert first["kind"] == "perf" and first["run_id"] == "r1" and first["payload"] == {"a": 1}
    assert isinstance(first["received_at_ms"], int)


def test_report_validates_kind(engine, tmp_path, monkeypatch):
    monkeypatch.setenv("SPIKE_REPORT_PATH", str(tmp_path / "r.jsonl"))
    client = TestClient(make_app(engine))
    assert client.post("/api/v1/spike/report", json={"kind": "bogus", "run_id": "r", "payload": {}}).status_code == 422


def test_report_without_sink_is_unavailable(engine, monkeypatch):
    monkeypatch.delenv("SPIKE_REPORT_PATH", raising=False)
    client = TestClient(make_app(engine))
    res = client.post("/api/v1/spike/report", json={"kind": "perf", "run_id": "r", "payload": {}})
    assert res.status_code == 503


@pytest.mark.parametrize("content_type", ["text/plain", "application/x-www-form-urlencoded", "multipart/form-data; boundary=x", None])
def test_report_requires_json_content_type(engine, tmp_path, monkeypatch, content_type):
    """A cross-site POST with a CORS-simple content type must not reach the sink (#121 item 1)."""
    path = tmp_path / "r.jsonl"
    monkeypatch.setenv("SPIKE_REPORT_PATH", str(path))
    client = TestClient(make_app(engine))
    body = json.dumps({"kind": "perf", "run_id": "forged", "payload": {}})
    headers = {"Content-Type": content_type} if content_type else {}
    res = client.post("/api/v1/spike/report", content=body, headers=headers)
    assert res.status_code == 415
    assert not path.exists()


def test_report_accepts_json_with_charset(engine, tmp_path, monkeypatch):
    path = tmp_path / "r.jsonl"
    monkeypatch.setenv("SPIKE_REPORT_PATH", str(path))
    client = TestClient(make_app(engine))
    body = json.dumps({"kind": "perf", "run_id": "r1", "payload": {}})
    res = client.post("/api/v1/spike/report", content=body, headers={"Content-Type": "application/json; charset=utf-8"})
    assert res.status_code == 204
    assert len(path.read_text().splitlines()) == 1
