"""Feed items become lineage-linked records with dedup and placements (live news map plan Task 9)."""
import json
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.collectors.types import AdapterResult, FeedItem
from backend.app.db.database import Base
from backend.app.db.models import (CanonicalRecord, CollectionJob, CollectionProvenance, DerivedArtefact,
                                   DuplicateClusterMember, MonitoringProfile, RawObject, RecordPlacement, Source,
                                   Watchlist)
from backend.app.dedup.services.dedup_pipeline import process
from backend.app.geo.gazetteer import Gazetteer
from backend.app.security.http_client import FetchResult
from backend.app.services.evidence_service import preserve
from backend.app.services.feed_ingest import IngestSummary, canonical_json, html_to_text, ingest
from backend.app.services.object_store import ObjectStore
from scripts.build_gazetteer import build

ROOT = Path(__file__).resolve().parents[2]
FIX = ROOT / "tests" / "fixtures" / "geo"
DATA = ROOT / "backend" / "app" / "geo" / "data"
NOW = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)


@pytest.fixture(scope="module")
def gaz():
    built = build(FIX / "cities15000.txt", FIX / "countryInfo.txt", FIX / "shapes_simplified_low.txt", DATA / "demonyms.tsv")
    return Gazetteer.from_data(built, stoplist=Gazetteer.read_stoplist(DATA / "stoplist.txt"))


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


@pytest.fixture
def store(tmp_path):
    return ObjectStore(str(tmp_path / "objects"))


def worldwide(db, name="World Feed", adapter="rss"):
    source = Source(name=name, source_class="NEWS", adapter_name=adapter, scope="WORLDWIDE",
                    allowed_domains=["feeds.example.org"], config={"url": "https://feeds.example.org/rss"})
    db.add(source); db.flush()
    job = CollectionJob(source_id=source.id, fingerprint=uuid.uuid4().hex * 2, query="", language="",
                        payload={"scope": "WORLDWIDE"})
    db.add(job); db.commit()
    return source, job


def item(entry_id, title, summary="", url=None, published=NOW - timedelta(hours=1), point=None):
    return FeedItem(entry_id=entry_id, title=title, url=url or f"https://feeds.example.org/{entry_id}",
                    published=published, summary=summary, author=None, point=point,
                    raw={"id": entry_id, "title": title, "summary": summary})


def result(*items, body=b"<rss>feed</rss>"):
    fetch = FetchResult("https://feeds.example.org/rss", "https://feeds.example.org/rss", 200, "application/rss+xml",
                        {"etag": '"v1"'}, body, [])
    return AdapterResult(fetch=fetch, items=list(items), checkpoint_before={}, checkpoint_after={"etag": '"v1"'},
                         not_modified=False)


def run(db, store, gaz, source, job, *items, body=b"<rss>feed</rss>"):
    return ingest(db, job, source, result(*items, body=body), object_store=store, gazetteer=gaz, now=NOW)


def test_ingest_creates_record_artefact_placement(db, store, gaz):
    source, job = worldwide(db)
    summary = run(db, store, gaz, source, job,
                  item("a1", "Curfew eased", "SRINAGAR, Dec 17 — Authorities relaxed restrictions."),
                  item("a2", "Markets rally", "Investors welcomed the decision."))
    assert summary == IngestSummary(new_records=2, skipped=0, placed=1, unplaced=1)

    raw = db.scalar(select(RawObject))
    assert raw.adapter_type == "RSS" and raw.watchlist_id is None
    record = db.scalar(select(CanonicalRecord).where(CanonicalRecord.title == "Curfew eased"))
    assert record.record_type == "feed_item" and record.watchlist_id is None and record.source_id == source.id
    assert record.evidence_id == raw.evidence_id
    assert record.retrieved_at.replace(tzinfo=timezone.utc) == NOW
    artefact = db.scalar(select(DerivedArtefact).where(DerivedArtefact.artefact_id == record.processing_quality["artefact_id"]))
    assert artefact.kind == "FEED_ENTRY" and artefact.raw_object_id == raw.id and artefact.processor == "feed_ingest"
    assert record.sha256 == artefact.sha256 and record.processing_quality["entry_id"] == "a1"
    assert store.get(artefact.object_uri) == canonical_json({"id": "a1", "title": "Curfew eased",
                                                              "summary": "SRINAGAR, Dec 17 — Authorities relaxed restrictions."})
    placement = db.scalar(select(RecordPlacement).where(RecordPlacement.record_id == record.record_id))
    assert (placement.place_name, placement.method, placement.placer_version) == ("Srinagar", "DATELINE", "gazetteer-1")
    unplaced = db.scalar(select(RecordPlacement).join(CanonicalRecord, CanonicalRecord.record_id == RecordPlacement.record_id)
                         .where(CanonicalRecord.title == "Markets rally"))
    assert unplaced.method == "UNPLACED" and unplaced.latitude is None
    assert db.scalar(select(func.count()).select_from(DuplicateClusterMember)) == 2


