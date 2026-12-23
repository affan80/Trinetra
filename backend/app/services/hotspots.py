# SPDX-License-Identifier: AGPL-3.0-only
# Ported from orodruin@a8ae009:backend/app/api/hotspots.py
"""Threat hotspots (#102): a weighted spatial aggregation of recent GDELT events, reinforced by FIRMS fires.

Formula ``hotspots-v1``:

- The map is cut into ``cell``-degree cells centred on multiples of ``cell``. A point belongs to the cell
  ``(floor(lat / cell + 0.5) * cell, floor(lon / cell + 0.5) * cell)`` (halves round up).
- Each GDELT event added in the last ``window_hours`` adds ``W[quad_class] * (1 + min(num_mentions, 30) / 30)``, with
  W = {4 material conflict: 5.0, 3 verbal conflict: 2.0, 2 material cooperation: 1.0, 1 verbal cooperation: 0.6} and
  1.0 for an unknown class. At most the 25,000 newest events are read.
- Each FIRMS detection in the last ``min(window_hours, 72)`` hours adds ``0.3 + min(frp, 100) / 100``, but only to a
  cell that already has an event (fires reinforce, they do not create hotspots).
- Scores are rounded to one decimal. Cells are ordered by score, then latitude, then longitude, so equal scores come
  out in the same order every time. A cell's country and place are its most frequent, ties broken alphabetically.

Visibility: ADMIN sees everything; everyone else sees events and fires collected from WORLDWIDE sources.
"""
from __future__ import annotations

import math
from collections import Counter
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.db.models import FireDetection, GdeltEvent, Source

FORMULA = "hotspots-v1"
WEIGHT = {4: 5.0, 3: 2.0, 2: 1.0, 1: 0.6}
MENTIONS_CAP = 30
EVENT_CAP = 25_000
FIRE_WINDOW_HOURS = 72


def _snap(value: float, cell: float) -> float:
    return round(math.floor(value / cell + 0.5) * cell, 6)


def _most_common(counter: Counter) -> str | None:
    return min(counter.items(), key=lambda item: (-item[1], item[0]))[0] if counter else None


def _visible(query, user, source_column):
    if user.role.value == "ADMIN":
        return query
    return query.join(Source, Source.id == source_column).where(Source.scope == "WORLDWIDE")


def hotspots(db: Session, user, *, now: datetime | None = None, window_hours: int = 48, cell: float = 2.0,
             limit: int = 12, include_fires: bool = True) -> dict:
    now = now or datetime.now(timezone.utc)
    events = db.execute(_visible(
        select(GdeltEvent.latitude, GdeltEvent.longitude, GdeltEvent.quad_class, GdeltEvent.geo_country,
               GdeltEvent.geo_fullname, GdeltEvent.num_mentions), user, GdeltEvent.source_id)
        .where(GdeltEvent.latitude.is_not(None), GdeltEvent.longitude.is_not(None),
               GdeltEvent.date_added >= now - timedelta(hours=window_hours))
        .order_by(GdeltEvent.date_added.desc(), GdeltEvent.global_event_id.desc())
        .limit(EVENT_CAP)).all()
    cells: dict[tuple[float, float], dict] = {}
    for lat, lon, quad, country, place, mentions in events:
        c = cells.setdefault((_snap(lat, cell), _snap(lon, cell)),
                             {"score": 0.0, "events": 0, "fires": 0, "countries": Counter(), "places": Counter()})
        c["score"] += WEIGHT.get(quad, 1.0) * (1 + min(mentions or 0, MENTIONS_CAP) / MENTIONS_CAP)
        c["events"] += 1
        if country:
            c["countries"][country] += 1
        if place:
            c["places"][place] += 1
    if include_fires and cells:
        fires = db.execute(_visible(select(FireDetection.latitude, FireDetection.longitude, FireDetection.frp), user,
                                    FireDetection.source_id)
                           .where(FireDetection.acquired_at >= now - timedelta(hours=min(window_hours, FIRE_WINDOW_HOURS))))
        for lat, lon, frp in fires:
            c = cells.get((_snap(lat, cell), _snap(lon, cell)))
            if c is not None:
                c["fires"] += 1
                c["score"] += 0.3 + min(frp or 0, 100) / 100
    out = [{"latitude": lat, "longitude": lon, "score": round(c["score"], 1), "events": c["events"], "fires": c["fires"],
            "country": _most_common(c["countries"]), "place": _most_common(c["places"])}
           for (lat, lon), c in cells.items()]
    out.sort(key=lambda h: (-h["score"], h["latitude"], h["longitude"]))
    return {"formula": FORMULA, "window_hours": window_hours, "cell_degrees": cell, "hotspots": out[:limit]}
