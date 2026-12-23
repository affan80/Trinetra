"""Read model for the live news map (live news map spec §7.5, plan Task 12).

Items are the visible records whose newest placement has a point (or, with ``placed=False``, whose newest placement
is UNPLACED). Only one record per duplicate cluster is returned: its representative when the user can see it,
otherwise the visible member with the lowest record id, so hiding one source never hides another source's copy of
the same story. Every subquery is a correlated EXISTS on an indexed key (no window function over all placements),
so the plan stays cheap however many placements exist. Records are ordered newest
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

# Registry classes beyond the API's source-create set: hazard alerts (USGS, GDACS, EONET, FIRMS; #96), public
# databases (GDELT, #95) and the registry's catch-all.
MAP_SOURCE_CLASSES = frozenset(SOURCE_CLASSES | {"ALERT", "PUBLIC_DATABASE", "OTHER"})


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


def _is_newest(placement):
    """True for a record's newest placement: no other placement of it is later (ties broken by id)."""
    newer = aliased(RecordPlacement)
    return ~exists(select(newer.id).where(
        newer.record_id == placement.record_id,
        or_(newer.created_at > placement.created_at, and_(newer.created_at == placement.created_at, newer.id > placement.id)),
    ))


def _stands_for_its_cluster(user):
    """True for the record that stands for its duplicate cluster to ``user``, and for records in no cluster.

    A record is outranked by a visible member of one of its clusters that is the representative or, when the record
    is not the representative itself, has a lower record id. So the representative stands when the user can see it;
    otherwise the visible member with the lowest record id does.
    """
    mine, theirs, cluster = aliased(DuplicateClusterMember), aliased(DuplicateClusterMember), aliased(DuplicateCluster)
    other = aliased(CanonicalRecord)
    outranks = or_(theirs.record_id == cluster.representative_record_id,
                   and_(CanonicalRecord.record_id != cluster.representative_record_id,
                        theirs.record_id < CanonicalRecord.record_id))
    return ~exists(select(theirs.id).select_from(mine)
                   .join(theirs, theirs.cluster_id == mine.cluster_id)
                   .join(cluster, cluster.id == mine.cluster_id)
                   .join(other, other.record_id == theirs.record_id)
                   .where(mine.record_id == CanonicalRecord.record_id, theirs.record_id != CanonicalRecord.record_id,
                          outranks, *_record_filter(user, other)))


def news_map(db: Session, user, *, since: datetime, bbox: tuple[float, float, float, float] | None,
             source_classes: list[str] | None, limit: int, cursor: str | None, placed: bool = True) -> dict:
    placement = RecordPlacement
    effective = func.coalesce(CanonicalRecord.published_at, CanonicalRecord.retrieved_at)
    base = [_is_newest(placement), effective >= _utc(since), _stands_for_its_cluster(user), *_record_filter(user)]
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


def _other_sources(db: Session, user, record_ids: list[str]) -> dict[str, set[str]]:
    """Source names of the other visible members of each shown record's clusters, in one query."""
    if not record_ids:
        return {}
    mine, theirs = aliased(DuplicateClusterMember), aliased(DuplicateClusterMember)
    rows = db.execute(
        select(mine.record_id, Source.name)
        .select_from(mine)
        .join(theirs, theirs.cluster_id == mine.cluster_id)
        .join(CanonicalRecord, CanonicalRecord.record_id == theirs.record_id)
        .join(Source, Source.id == CanonicalRecord.source_id)
        .where(mine.record_id.in_(record_ids), theirs.record_id != mine.record_id, *_record_filter(user))
    ).all()
    others: dict[str, set[str]] = {}
    for record_id, name in rows:
        others.setdefault(record_id, set()).add(name)
    return others
