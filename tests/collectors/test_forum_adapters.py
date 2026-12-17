"""Hacker News (Algolia), Lemmy and Discourse adapters (live news map Task 5). Fixtures are real responses recorded
once on 2026-12-17 and trimmed to five items or fewer (user detail fields dropped)."""

import copy
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from backend.app.collectors.adapters import discourse, hackernews, lemmy
from backend.app.collectors.registry import ADAPTERS
from backend.app.collectors.types import InvalidFeed, SourceSpec
from backend.app.security.http_client import FetchResult

FEEDS = Path(__file__).resolve().parents[1] / "fixtures" / "feeds"
HN = json.loads((FEEDS / "hn_search.json").read_text())
LEMMY = json.loads((FEEDS / "lemmy_posts.json").read_text())
DISCOURSE = json.loads((FEEDS / "discourse_latest.json").read_text())

HN_SPEC = SourceSpec("Hacker News", "hackernews", "https://hn.algolia.com/api/v1/search_by_date?tags=story&hitsPerPage=50",
                     ["hn.algolia.com"], {})
LEMMY_SPEC = SourceSpec("Lemmy world", "lemmy", "https://lemmy.world/api/v3/post/list?community_name=world&sort=New&limit=50",
                        ["lemmy.world"], {})
DISCOURSE_SPEC = SourceSpec("OSM community", "discourse", "https://community.openstreetmap.org/latest.json",
                            ["community.openstreetmap.org"], {})


def _fetch(payload, status=200, content_type="application/json", headers=None):
    body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
    calls = []

    def fetch(url, allowed_domains, *, headers=None, **_):
        calls.append({"url": url, "headers": headers or {}})
        return FetchResult(url, url, status, content_type, response_headers, body, [])

    response_headers = headers or {}
    fetch.calls = calls
    return fetch


# --- Hacker News -------------------------------------------------------------------------------------------------

def test_hn_parses_fixture():
    result = hackernews.collect(HN_SPEC, None, fetch=_fetch(HN))
    assert len(result.items) == 5
    first = result.items[0]
    assert first.entry_id == "50931450"
    assert first.title == "The Interactive Guide to Unicycling"
    assert first.url == "https://vale.rocks/posts/unicycle-guide"
    assert first.published == datetime.fromtimestamp(1797487435, tz=timezone.utc)
    assert first.point is None and first.summary == ""
    json.dumps(first.raw)
    assert result.checkpoint_after["last_seen_entry_id"] == "50931450"


def test_hn_falls_back_to_item_url():
    last = hackernews.collect(HN_SPEC, None, fetch=_fetch(HN)).items[-1]
    assert last.entry_id == "50931162"
    assert last.url == "https://news.ycombinator.com/item?id=50931162"


def test_hn_invalid_json_raises_invalid_feed():
    with pytest.raises(InvalidFeed):
        hackernews.collect(HN_SPEC, None, fetch=_fetch(b"<html>oops</html>", content_type="text/html"))


def test_hn_wrong_shape_raises_invalid_feed():
    with pytest.raises(InvalidFeed):
        hackernews.collect(HN_SPEC, None, fetch=_fetch({"message": "rate limited"}))


# --- Lemmy -------------------------------------------------------------------------------------------------------

def test_lemmy_parses_fixture():
    result = lemmy.collect(LEMMY_SPEC, None, fetch=_fetch(LEMMY))
    assert len(result.items) == 4
    first = result.items[0]
    assert first.entry_id == "https://lemmy.world/post/55795403"
    assert first.title == "Nearly 300 killed in security operation against Haitian gangs in Carrefour"
    assert first.url.startswith("https://www.theguardian.com/world/2026/dec/15/")
    assert first.summary.startswith("Hundreds of people have fled")
    assert first.published == datetime(2026, 12, 17, 2, 23, 36, 910101, tzinfo=timezone.utc)
    json.dumps(first.raw)


def test_lemmy_missing_url_uses_ap_id():
    payload = copy.deepcopy(LEMMY)
    payload["posts"][0]["post"]["url"] = None
    first = lemmy.collect(LEMMY_SPEC, None, fetch=_fetch(payload)).items[0]
    assert first.url == "https://lemmy.world/post/55795403"


