"""Worldwide adapters by name. A source's `adapter_name` must be a key here to be polled (live news map §7.1)."""

import os
from typing import Callable

from backend.app.collectors.adapters import discourse, eonet, firms, gdacs, gdelt, hackernews, lemmy, rss, usgs

ADAPTERS: dict[str, Callable] = {
    "rss": rss.collect_feed,
    "hackernews": hackernews.collect,
    "lemmy": lemmy.collect,
    "discourse": discourse.collect,
    "gdelt": gdelt.collect,
    "usgs": usgs.collect,
    "gdacs": gdacs.collect,
    "eonet": eonet.collect,
    "firms": firms.collect,
}

# Environment variables an adapter needs. A source whose adapter lacks one is not polled at all (no job, no request,
# no failure counted), so a deployment without the key simply has no such layer.
REQUIRED_ENV: dict[str, tuple[str, ...]] = {
    "firms": (firms.KEY_ENV,),
}


def configured(adapter: str) -> bool:
    return all(os.environ.get(name, "").strip() for name in REQUIRED_ENV.get(adapter, ()))


def _store_gdelt_events(db, source, result):
    from backend.app.services.gdelt_events import store  # deferred: the service imports models and feed ingest
    return store(db, source, result)


def _store_fire_detections(db, source, result):
    from backend.app.services.fire_detections import store  # deferred, as above
    return store(db, source, result)


# Run after feed ingest for adapters whose responses carry more than records (GDELT: every event and its actors;
# FIRMS: fire detections, which are not records).
POST_INGEST: dict[str, Callable] = {
    "gdelt": _store_gdelt_events,
    "firms": _store_fire_detections,
}
