"""Worldwide adapters by name. A source's `adapter_name` must be a key here to be polled (live news map §7.1)."""

from typing import Callable

from backend.app.collectors.adapters import rss

ADAPTERS: dict[str, Callable] = {
    "rss": rss.collect_feed,
}
