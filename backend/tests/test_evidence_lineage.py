"""Evidence contract (issue #45): provenance, multi-source references, derived artefacts, immutability."""
import hashlib
import uuid

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.db.database import Base
from backend.app.db.models import (
    CollectionJob, CollectionProvenance, DerivedArtefact, ImmutableEvidenceError, RawObject, Source,
)
from backend.app.services.evidence_service import derive, evidence_lineage, preserve, provenance_for
from backend.app.services.object_store import ObjectStore

BODY = b"<rss><item>Original public report</item></rss>"


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


@pytest.fixture
def store(tmp_path):
    return ObjectStore(str(tmp_path))


def make_job(db, name):
    source = Source(name=name, source_class="NEWS", adapter_name="rss")
    db.add(source)
    db.flush()
    job = CollectionJob(plan_id=uuid.uuid4(), profile_id=uuid.uuid4(), source_id=source.id,
                        fingerprint=uuid.uuid4().hex, query="q", language="en")
    db.add(job)
    db.flush()
    return job, source


def collect(db, store, name, body=BODY, url="https://example.org/feed"):
    job, source = make_job(db, name)
    saved = preserve(db, job, source, {
        "body": body, "requested_url": url, "final_url": url + "?final", "content_type": "application/rss+xml",
        "status_code": 200, "headers": {"etag": "abc"}, "redirect_chain": [url],
        "checkpoint_before": {}, "checkpoint_after": {"etag": "abc"},
    }, object_store=store, collector_version="test-collector-1.2")
    return db.scalar(select(RawObject).where(RawObject.evidence_id == saved["evidence_id"])), source


def test_preserve_records_bytes_hash_source_time_and_collector(db, store):
    raw, source = collect(db, store, "Feed A")
    assert raw.sha256 == hashlib.sha256(BODY).hexdigest()
    assert store.get(raw.object_uri) == BODY
    assert raw.content_length == len(BODY)
    assert raw.source_id == source.id
    assert raw.retrieved_at is not None
    assert raw.collector_version == "test-collector-1.2"
    [provenance] = provenance_for(db, raw)
    assert provenance.source_id == source.id
    assert provenance.requested_url == "https://example.org/feed"
    assert provenance.final_url == "https://example.org/feed?final"
    assert provenance.redirect_chain == ["https://example.org/feed"]
    assert provenance.collector_version == "test-collector-1.2"


def test_same_bytes_from_two_sources_share_one_object_and_keep_both_provenances(db, store, tmp_path):
    first, source_a = collect(db, store, "Feed A", url="https://a.example/feed")
    second, source_b = collect(db, store, "Feed B", url="https://b.example/feed")
    assert first.evidence_id != second.evidence_id
    assert first.object_uri == second.object_uri
    assert len([p for p in tmp_path.rglob("*") if p.is_file()]) == 1
    sources = {(p.source_id, p.requested_url) for p in provenance_for(db, first)}
    assert sources == {(source_a.id, "https://a.example/feed"), (source_b.id, "https://b.example/feed")}
    assert {p.source_id for p in provenance_for(db, second)} == {source_a.id, source_b.id}


def test_derivative_is_stored_separately_and_never_touches_the_original(db, store):
    raw, _ = collect(db, store, "Feed A")
    before = {c.name: getattr(raw, c.name) for c in RawObject.__table__.columns}
    artefact = derive(db, raw, b"Original public report", kind="PARSED_TEXT", processor="rss-parser",
                      processor_version="2.0", content_type="text/plain", object_store=store)
    assert artefact.raw_object_id == raw.id
    assert artefact.object_uri != raw.object_uri
    assert artefact.sha256 == hashlib.sha256(b"Original public report").hexdigest()
    assert store.get(artefact.object_uri) == b"Original public report"
    assert store.verify(raw.object_uri, raw.sha256) == "ok"
    db.refresh(raw)
    assert {c.name: getattr(raw, c.name) for c in RawObject.__table__.columns} == before


def test_derivatives_chain_and_appear_in_lineage(db, store):
    raw, source = collect(db, store, "Feed A")
    parsed = derive(db, raw, b"Bonjour", kind="PARSED_TEXT", processor="rss-parser", processor_version="2.0",
                    content_type="text/plain", object_store=store)
    translated = derive(db, raw, b"Hello", kind="TRANSLATION", processor="translator", processor_version="1.1",
                        content_type="text/plain", object_store=store, parent=parsed, parameters={"target": "en"})
    assert translated.parent_artefact_id == parsed.id
    lineage = evidence_lineage(db, raw)
    assert lineage["evidence"]["evidence_id"] == raw.evidence_id
    assert lineage["evidence"]["sha256"] == raw.sha256
    assert [p["source_id"] for p in lineage["provenance"]] == [str(source.id)]
    assert [(d["kind"], d["parent_artefact_id"]) for d in lineage["derivatives"]] == [
        ("PARSED_TEXT", None), ("TRANSLATION", parsed.artefact_id)]
    assert lineage["derivatives"][1]["parameters"] == {"target": "en"}


def test_derive_rejects_a_parent_from_another_original(db, store):
    raw_a, _ = collect(db, store, "Feed A", body=b"a")
    raw_b, _ = collect(db, store, "Feed B", body=b"b")
    parent = derive(db, raw_a, b"x", kind="PARSED_TEXT", processor="p", processor_version="1",
                    content_type="text/plain", object_store=store)
    with pytest.raises(ValueError):
        derive(db, raw_b, b"y", kind="TRANSLATION", processor="t", processor_version="1",
               content_type="text/plain", object_store=store, parent=parent)


def test_lineage_hides_provenance_the_caller_may_not_see(db, store):
    raw, source_a = collect(db, store, "Feed A")
    collect(db, store, "Feed B")
    lineage = evidence_lineage(db, raw, can_see=lambda other: other.source_id == source_a.id)
    assert [p["source_id"] for p in lineage["provenance"]] == [str(source_a.id)]


def test_original_evidence_content_is_immutable(db, store):
    raw, _ = collect(db, store, "Feed A")
    raw.malware_status = "CLEAN"  # scan results may still be recorded
    db.commit()
    raw.sha256 = "0" * 64
    with pytest.raises(ImmutableEvidenceError):
        db.flush()
    db.rollback()
    raw.object_uri = "file:///elsewhere"
    with pytest.raises(ImmutableEvidenceError):
        db.flush()


def test_original_evidence_cannot_be_deleted(db, store):
    raw, _ = collect(db, store, "Feed A")
    db.delete(raw)
    with pytest.raises(ImmutableEvidenceError):
        db.flush()


def test_provenance_and_derivatives_are_immutable(db, store):
    raw, _ = collect(db, store, "Feed A")
    [provenance] = provenance_for(db, raw)
    provenance.final_url = "https://rewritten.example"
    with pytest.raises(ImmutableEvidenceError):
        db.flush()
    db.rollback()
    artefact = derive(db, raw, b"t", kind="PARSED_TEXT", processor="p", processor_version="1",
                      content_type="text/plain", object_store=store)
    artefact.sha256 = "0" * 64
    with pytest.raises(ImmutableEvidenceError):
        db.flush()