def test_ingest_strips_html(db, store, gaz):
    source, job = worldwide(db)
    run(db, store, gaz, source, job,
        item("h1", "Blast in <b>Kabul</b> &amp; Herat", "<p>Officials said&#8217;s <script>x()</script>more.</p>"))
    record = db.scalar(select(CanonicalRecord))
    assert record.title == "Blast in Kabul & Herat"
    assert "<" not in record.plain_text and "&amp;" not in record.plain_text and "x()" not in record.plain_text
    assert "Officials said’s more." in record.plain_text
    placement = db.scalar(select(RecordPlacement))
    assert placement.place_name == "Kabul"


def test_html_to_text():
    assert html_to_text("<p>A&nbsp;<i>b</i></p><p>c</p>") == "A b c"
    assert html_to_text("<style>p{}</style>Only &lt;this&gt;") == "Only <this>"
    assert html_to_text("") == "" and html_to_text(None) == ""


def test_ingest_skips_seen_entry_even_if_title_changed(db, store, gaz):
    source, job = worldwide(db)
    run(db, store, gaz, source, job, item("e1", "Delhi police arrest man"))
    second = run(db, store, gaz, source, job, item("e1", "Delhi police arrest man (updated)"), body=b"<rss>v2</rss>")
    assert second == IngestSummary(new_records=0, skipped=1, placed=0, unplaced=0)
    assert db.scalar(select(func.count()).select_from(CanonicalRecord)) == 1
    assert db.scalar(select(func.count()).select_from(RecordPlacement)) == 1


def test_ingest_skips_seen_url_with_new_entry_id(db, store, gaz):
    source, job = worldwide(db)
    run(db, store, gaz, source, job, item("guid-1", "Kabul talks", url="https://feeds.example.org/story"))
    second = run(db, store, gaz, source, job, item("guid-2", "Kabul talks", url="https://feeds.example.org/story"))
    assert second.skipped == 1 and second.new_records == 0


def test_same_entry_id_from_another_source_is_new(db, store, gaz):
    first, job1 = worldwide(db, "Feed A")
    second, job2 = worldwide(db, "Feed B")
    run(db, store, gaz, first, job1, item("shared-id", "Kabul talks resume"))
    assert run(db, store, gaz, second, job2, item("shared-id", "Kabul talks resume")).new_records == 1


def test_duplicate_entry_within_one_poll_stored_once(db, store, gaz):
    source, job = worldwide(db)
    summary = run(db, store, gaz, source, job, item("d1", "Kabul"), item("d1", "Kabul"))
    assert (summary.new_records, summary.skipped) == (1, 1)


def test_ingest_date_edge_cases(db, store, gaz):
    source, job = worldwide(db)
    run(db, store, gaz, source, job,
        item("t-none", "No date", published=None),
        item("t-future", "Far future", published=NOW + timedelta(hours=3)),
        item("t-soon", "Slightly ahead", published=NOW + timedelta(minutes=30)),
        item("t-past", "Past", published=NOW - timedelta(days=2)))
    dates = {r.title: r.published_at and r.published_at.replace(tzinfo=timezone.utc)
             for r in db.scalars(select(CanonicalRecord))}
    assert dates == {"No date": None, "Far future": NOW, "Slightly ahead": NOW + timedelta(minutes=30),
                     "Past": NOW - timedelta(days=2)}


