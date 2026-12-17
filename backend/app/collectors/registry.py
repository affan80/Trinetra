"""Worldwide adapters by name. A source's `adapter_name` must be a key here to be polled (live news map §7.1)."""

from typing import Callable

from backend.app.collectors.adapters import discourse, hackernews, lemmy, rss

ADAPTERS: dict[str, Callable] = {
    "rss": rss.collect_feed,
    "hackernews": hackernews.collect,
    "lemmy": lemmy.collect,
    "discourse": discourse.collect,
}
