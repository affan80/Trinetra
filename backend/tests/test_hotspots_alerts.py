"""Hotspots and the alert feed (#102): read models over GDELT events (#95), hazard records and FIRMS fires (#96)."""
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.core.security import create_access_token
from backend.app.db.database import Base, get_db
from backend.app.db.models import (CanonicalRecord, CollectionJob, FireDetection, GdeltActor, GdeltEvent, RawObject,
                                   Role, Source, User)
from backend.app.main import app
from backend.app.services.alerts import alert_feed
from backend.app.services.hotspots import hotspots

NOW = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def db(monkeypatch):
    monkeypatch.delenv("TRINETRA_DEMO_SEED", raising=False)
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


def source(db, name, adapter, scope="WORLDWIDE", source_class="ALERT"):
    row = Source(name=name, source_class=source_class, adapter_name=adapter, scope=scope, allowed_domains=["x.org"],
                 config={"url": "https://x.org/"})
    db.add(row); db.flush()
    return row


_counter = iter(range(1, 10_000))


def event(db, src, lat, lon, quad, mentions, hours_ago=1, root="19", country="NG", place="Sokoto, Nigeria",
          url="https://news.example.org/a"):
    actor1 = db.query(GdeltActor).filter_by(code="MIL").one_or_none() or GdeltActor(code="MIL", name="MILITARY")
    actor2 = db.query(GdeltActor).filter_by(code="REB").one_or_none() or GdeltActor(code="REB", name="REBELS")
    db.add_all([actor1, actor2]); db.flush()
    row = GdeltEvent(global_event_id=next(_counter), source_id=src.id, date_added=NOW - timedelta(hours=hours_ago),
                     event_root_code=root, quad_class=quad, num_mentions=mentions, latitude=lat, longitude=lon,
                     geo_country=country, geo_fullname=place, source_url=url, actor1_id=actor1.id, actor2_id=actor2.id)
    db.add(row); db.flush()
    return row


def evidence(db, src):
    job = CollectionJob(source_id=src.id, fingerprint=uuid.uuid4().hex * 2, query="", language="", payload={})
    db.add(job); db.flush()
    raw = RawObject(evidence_id=f"EV-{uuid.uuid4().hex[:12]}", job_id=job.id, source_id=src.id, source_url="https://x.org/",
                    final_url="https://x.org/", adapter_type="FIRMS", object_uri=f"file:///{uuid.uuid4().hex}",
                    sha256=uuid.uuid4().hex * 2, content_type="text/csv", content_length=1, http_status=200,
                    retrieved_at=NOW, malware_status="NOT_SCANNED", collector_version="t")
    db.add(raw); db.flush()
    return raw


def fire(db, src, raw, lat, lon, frp, hours_ago=1):
    db.add(FireDetection(detection_key=uuid.uuid4().hex, source_id=src.id, evidence_id=raw.evidence_id, latitude=lat,
                         longitude=lon, acquired_at=NOW - timedelta(hours=hours_ago), satellite="N20", confidence="nominal",
                         frp=frp))
    db.flush()


def alert_record(db, src, record_id, title, level, hours_ago=1, url="https://www.gdacs.org/report.aspx?eventid=1"):
    db.add(CanonicalRecord(record_id=record_id, evidence_id="EV-x", source_id=src.id, record_type="feed_item",
                           canonical_url=url, title=title, plain_text=title, published_at=NOW - timedelta(hours=hours_ago),
                           retrieved_at=NOW, sha256=uuid.uuid4().hex * 2,
                           processing_quality={"entry_id": record_id, "alert_level": level}, content_blocks=[]))
    db.flush()


def user(db, role=Role.VIEWER):
    row = User(email=f"{uuid.uuid4().hex[:8]}@example.com", password_hash="x", role=role)
    db.add(row); db.commit()
    return row


# --- hotspots -----------------------------------------------------------------------------------------------------------

