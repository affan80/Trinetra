"""Deterministic placement of a news item on the map (live news map spec §7.3, plan Task 8).

``place(title, summary, feed_point, gaz)`` is a pure function. Rules, first that applies wins:

1. coordinates supplied by the feed               -> FEED_COORDINATES, EXACT
2. a dateline ("SRINAGAR, Dec 17 —", "KABUL (AP) –") on the summary, then the title
                                                  -> DATELINE, CITY
3. the first city named in the title, else in the summary
                                                  -> TITLE / SUMMARY, CITY
4. the first country (name, alias or demonym) in the title, else in the summary
                                                  -> TITLE / SUMMARY, COUNTRY (country centroid)
5. nothing                                        -> UNPLACED, no point

Among cities sharing a name, one in a country also named in the text wins; otherwise the largest population.
The caller passes plain text: HTML is stripped at ingest (Task 9).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from backend.app.geo.gazetteer import Gazetteer, Place

PLACER_VERSION = "gazetteer-1"
EVIDENCE_MAX = 200
CONTEXT = 40
DATELINE_MAX = 40

# An all-caps run at the start of the text, ended by a dateline separator. The run may itself contain hyphens and
# spaces ("PORT-AU-PRINCE", "NEW DELHI"), so every prefix ending at a separator is a candidate, longest first.
_DATELINE_HEAD = re.compile(r"\s*([A-Z][A-Z .'’\-]{1,%d})" % DATELINE_MAX)
_DATELINE_SEPARATOR = re.compile(r"\s*(?:,|\(|—|–|-)")


@dataclass(frozen=True)
class Placement:
    latitude: float | None
    longitude: float | None
    place_name: str | None
    country_code: str | None
    geonames_id: int | None
    method: str  # FEED_COORDINATES | DATELINE | TITLE | SUMMARY | UNPLACED
    precision: str | None  # EXACT | CITY | COUNTRY; None when unplaced
    evidence: str  # the matched span with up to 40 chars of context either side, at most 200 chars
    placer_version: str = PLACER_VERSION


def _evidence(text: str, start: int, end: int) -> str:
    snippet = text[max(0, start - CONTEXT):end + CONTEXT].strip()
    if len(snippet) <= EVIDENCE_MAX:
        return snippet
    span = text[start:end]  # a span longer than 200 chars cannot come from the gazetteer, but cap it anyway
    return span[:EVIDENCE_MAX]


def _pick_city(gaz: Gazetteer, name: str, countries: list[str]) -> Place | None:
    candidates = gaz.lookup(name)  # largest population first
    for code in countries:
        for candidate in candidates:
            if candidate.country_code == code:
                return candidate
    return candidates[0] if candidates else None


def _city(place: Place, method: str, evidence: str) -> Placement:
    return Placement(place.latitude, place.longitude, place.name, place.country_code, place.geonames_id,
                     method, "CITY", evidence)


def _dateline(gaz: Gazetteer, text: str) -> tuple[str, int, int] | None:
    head = _DATELINE_HEAD.match(text)
    if not head:
        return None
    run_start, run_end = head.span(1)
    for end in range(run_end, run_start, -1):  # longest candidate first
        if not _DATELINE_SEPARATOR.match(text, end) or text[end - 1] in " -":
            continue
        candidate = text[run_start:end]
        spans = gaz.find_all(candidate)
        if len(spans) == 1 and spans[0][0] == 0 and spans[0][1] == len(candidate):
            return candidate, run_start, end
    return None


def place(title: str, summary: str, feed_point: tuple[float, float] | None, gaz: Gazetteer, *,
          point_precision: str = "EXACT", point_name: str | None = None) -> Placement:
    """``point_precision`` and ``point_name`` describe ``feed_point`` as the source does (EXACT, CITY or COUNTRY)."""
    title, summary = title or "", summary or ""
    if feed_point is not None:
        if point_precision not in ("EXACT", "CITY", "COUNTRY"):
            raise ValueError(f"unknown point precision {point_precision!r}")
        latitude, longitude = feed_point
        evidence = f"source location '{point_name}'" if point_name else f"feed coordinates {latitude}, {longitude}"
        return Placement(float(latitude), float(longitude), point_name[:200] if point_name else None, None, None,
                         "FEED_COORDINATES", point_precision, evidence[:EVIDENCE_MAX])

    countries = gaz.countries_in(f"{title}\n{summary}")
    for text in (summary, title):
        found = _dateline(gaz, text)
        if found:
            name, start, end = found
            city = _pick_city(gaz, name, countries)
            if city:
                return _city(city, "DATELINE", _evidence(text, start, end))

    for method, text in (("TITLE", title), ("SUMMARY", summary)):
        for start, end, name in gaz.find_all(text):
            city = _pick_city(gaz, name, countries)
            if city:
                return _city(city, method, _evidence(text, start, end))

    for method, text in (("TITLE", title), ("SUMMARY", summary)):
        for start, end, code in gaz.find_countries(text):
            country = gaz.country(code)
            if country is not None:  # a country without a centroid cannot be pinned; try the next one
                return Placement(country.latitude, country.longitude, country.name, code, country.geonames_id, method, "COUNTRY",
                                 _evidence(text, start, end))

    return Placement(None, None, None, None, None, "UNPLACED", None, "")