def test_each_item_distinct_sha(db, store, gaz):
    source, job = worldwide(db)
    run(db, store, gaz, source, job, item("s1", "One"), item("s2", "Two"), item("s3", "Three"))
    shas = [r.sha256 for r in db.scalars(select(CanonicalRecord))]
    assert len(set(shas)) == 3 and all(len(s) == 64 for s in shas)


def test_title_only_items_do_not_cluster_together(db, store, gaz):
    source, job = worldwide(db, adapter="hackernews")
    run(db, store, gaz, source, job, item("hn1", "Show HN: a parser"), item("hn2", "Ask HN: hiring?"))
    clusters = {m.cluster_id for m in db.scalars(select(DuplicateClusterMember))}
    assert len(clusters) == 2


def test_syndicated_copy_clusters(db, store, gaz):
    text = "Rescue teams reached Herat on Monday after floods forced thousands from their homes."
    a, job_a = worldwide(db, "Agency A")
    b, job_b = worldwide(db, "Agency B")
    run(db, store, gaz, a, job_a, item("x1", "Floods in Herat", text, url="https://a.example/1"))
    run(db, store, gaz, b, job_b, item("y9", "Floods in Herat", f"<p>{text}</p>", url="https://b.example/9"))
    members = list(db.scalars(select(DuplicateClusterMember)))
    assert len(members) == 2 and len({m.cluster_id for m in members}) == 1


def test_worldwide_never_clusters_with_watchlist_record(db, store, gaz):
    text = "Delhi police arrest man after protest\n\nOfficers detained a man near the parliament on Tuesday."
    watchlist = Watchlist(name="Mine", created_by=uuid.uuid4())
    db.add(watchlist); db.flush()
    db.add(CanonicalRecord(record_id="wl-1", evidence_id="EV-WL", watchlist_id=watchlist.id, record_type="text",
                           title="Delhi police arrest man after protest", plain_text=text,
                           canonical_url="https://feeds.example.org/w1", sha256="a" * 64))
    db.commit()
    process(db, "wl-1")
    source, job = worldwide(db)
    run(db, store, gaz, source, job, item("w1", "Delhi police arrest man after protest",
                                          "Officers detained a man near the parliament on Tuesday.",
                                          url="https://feeds.example.org/w1"))
    members = {m.record_id: m.cluster_id for m in db.scalars(select(DuplicateClusterMember))}
    assert len(members) == 2 and len(set(members.values())) == 2


def test_empty_text_records_never_cluster(db):
    for n in (1, 2):
        db.add(CanonicalRecord(record_id=f"empty-{n}", evidence_id=f"EV-{n}", record_type="text", title="",
                               plain_text="", sha256=f"{n}" * 64))
    db.commit()
    process(db, "empty-1"); process(db, "empty-2")
    assert len({m.cluster_id for m in db.scalars(select(DuplicateClusterMember))}) == 2


def test_not_modified_stores_nothing(db, store, gaz):
    source, job = worldwide(db)
    unchanged = AdapterResult(fetch=None, items=[], checkpoint_before={}, checkpoint_after={}, not_modified=True)
    assert ingest(db, job, source, unchanged, object_store=store, gazetteer=gaz, now=NOW) == IngestSummary(0, 0, 0, 0)
    assert db.scalar(select(func.count()).select_from(RawObject)) == 0


def test_feed_point_is_exact(db, store, gaz):
    source, job = worldwide(db, adapter="usgs")
    run(db, store, gaz, source, job, item("q1", "M 5.1 - 10 km S of Somewhere", point=(-33.45, -70.66)))
    placement = db.scalar(select(RecordPlacement))
    assert (placement.method, placement.latitude, placement.longitude) == ("FEED_COORDINATES", -33.45, -70.66)


