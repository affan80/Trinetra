"""Hazard layers end to end (#96): the worker polls USGS, GDACS and EONET into records with EXACT pins on the news
map, FIRMS only when FIRMS_MAP_KEY is set, and FIRMS detections are stored with their evidence and served by
GET /api/v1/hazards/fires."""
import csv
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.core.security import create_access_token
from backend.app.db.database import Base, get_db
from backend.app.db.models import (CanonicalRecord, CollectionJob, FireDetection, RawObject, RecordPlacement, Role,
                                   Source, User)
from backend.app.geo.gazetteer import Gazetteer
from backend.app.main import app
from backend.app.security.http_client import FetchResult
from backend.app.services.news_map import news_map
from backend.app.services.object_store import ObjectStore
from backend.app.workers.worldwide import due_sources, poll_source

ROOT = Path(__file__).resolve().parents[2]
FIX = ROOT / "tests" / "fixtures" / "hazards"
NOW = datetime(2026, 12, 23, 7, 0, tzinfo=timezone.utc)
KEY = "0123456789abcdef0123456789abcdef"
URLS = {
    "usgs": ("https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/2.5_day.geojson", ["earthquake.usgs.gov"],
             "usgs_2.5_day.geojson", "application/json"),
    "gdacs": ("https://www.gdacs.org/gdacsapi/api/events/geteventlist/EVENTS4APP", ["www.gdacs.org"],
              "gdacs_events4app.json", "application/json"),
    "eonet": ("https://eonet.gsfc.nasa.gov/api/v3/events?status=open&limit=500", ["eonet.gsfc.nasa.gov"],
              "eonet_open.json", "application/rss+xml"),
    "firms": ("https://firms.modaps.eosdis.nasa.gov/api/area/csv/{MAP_KEY}/VIIRS_NOAA20_NRT/world/1",
              ["firms.modaps.eosdis.nasa.gov"], "firms_viirs_noaa20_south_asia_24h.csv", "text/csv"),
}
VIIRS_ROWS = list(csv.DictReader((FIX / "firms_viirs_noaa20_south_asia_24h.csv").read_text().splitlines()))


def fetch(url, allowed_domains, *, headers=None, **_):
    for template, _domains, name, content_type in URLS.values():
        if url == template.replace("{MAP_KEY}", KEY):
            return FetchResult(url, url, 200, content_type, {}, (FIX / name).read_bytes(), [])
    raise AssertionError(f"unexpected fetch {url}")


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.delenv("TRINETRA_DEMO_SEED", raising=False)
    monkeypatch.delenv("FIRMS_MAP_KEY", raising=False)
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        for adapter, (url, domains, _, _) in URLS.items():
            db.add(Source(name=f"{adapter} hazards", source_class="ALERT", adapter_name=adapter, scope="WORLDWIDE",
                          allowed_domains=domains, config={"url": url}))
        db.commit()
    store = ObjectStore(str(tmp_path / "objects"))
    gazetteer = Gazetteer.from_data({"cities": [], "countries": []})
    polls = []

    def poll(adapter):
        polls.append(adapter)
        with Session(engine) as db:
            source = db.scalar(select(Source).where(Source.adapter_name == adapter))
            return poll_source(db, source, now=NOW + timedelta(minutes=10 * len(polls)), fetch=fetch,
                               object_store=store, gazetteer=gazetteer)

    def test_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = test_db
    yield engine, poll
    app.dependency_overrides.pop(get_db, None)


def _user(db, role=Role.VIEWER):
    user = User(email=f"{uuid.uuid4().hex[:8]}@example.com", password_hash="x", role=role)
    db.add(user); db.commit()
    return user


def _headers(user):
    return {"Authorization": f"Bearer {create_access_token(str(user.id), user.role.value)}"}


