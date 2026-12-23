"""Turn one adapter poll into evidence, records, dedup decisions and placements (live news map plan Task 9).

For a poll that returned a body:

1. the fetched bytes are preserved once as a raw object with provenance (``evidence_service.preserve``);
2. each new item's source fields are stored as a ``FEED_ENTRY`` derived artefact of that raw object;
3. a worldwide canonical record (``watchlist_id`` NULL, ``record_type`` ``feed_item``) points at both;
4. the dedup pipeline runs, and a placement row is added.

Idempotent per source: the record id is derived from ``(source_id, entry_id)``, so an entry seen again, even with an
edited title, is skipped; an entry whose id changed but whose URL is already stored for the source is skipped too.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from html.parser import HTMLParser

from sqlalchemy import select

from backend.app.collectors.types import AdapterResult, FeedItem
from backend.app.db.models import CanonicalRecord, RawObject, RecordPlacement
from backend.app.dedup.services.dedup_pipeline import process as dedup
from backend.app.geo.gazetteer import Gazetteer
from backend.app.geo.placer import place
from backend.app.services.evidence_service import derive, preserve

PROCESSOR = "feed_ingest"
PROCESSOR_VERSION = "1"
FUTURE_TOLERANCE = timedelta(hours=1)


@dataclass(frozen=True)
class IngestSummary:
    new_records: int
    skipped: int
    placed: int
    unplaced: int


def canonical_json(value) -> bytes:
    """Stable bytes for a JSON-like value: sorted keys, no whitespace, UTF-8, datetimes as ISO 8601."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      default=lambda o: o.isoformat() if isinstance(o, datetime) else str(o)).encode("utf-8")


class _TextExtractor(HTMLParser):
    _SKIP = {"script", "style", "noscript", "template"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skipping = 0

    def handle_starttag(self, tag, attrs):
        if tag in self._SKIP:
            self._skipping += 1
        self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag in self._SKIP and self._skipping:
            self._skipping -= 1
        self.parts.append(" ")

    def handle_data(self, data):
        if not self._skipping:
            self.parts.append(data)


def html_to_text(value: str | None) -> str:
    """Plain text from feed HTML: tags dropped (script/style content too), entities decoded, whitespace collapsed."""
    if not value:
        return ""
    parser = _TextExtractor()
    parser.feed(value)
    parser.close()
    return " ".join("".join(parser.parts).replace("\xa0", " ").split())


def record_id_for(source_id, entry_id: str) -> str:
    return "FEED-" + hashlib.sha256(f"{source_id}\n{entry_id}".encode("utf-8")).hexdigest()[:40]


def _published(item: FeedItem, now: datetime) -> datetime | None:
    if item.published is None:
        return None
    return now if item.published > now + FUTURE_TOLERANCE else item.published


def _seen(db, source, items: list[FeedItem]) -> tuple[set[str], set[str]]:
    ids = [record_id_for(source.id, item.entry_id) for item in items]
    urls = [item.url for item in items if item.url]
    seen_ids = set(db.scalars(select(CanonicalRecord.record_id).where(CanonicalRecord.record_id.in_(ids)))) if ids else set()
    seen_urls = set(db.scalars(select(CanonicalRecord.canonical_url).where(
        CanonicalRecord.source_id == source.id, CanonicalRecord.canonical_url.in_(urls)))) if urls else set()
    return seen_ids, seen_urls


def ingest(db, job, source, result: AdapterResult, *, object_store, gazetteer: Gazetteer, now: datetime) -> IngestSummary:
    if result.not_modified or result.fetch is None:
        return IngestSummary(0, 0, 0, 0)
    response = result.fetch
    saved = preserve(db, job, source, {
        "body": response.body, "requested_url": response.requested_url, "final_url": response.final_url,
        "content_type": response.content_type, "status_code": response.status_code, "headers": response.headers,
        "redirect_chain": response.redirect_chain, "checkpoint_before": result.checkpoint_before,
        "checkpoint_after": result.checkpoint_after,
    }, object_store=object_store, adapter_type=source.adapter_name.upper())
    snapshot = db.scalar(select(RawObject).where(RawObject.evidence_id == saved["evidence_id"]))

    seen_ids, seen_urls = _seen(db, source, result.items)
    new = skipped = placed = unplaced = 0
    for item in result.items:
        record_id = record_id_for(source.id, item.entry_id)
        if record_id in seen_ids or (item.url and item.url in seen_urls):
            skipped += 1
            continue
        seen_ids.add(record_id)
        if item.url:
            seen_urls.add(item.url)

        artefact = derive(db, snapshot, canonical_json(item.raw), kind="FEED_ENTRY", processor=PROCESSOR,
                          processor_version=PROCESSOR_VERSION, content_type="application/json",
                          object_store=object_store)
        title = html_to_text(item.title)
        summary = html_to_text(item.summary)
        # The title is part of the text: title-only items (most forum posts) would otherwise all share the
        # fingerprint of an empty string and be clustered together.
        plain_text = "\n\n".join(part for part in (title, summary) if part)
        db.add(CanonicalRecord(
            record_id=record_id, evidence_id=snapshot.evidence_id, source_id=source.id, watchlist_id=None,
            record_type="feed_item", canonical_url=item.url, title=title, plain_text=plain_text,
            published_at=_published(item, now), retrieved_at=now, sha256=artefact.sha256,
            processing_quality={"entry_id": item.entry_id, "artefact_id": artefact.artefact_id,
                                **({"alert_level": item.alert_level} if item.alert_level else {})},
            content_blocks=[{"type": "paragraph", "text": summary}] if summary else [],
        ))
        # Place before dedup: dedup commits, and the record must never be committed without its placement.
        placement = place(title, summary, item.point, gazetteer, point_precision=item.point_precision,
                          point_name=item.point_name)
        db.flush()
        db.add(RecordPlacement(record_id=record_id, latitude=placement.latitude, longitude=placement.longitude,
                               place_name=placement.place_name, country_code=placement.country_code,
                               geonames_id=placement.geonames_id, method=placement.method,
                               precision=placement.precision, evidence=placement.evidence,
                               placer_version=placement.placer_version))
        db.flush()
        dedup(db, record_id)
        db.commit()
        new += 1
        if placement.method == "UNPLACED":
            unplaced += 1
        else:
            placed += 1
    return IngestSummary(new_records=new, skipped=skipped, placed=placed, unplaced=unplaced)
