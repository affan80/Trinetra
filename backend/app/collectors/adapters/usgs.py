# SPDX-License-Identifier: AGPL-3.0-only
# Ported from orodruin@a8ae009:backend/app/api/quakes.py
"""USGS earthquakes (#96): the public GeoJSON summary feeds, free and keyless, updated every minute.

One item per earthquake at its epicentre (an EXACT point). GeoJSON coordinates are ``[lon, lat, depth_km]`` and
``properties.time`` is epoch milliseconds (UTC).
"""
from typing import Callable

from backend.app.collectors.adapters._json_api import collect_json, epoch_utc, require_list
from backend.app.collectors.polite import polite_fetch
from backend.app.collectors.types import AdapterResult, FeedItem, SourceSpec

RAW_PROPERTIES = ("mag", "magType", "place", "time", "updated", "url", "title", "alert", "tsunami", "status", "type",
                  "sig", "net", "code")


def valid_point(lat, lon) -> bool:
    return (isinstance(lat, (int, float)) and isinstance(lon, (int, float)) and not isinstance(lat, bool)
            and not isinstance(lon, bool) and -90 <= lat <= 90 and -180 <= lon <= 180)


def _summary(props: dict, depth) -> str:
    parts = []
    if props.get("mag") is not None:
        parts.append(f"Magnitude {props['mag']} {props.get('magType') or ''}".rstrip())
    if isinstance(depth, (int, float)):
        parts.append(f"depth {depth:.1f} km")
    text = ", ".join(parts) + "." if parts else ""
    if props.get("alert"):
        text += f" PAGER alert: {props['alert']}."
    if props.get("tsunami"):
        text += " Tsunami flag set."
    if props.get("status"):
        text += f" Review status: {props['status']}."
    return text.strip()


def _items(data) -> list[FeedItem]:
    items = []
    for feature in require_list(data["features"], "features"):
        geometry = feature.get("geometry") or {}
        coordinates = geometry.get("coordinates") or []
        if geometry.get("type") != "Point" or len(coordinates) < 2 or not valid_point(coordinates[1], coordinates[0]):
            continue
        props = feature.get("properties") or {}
        entry_id = str(feature.get("id") or "")
        if not entry_id:
            continue
        depth = coordinates[2] if len(coordinates) > 2 else None
        items.append(FeedItem(
            entry_id=entry_id,
            title=(props.get("title") or props.get("place") or entry_id).strip(),
            url=props.get("url"),
            published=epoch_utc(props["time"] / 1000) if isinstance(props.get("time"), (int, float)) else None,
            summary=_summary(props, depth),
            author=None,
            point=(float(coordinates[1]), float(coordinates[0])),
            point_precision="EXACT",
            point_name=props.get("place") or None,
            alert_level=(props.get("alert") or "").lower() or None,
            raw={"id": entry_id, "geometry": {"type": "Point", "coordinates": coordinates[:3]},
                 "properties": {key: props.get(key) for key in RAW_PROPERTIES if key in props}},
        ))
    return items


def collect(spec: SourceSpec, checkpoint: dict | None, *, fetch: Callable = polite_fetch) -> AdapterResult:
    return collect_json(spec, checkpoint, fetch, _items)