def test_preserve_records_real_adapter_type(db, store):
    source, job = worldwide(db, adapter="hackernews")
    value = {"body": b"{}", "requested_url": "https://hn.algolia.com/api", "final_url": "https://hn.algolia.com/api",
             "content_type": "application/json", "status_code": 200, "headers": {}, "redirect_chain": [],
             "checkpoint_before": {}, "checkpoint_after": {}}
    saved = preserve(db, job, source, value, object_store=store, adapter_type="HACKERNEWS")
    raw = db.scalar(select(RawObject).where(RawObject.evidence_id == saved["evidence_id"]))
    provenance = db.scalar(select(CollectionProvenance).where(CollectionProvenance.raw_object_id == raw.id))
    assert raw.adapter_type == provenance.adapter_type == "HACKERNEWS"
    assert provenance.collection_method == "hackernews" and raw.watchlist_id is None


def test_preserve_tolerates_planless_job_without_warning(db, store, recwarn):
    source, job = worldwide(db)
    value = {"body": b"x", "requested_url": "https://feeds.example.org/rss", "final_url": "https://feeds.example.org/rss",
             "content_type": "text/xml", "status_code": 200, "headers": {}, "redirect_chain": [],
             "checkpoint_before": {}, "checkpoint_after": {}}
    preserve(db, job, source, value, object_store=store)
    assert not [w for w in recwarn if "None" in str(w.message)]


def test_canonical_json_is_stable():
    assert canonical_json({"b": 1, "a": "é"}) == canonical_json({"a": "é", "b": 1}) == '{"a":"é","b":1}'.encode()
    assert json.loads(canonical_json({"when": datetime(2026, 1, 1, tzinfo=timezone.utc)}))["when"].startswith("2026-01-01")


def test_real_rss_adapter_output_ingests_end_to_end(db, store, gaz):
    """Integration: rss.collect_feed (the real adapter, fixture bytes) -> ingest -> records, artefacts, placements."""
    from backend.app.collectors.adapters.rss import collect_feed
    from backend.app.collectors.types import SourceSpec

    body = (ROOT / "tests" / "fixtures" / "feeds" / "bbc_world_rss.xml").read_bytes()
    url = "https://feeds.example.org/rss"

    def fetch(target, allowed_domains, *, headers=None, **_):
        return FetchResult(target, target, 200, "application/rss+xml", {}, body, [])

    source, job = worldwide(db)
    spec = SourceSpec.from_source(source)
    polled = collect_feed(spec, {}, fetch=fetch)
    first = ingest(db, job, source, polled, object_store=store, gazetteer=gaz, now=NOW)
    assert first.new_records == len(polled.items) > 0 and first.placed + first.unplaced == first.new_records
    records = list(db.scalars(select(CanonicalRecord)))
    assert all(r.processing_quality["artefact_id"].startswith("DA-") for r in records)
    assert db.scalar(select(func.count()).select_from(RecordPlacement)) == len(records)
    assert all("<" not in r.title for r in records)
    again = ingest(db, job, source, collect_feed(spec, {}, fetch=fetch), object_store=store, gazetteer=gaz, now=NOW)
    assert (again.new_records, again.skipped) == (0, len(polled.items))


def test_record_is_never_committed_without_its_placement(db, store, gaz, monkeypatch):
    """Review finding 5: dedup committed the record before its placement, so a failure in between left a record that
    was never pinned, never counted as unplaced, and never retried (later polls skip entries already seen)."""
    import backend.app.services.feed_ingest as feed_ingest
    source, job = worldwide(db)

    def broken_place(*args, **kwargs):
        raise RuntimeError("placer crashed")

    monkeypatch.setattr(feed_ingest, "place", broken_place)
    with pytest.raises(RuntimeError):
        run(db, store, gaz, source, job, item("crash-1", "Curfew eased"))
    db.rollback()
    assert db.scalar(select(func.count()).select_from(CanonicalRecord)) == 0
    monkeypatch.undo()
    assert run(db, store, gaz, source, job, item("crash-1", "Curfew eased")).new_records == 1  # retried on the next poll
