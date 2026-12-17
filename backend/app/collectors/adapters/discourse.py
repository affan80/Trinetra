"""Discourse forum topics via `/latest.json`. Pinned topics (forum guides and rules) are skipped."""

from typing import Callable
from urllib.parse import urlsplit

from backend.app.collectors.adapters._json_api import collect_json, iso_utc, require_list
from backend.app.collectors.polite import polite_fetch
from backend.app.collectors.types import AdapterResult, FeedItem, InvalidFeed, SourceSpec

RAW_FIELDS = ("id", "slug", "title", "excerpt", "created_at", "category_id", "tags", "posts_count", "views")


def _parser(forum: str):
    def parse(data) -> list[FeedItem]:
        items = []
        for topic in require_list(data["topic_list"]["topics"], "topic_list.topics"):
            if not isinstance(topic, dict):
                raise InvalidFeed("topic is not an object")
            if topic.get("pinned") or topic.get("pinned_globally") or topic.get("id") is None:
                continue
            topic_id, slug = topic["id"], topic.get("slug") or "topic"
            items.append(FeedItem(
                entry_id=f"{forum}/t/{topic_id}",
                title=(topic.get("title") or "").strip(),
                url=f"{forum}/t/{slug}/{topic_id}",
                published=iso_utc(topic.get("created_at")),
                summary=topic.get("excerpt") or "",
                author=None,
                point=None,
                raw={key: topic.get(key) for key in RAW_FIELDS if key in topic},
            ))
        return items
    return parse


def collect(spec: SourceSpec, checkpoint: dict | None, *, fetch: Callable = polite_fetch) -> AdapterResult:
    parts = urlsplit(spec.url)
    return collect_json(spec, checkpoint, fetch, _parser(f"{parts.scheme}://{parts.netloc}"))
