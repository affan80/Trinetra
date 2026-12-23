"""GET /api/v1/news/map: placed, visible cluster representatives, newest first (plan Task 12, spec §7.5)."""
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.core.security import decode_access_token
from backend.app.db.database import Base, get_db
from backend.app.db.models import (CanonicalRecord, CollectionJob, DuplicateCluster, RawObject, RecordPlacement, Role,
                                   Source, User, Watchlist)
from backend.app.dedup.services.dedup_pipeline import process
from backend.app.main import app

NOW = datetime.now(timezone.utc).replace(microsecond=0)
ITEM_KEYS = {"record_id", "title", "source", "source_class", "url", "published", "latitude", "longitude", "place_name",
             "method", "precision", "evidence", "other_sources"}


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
    sources = {}

    def headers(role=Role.VIEWER):
        token = client.post("/api/v1/auth/register", json={"email": f"{uuid.uuid4().hex[:8]}@example.com",
                                                           "password": "test-password-123"}).json()["access_token"]
        user_id = uuid.UUID(decode_access_token(token)["sub"])
        with Session(engine) as db:
            db.execute(User.__table__.update().where(User.id == user_id).values(role=role)); db.commit()
        return {"Authorization": f"Bearer {token}"}, user_id

    def record(record_id, *, source="Reuters", source_class="NEWS", scope="WORLDWIDE", text=None, published=None,
               retrieved=None, placement=(28.61, 77.21, "New Delhi", "TITLE", "CITY"), url=None, watchlist_owner=None):
        """A deduplicated record with one placement (or none when placement is None)."""
        with Session(engine) as db:
            if source not in sources:
                row = Source(name=source, source_class=source_class, adapter_name="rss", scope=scope)
                db.add(row); db.flush(); sources[source] = row.id
            source_id = sources[source]
            watchlist_id = None
            if watchlist_owner:
                watchlist = Watchlist(name=f"W-{record_id}", created_by=watchlist_owner)
                db.add(watchlist); db.flush(); watchlist_id = watchlist.id
            job = CollectionJob(source_id=source_id, fingerprint=uuid.uuid4().hex * 2, query="", language="")
            db.add(job); db.flush()
            db.add(RawObject(evidence_id=f"EV-{record_id}", job_id=job.id, source_id=source_id, watchlist_id=watchlist_id,
                             source_url="https://example.org/feed", final_url="https://example.org/feed",
                             adapter_type="RSS", object_uri=f"file:///x/{record_id}", sha256=uuid.uuid4().hex * 2,
                             content_type="text/xml", content_length=1, http_status=200, collector_version="t"))
            db.add(CanonicalRecord(record_id=record_id, evidence_id=f"EV-{record_id}", source_id=source_id,
                                   watchlist_id=watchlist_id, record_type="feed_item", title=f"Title {record_id}",
                                   plain_text=text or f"Body of {record_id}",
                                   canonical_url=url or f"https://example.org/{record_id}", sha256=uuid.uuid4().hex * 2,
                                   published_at=published, retrieved_at=retrieved or NOW - timedelta(minutes=5)))
            db.commit()
            process(db, record_id)
            if placement:
                place(record_id, *placement)
        return record_id

    def place(record_id, latitude, longitude, place_name, method, precision, created=None):
        with Session(engine) as db:
            db.add(RecordPlacement(record_id=record_id, latitude=latitude, longitude=longitude, place_name=place_name,
                                   method=method, precision=precision, evidence=f"{method.lower()} '{place_name}'",
                                   placer_version="gazetteer-1", created_at=created or NOW))
            db.commit()

    def representative_of(record_id):
        with Session(engine) as db:
            from backend.app.db.models import DuplicateClusterMember
            cluster_id = db.scalar(select(DuplicateClusterMember.cluster_id).where(DuplicateClusterMember.record_id == record_id))
            return db.get(DuplicateCluster, cluster_id).representative_record_id

    yield client, headers, record, place, representative_of
    app.dependency_overrides.pop(get_db, None)


def _ids(response):
    assert response.status_code == 200, response.text
    return [item["record_id"] for item in response.json()["items"]]


def test_requires_auth(env):
    client, *_ = env
    assert client.get("/api/v1/news/map").status_code == 401


