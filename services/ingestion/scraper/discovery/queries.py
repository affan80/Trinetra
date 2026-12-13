"""GDELT search phrases built from active watchlists and the source registry."""
from __future__ import annotations

PRIORITY_ORDER = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}


def _quote(term: str) -> str:
    return '"' + " ".join(term.replace('"', "").split()) + '"'


def watchlist_query(include: list[str], exclude: list[str]) -> str | None:
    """One GDELT query: INCLUDE terms OR-ed (parentheses only around an OR), EXCLUDE as -"term"."""
    include = [term for term in include if term and term.replace('"', "").strip()]
    if not include:
        return None
    quoted = [_quote(term) for term in include]
    query = quoted[0] if len(quoted) == 1 else "(" + " OR ".join(quoted) + ")"
    for term in exclude:
        if term and term.replace('"', "").strip():
            query += " -" + _quote(term)
    return query


def watchlist_queries(session) -> list[str]:
    """One query per ACTIVE watchlist, most urgent first, then oldest first."""
    from backend.app.db.enums import KeywordKind, WatchlistStatus
    from backend.app.db.models import Watchlist

    watchlists = session.query(Watchlist).filter(Watchlist.status == WatchlistStatus.ACTIVE).all()
    watchlists.sort(key=lambda wl: (PRIORITY_ORDER.get(getattr(wl.priority, "value", wl.priority), 9), wl.created_at))
    queries = []
    for wl in watchlists:
        include = [k.value for k in wl.keywords if k.kind == KeywordKind.INCLUDE]
        exclude = [k.value for k in wl.keywords if k.kind == KeywordKind.EXCLUDE]
        query = watchlist_query(include, exclude)
        if query:
            queries.append(query)
    return queries


def build_queries(watchlist: list[str], registry: list[str], extra: list[str], cap: int) -> list[str]:
    result, seen = [], set()
    for value in [*watchlist, *registry, *extra]:
        text = str(value or "").strip()
        if text and text.lower() not in seen:
            seen.add(text.lower())
            result.append(text)
    return result[:max(0, cap)]
