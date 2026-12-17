import calendar
from datetime import datetime, timezone
from typing import Callable

import feedparser

from backend.app.collectors.polite import polite_fetch
from backend.app.collectors.types import AdapterResult, FeedItem, InvalidFeed, SourceSpec
from backend.app.security.http_client import fetch

def collect(feed_url: str, allowed_domains: list[str], checkpoint: dict | None = None) -> dict:
    checkpoint = checkpoint or {}; headers = {}
    if checkpoint.get("etag"): headers["If-None-Match"] = checkpoint["etag"]
    if checkpoint.get("last_modified"): headers["If-Modified-Since"] = checkpoint["last_modified"]
    response = fetch(feed_url, allowed_domains, headers=headers, max_bytes=10 * 1024 * 1024)
    parsed = feedparser.parse(response.body)
    if parsed.bozo and not parsed.entries: raise ValueError("INVALID_RSS")
    entries = [{"entry_id": e.get("id") or e.get("link"), "title": e.get("title"), "url": e.get("link"), "published": e.get("published"), "updated": e.get("updated"), "author": e.get("author"), "tags": [t.get("term") for t in e.get("tags", [])], "summary": e.get("summary")} for e in parsed.entries]
    after = {"etag": response.headers.get("etag"), "last_modified": response.headers.get("last-modified"), "last_seen_entry_id": entries[0]["entry_id"] if entries else checkpoint.get("last_seen_entry_id"), "last_seen_timestamp": entries[0].get("published") if entries else checkpoint.get("last_seen_timestamp")}
    return {"requested_url": response.requested_url, "final_url": response.final_url, "status_code": response.status_code, "content_type": response.content_type, "body": response.body, "redirect_chain": response.redirect_chain, "entries": entries, "checkpoint_before": checkpoint, "checkpoint_after": after, "headers": response.headers}


# --- Worldwide collector contract (live news map Task 4). `collect` above stays for the watchlist RSS job endpoint
# --- and the registry audit; new callers use `collect_feed`.

RAW_FIELDS = ("id", "title", "link", "published", "updated", "author", "summary")


def _utc(struct) -> datetime | None:
    if not struct:
        return None
    try:
        return datetime.fromtimestamp(calendar.timegm(struct), tz=timezone.utc)
    except (ValueError, OverflowError, OSError):  # one absurd entry date must not abort the whole feed
        return None


def _item(entry) -> FeedItem | None:
    # dict.get reads what the feed actually sent; FeedParserDict.get would alias published <-> updated (and warn).
    get = lambda key: dict.get(entry, key)  # noqa: E731
    entry_id = get("id") or get("link")
    if not entry_id:
        return None
    raw = {key: get(key) for key in RAW_FIELDS if isinstance(get(key), str)}
    raw["tags"] = [t.get("term") for t in get("tags") or [] if isinstance(t.get("term"), str)]
    return FeedItem(
        entry_id=entry_id,
        title=(get("title") or "").strip(),
        url=get("link") or None,
        published=_utc(get("published_parsed") or get("updated_parsed")),
        summary=get("summary") or "",
        author=get("author") or None,
        point=None,
        raw=raw,
    )


def collect_polite(feed_url: str, allowed_domains: list[str], checkpoint: dict | None = None, *,
                   fetch: Callable = polite_fetch) -> dict:
    """`collect`'s dict shape (as `evidence_service.preserve` expects), fetched politely through `collect_feed`:
    robots.txt, Retry-After and typed failures. A 304 returns `not_modified=True` and no body to preserve."""
    result = collect_feed(SourceSpec(name=feed_url, adapter="rss", url=feed_url, allowed_domains=list(allowed_domains),
                                     options={}), checkpoint, fetch=fetch)
    response = result.fetch
    entries = [{"entry_id": item.entry_id, "title": item.title, "url": item.url, "published": item.raw.get("published"),
                "updated": item.raw.get("updated"), "author": item.author, "tags": item.raw.get("tags", []),
                "summary": item.summary} for item in result.items]
    return {"requested_url": response.requested_url, "final_url": response.final_url,
            "status_code": response.status_code, "content_type": response.content_type, "body": response.body,
            "redirect_chain": response.redirect_chain, "headers": response.headers, "entries": entries,
            "checkpoint_before": result.checkpoint_before, "checkpoint_after": result.checkpoint_after,
            "not_modified": result.not_modified}


def collect_feed(spec: SourceSpec, checkpoint: dict | None, *, fetch: Callable = polite_fetch) -> AdapterResult:
    before = dict(checkpoint or {})
    headers = {}
    if before.get("etag"):
        headers["If-None-Match"] = before["etag"]
    if before.get("last_modified"):
        headers["If-Modified-Since"] = before["last_modified"]
    response = fetch(spec.url, spec.allowed_domains, headers=headers)
    if response.status_code == 304:
        return AdapterResult(fetch=response, items=[], checkpoint_before=before, checkpoint_after=dict(before), not_modified=True)
    parsed = feedparser.parse(response.body)
    if not parsed.get("version") or (parsed.get("bozo") and not parsed.entries):
        raise InvalidFeed(f"not an RSS/Atom feed ({response.content_type or 'unknown type'})")
    items = [item for item in (_item(entry) for entry in parsed.entries) if item]
    lower = {key.lower(): value for key, value in (response.headers or {}).items()}
    after = {
        "etag": lower.get("etag") or before.get("etag"),
        "last_modified": lower.get("last-modified") or before.get("last_modified"),
        "last_seen_entry_id": items[0].entry_id if items else before.get("last_seen_entry_id"),
    }
    return AdapterResult(fetch=response, items=items, checkpoint_before=before, checkpoint_after=after, not_modified=False)