def test_viewer_sees_worldwide_pins(env):
    client, headers, record, _, _ = env
    owner_headers, owner = headers(Role.ANALYST)
    record("ww-1", published=NOW - timedelta(hours=1))
    record("private-1", scope="WATCHLIST", source="Private", watchlist_owner=owner, published=NOW - timedelta(hours=1))
    viewer, _ = headers()
    body = client.get("/api/v1/news/map", headers=viewer).json()
    assert [item["record_id"] for item in body["items"]] == ["ww-1"]
    item = body["items"][0]
    assert set(item) == ITEM_KEYS
    assert (item["latitude"], item["longitude"], item["place_name"]) == (28.61, 77.21, "New Delhi")
    assert (item["method"], item["precision"], item["source"], item["source_class"]) == ("TITLE", "CITY", "Reuters", "NEWS")
    assert item["url"] == "https://example.org/ww-1" and item["other_sources"] == []
    assert set(_ids(client.get("/api/v1/news/map", headers=owner_headers))) == {"ww-1", "private-1"}


def test_bbox_filters(env):
    client, headers, record, _, _ = env
    record("delhi")
    record("paris", placement=(48.85, 2.35, "Paris", "TITLE", "CITY"))
    viewer, _ = headers()
    assert _ids(client.get("/api/v1/news/map?bbox=60,0,100,40", headers=viewer)) == ["delhi"]
    assert _ids(client.get("/api/v1/news/map?bbox=-10,40,10,60", headers=viewer)) == ["paris"]


def test_source_class_filters(env):
    client, headers, record, _, _ = env
    record("news-1")
    record("forum-1", source="HN", source_class="FORUM")
    viewer, _ = headers()
    assert _ids(client.get("/api/v1/news/map?source_class=FORUM", headers=viewer)) == ["forum-1"]
    assert set(_ids(client.get("/api/v1/news/map?source_class=FORUM&source_class=NEWS", headers=viewer))) == {"news-1", "forum-1"}


@pytest.mark.parametrize("query", [
    "limit=0", "limit=2001",
    "since=" + (NOW - timedelta(days=8)).isoformat().replace("+00:00", "Z"),
    "bbox=1,2,3", "bbox=a,b,c,d", "bbox=10,0,5,5", "bbox=0,10,5,5", "bbox=-181,0,5,5", "bbox=0,-91,5,5",
    "source_class=NOT_A_CLASS", "cursor=%%%not-base64",
])
def test_validation_422_cases(env, query):
    client, headers, *_ = env
    viewer, _ = headers()
    assert client.get(f"/api/v1/news/map?{query}", headers=viewer).status_code == 422


def test_one_pin_per_cluster_with_other_sources(env):
    client, headers, record, _, representative_of = env
    record("dup-a", source="Reuters", text="Same story text")
    record("dup-b", source="AP", text="Same story text")
    viewer, _ = headers()
    items = client.get("/api/v1/news/map", headers=viewer).json()["items"]
    representative = representative_of("dup-a")
    assert representative_of("dup-b") == representative
    assert [item["record_id"] for item in items] == [representative]
    other = "AP" if representative == "dup-a" else "Reuters"
    assert items[0]["other_sources"] == [other]


def test_newest_placement_used(env):
    client, headers, record, place, _ = env
    record("moved", placement=(28.61, 77.21, "New Delhi", "TITLE", "CITY"))
    place("moved", 19.07, 72.88, "Mumbai", "DATELINE", "CITY", created=NOW + timedelta(minutes=1))
    viewer, _ = headers()
    item = client.get("/api/v1/news/map", headers=viewer).json()["items"][0]
    assert (item["place_name"], item["method"]) == ("Mumbai", "DATELINE")


def test_news_map_orders_by_effective_time(env):
    client, headers, record, _, _ = env
    record("published-old", published=NOW - timedelta(hours=3), retrieved=NOW - timedelta(minutes=1))
    record("no-date", published=None, retrieved=NOW - timedelta(hours=2))
    record("published-new", published=NOW - timedelta(hours=1), retrieved=NOW - timedelta(minutes=1))
    record("too-old", published=NOW - timedelta(hours=30), retrieved=NOW - timedelta(minutes=1))
    viewer, _ = headers()
    assert _ids(client.get("/api/v1/news/map", headers=viewer)) == ["published-new", "no-date", "published-old"]
    since = (NOW - timedelta(hours=48)).isoformat().replace("+00:00", "Z")
    assert _ids(client.get(f"/api/v1/news/map?since={since}", headers=viewer))[-1] == "too-old"


