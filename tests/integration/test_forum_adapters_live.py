"""Live check (network): Hacker News (Algolia), Lemmy and Discourse through the full polite chain.

One robots.txt request and one API request per host. Each case is skipped when its host is unreachable.
"""
import socket

import pytest

from backend.app.collectors.adapters import discourse, hackernews, lemmy
from backend.app.collectors.polite import RobotsCache, polite_fetch
from backend.app.collectors.types import SourceSpec

CASES = [
    (hackernews, SourceSpec("Hacker News", "hackernews",
                            "https://hn.algolia.com/api/v1/search_by_date?tags=story&hitsPerPage=50", ["hn.algolia.com"], {})),
    (lemmy, SourceSpec("Lemmy world", "lemmy",
                       "https://lemmy.world/api/v3/post/list?community_name=world&sort=New&limit=50", ["lemmy.world"], {})),
    (discourse, SourceSpec("OSM community", "discourse", "https://community.openstreetmap.org/latest.json",
                           ["community.openstreetmap.org"], {})),
]


def _online(host: str) -> bool:
    try:
        socket.create_connection((host, 443), timeout=5).close()
        return True
    except OSError:
        return False


@pytest.mark.parametrize("module,spec", CASES, ids=[c[1].adapter for c in CASES])
def test_forum_adapter_live(module, spec):
    host = spec.allowed_domains[0]
    if not _online(host):
        pytest.skip(f"{host} unreachable")
    robots = RobotsCache()
    result = module.collect(spec, None, fetch=lambda url, domains, **kw: polite_fetch(url, domains, robots=robots, **kw))
    assert result.fetch.status_code == 200
    assert len(result.items) >= 3
    assert all(item.entry_id and item.title and item.url for item in result.items)
    assert all(item.published is not None for item in result.items)
