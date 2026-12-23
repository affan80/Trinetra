# SPDX-License-Identifier: AGPL-3.0-only
# Ported from orodruin@a8ae009:backend/app/ingest/firms.py
"""NASA FIRMS active fires (#96): the area API's CSV for the whole world, one day back.

Needs a free MAP_KEY (https://firms.modaps.eosdis.nasa.gov/api/map_key/) in ``FIRMS_MAP_KEY``. Without one the
source is never polled (the worker skips it) and calling the adapter raises NotConfigured before any request.

The registry URL holds ``{MAP_KEY}``; the key is put in only for the request and taken out of everything kept: the
evidence's URLs and redirect chain, and any error message. The CSV is kept as evidence; its detections are not
records (tens of thousands a day) but rows of ``fire_detections``, written by the post-ingest hook from that evidence.

Columns are read by name, so VIIRS (``bright_ti4``, confidence ``l``/``n``/``h`` or ``low``/``nominal``/``high``)
and MODIS (``brightness``, confidence 0-100) files both parse. ``acq_date`` + ``acq_time`` (HHMM) are UTC.
"""
from __future__ import annotations

import csv
import io
import os
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Callable

from backend.app.collectors.polite import polite_fetch
from backend.app.collectors.types import (AdapterResult, CollectorError, HttpError, InvalidFeed, NotConfigured,
                                          RateLimited, RobotsDisallowed, SourceSpec)

KEY_ENV = "FIRMS_MAP_KEY"
KEY_PLACEHOLDER = "{MAP_KEY}"
MAX_BYTES = 64 * 1024 * 1024  # a world day of VIIRS detections is several MB; leave room for busy fire seasons
REQUIRED_COLUMNS = {"latitude", "longitude", "acq_date", "acq_time"}
VIIRS_CONFIDENCE = {"l": "low", "n": "nominal", "h": "high", "low": "low", "nominal": "nominal", "high": "high"}
SATELLITE_INSTRUMENT = {"N": "VIIRS", "N20": "VIIRS", "N21": "VIIRS", "1": "VIIRS", "A": "MODIS", "T": "MODIS",
                        "Aqua": "MODIS", "Terra": "MODIS"}


@dataclass(frozen=True)
class Detection:
    latitude: float
    longitude: float
    acquired_at: datetime
    satellite: str
    instrument: str | None
    confidence: str | None
    brightness: float | None
    frp: float | None
    daynight: str | None

    @property
    def key(self) -> str:
        """Orodruin's identity for a detection: place to 4 decimals, time and satellite."""
        return (f"{self.latitude:.4f}|{self.longitude:.4f}|{self.acquired_at:%Y-%m-%d}|{self.acquired_at:%H%M}|"
                f"{self.satellite}")


def _float(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _confidence(value: str) -> str | None:
    value = (value or "").strip()
    if value.isdigit():  # MODIS scores 0-100: FIRMS calls <30 low, 30-79 nominal, >=80 high
        score = int(value)
        return "low" if score < 30 else "high" if score >= 80 else "nominal"
    return VIIRS_CONFIDENCE.get(value.lower())


def parse_detections(body: bytes) -> list[Detection]:
    """Every detection in a FIRMS CSV. Raises InvalidFeed if the body is not a FIRMS CSV."""
    text = body.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    columns = set(reader.fieldnames or [])
    if not REQUIRED_COLUMNS <= columns:
        raise InvalidFeed("not a FIRMS CSV (missing latitude, longitude, acq_date or acq_time)")
    detections = []
    for row in reader:
        lat, lon = _float(row.get("latitude")), _float(row.get("longitude"))
        if lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180):
            continue
        try:
            acquired = datetime.strptime(f"{row['acq_date'].strip()} {row['acq_time'].strip().zfill(4)}", "%Y-%m-%d %H%M")
        except (AttributeError, ValueError):
            continue
        satellite = (row.get("satellite") or "").strip()
        detections.append(Detection(
            latitude=lat, longitude=lon, acquired_at=acquired.replace(tzinfo=timezone.utc), satellite=satellite,
            instrument=(row.get("instrument") or "").strip() or SATELLITE_INSTRUMENT.get(satellite),
            confidence=_confidence(row.get("confidence")),
            brightness=_float(row.get("bright_ti4") if "bright_ti4" in columns else row.get("brightness")),
            frp=_float(row.get("frp")),
            daynight=(row.get("daynight") or "").strip() or None,
        ))
    return detections


def _redact(text: str, key: str) -> str:
    return text.replace(key, KEY_PLACEHOLDER)


def collect(spec: SourceSpec, checkpoint: dict | None, *, fetch: Callable = polite_fetch) -> AdapterResult:
    key = os.environ.get(KEY_ENV, "").strip()
    if not key:
        raise NotConfigured(f"{KEY_ENV} is not set")
    if KEY_PLACEHOLDER not in spec.url:
        raise NotConfigured(f"the FIRMS source URL must contain {KEY_PLACEHOLDER}")
    before = dict(checkpoint or {})
    try:
        response = fetch(spec.url.replace(KEY_PLACEHOLDER, key), spec.allowed_domains, max_bytes=MAX_BYTES)
    except (RateLimited, HttpError):
        raise  # their messages carry no URL
    except RobotsDisallowed as error:
        raise RobotsDisallowed(_redact(str(error), key)) from None
    except Exception as error:  # anything else may quote the URL, and with it the key
        raise CollectorError(_redact(f"{type(error).__name__}: {error}", key)) from None
    response = replace(response, requested_url=_redact(response.requested_url, key),
                       final_url=_redact(response.final_url, key),
                       redirect_chain=[_redact(url, key) for url in response.redirect_chain])
    head = response.body.lstrip()[:64].lower()
    if head.startswith((b"invalid", b"<!doctype", b"<html")):
        raise InvalidFeed("FIRMS rejected the key or the request")
    parse_detections(response.body)  # refuse a body that is not a FIRMS CSV before it is kept as evidence
    return AdapterResult(fetch=response, items=[], checkpoint_before=before,
                         checkpoint_after={"last_rows": response.body.count(b"\n")}, not_modified=False)