def test_cursor_pagination_no_gaps_or_repeats(env):
    client, headers, record, _, _ = env
    same_time = NOW - timedelta(hours=1)
    expected = set()
    for n in range(7):  # three share one timestamp, so the cursor must break ties by record id
        expected.add(record(f"page-{n}", published=same_time if n < 3 else NOW - timedelta(minutes=10 * n)))
    viewer, _ = headers()
    seen, cursor = [], None
    for _ in range(10):
        query = "limit=2" + (f"&cursor={cursor}" if cursor else "")
        body = client.get(f"/api/v1/news/map?{query}", headers=viewer).json()
        seen += [item["record_id"] for item in body["items"]]
        cursor = body["next_cursor"]
        if not cursor:
            break
    assert len(seen) == len(set(seen)) == 7
    assert set(seen) == expected


def test_unplaced_count(env):
    client, headers, record, place, _ = env
    record("placed")
    record("unplaced", placement=(None, None, None, "UNPLACED", None))
    record("never-placed", placement=None)
    viewer, _ = headers()
    body = client.get("/api/v1/news/map", headers=viewer).json()
    assert [item["record_id"] for item in body["items"]] == ["placed"]
    assert body["unplaced_count"] == 1
    unplaced = client.get("/api/v1/news/map?placed=false", headers=viewer).json()["items"]
    assert [item["record_id"] for item in unplaced] == ["unplaced"]
    assert unplaced[0]["latitude"] is None and unplaced[0]["longitude"] is None


def test_non_http_url_dropped(env):
    client, headers, record, _, _ = env
    record("js", url="javascript:alert(1)")
    viewer, _ = headers()
    assert client.get("/api/v1/news/map", headers=viewer).json()["items"][0]["url"] is None



def test_flipping_one_source_keeps_another_sources_copy_on_the_map(env):
    """Review finding 2: a hidden representative must not hide the visible copies of its story."""
    client, headers, record, _, representative_of = env
    record("wire-a", source="FlippedWire", text="Same wire story", published=NOW - timedelta(hours=2))
    record("wire-b", source="StillWorldwide", text="Same wire story", published=NOW - timedelta(hours=1))
    record("wire-c", source="AlsoWorldwide", text="Same wire story", published=NOW - timedelta(minutes=30))
    assert representative_of("wire-b") == "wire-a"
    from backend.app.db.database import get_db as _get_db
    db = next(app.dependency_overrides[_get_db]())
    db.query(Source).filter(Source.name == "FlippedWire").update({"scope": "WATCHLIST"}); db.commit()
    viewer, _ = headers()
    items = client.get("/api/v1/news/map", headers=viewer).json()["items"]
    assert [item["record_id"] for item in items] == ["wire-b"]  # one pin: the lowest visible record id stands in
    assert items[0]["other_sources"] == ["AlsoWorldwide"]  # the hidden source is never named
    admin, _ = headers(Role.ADMIN)
    assert [item["record_id"] for item in client.get("/api/v1/news/map", headers=admin).json()["items"]] == ["wire-a"]


def test_map_query_has_no_window_function(env):
    """Review finding 1: a row_number() window over every placement made the page query unusable on PostgreSQL."""
    from sqlalchemy import event
    client, headers, record, _, _ = env
    record("plain")
    from backend.app.db.database import get_db as _get_db
    db = next(app.dependency_overrides[_get_db]())
    statements = []
    event.listen(db.get_bind(), "before_cursor_execute", lambda *args: statements.append(args[2]))
    from backend.app.services.news_map import news_map
    from types import SimpleNamespace
    news_map(db, SimpleNamespace(id=uuid.uuid4(), role=Role.ADMIN), since=NOW - timedelta(days=1), bbox=None,
             source_classes=None, limit=10, cursor=None)
    assert statements and not any("row_number" in statement.lower() for statement in statements)
