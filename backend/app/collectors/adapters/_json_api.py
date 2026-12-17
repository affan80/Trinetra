"""Shared plumbing for JSON API adapters: conditional GET, 304, JSON parsing, dates, checkpoints."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Callable

from backend.app.collectors.types import AdapterResult, FeedItem, InvalidFeed, SourceSpec


def conditional_headers(before: dict) -> dict:
    headers = {}
    if before.get("etag"):
        headers["If-None-Match"] = before["etag"]
    if before.get("last_modified"):
        headers["If-Modified-Since"] = before["last_modified"]
    return headers


def iso_utc(value) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)


def epoch_utc(value) -> datetime | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        return datetime.fromtimestamp(value, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None


def collect_json(spec: SourceSpec, checkpoint: dict | None, fetch: Callable,
                 parse: Callable[[object], list[FeedItem]]) -> AdapterResult:
    """GET spec.url as JSON and turn it into items with `parse`, which raises InvalidFeed on a wrong shape."""
    before = dict(checkpoint or {})
    response = fetch(spec.url, spec.allowed_domains, headers=conditional_headers(before))
    if response.status_code == 304:
        return AdapterResult(fetch=response, items=[], checkpoint_before=before, checkpoint_after=dict(before), not_modified=True)
    try:
        data = json.loads(response.body)
    except (UnicodeDecodeError, ValueError) as error:
        raise InvalidFeed(f"not JSON ({response.content_type or 'unknown type'})") from error
    try:
        items = parse(data)
    except (KeyError, TypeError, AttributeError) as error:
        raise InvalidFeed(f"unexpected JSON shape: {error!r}") from error
    lower = {key.lower(): value for key, value in (response.headers or {}).items()}
    after = {
        "etag": lower.get("etag") or before.get("etag"),
        "last_modified": lower.get("last-modified") or before.get("last_modified"),
        "last_seen_entry_id": items[0].entry_id if items else before.get("last_seen_entry_id"),
    }
    return AdapterResult(fetch=response, items=items, checkpoint_before=before, checkpoint_after=after, not_modified=False)


def require_list(value, what: str) -> list:
    if not isinstance(value, list):
        raise InvalidFeed(f"{what} is not a list")
    return value
