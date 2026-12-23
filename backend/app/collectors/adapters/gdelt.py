# SPDX-License-Identifier: AGPL-3.0-only
# Ported from orodruin@a8ae009:backend/app/ingest/gdelt.py
"""GDELT 2.0 event export adapter (#95). Free, no key; a new slice every 15 minutes.

The source URL is ``lastupdate.txt``, which lists the latest export ZIP with its size and MD5. The ZIP is downloaded
through the polite, hardened fetch (robots.txt, size cap), checked against that MD5, and its 61-column TSV parsed.

One item per article (``SOURCEURL``): GDELT codes several events from one article, so the article is the record and
the map pin, placed at the ActionGeo point of its most-mentioned event; every event is kept in ``raw["events"]`` and
stored as rows by ``backend.app.services.gdelt_events.store``.

Column reference (GDELT 2.0 Event schema, 0-indexed):
  0  GLOBALEVENTID     1  SQLDATE
  5  Actor1Code        6  Actor1Name      7  Actor1CountryCode   12 Actor1Type1Code
  15 Actor2Code        16 Actor2Name      17 Actor2CountryCode   22 Actor2Type1Code
  26 EventCode         27 EventBaseCode   28 EventRootCode       29 QuadClass   30 GoldsteinScale
  31 NumMentions       32 NumSources      33 NumArticles         34 AvgTone
  51 ActionGeo_Type    52 ActionGeo_FullName  53 ActionGeo_CountryCode
  56 ActionGeo_Lat     57 ActionGeo_Long
  59 DATEADDED (YYYYMMDDHHMMSS, UTC)      60 SOURCEURL
"""

from __future__ import annotations

import csv
import hashlib
import io
import zipfile
from datetime import datetime, timedelta, timezone
from typing import Callable

from backend.app.collectors.cameo import quad_label, root_label
from backend.app.collectors.polite import polite_fetch
from backend.app.collectors.types import AdapterResult, CollectorError, FeedItem, InvalidFeed, SourceSpec

GDELT_MIN_COLS = 61
MAX_SLICE_BYTES = 10 * 1024 * 1024  # the hardened client's own cap; real slices are well under 1 MB
MAX_UNCOMPRESSED_BYTES = 100 * 1024 * 1024
SLICE_MINUTES = 15
# ActionGeo_Type -> placement precision. 1 country; 2 US state and 5 other first-order division are regions, shown
# as COUNTRY (the coarsest honest label); 3 US city and 4 other city are CITY. 0 or blank: no location.
PRECISION_BY_GEO_TYPE = {1: "COUNTRY", 2: "COUNTRY", 3: "CITY", 4: "CITY", 5: "COUNTRY"}


def _f(value: str) -> float | None:
    value = (value or "").strip()
    if not value:
        return None
    try:
        return float(value)
    except ValueError:
        return None


def _i(value: str) -> int | None:
    number = _f(value)
    return int(number) if number is not None else None


def _s(value: str) -> str | None:
    return (value or "").strip() or None


def _export_entry(listing: bytes) -> tuple[int, str, str]:
    """(size, md5, url) of the export ZIP named in lastupdate.txt."""
    for line in listing.decode("utf-8", errors="replace").splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[2].endswith(".export.CSV.zip") and parts[0].isdigit():
            return int(parts[0]), parts[1].lower(), parts[2]
    raise InvalidFeed("lastupdate.txt lists no export file")


def _rows(body: bytes):
    try:
        archive = zipfile.ZipFile(io.BytesIO(body))
    except zipfile.BadZipFile as error:
        raise InvalidFeed("export slice is not a ZIP archive") from error
    members = archive.infolist()
    if len(members) != 1:
        raise InvalidFeed(f"export slice has {len(members)} files, expected 1")
    if members[0].file_size > MAX_UNCOMPRESSED_BYTES:
        raise InvalidFeed("export slice uncompressed size is over the cap")
    with archive.open(members[0]) as handle:
        data = handle.read(MAX_UNCOMPRESSED_BYTES + 1)  # the header can lie; never inflate past the cap
    if len(data) > MAX_UNCOMPRESSED_BYTES:
        raise InvalidFeed("export slice uncompressed size is over the cap")
    for row in csv.reader(io.StringIO(data.decode("utf-8", errors="replace")), delimiter="\t"):
        if len(row) >= GDELT_MIN_COLS:
            yield row