def test_lemmy_skips_deleted_and_removed():
    payload = copy.deepcopy(LEMMY)
    payload["posts"][0]["post"]["deleted"] = True
    payload["posts"][1]["post"]["removed"] = True
    assert len(lemmy.collect(LEMMY_SPEC, None, fetch=_fetch(payload)).items) == 2


def test_lemmy_invalid_json_raises_invalid_feed():
    with pytest.raises(InvalidFeed):
        lemmy.collect(LEMMY_SPEC, None, fetch=_fetch(b"{not json"))


def test_lemmy_wrong_shape_raises_invalid_feed():
    with pytest.raises(InvalidFeed):
        lemmy.collect(LEMMY_SPEC, None, fetch=_fetch({"error": "couldnt_find_community"}))


# --- Discourse ---------------------------------------------------------------------------------------------------

def test_discourse_parses_fixture_and_skips_pinned():
    result = discourse.collect(DISCOURSE_SPEC, None, fetch=_fetch(DISCOURSE))
    assert [item.entry_id for item in result.items] == [
        "https://community.openstreetmap.org/t/151503",
        "https://community.openstreetmap.org/t/151554",
        "https://community.openstreetmap.org/t/148767",
        "https://community.openstreetmap.org/t/151550",
    ]
    flood = result.items[-1]
    assert flood.title == 'The "flooding" of Ynys Môn'
    assert flood.url == "https://community.openstreetmap.org/t/the-flooding-of-ynys-mon/151550"
    assert flood.published == datetime(2026, 12, 16, 23, 6, 7, 170000, tzinfo=timezone.utc)
    json.dumps(flood.raw)


def test_discourse_missing_excerpt_is_empty_summary():
    payload = copy.deepcopy(DISCOURSE)
    for topic in payload["topic_list"]["topics"]:
        topic.pop("excerpt", None)
    assert all(item.summary == "" for item in discourse.collect(DISCOURSE_SPEC, None, fetch=_fetch(payload)).items)


def test_discourse_invalid_json_raises_invalid_feed():
    with pytest.raises(InvalidFeed):
        discourse.collect(DISCOURSE_SPEC, None, fetch=_fetch(b"<!DOCTYPE html><title>Login</title>", content_type="text/html"))


def test_discourse_wrong_shape_raises_invalid_feed():
    with pytest.raises(InvalidFeed):
        discourse.collect(DISCOURSE_SPEC, None, fetch=_fetch({"topic_list": {"topics": "nope"}}))


# --- shared behaviour --------------------------------------------------------------------------------------------

@pytest.mark.parametrize("module,spec,payload", [(hackernews, HN_SPEC, HN), (lemmy, LEMMY_SPEC, LEMMY),
                                                 (discourse, DISCOURSE_SPEC, DISCOURSE)])
def test_304_not_modified(module, spec, payload):
    before = {"etag": '"e1"'}
    fetch = _fetch(b"", status=304)
    result = module.collect(spec, before, fetch=fetch)
    assert result.not_modified and result.items == [] and result.checkpoint_after == before
    assert fetch.calls[0]["headers"] == {"If-None-Match": '"e1"'}


@pytest.mark.parametrize("module,spec,payload", [(hackernews, HN_SPEC, HN), (lemmy, LEMMY_SPEC, LEMMY),
                                                 (discourse, DISCOURSE_SPEC, DISCOURSE)])
def test_bad_dates_are_none(module, spec, payload):
    payload = copy.deepcopy(payload)
    if module is hackernews:
        payload["hits"][0]["created_at_i"] = "soon"
    elif module is lemmy:
        payload["posts"][0]["post"]["published"] = "yesterday"
    else:
        payload["topic_list"]["topics"][1]["created_at"] = None
    assert module.collect(spec, None, fetch=_fetch(payload)).items[0].published is None


def test_registry_has_forum_adapters():
    assert ADAPTERS["hackernews"] is hackernews.collect
    assert ADAPTERS["lemmy"] is lemmy.collect
    assert ADAPTERS["discourse"] is discourse.collect
