"""Worldwide adapters by name. A source's `adapter_name` must be a key here to be polled (live news map §7.1)."""

from typing import Callable

from backend.app.collectors.adapters import discourse, gdelt, hackernews, lemmy, rss

ADAPTERS: dict[str, Callable] = {
    "rss": rss.collect_feed,
    "hackernews": hackernews.collect,
    "lemmy": lemmy.collect,
    "discourse": discourse.collect,
    "gdelt": gdelt.collect,
}


def _store_gdelt_events(db, source, result):
    from backend.app.services.gdelt_events import store  # deferred: the service imports models and feed ingest
    return store(db, source, result)


# Run after feed ingest for adapters whose items carry more than a record (GDELT: every event and its actors).
POST_INGEST: dict[str, Callable] = {
    "gdelt": _store_gdelt_events,
}
