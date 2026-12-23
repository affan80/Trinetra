"""Who may read a record or its raw evidence (live news map spec §7.4, plan Task 11).

- ADMIN: everything.
- Everyone else: records and evidence of their own watchlists, plus **worldwide public** ones: no watchlist, and
  collected from a source whose scope is WORLDWIDE now.
- A record with no watchlist from any other source stays ADMIN-only.

The clauses are SQL so list queries apply them before LIMIT. Each uses its own alias of ``sources``, so it never
correlates with a ``sources`` table the outer query already joins.
"""
from sqlalchemy import and_, select
from sqlalchemy.orm import aliased

from backend.app.db.models import CanonicalRecord, RawObject, Source


def _worldwide_source_ids():
    source = aliased(Source)
    return select(source.id).where(source.scope == "WORLDWIDE")


def worldwide_record_clause(record=CanonicalRecord):
    """``record`` may be an alias of CanonicalRecord, to test a record other than the outer query's."""
    return and_(record.watchlist_id.is_(None), record.source_id.in_(_worldwide_source_ids()))


def worldwide_raw_clause():
    return and_(RawObject.watchlist_id.is_(None), RawObject.source_id.in_(_worldwide_source_ids()))


def is_worldwide(db, row) -> bool:
    """A loaded record or raw object is worldwide public: no watchlist, and its source is WORLDWIDE now."""
    if row.watchlist_id is not None or row.source_id is None:
        return False
    return db.scalar(select(Source.scope).where(Source.id == row.source_id)) == "WORLDWIDE"
