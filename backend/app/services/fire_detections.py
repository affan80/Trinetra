# SPDX-License-Identifier: AGPL-3.0-only
# Ported from orodruin@a8ae009:backend/app/ingest/firms.py
"""NASA FIRMS fire detections (#96): stored from the CSV the worker kept as evidence, listed for the map.

``store`` runs after feed ingest (registry POST_INGEST). It links every new detection to the raw object the poll just
preserved, skips detections already stored (by ``detection_key``), and prunes detections older than RETENTION before
the newest one in the poll, so the table stays bounded without depending on the wall clock. The CSVs stay preserved as
evidence, so pruned detections can be parsed again.
"""
from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, insert, select
from sqlalchemy.orm import Session

from backend.app.collectors.adapters.firms import parse_detections
from backend.app.db.models import FireDetection, RawObject, Source

RETENTION = timedelta(days=14)
CHUNK = 500
CONFIDENCE_AT_LEAST = {"low": None, "nominal": ("nominal", "high"), "high": ("high",)}


def store(db: Session, source: Source, result) -> int:
    """Store the poll's new detections; returns how many were added."""
    if result.not_modified or result.fetch is None:
        return 0
    detections = parse_detections(result.fetch.body)
    if not detections:
        return 0
    sha256 = hashlib.sha256(result.fetch.body).hexdigest()
    evidence_id = db.scalar(select(RawObject.evidence_id)
                            .where(RawObject.sha256 == sha256, RawObject.source_id == source.id)
                            .order_by(RawObject.created_at.desc(), RawObject.id.desc()).limit(1))
    if evidence_id is None:
        raise ValueError("the FIRMS CSV was not preserved as evidence")
    unique = {detection.key: detection for detection in detections}
    keys = list(unique)
    existing: set[str] = set()
    for start in range(0, len(keys), CHUNK):
        existing |= set(db.scalars(select(FireDetection.detection_key)
                                   .where(FireDetection.detection_key.in_(keys[start:start + CHUNK]))))
    now = datetime.now(timezone.utc)
    rows = [{"id": uuid.uuid4(), "detection_key": key, "source_id": source.id, "evidence_id": evidence_id,
             "latitude": d.latitude, "longitude": d.longitude, "acquired_at": d.acquired_at, "satellite": d.satellite,
             "instrument": d.instrument, "confidence": d.confidence, "brightness": d.brightness, "frp": d.frp,
             "daynight": d.daynight, "created_at": now}
            for key, d in unique.items() if key not in existing]
    for start in range(0, len(rows), CHUNK):
        db.execute(insert(FireDetection), rows[start:start + CHUNK])
    prune(db, newest=max(d.acquired_at for d in detections), commit=False)
    db.commit()
    return len(rows)


def prune(db: Session, *, newest: datetime, commit: bool = True) -> int:
    """Delete detections acquired more than RETENTION before ``newest``; returns how many."""
    deleted = db.execute(delete(FireDetection).where(FireDetection.acquired_at < newest - RETENTION)).rowcount or 0
    if commit:
        db.commit()
    return deleted


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def list_fires(db: Session, user, *, since: datetime, bbox: tuple[float, float, float, float] | None,
               confidence: str | None, limit: int) -> list[dict]:
    """Detections newest first. Everyone sees those from WORLDWIDE sources; others are ADMIN-only."""
    query = (select(FireDetection).join(Source, Source.id == FireDetection.source_id)
             .where(FireDetection.acquired_at >= _utc(since)))
    if user.role.value != "ADMIN":
        query = query.where(Source.scope == "WORLDWIDE")
    if bbox:
        west, south, east, north = bbox
        query = query.where(FireDetection.longitude.between(west, east), FireDetection.latitude.between(south, north))
    accepted = CONFIDENCE_AT_LEAST.get(confidence or "low")
    if accepted:
        query = query.where(FireDetection.confidence.in_(accepted))
    rows = db.scalars(query.order_by(FireDetection.acquired_at.desc(), FireDetection.id.desc()).limit(limit)).all()
    return [{
        "latitude": row.latitude, "longitude": row.longitude, "precision": "EXACT",
        "acquired_at": _utc(row.acquired_at).isoformat(), "satellite": row.satellite, "instrument": row.instrument,
        "confidence": row.confidence, "brightness": row.brightness, "frp": row.frp, "daynight": row.daynight,
        "evidence_id": row.evidence_id,
    } for row in rows]
