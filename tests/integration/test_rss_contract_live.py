"""Live check (network): the real BBC World feed through the full polite chain (robots.txt, hardened client).

Skipped when the host is unreachable. One robots.txt request and one feed request per run.
"""
import socket

import pytest

from backend.app.collectors.adapters import rss
from backend.app.collectors.polite import RobotsCache, polite_fetch
from backend.app.collectors.types import SourceSpec

HOST = "feeds.bbci.co.uk"


def _online() -> bool:
    try:
        socket.create_connection((HOST, 443), timeout=5).close()
        return True
    except OSError:
        return False


pytestmark = pytest.mark.skipif(not _online(), reason=f"{HOST} unreachable")


def test_bbc_world_feed_live():
    spec = SourceSpec(name="BBC World", adapter="rss", url=f"https://{HOST}/news/world/rss.xml",
                      allowed_domains=[HOST], options={})
    robots = RobotsCache()
    result = rss.collect_feed(spec, None, fetch=lambda url, domains, **kw: polite_fetch(url, domains, robots=robots, **kw))
    assert result.fetch.status_code == 200
    assert len(result.items) >= 5
    assert all(item.entry_id and item.title for item in result.items)
    assert sum(item.published is not None for item in result.items) >= len(result.items) // 2