@pytest.mark.parametrize("adapter, records", [("usgs", 30), ("gdacs", 41), ("eonet", 42)])
def test_alert_poll_makes_records_with_exact_pins(env, adapter, records):
    engine, poll = env
    outcome = poll(adapter)
    assert (outcome.status, outcome.new_records) == ("OK", records), outcome.error
    with Session(engine) as db:
        placements = db.scalars(select(RecordPlacement)).all()
        assert len(placements) == records
        assert {(p.method, p.precision) for p in placements} == {("FEED_COORDINATES", "EXACT")}
    assert poll(adapter).new_records == 0  # the same response again adds nothing


def test_quake_reaches_the_news_map_as_an_exact_pin(env):
    engine, poll = env
    poll("usgs")
    with Session(engine) as db:
        pins = news_map(db, _user(db), since=NOW - timedelta(days=3), bbox=None, source_classes=["ALERT"], limit=100,
                        cursor=None)
    pin = next(item for item in pins["items"] if item["url"] == "https://earthquake.usgs.gov/earthquakes/eventpage/nc75482696")
    assert (pin["latitude"], pin["longitude"]) == (38.2509994506836, -119.423500061035)
    assert (pin["method"], pin["precision"], pin["source_class"]) == ("FEED_COORDINATES", "EXACT", "ALERT")
    assert pin["place_name"] == "17 km W of Bridgeport, CA"


def test_firms_is_not_polled_without_a_key(env, monkeypatch):
    engine, _ = env
    with Session(engine) as db:
        assert "firms" not in {source.adapter_name for source in due_sources(db, NOW)}
        assert {"usgs", "gdacs", "eonet"} <= {source.adapter_name for source in due_sources(db, NOW)}
        assert db.scalar(select(func.count()).select_from(CollectionJob)) == 0
    monkeypatch.setenv("FIRMS_MAP_KEY", KEY)
    with Session(engine) as db:
        assert "firms" in {source.adapter_name for source in due_sources(db, NOW)}


def test_firms_poll_stores_detections_with_their_evidence(env, monkeypatch):
    engine, poll = env
    monkeypatch.setenv("FIRMS_MAP_KEY", KEY)
    outcome = poll("firms")
    assert (outcome.status, outcome.new_records) == ("OK", 0), outcome.error  # detections are not records
    with Session(engine) as db:
        raw = db.scalar(select(RawObject))
        assert KEY not in raw.source_url and KEY not in (raw.final_url or "")
        detections = db.scalars(select(FireDetection)).all()
        assert len(detections) == 150
        assert {d.evidence_id for d in detections} == {raw.evidence_id}
        assert db.scalar(select(func.count()).select_from(CanonicalRecord)) == 0
    assert poll("firms").status == "OK"
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(FireDetection)) == 150  # the same detections again add nothing


def test_old_detections_are_pruned(env, monkeypatch):
    """Retention is measured from the newest detection a poll brings, never from the wall clock."""
    from backend.app.services import fire_detections
    engine, poll = env
    monkeypatch.setenv("FIRMS_MAP_KEY", KEY)
    poll("firms")
    oldest = min(datetime.strptime(f"{r['acq_date']} {r['acq_time']}", "%Y-%m-%d %H%M").replace(tzinfo=timezone.utc)
                 for r in VIIRS_ROWS)
    with Session(engine) as db:
        assert fire_detections.prune(db, newest=oldest + fire_detections.RETENTION) == 0
        assert fire_detections.prune(db, newest=datetime(2027, 1, 30, tzinfo=timezone.utc)) == 150
        assert db.scalar(select(func.count()).select_from(FireDetection)) == 0


@pytest.fixture
def fires(env, monkeypatch):
    engine, poll = env
    monkeypatch.setenv("FIRMS_MAP_KEY", KEY)
    poll("firms")
    return engine


def test_fires_api_lists_detections_newest_first(fires):
    with Session(fires) as db:
        headers = _headers(_user(db))
    response = TestClient(app).get("/api/v1/hazards/fires", headers=headers,
                                   params={"since": "2026-12-22T00:00:00Z", "limit": 1000})
    assert response.status_code == 200
    items = response.json()["items"]
    assert len(items) == 150
    assert [item["acquired_at"] for item in items] == sorted((item["acquired_at"] for item in items), reverse=True)
    first = next(item for item in items if (item["latitude"], item["longitude"]) == (22.03419, 94.77477))
    assert first["acquired_at"].startswith("2026-12-22T06:31:00")
    assert (first["satellite"], first["confidence"], first["frp"], first["precision"]) == ("N20", "nominal", 2.85, "EXACT")
    assert first["evidence_id"].startswith("EV-")


