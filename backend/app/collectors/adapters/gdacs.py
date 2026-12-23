# SPDX-License-Identifier: AGPL-3.0-only
# Ported from orodruin@a8ae009:backend/app/ingest/gdacs.py
"""GDACS disaster alerts (#96): the open EVENTS4APP list, keyless. Earthquakes, tropical cyclones, floods, volcanoes,
droughts and wildfires, scored Green, Orange or Red.

One item per episode (an update of the event, ``{eventtype}{eventid}-{episodeid}``) at the event's point, EXACT.
Orodruin overwrote the alert level in place; here each episode is kept as its own evidence, so a raised alert is a new
record. GDACS dates carry no offset and are UTC; ``published`` is when the episode was issued (``datemodified``).
"""
from typing import Callable

from backend.app.collectors.adapters._json_api import collect_json, iso_utc, require_list
from backend.app.collectors.adapters.usgs import valid_point
from backend.app.collectors.polite import polite_fetch
from backend.app.collectors.types import AdapterResult, FeedItem, SourceSpec

RAW_PROPERTIES = ("eventtype", "eventid", "episodeid", "alertlevel", "alertscore", "episodealertlevel", "name",
                  "country", "iso3", "fromdate", "todate", "datemodified", "iscurrent", "severitydata", "glide")


def _items(data) -> list[FeedItem]:
    items = []
    for feature in require_list(data["features"], "features"):
        geometry = feature.get("geometry") or {}
        coordinates = geometry.get("coordinates") or []
        if geometry.get("type") != "Point" or len(coordinates) < 2 or not valid_point(coordinates[1], coordinates[0]):
            continue
        props = feature.get("properties") or {}
        event_type, event_id = props.get("eventtype"), props.get("eventid")
        if not event_type or event_id is None:
            continue
        name = (props.get("name") or props.get("description") or f"{event_type} {event_id}").strip()
        level = (props.get("alertlevel") or "").strip()
        severity = ((props.get("severitydata") or {}).get("severitytext") or "").strip()
        description = (props.get("htmldescription") or "").strip()
        links = props.get("url") or {}
        items.append(FeedItem(
            entry_id=f"{event_type}{event_id}-{props.get('episodeid', '')}",
            title=f"{name} ({level} alert)" if level else name,
            url=links.get("report") if isinstance(links, dict) else None,
            published=iso_utc(props.get("datemodified")) or iso_utc(props.get("fromdate")),
            summary=" ".join(part for part in (severity + "." if severity else "", description) if part),
            author=None,
            point=(float(coordinates[1]), float(coordinates[0])),
            point_precision="EXACT",
            point_name=(props.get("country") or "").strip() or None,
            alert_level=level.lower() or None,
            raw={key: props.get(key) for key in RAW_PROPERTIES if key in props} | {"coordinates": coordinates[:2]},
        ))
    return items


def collect(spec: SourceSpec, checkpoint: dict | None, *, fetch: Callable = polite_fetch) -> AdapterResult:
    return collect_json(spec, checkpoint, fetch, _items)
