"""Lemmy community posts via `/api/v3/post/list?community_name=<c>&sort=New`. Public JSON, no key."""

from typing import Callable

from backend.app.collectors.adapters._json_api import collect_json, iso_utc, require_list
from backend.app.collectors.polite import polite_fetch
from backend.app.collectors.types import AdapterResult, FeedItem, SourceSpec

RAW_FIELDS = ("id", "ap_id", "name", "url", "body", "published", "language_id", "nsfw")


def _items(data) -> list[FeedItem]:
    items = []
    for row in require_list(data["posts"], "posts"):
        post = row["post"]
        if post.get("deleted") or post.get("removed") or not post.get("ap_id"):
            continue
        items.append(FeedItem(
            entry_id=post["ap_id"],
            title=(post.get("name") or "").strip(),
            url=post.get("url") or post["ap_id"],
            published=iso_utc(post.get("published")),
            summary=post.get("body") or "",
            author=None,  # creator details are not kept
            point=None,
            raw={**{key: post.get(key) for key in RAW_FIELDS if key in post},
                 "community": (row.get("community") or {}).get("name")},
        ))
    return items


def collect(spec: SourceSpec, checkpoint: dict | None, *, fetch: Callable = polite_fetch) -> AdapterResult:
    return collect_json(spec, checkpoint, fetch, _items)
