"""GDELT events end to end (#95): a worker poll of the recorded slice becomes evidence, one record and pin per
article, and one stored event per GDELT event with its actors; re-ingesting adds nothing; the events API is
authenticated and follows worldwide visibility."""
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.core.security import decode_access_token
from backend.app.db.database import Base, get_db
from backend.app.db.models import (CanonicalRecord, SourceCheckpoint, GdeltActor, GdeltEvent, RawObject,
                                   RecordPlacement, Role, Source, User)
from backend.app.geo.gazetteer import Gazetteer
from backend.app.main import app
from backend.app.security.http_client import FetchResult
from backend.app.services.news_map import news_map
from backend.app.services.object_store import ObjectStore
from backend.app.workers.worldwide import poll_source

ROOT = Path(__file__).resolve().parents[2]
FIX = ROOT / "tests" / "fixtures" / "gdelt"
SLICE = (FIX / "20261223064500.export.CSV.zip").read_bytes()
LASTUPDATE_URL = "http://data.gdeltproject.org/gdeltv2/lastupdate.txt"
SLICE_URL = "http://data.gdeltproject.org/gdeltv2/20261223064500.export.CSV.zip"
LEAD_URL = "https://www.christianpost.com/voices/nigerias-christians-are-still-dying-is-washington-distracted.html"
NOW = datetime(2026, 12, 23, 7, 0, tzinfo=timezone.utc)


def fetch(url, allowed_domains, *, headers=None, **_):
    body = {LASTUPDATE_URL: (FIX / "lastupdate.txt").read_bytes(), SLICE_URL: SLICE}[url]
    return FetchResult(url, url, 200, "text/plain" if url.endswith(".txt") else "application/zip", {}, body, [])


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.delenv("TRINETRA_DEMO_SEED", raising=False)
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(Source(name="GDELT 2.0 events", source_class="PUBLIC_DATABASE", adapter_name="gdelt", scope="WORLDWIDE",
                      allowed_domains=["data.gdeltproject.org"], config={"url": LASTUPDATE_URL}))
        db.commit()
    store = ObjectStore(str(tmp_path / "objects"))
    gazetteer = Gazetteer.from_data({"cities": [], "countries": []})

    polls = []

    def poll():  # each poll is 15 minutes after the last, as the worker's are (a job's fingerprint includes its time)
        polls.append(None)
        with Session(engine) as db:
            source = db.scalar(select(Source).where(Source.adapter_name == "gdelt"))
            return poll_source(db, source, now=NOW + timedelta(minutes=15 * (len(polls) - 1)), fetch=fetch,
                               object_store=store, gazetteer=gazetteer)

    def counts():
        with Session(engine) as db:
            return {model.__name__: db.scalar(select(func.count()).select_from(model))
                    for model in (RawObject, CanonicalRecord, RecordPlacement, GdeltEvent, GdeltActor)}

    def forget_checkpoint():
        with Session(engine) as db:
            db.query(SourceCheckpoint).delete(); db.commit()

    yield engine, poll, counts, forget_checkpoint
    app.dependency_overrides.pop(get_db, None)


def test_poll_stores_articles_events_actors_and_pins(env):
    engine, poll, counts, _ = env
    outcome = poll()
    assert outcome.status == "OK", outcome.error
    assert counts() == {"RawObject": 1, "CanonicalRecord": 161, "RecordPlacement": 161, "GdeltEvent": 912, "GdeltActor": 151}
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(GdeltEvent).where(GdeltEvent.record_id.is_(None))) == 0
        record = db.scalar(select(CanonicalRecord).where(CanonicalRecord.canonical_url == LEAD_URL))
        placement = db.scalar(select(RecordPlacement).where(RecordPlacement.record_id == record.record_id))
        assert (placement.method, placement.precision, placement.place_name) == ("FEED_COORDINATES", "CITY", "Sokoto, Sokoto, Nigeria")
        assert (placement.latitude, placement.longitude) == (13.0609, 5.23902)
        event = db.get(GdeltEvent, 1339349922)
        assert event.record_id == record.record_id and event.event_root_code == "19" and event.geo_type == 4
        assert (event.actor1.code, event.actor1.name, event.actor2.name) == ("MIL", "MILITARY", "ISLAMIC")
        viewer = _viewer(db)
        pins = news_map(db, viewer, since=datetime(2026, 12, 22, tzinfo=timezone.utc), bbox=None, source_classes=None,
                        limit=2000, cursor=None)
        assert len(pins["items"]) + pins["unplaced_count"] <= 161
        lead = next(item for item in pins["items"] if item["url"] == LEAD_URL)
        assert (lead["method"], lead["precision"], lead["source_class"]) == ("FEED_COORDINATES", "CITY", "PUBLIC_DATABASE")


