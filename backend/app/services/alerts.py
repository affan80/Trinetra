# SPDX-License-Identifier: AGPL-3.0-only
# Ported from orodruin@a8ae009:backend/app/api/alerts.py
"""The alert feed (#102): the most severe recent items across GDELT (#95) and the hazard layers (#96).

Kinds and severities (5 is most severe):

- ``conflict``: GDELT material-conflict events (quad class 4) with a point. 5 with 40+ mentions, 4 with 10-39, else 3.
- ``disaster``: hazard records (GDACS, USGS) whose alert level is red (5) or orange (4).
- ``fire``: FIRMS detections with fire radiative power of at least 100 MW (3).

Orodruin's emergency-aircraft alerts wait for the movement layers (#97).

Items are ordered by severity, then time (newest first), then kind and id, and paged with ``offset``. Each kind is
read in that same order with ``offset + limit + 1`` rows, so the merged page is exact. Visibility is applied in SQL:
records through the overview's record filter, events and fires through their source's scope (WORLDWIDE for everyone,
the rest ADMIN-only). Links leave the server only when they are absolute http(s) URLs.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import case, select
from sqlalchemy.orm import Session, aliased

from backend.app.collectors.cameo import root_label
from backend.app.db.models import CanonicalRecord, FireDetection, GdeltActor, GdeltEvent, RecordPlacement, Source
from backend.app.services.overview import _public_url, _record_filter

MAX_OFFSET = 1000
INTENSE_FIRE_MW = 100
ALERT_SEVERITY = {"red": 5, "orange": 4}


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _worldwide_only(query, user, source_column):
    if user.role.value == "ADMIN":
        return query
    return query.join(Source, Source.id == source_column).where(Source.scope == "WORLDWIDE")


def _conflicts(db, user, cutoff, rows):
    severity = case((GdeltEvent.num_mentions >= 40, 5), (GdeltEvent.num_mentions >= 10, 4), else_=3)
    actor1, actor2 = aliased(GdeltActor), aliased(GdeltActor)
    query = (select(GdeltEvent, severity.label("severity"), actor1.name, actor2.name)
             .outerjoin(actor1, actor1.id == GdeltEvent.actor1_id).outerjoin(actor2, actor2.id == GdeltEvent.actor2_id)
             .where(GdeltEvent.quad_class == 4, GdeltEvent.latitude.is_not(None), GdeltEvent.date_added >= cutoff))
    query = _worldwide_only(query, user, GdeltEvent.source_id)
    for event, level, name1, name2 in db.execute(query.order_by(severity.desc(), GdeltEvent.date_added.desc(),
                                                                GdeltEvent.global_event_id).limit(rows)):
        yield {"id": f"gdelt:{event.global_event_id}", "kind": "conflict", "severity": level,
               "title": f"{root_label(event.event_root_code)}: {name1 or '?'} → {name2 or '?'}",
               "place": event.geo_fullname or event.geo_country, "latitude": event.latitude,
               "longitude": event.longitude, "time": _utc(event.date_added), "source": "GDELT",
               "link": _public_url(event.source_url)}


def _disasters(db, user, cutoff, rows):
    level = CanonicalRecord.processing_quality["alert_level"].as_string()
    severity = case((level == "red", 5), else_=4)
    effective = CanonicalRecord.published_at
    newest = aliased(RecordPlacement)
    query = (select(CanonicalRecord, severity.label("severity"), Source.name, RecordPlacement)
             .join(Source, Source.id == CanonicalRecord.source_id)
             .outerjoin(RecordPlacement, RecordPlacement.record_id == CanonicalRecord.record_id)
             .where(level.in_(ALERT_SEVERITY), effective >= cutoff, *_record_filter(user),
                    ~select(newest.id).where(newest.record_id == RecordPlacement.record_id,
                                             newest.created_at > RecordPlacement.created_at).exists()))
    for record, sev, source_name, place in db.execute(query.order_by(severity.desc(), effective.desc(),
                                                                     CanonicalRecord.record_id).limit(rows)):
        yield {"id": f"record:{record.record_id}", "kind": "disaster", "severity": sev, "title": record.title,
               "place": place.place_name if place else None, "latitude": place.latitude if place else None,
               "longitude": place.longitude if place else None, "time": _utc(record.published_at),
               "source": source_name, "link": _public_url(record.canonical_url)}


def _fires(db, user, cutoff, rows):
    query = (select(FireDetection)
             .where(FireDetection.frp >= INTENSE_FIRE_MW, FireDetection.acquired_at >= cutoff))
    query = _worldwide_only(query, user, FireDetection.source_id)
    for fire in db.scalars(query.order_by(FireDetection.acquired_at.desc(), FireDetection.frp.desc(),
                                          FireDetection.id).limit(rows)):
        yield {"id": f"fire:{fire.id}", "kind": "fire", "severity": 3, "title": f"Intense fire — {fire.frp:.0f} MW",
               "place": None, "latitude": fire.latitude, "longitude": fire.longitude, "time": _utc(fire.acquired_at),
               "source": "FIRMS", "link": None}


def alert_feed(db: Session, user, *, now: datetime | None = None, hours: int = 24, limit: int = 40,
               offset: int = 0) -> dict:
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=hours)
    rows = offset + limit + 1
    merged = [*_conflicts(db, user, cutoff, rows), *_disasters(db, user, cutoff, rows), *_fires(db, user, cutoff, rows)]
    oldest = datetime.min.replace(tzinfo=timezone.utc)
    merged.sort(key=lambda item: (-item["severity"], -(item["time"] or oldest).timestamp(), item["kind"], item["id"]))
    page = merged[offset:offset + limit]
    more = len(merged) > offset + limit and offset + limit <= MAX_OFFSET
    for item in page:
        item["time"] = item["time"].isoformat() if item["time"] else None
    return {"items": page, "next_offset": offset + limit if more else None}
