"""News leads: GDELT hits on sites outside the source registry.

A lead keeps only what GDELT already returned (headline, link, site, date). The
site itself is never fetched. Leads go to their own Redis list so nothing
downstream mistakes them for collected articles.
"""
from __future__ import annotations

from datetime import datetime

from services.ingestion.scraper.discovery import UrlCandidate

LEAD_QUEUE = "news_leads"
LEAD_CAP = 10_000
LEAD_TTL_SECONDS = 7 * 24 * 3600
LEAD_DEDUPE_SOURCE = "gdelt_lead"


def lead_from_candidate(candidate: UrlCandidate, now: datetime) -> dict:
    meta = candidate.metadata or {}
    return {
        "item_type": "news_lead",
        "url": candidate.url,
        "title": meta.get("title", ""),
        "domain": meta.get("domain", ""),
        "published_at": meta.get("published_at", ""),
        "language": meta.get("language", ""),
        "source_country": meta.get("source_country", ""),
        "query": candidate.query,
        "discovered_from": candidate.discovered_from,
        "discovered_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


class LeadSink:
    def __init__(self, queue=None, dedupe=None, cap: int = LEAD_CAP, ttl_seconds: int = LEAD_TTL_SECONDS):
        if queue is None:
            from services.storage.shared.redis_queue import RedisQueue
            queue = RedisQueue(LEAD_QUEUE)
        if dedupe is None:
            from services.storage.shared.redis_dedupe import RedisDedupe
            dedupe = RedisDedupe()
        self.queue, self.dedupe, self.cap, self.ttl_seconds = queue, dedupe, cap, ttl_seconds

    def push(self, lead: dict) -> bool:
        """Store a lead; False when the same URL was stored within the TTL."""
        if not self.dedupe.is_new_url(lead["url"], source=LEAD_DEDUPE_SOURCE, ttl_seconds=self.ttl_seconds):
            return False
        self.queue.push(lead)
        self.queue.redis.ltrim(self.queue.key, 0, self.cap - 1)  # LPUSH puts newest first
        return True