def test_same_slice_again_adds_nothing(env):
    _, poll, counts, forget_checkpoint = env
    poll()
    first = counts()
    assert poll().status == "NOT_MODIFIED"  # the checkpoint names the slice
    forget_checkpoint()
    assert poll().status == "OK"  # downloaded and parsed again, but every article and event is already stored
    assert counts() == {**first, "RawObject": 2}  # the second download is preserved as evidence of that poll


def _viewer(db):
    user = User(email=f"{uuid.uuid4().hex[:8]}@example.com", password_hash="x", role=Role.VIEWER)
    db.add(user); db.commit()
    return user


@pytest.fixture
def api(env):
    engine, poll, _, _ = env
    poll()

    def test_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = test_db
    client = TestClient(app)

    def headers(role=Role.VIEWER):
        token = client.post("/api/v1/auth/register", json={"email": f"{uuid.uuid4().hex[:8]}@example.com",
                                                           "password": "test-password-123"}).json()["access_token"]
        with Session(engine) as db:
            db.execute(User.__table__.update().where(User.id == uuid.UUID(decode_access_token(token)["sub"])).values(role=role))
            db.commit()
        return {"Authorization": f"Bearer {token}"}

    def flip(scope):
        with Session(engine) as db:
            db.scalar(select(Source).where(Source.adapter_name == "gdelt")).scope = scope
            db.commit()

    return client, headers, flip


SINCE = "since=2026-12-23T00:00:00Z"


def test_events_api_requires_auth(api):
    client, _, _ = api
    assert client.get(f"/api/v1/gdelt/events?{SINCE}").status_code == 401


def test_events_api_lists_labelled_events_newest_first(api):
    client, headers, _ = api
    body = client.get(f"/api/v1/gdelt/events?{SINCE}&limit=1000", headers=headers()).json()
    assert len(body["items"]) == 912
    event = next(item for item in body["items"] if item["id"] == 1339349922)
    assert event["event_root_label"] == "Fight" and event["quad_label"] == "Material Conflict"
    assert (event["actor1"], event["actor2"], event["geo_country"]) == ("MILITARY", "ISLAMIC", "NI")
    assert event["source_url"] == LEAD_URL and event["record_id"].startswith("FEED-")


@pytest.mark.parametrize("query,check", [
    ("root_code=19", lambda e: e["event_root_code"] == "19"),
    ("quad_class=4", lambda e: e["quad_class"] == 4),
    ("country=ni", lambda e: e["geo_country"] == "NI"),
    ("actor=milit", lambda e: "MILIT" in f"{e['actor1']} {e['actor2']}"),
    ("bbox=0,0,20,20", lambda e: 0 <= e["lon"] <= 20 and 0 <= e["lat"] <= 20),
])
def test_events_api_filters(api, query, check):
    client, headers, _ = api
    items = client.get(f"/api/v1/gdelt/events?{SINCE}&limit=1000&{query}", headers=headers()).json()["items"]
    assert items and all(check(item) for item in items)


@pytest.mark.parametrize("query", ["limit=0", "limit=1001", "bbox=1,2,3", "bbox=10,0,5,5", "quad_class=5",
                                   "since=not-a-date"])
def test_events_api_validation(api, query):
    client, headers, _ = api
    assert client.get(f"/api/v1/gdelt/events?{query}", headers=headers()).status_code == 422


def test_events_hidden_when_source_is_not_worldwide(api):
    client, headers, flip = api
    flip("WATCHLIST")
    assert client.get(f"/api/v1/gdelt/events?{SINCE}", headers=headers()).json()["items"] == []
    assert len(client.get(f"/api/v1/gdelt/events?{SINCE}&limit=1000", headers=headers(Role.ADMIN)).json()["items"]) == 912