def test_hotspot_score_follows_the_documented_formula(db):
    gdelt, firms = source(db, "GDELT", "gdelt", source_class="PUBLIC_DATABASE"), source(db, "FIRMS", "firms")
    raw = evidence(db, firms)
    event(db, gdelt, 12.50, 5.50, quad=4, mentions=30)   # 5.0 * (1 + 30/30) = 10.0
    event(db, gdelt, 11.60, 6.20, quad=3, mentions=0)    # 2.0 * 1             = 2.0  (cell centred on 12, 6)
    event(db, gdelt, 12.10, 5.80, quad=1, mentions=60)   # 0.6 * (1 + 1)       = 1.2  (mentions capped at 30)
    fire(db, firms, raw, 12.00, 6.00, frp=250)           # 0.3 + min(250, 100)/100 = 1.3
    event(db, gdelt, 48.85, 2.35, quad=2, mentions=15, country="FR", place="Paris, France")  # 1.0 * 1.5 = 1.5
    fire(db, firms, raw, -20.0, 130.0, frp=50)           # a cell with no events: ignored
    db.commit()
    body = hotspots(db, user(db), now=NOW)
    assert body["formula"] == "hotspots-v1"
    first, second = body["hotspots"]
    assert (first["latitude"], first["longitude"], first["score"], first["events"], first["fires"]) == (12.0, 6.0, 14.5, 3, 1)
    assert (first["country"], first["place"]) == ("NG", "Sokoto, Nigeria")
    assert (second["latitude"], second["longitude"], second["score"], second["events"], second["fires"]) == (48.0, 2.0, 1.5, 1, 0)


def test_hotspots_are_deterministic_and_windowed(db):
    gdelt = source(db, "GDELT", "gdelt", source_class="PUBLIC_DATABASE")
    for lat, lon in ((10.0, 10.0), (30.0, 30.0), (50.0, 50.0)):
        event(db, gdelt, lat, lon, quad=4, mentions=0)  # three equal scores
    event(db, gdelt, -40.0, -40.0, quad=4, mentions=30, hours_ago=60)  # outside the 48 h window
    db.commit()
    viewer = user(db)
    first = hotspots(db, viewer, now=NOW)["hotspots"]
    assert [(h["latitude"], h["longitude"]) for h in first] == [(10.0, 10.0), (30.0, 30.0), (50.0, 50.0)]  # ties: south first
    assert first == hotspots(db, viewer, now=NOW)["hotspots"]
    assert len(hotspots(db, viewer, now=NOW, window_hours=72)["hotspots"]) == 4
    assert len(hotspots(db, viewer, now=NOW, limit=2)["hotspots"]) == 2


def test_hotspots_respect_source_visibility(db):
    hidden = source(db, "Private GDELT", "gdelt", scope="WATCHLIST", source_class="PUBLIC_DATABASE")
    event(db, hidden, 10.0, 10.0, quad=4, mentions=30)
    db.commit()
    assert hotspots(db, user(db), now=NOW)["hotspots"] == []
    assert len(hotspots(db, user(db, Role.ADMIN), now=NOW)["hotspots"]) == 1


# --- alert feed ---------------------------------------------------------------------------------------------------------

def _feed(db):
    gdelt, gdacs, usgs = (source(db, "GDELT", "gdelt", source_class="PUBLIC_DATABASE"), source(db, "GDACS", "gdacs"),
                          source(db, "USGS", "usgs"))
    firms = source(db, "FIRMS", "firms")
    raw = evidence(db, firms)
    event(db, gdelt, 13.0, 5.2, quad=4, mentions=50, hours_ago=2)                      # severity 5
    event(db, gdelt, 14.0, 6.0, quad=4, mentions=12, hours_ago=1)                      # severity 4
    event(db, gdelt, 15.0, 7.0, quad=4, mentions=2, hours_ago=3, url="javascript:alert(1)")  # severity 3, unsafe link
    event(db, gdelt, 16.0, 8.0, quad=1, mentions=99)                                   # cooperation: not an alert
    alert_record(db, gdacs, "R-red", "Tropical Cyclone X (Red alert)", "red", hours_ago=5)      # severity 5
    alert_record(db, gdacs, "R-orange", "Flood in Y (Orange alert)", "orange", hours_ago=4)     # severity 4
    alert_record(db, gdacs, "R-green", "Earthquake in Z (Green alert)", "green")                # not an alert
    alert_record(db, usgs, "Q-orange", "M 6.8 - somewhere", "orange", hours_ago=6, url="https://earthquake.usgs.gov/q")
    fire(db, firms, raw, 1.0, 1.0, frp=320.4)                                          # severity 3
    fire(db, firms, raw, 2.0, 2.0, frp=40)                                             # too weak
    db.commit()


