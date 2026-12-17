"""Hacker News stories via the Algolia search API (`/api/v1/search_by_date?tags=story`). Free, no key."""

from typing import Callable

from backend.app.collectors.adapters._json_api import collect_json, epoch_utc, require_list
from backend.app.collectors.polite import polite_fetch
from backend.app.collectors.types import AdapterResult, FeedItem, SourceSpec

ITEM_URL = "https://news.ycombinator.com/item?id={}"
RAW_FIELDS = ("objectID", "title", "url", "author", "created_at", "created_at_i", "story_text", "points", "num_comments")


def _items(data) -> list[FeedItem]:
    items = []
    for hit in require_list(data["hits"], "hits"):
        entry_id = str(hit.get("objectID") or "")
        if not entry_id:
            continue
        items.append(FeedItem(
            entry_id=entry_id,
            title=(hit.get("title") or "").strip(),
            url=hit.get("url") or ITEM_URL.format(entry_id),
            published=epoch_utc(hit.get("created_at_i")),
            summary=hit.get("story_text") or "",
            author=hit.get("author") or None,
            point=None,
            raw={key: hit.get(key) for key in RAW_FIELDS if key in hit},
        ))
    return items


def collect(spec: SourceSpec, checkpoint: dict | None, *, fetch: Callable = polite_fetch) -> AdapterResult:
    return collect_json(spec, checkpoint, fetch, _items)