def test_fires_api_filters(fires):
    with Session(fires) as db:
        headers = _headers(_user(db))
    client = TestClient(app)
    since = "2026-12-22T00:00:00Z"
    inside = [r for r in VIIRS_ROWS if 94 <= float(r["longitude"]) <= 97 and 19 <= float(r["latitude"]) <= 23]
    assert 0 < len(inside) < 150
    boxed = client.get("/api/v1/hazards/fires", headers=headers, params={"since": since, "bbox": "94,19,97,23"}).json()
    assert len(boxed["items"]) == len(inside)
    confident = client.get("/api/v1/hazards/fires", headers=headers, params={"since": since, "confidence": "nominal"}).json()
    assert len(confident["items"]) == sum(1 for r in VIIRS_ROWS if r["confidence"] in ("nominal", "high"))
    assert len(client.get("/api/v1/hazards/fires", headers=headers, params={"since": since, "limit": 7}).json()["items"]) == 7


@pytest.mark.parametrize("params", [{"since": "not-a-date"}, {"bbox": "1,2,3"}, {"bbox": "10,0,5,5"},
                                    {"confidence": "certain"}, {"limit": 0}, {"limit": 10001}])
def test_fires_api_validation(fires, params):
    with Session(fires) as db:
        headers = _headers(_user(db))
    response = TestClient(app).get("/api/v1/hazards/fires", headers=headers, params=params)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_failed"


def test_fires_api_needs_a_signed_in_user(fires):
    assert TestClient(app).get("/api/v1/hazards/fires").status_code == 401


def test_fires_from_a_watchlist_source_are_admin_only(fires):
    with Session(fires) as db:
        db.query(Source).filter(Source.adapter_name == "firms").update({"scope": "WATCHLIST"}); db.commit()
        viewer, admin = _headers(_user(db)), _headers(_user(db, Role.ADMIN))
    client = TestClient(app)
    params = {"since": "2026-12-22T00:00:00Z", "limit": 1000}
    assert client.get("/api/v1/hazards/fires", headers=viewer, params=params).json()["items"] == []
    assert len(client.get("/api/v1/hazards/fires", headers=admin, params=params).json()["items"]) == 150


def test_registry_hazard_sources_poll_no_faster_than_their_providers():
    sources = yaml.safe_load((ROOT / "config" / "source_registry.yaml").read_text())["sources"]
    hazards = {s["adapter"]: s for s in sources if s.get("adapter") in ("usgs", "gdacs", "eonet", "firms")}
    assert set(hazards) == {"usgs", "gdacs", "eonet", "firms"}
    for adapter, source in hazards.items():
        assert (source["scope"], source["source_class"], source["enabled"]) == ("WORLDWIDE", "ALERT", True)
        assert source["poll_interval_s"] >= 300, adapter
        assert source["url"] == URLS[adapter][0]
    assert "{MAP_KEY}" in hazards["firms"]["url"]  # the key comes from the environment, never the registry


def test_news_map_accepts_every_registry_source_class():
    from backend.app.services.news_map import MAP_SOURCE_CLASSES
    sources = yaml.safe_load((ROOT / "config" / "source_registry.yaml").read_text())["sources"]
    assert {s.get("source_class", "OTHER") for s in sources if s.get("scope") == "WORLDWIDE"} <= MAP_SOURCE_CLASSES


def test_ingest_keeps_the_alert_level_on_the_record(env):
    engine, poll = env
    poll("gdacs")
    with Session(engine) as db:
        levels = {r.processing_quality.get("alert_level") for r in db.scalars(select(CanonicalRecord))}
    assert levels == {"green"}