def test_alert_feed_orders_by_severity_then_time(db):
    _feed(db)
    items = alert_feed(db, user(db), now=NOW)["items"]
    assert [(i["severity"], i["kind"], i["title"]) for i in items] == [
        (5, "conflict", "Fight: MILITARY → REBELS"),
        (5, "disaster", "Tropical Cyclone X (Red alert)"),
        (4, "conflict", "Fight: MILITARY → REBELS"),
        (4, "disaster", "Flood in Y (Orange alert)"),
        (4, "disaster", "M 6.8 - somewhere"),
        (3, "fire", "Intense fire — 320 MW"),
        (3, "conflict", "Fight: MILITARY → REBELS"),
    ]
    assert items[0]["link"] == "https://news.example.org/a" and items[0]["source"] == "GDELT"
    assert items[-1]["link"] is None  # only http(s) links leave the server
    assert items[5]["link"] is None and items[5]["latitude"] == 1.0


def test_alert_feed_pages_without_gaps_or_repeats(db):
    _feed(db)
    viewer = user(db)
    whole = alert_feed(db, viewer, now=NOW, limit=100)["items"]
    pages, offset = [], 0
    while offset is not None:
        body = alert_feed(db, viewer, now=NOW, limit=3, offset=offset)
        pages += body["items"]
        offset = body["next_offset"]
    assert [i["id"] for i in pages] == [i["id"] for i in whole] and len(whole) == 7


def test_alert_feed_is_permission_filtered(db):
    _feed(db)
    db.query(Source).filter(Source.name.in_(["GDACS", "FIRMS"])).update({"scope": "WATCHLIST"}, synchronize_session=False)
    db.commit()
    kinds = [i["kind"] for i in alert_feed(db, user(db), now=NOW)["items"]]
    assert "fire" not in kinds and kinds.count("disaster") == 1  # the USGS quake is still worldwide
    assert len(alert_feed(db, user(db, Role.ADMIN), now=NOW)["items"]) == 7


def test_alert_feed_window(db):
    _feed(db)
    assert len(alert_feed(db, user(db), now=NOW, hours=2)["items"]) == 3  # 2 h: two conflicts and the fire


# --- API ----------------------------------------------------------------------------------------------------------------

@pytest.fixture
def client(db):
    app.dependency_overrides[get_db] = lambda: db
    yield TestClient(app)
    app.dependency_overrides.pop(get_db, None)


def _headers(row):
    return {"Authorization": f"Bearer {create_access_token(str(row.id), row.role.value)}"}


def test_api_routes(db, client):
    _feed(db)
    headers = _headers(user(db))
    assert client.get("/api/v1/alerts").status_code == 401
    assert client.get("/api/v1/hotspots").status_code == 401
    feed = client.get("/api/v1/alerts", headers=headers, params={"hours": 168, "limit": 2})
    assert feed.status_code == 200 and set(feed.json()) == {"items", "next_offset"}  # counts: the service tests, at NOW
    spots = client.get("/api/v1/hotspots", headers=headers, params={"window_hours": 720})
    assert spots.status_code == 200 and spots.json()["formula"] == "hotspots-v1"


@pytest.mark.parametrize("path, params", [
    ("/api/v1/alerts", {"hours": 0}), ("/api/v1/alerts", {"hours": 169}), ("/api/v1/alerts", {"limit": 101}),
    ("/api/v1/alerts", {"offset": 1001}), ("/api/v1/hotspots", {"window_hours": 721}),
    ("/api/v1/hotspots", {"cell": 0.1}), ("/api/v1/hotspots", {"limit": 51}),
])
def test_api_validation(db, client, path, params):
    response = client.get(path, headers=_headers(user(db)), params=params)
    assert response.status_code == 422 and response.json()["error"]["code"] == "validation_failed"
