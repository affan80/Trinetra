"""Read model for the live news map (live news map spec §7.5, plan Task 12).

Items are the visible records whose newest placement has a point (or, with ``placed=False``, whose newest placement
is UNPLACED). Only one record per duplicate cluster is returned: its representative. Records are ordered newest
first by effective time, ``coalesce(published_at, retrieved_at)``, then record id, and paged with an opaque cursor
over that pair. Every filter is SQL, so visibility applies before LIMIT, and the query count is fixed.
"""
import base64
import binascii
from datetime import datetime, timezone

from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.orm import Session, aliased

from backend.app.db.models import CanonicalRecord, DuplicateCluster, DuplicateClusterMember, RecordPlacement, Source
from backend.app.schemas import SOURCE_CLASSES
from backend.app.services.overview import _public_url, _record_filter

# Registry classes beyond the API's source-create set: alerts (GDACS/USGS, #96) and the registry's catch-all.
MAP_SOURCE_CLASSES = frozenset(SOURCE_CLASSES | {"ALERT", "OTHER"})


def encode_cursor(effective: datetime, record_id: str) -> str:
    return base64.urlsafe_b64encode(f"{_utc(effective).isoformat()}|{record_id}".encode()).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime, str]:
    """Raises ValueError for anything that is not a cursor this module made."""
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
    except (binascii.Error, UnicodeDecodeError) as exc:
        raise ValueError("invalid cursor") from exc
    effective, sep, record_id = raw.partition("|")
    if not sep or not record_id:
        raise ValueError("invalid cursor")
    return _utc(datetime.fromisoformat(effective)), record_id


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _newest_placement():
    ranked = select(
        RecordPlacement,
        func.row_number().over(partition_by=RecordPlacement.record_id,
                               order_by=(RecordPlacement.created_at.desc(), RecordPlacement.id.desc())).label("rank"),
    ).subquery()
    return aliased(RecordPlacement, ranked), ranked.c.rank


def _not_shadowed():
    """True for a cluster's representative and for records in no cluster."""
    member, cluster = aliased(DuplicateClusterMember), aliased(DuplicateCluster)
    return ~exists(select(member.id).join(cluster, cluster.id == member.cluster_id)
                   .where(member.record_id == CanonicalRecord.record_id,
                          cluster.representative_record_id != CanonicalRecord.record_id))


def news_map(db: Session, user, *, since: datetime, bbox: tuple[float, float, float, float] | None,
             source_classes: list[str] | None, limit: int, cursor: str | None, placed: bool = True) -> dict:
    placement, rank = _newest_placement()
    effective = func.coalesce(CanonicalRecord.published_at, CanonicalRecord.retrieved_at)
    base = [rank == 1, effective >= _utc(since), _not_shadowed(), *_record_filter(user)]
    if source_classes:
        base.append(Source.source_class.in_(source_classes))

    def query(*columns):
        return (select(*columns).select_from(CanonicalRecord)
                .join(placement, placement.record_id == CanonicalRecord.record_id)
                .outerjoin(Source, Source.id == CanonicalRecord.source_id))

    conditions = [*base, placement.method != "UNPLACED" if placed else placement.method == "UNPLACED"]
    if placed and bbox:
        west, south, east, north = bbox
        conditions += [placement.longitude.between(west, east), placement.latitude.between(south, north)]
    if cursor:
        after_time, after_id = decode_cursor(cursor)
        conditions.append(or_(effective < after_time, and_(effective == after_time, CanonicalRecord.record_id < after_id)))

    rows = db.execute(query(CanonicalRecord, placement, Source.name, Source.source_class, effective.label("effective"))
                      .where(*conditions)
                      .order_by(effective.desc(), CanonicalRecord.record_id.desc())
                      .limit(limit + 1)).all()
    page, more = rows[:limit], len(rows) > limit
    unplaced_count = db.scalar(query(func.count()).where(*base, placement.method == "UNPLACED")) or 0
    others = _other_sources(db, user, [row[0].record_id for row in page])
    items = [{
        "record_id": record.record_id,
        "title": record.title,
        "source": source_name,
        "source_class": source_class,
        "url": _public_url(record.canonical_url),
        "published": _utc(effective_at).isoformat() if effective_at else None,
        "latitude": place.latitude,
        "longitude": place.longitude,
        "place_name": place.place_name,
        "method": place.method,
        "precision": place.precision,
        "evidence": place.evidence,
        "other_sources": sorted(others.get(record.record_id, set()) - {source_name}),
    } for record, place, source_name, source_class, effective_at in page]
    next_cursor = encode_cursor(page[-1][4], page[-1][0].record_id) if more and page else None
    return {"items": items, "next_cursor": next_cursor, "unplaced_count": unplaced_count}


def _other_sources(db: Session, user, representative_ids: list[str]) -> dict[str, set[str]]:
    """Source names of the other visible members of each representative's cluster, in one query."""
    if not representative_ids:
        return {}
    cluster = aliased(DuplicateCluster)
    rows = db.execute(
        select(cluster.representative_record_id, Source.name)
        .select_from(DuplicateClusterMember)
        .join(cluster, cluster.id == DuplicateClusterMember.cluster_id)
        .join(CanonicalRecord, CanonicalRecord.record_id == DuplicateClusterMember.record_id)
        .join(Source, Source.id == CanonicalRecord.source_id)
        .where(cluster.representative_record_id.in_(representative_ids),
               DuplicateClusterMember.record_id != cluster.representative_record_id, *_record_filter(user))
    ).all()
    others: dict[str, set[str]] = {}
    for representative_id, name in rows:
        others.setdefault(representative_id, set()).add(name)
    return others
