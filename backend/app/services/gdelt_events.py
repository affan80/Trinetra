# SPDX-License-Identifier: AGPL-3.0-only
# Ported from orodruin@a8ae009:backend/app/api/events.py
"""GDELT events and actors (#95): storing a poll's events, and the read model behind GET /api/v1/gdelt/events.

Events are stored after feed ingest has created the article records, so each event links to its article's record.
Visibility follows the record rule (live news map §7.4): everyone sees events from a WORLDWIDE source, ADMIN sees all.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, aliased

from backend.app.collectors.cameo import quad_label, root_label
from backend.app.collectors.types import AdapterResult
from backend.app.db.models import CanonicalRecord, GdeltActor, GdeltEvent, Source
from backend.app.services.feed_ingest import record_id_for
from backend.app.services.overview import _public_url

CHUNK = 500  # bound on IN (...) parameters per query


def _chunks(values: list):
    for start in range(0, len(values), CHUNK):
        yield values[start:start + CHUNK]


def _actor_key(actor: dict) -> str | None:
    return actor.get("code") or actor.get("name")


def store(db: Session, source: Source, result: AdapterResult) -> int:
    """Store every event of a poll with its actors; events already stored are skipped. Returns the number added."""
    pairs = [(item, event) for item in result.items for event in item.raw.get("events", [])]
    if result.not_modified or not pairs:
        return 0
    ids = [event["global_event_id"] for _, event in pairs]
    existing = {found for chunk in _chunks(ids)
                for found in db.scalars(select(GdeltEvent.global_event_id).where(GdeltEvent.global_event_id.in_(chunk)))}
    wanted_records = list({record_id_for(source.id, item.entry_id) for item, _ in pairs})
    records = {found for chunk in _chunks(wanted_records)
               for found in db.scalars(select(CanonicalRecord.record_id).where(CanonicalRecord.record_id.in_(chunk)))}
    keys = list({key for _, event in pairs for key in (_actor_key(event["actor1"]), _actor_key(event["actor2"])) if key})
    actors = {actor.code: actor for chunk in _chunks(keys)
              for actor in db.scalars(select(GdeltActor).where(GdeltActor.code.in_(chunk)))}

    def actor_id(actor: dict):
        key = _actor_key(actor)
        if not key:
            return None
        if key not in actors:
            actors[key] = GdeltActor(code=key[:120], name=(actor.get("name") or key)[:255],
                                     country_code=actor.get("country_code"), type_code=actor.get("type_code"))
            db.add(actors[key])
            db.flush()
        return actors[key].id

    added = 0
    for item, event in pairs:
        if event["global_event_id"] in existing:
            continue
        existing.add(event["global_event_id"])
        record_id = record_id_for(source.id, item.entry_id)
        db.add(GdeltEvent(
            global_event_id=event["global_event_id"], record_id=record_id if record_id in records else None,
            source_id=source.id, sqldate=event["sqldate"],
            date_added=datetime.fromisoformat(event["date_added"]) if event["date_added"] else None,
            event_code=event["event_code"], event_base_code=event["event_base_code"],
            event_root_code=event["event_root_code"], quad_class=event["quad_class"], goldstein=event["goldstein"],
            avg_tone=event["avg_tone"], num_mentions=event["num_mentions"], num_sources=event["num_sources"],
            num_articles=event["num_articles"], actor1_id=actor_id(event["actor1"]), actor2_id=actor_id(event["actor2"]),
            geo_type=event["geo_type"], geo_fullname=event["geo_fullname"], geo_country=event["geo_country"],
            latitude=event["latitude"], longitude=event["longitude"], source_url=event["source_url"],
        ))
        added += 1
    db.commit()
    return added


def list_events(db: Session, user, *, since: datetime, root_code: str | None, quad_class: int | None,
                country: str | None, actor: str | None, bbox: tuple[float, float, float, float] | None,
                limit: int) -> list[dict]:
    """Visible events newest first, in one query."""
    actor1, actor2 = aliased(GdeltActor), aliased(GdeltActor)
    query = (select(GdeltEvent, actor1.name, actor2.name)
             .outerjoin(actor1, actor1.id == GdeltEvent.actor1_id)
             .outerjoin(actor2, actor2.id == GdeltEvent.actor2_id)
             .where(GdeltEvent.date_added >= since))
    if user.role.value != "ADMIN":
        worldwide = aliased(Source)
        query = query.where(GdeltEvent.source_id.in_(select(worldwide.id).where(worldwide.scope == "WORLDWIDE")))
    if root_code:
        query = query.where(GdeltEvent.event_root_code == root_code.zfill(2))
    if quad_class:
        query = query.where(GdeltEvent.quad_class == quad_class)
    if country:
        query = query.where(GdeltEvent.geo_country == country.upper())
    if actor:
        like = f"%{actor}%"
        query = query.where(or_(actor1.name.ilike(like), actor2.name.ilike(like)))
    if bbox:
        west, south, east, north = bbox
        query = query.where(GdeltEvent.longitude.between(west, east), GdeltEvent.latitude.between(south, north))
    rows = db.execute(query.order_by(GdeltEvent.date_added.desc(), GdeltEvent.global_event_id.desc()).limit(limit)).all()
    return [{
        "id": event.global_event_id, "record_id": event.record_id, "sqldate": event.sqldate,
        "date_added": event.date_added.isoformat() if event.date_added else None,
        "event_code": event.event_code, "event_root_code": event.event_root_code,
        "event_root_label": root_label(event.event_root_code), "quad_class": event.quad_class,
        "quad_label": quad_label(event.quad_class), "goldstein": event.goldstein, "avg_tone": event.avg_tone,
        "num_mentions": event.num_mentions, "num_sources": event.num_sources, "num_articles": event.num_articles,
        "actor1": actor1_name, "actor2": actor2_name, "geo_fullname": event.geo_fullname,
        "geo_country": event.geo_country, "lat": event.latitude, "lon": event.longitude,
        "source_url": _public_url(event.source_url),
    } for event, actor1_name, actor2_name in rows]