def _event(row: list[str]) -> dict | None:
    try:
        event_id = int(row[0])
    except ValueError:
        return None
    try:
        date_added = datetime.strptime(row[59].strip(), "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
    except ValueError:
        date_added = None
    root = _s(row[28])
    quad = _i(row[29])
    return {
        "global_event_id": event_id, "sqldate": _i(row[1]),
        "date_added": date_added.isoformat() if date_added else None,
        "actor1": {"code": _s(row[5]), "name": _s(row[6]), "country_code": _s(row[7]), "type_code": _s(row[12])},
        "actor2": {"code": _s(row[15]), "name": _s(row[16]), "country_code": _s(row[17]), "type_code": _s(row[22])},
        "event_code": _s(row[26]), "event_base_code": _s(row[27]), "event_root_code": root,
        "event_root_label": root_label(root), "quad_class": quad, "quad_label": quad_label(quad),
        "goldstein": _f(row[30]), "num_mentions": _i(row[31]), "num_sources": _i(row[32]),
        "num_articles": _i(row[33]), "avg_tone": _f(row[34]),
        "geo_type": _i(row[51]), "geo_fullname": _s(row[52]), "geo_country": _s(row[53]),
        "latitude": _f(row[56]), "longitude": _f(row[57]), "source_url": _s(row[60]),
    }


def _title(event: dict) -> str:
    actors = " – ".join(name for name in (event["actor1"]["name"], event["actor2"]["name"]) if name)
    head = event["event_root_label"] or "Event"
    text = f"{head}: {actors}" if actors else head
    return f"{text} ({event['geo_fullname']})" if event["geo_fullname"] else text


def _item(events: list[dict]) -> FeedItem:
    events.sort(key=lambda event: (-(event["num_mentions"] or 0), event["global_event_id"]))
    lead = events[0]
    point, precision = None, "EXACT"
    if lead["latitude"] is not None and lead["longitude"] is not None and lead["geo_type"] in PRECISION_BY_GEO_TYPE:
        point, precision = (lead["latitude"], lead["longitude"]), PRECISION_BY_GEO_TYPE[lead["geo_type"]]
    url = lead["source_url"]
    return FeedItem(
        entry_id=url or f"gdelt-event:{lead['global_event_id']}",
        title=_title(lead), url=url,
        published=datetime.fromisoformat(lead["date_added"]) if lead["date_added"] else None,
        summary="", author=None, point=point, raw={"source_url": url, "events": events},
        point_precision=precision, point_name=lead["geo_fullname"] if point else None,
    )


def parse_slice(body: bytes) -> list[FeedItem]:
    """Items of one export slice, one per article, in first-seen order."""
    by_article: dict[str, list[dict]] = {}
    for row in _rows(body):
        event = _event(row)
        if event is not None:
            by_article.setdefault(event["source_url"] or f"gdelt-event:{event['global_event_id']}", []).append(event)
    return [_item(events) for events in by_article.values()]


def collect(spec: SourceSpec, checkpoint: dict | None, *, fetch: Callable = polite_fetch) -> AdapterResult:
    before = dict(checkpoint or {})
    size, md5, export_url = _export_entry(fetch(spec.url, spec.allowed_domains).body)
    if export_url == before.get("last_export_url"):
        return AdapterResult(fetch=None, items=[], checkpoint_before=before, checkpoint_after=dict(before), not_modified=True)
    if size > MAX_SLICE_BYTES:
        raise InvalidFeed(f"export slice is too large ({size} bytes)")
    response = fetch(export_url, spec.allowed_domains)
    if hashlib.md5(response.body).hexdigest() != md5:  # integrity against the listing, not a security boundary
        raise InvalidFeed("export slice MD5 does not match lastupdate.txt")
    items = parse_slice(response.body)
    return AdapterResult(fetch=response, items=items, checkpoint_before=before,
                         checkpoint_after={**before, "last_export_url": export_url}, not_modified=False)


def backfill(spec: SourceSpec, hours: int, *, fetch: Callable = polite_fetch) -> tuple[list[AdapterResult], list[tuple[str, Exception]]]:
    """The latest slice and the ones before it, ``hours * 4`` in all. Earlier slices have no listed MD5. A slice
    that fails is recorded in the failures and skipped."""
    _, _, latest = _export_entry(fetch(spec.url, spec.allowed_domains).body)
    base, name = latest.rsplit("/", 1)
    stamp = datetime.strptime(name.split(".", 1)[0], "%Y%m%d%H%M%S")
    results, failures = [], []
    for step in range(hours * 60 // SLICE_MINUTES):
        url = f"{base}/{(stamp - timedelta(minutes=SLICE_MINUTES * step)).strftime('%Y%m%d%H%M%S')}.export.CSV.zip"
        try:
            response = fetch(url, spec.allowed_domains)
            results.append(AdapterResult(fetch=response, items=parse_slice(response.body), checkpoint_before={},
                                         checkpoint_after={"last_export_url": url}, not_modified=False))
        except (CollectorError, ValueError) as error:
            failures.append((url, error))
    return results, failures
