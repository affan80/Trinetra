# SPDX-License-Identifier: AGPL-3.0-only
# Ported from orodruin@a8ae009:backend/app/api/eonet.py
"""NASA EONET natural events (#96): storms, volcanoes, wildfires, sea and lake ice; open and keyless.

One item per event position: the event's newest geometry, keyed ``{id}@{date}``, so a storm that moves becomes a new
record at its new point. Its URL is the first source's page (else EONET's event link) with ``#{id}@{date}`` appended:
feed ingest skips a URL it has already seen, and sources are shared (a storm's every position cites the same warning,
icebergs cite one table), so the fragment keeps each position's URL its own while still opening the page.

A Point is EXACT. A Polygon becomes the centre of its outer ring, marked CITY (approximate), not EXACT. EONET serves
this JSON as ``application/rss+xml``; the body is parsed as JSON whatever the type says.
"""
from typing import Callable

from backend.app.collectors.adapters._json_api import collect_json, iso_utc, require_list
from backend.app.collectors.adapters.usgs import valid_point
from backend.app.collectors.polite import polite_fetch
from backend.app.collectors.types import AdapterResult, FeedItem, SourceSpec

AREA_NAME = "centre of the reported area"


def _newest_point(geometries: list) -> tuple[float, float, str, str | None, dict] | None:
    """(lat, lon, precision, date, geometry) of the newest geometry, or None."""
    if not geometries:
        return None
    geometry = geometries[-1] or {}
    kind, coordinates = geometry.get("type"), geometry.get("coordinates")
    if kind == "Point" and isinstance(coordinates, list) and len(coordinates) >= 2:
        lon, lat = coordinates[0], coordinates[1]
        if valid_point(lat, lon):
            return float(lat), float(lon), "EXACT", geometry.get("date"), geometry
    if kind == "Polygon" and isinstance(coordinates, list) and coordinates:
        ring = [point for point in coordinates[0] if isinstance(point, list) and len(point) >= 2]
        if len(ring) > 1 and ring[0] == ring[-1]:
            ring = ring[:-1]  # GeoJSON closes a ring by repeating its first vertex
        if ring:
            lat = sum(point[1] for point in ring) / len(ring)
            lon = sum(point[0] for point in ring) / len(ring)
            if valid_point(lat, lon):
                return lat, lon, "CITY", geometry.get("date"), geometry
    return None


def _items(data) -> list[FeedItem]:
    items = []
    for event in require_list(data["events"], "events"):
        newest = _newest_point(event.get("geometry") or [])
        event_id = event.get("id")
        if not newest or not event_id:
            continue
        lat, lon, precision, date, geometry = newest
        category = ((event.get("categories") or [{}])[0] or {}).get("title") or ""
        title = (event.get("title") or event_id).strip()
        sources = [source for source in (event.get("sources") or []) if isinstance(source, dict)]
        magnitude = ""
        if geometry.get("magnitudeValue") is not None:
            magnitude = f" Magnitude {geometry['magnitudeValue']} {geometry.get('magnitudeUnit') or ''}".rstrip() + "."
        source_ids = ", ".join(source.get("id") for source in sources if source.get("id"))
        entry_id = f"{event_id}@{date or ''}"
        page = (sources[0].get("url") if sources else None) or event.get("link")
        items.append(FeedItem(
            entry_id=entry_id,
            title=f"{title} ({category})" if category else title,
            url=f"{page.split('#', 1)[0]}#{entry_id}" if page else None,
            published=iso_utc(date),
            summary=(f"{category}. Observed {date}." if category else f"Observed {date}.") + magnitude
                    + (f" Reported by {source_ids}." if source_ids else ""),
            author=None,
            point=(lat, lon),
            point_precision=precision,
            point_name=AREA_NAME if precision != "EXACT" else None,
            raw={"id": event_id, "title": event.get("title"), "link": event.get("link"),
                 "categories": event.get("categories"), "sources": sources, "geometry": geometry},
        ))
    return items


def collect(spec: SourceSpec, checkpoint: dict | None, *, fetch: Callable = polite_fetch) -> AdapterResult:
    return collect_json(spec, checkpoint, fetch, _items)
