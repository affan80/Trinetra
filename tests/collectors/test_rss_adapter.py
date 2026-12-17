"""RSS adapter on the worldwide collector contract (live news map Task 4). Fixture: real BBC World feed, trimmed."""

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest

from backend.app.collectors.adapters import rss
from backend.app.collectors.registry import ADAPTERS
from backend.app.collectors.types import AdapterResult, FeedItem, InvalidFeed, SourceSpec
from backend.app.db.models import Source
from backend.app.security.http_client import FetchResult

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
BBC = (FIXTURES / "feeds" / "bbc_world_rss.xml").read_bytes()
SPEC = SourceSpec(name="BBC World", adapter="rss", url="https://feeds.bbci.co.uk/news/world/rss.xml",
                  allowed_domains=["bbci.co.uk", "bbc.co.uk"], options={})


def _fetch(body=BBC, status=200, headers=None, content_type="text/xml"):
    calls = []

    def fetch(url, allowed_domains, *, headers=None, **_):
        calls.append({"url": url, "allowed_domains": allowed_domains, "headers": headers or {}})
        return FetchResult(url, url, status, content_type, response_headers, body, [])

    response_headers = headers or {}
    fetch.calls = calls
    return fetch


def test_rss_parses_fixture():
    result = rss.collect_feed(SPEC, None, fetch=_fetch(headers={"etag": '"abc"', "last-modified": "Thu, 17 Dec 2026 05:59:39 GMT"}))
    assert isinstance(result, AdapterResult) and not result.not_modified
    assert len(result.items) == 3
    first = result.items[0]
    assert isinstance(first, FeedItem)
    assert first.entry_id == "https://www.bbc.co.uk/news/articles/c6x2wvzz2ez1o#0"
    assert first.title == "Trump vetoes Epstein files bill minutes before deadline"
    assert first.url == "https://www.bbc.co.uk/news/articles/c6x2wvzz2ez1o?at_medium=RSS&at_campaign=rss"
    assert first.published == datetime(2026, 12, 17, 5, 7, 15, tzinfo=timezone.utc)
    assert first.summary.startswith("The bill would have become a law")
    assert first.point is None
    json.dumps(first.raw)  # raw must be JSON-serialisable: it is preserved as a derived artefact later
    assert result.checkpoint_after["etag"] == '"abc"'
    assert result.checkpoint_after["last_modified"] == "Thu, 17 Dec 2026 05:59:39 GMT"
    assert result.checkpoint_after["last_seen_entry_id"] == first.entry_id
    assert result.fetch.status_code == 200


def test_rss_uses_spec_url_and_domains():
    fetch = _fetch()
    rss.collect_feed(SPEC, None, fetch=fetch)
    assert fetch.calls[0]["url"] == SPEC.url and fetch.calls[0]["allowed_domains"] == SPEC.allowed_domains


def test_rss_sends_conditional_headers():
    fetch = _fetch()
    rss.collect_feed(SPEC, {"etag": '"abc"', "last_modified": "Thu, 17 Dec 2026 05:59:39 GMT"}, fetch=fetch)
    assert fetch.calls[0]["headers"] == {"If-None-Match": '"abc"', "If-Modified-Since": "Thu, 17 Dec 2026 05:59:39 GMT"}


def test_304_not_modified():
    before = {"etag": '"abc"', "last_seen_entry_id": "x"}
    result = rss.collect_feed(SPEC, before, fetch=_fetch(body=b"", status=304))
    assert result.not_modified is True and result.items == []
    assert result.checkpoint_before == before and result.checkpoint_after == before


def test_rss_html_page_is_invalid():
    html = (FIXTURES / "web_rss_autodiscovery.html").read_bytes()
    with pytest.raises(InvalidFeed):
        rss.collect_feed(SPEC, None, fetch=_fetch(body=html, content_type="text/html"))


def test_rss_garbage_is_invalid():
    with pytest.raises(InvalidFeed):
        rss.collect_feed(SPEC, None, fetch=_fetch(body=b"\x00\x01 not xml at all"))


def test_rss_empty_channel_is_valid_with_no_items():
    empty = b'<?xml version="1.0"?><rss version="2.0"><channel><title>Quiet</title></channel></rss>'
    result = rss.collect_feed(SPEC, {"last_seen_entry_id": "old"}, fetch=_fetch(body=empty))
    assert result.items == [] and result.checkpoint_after["last_seen_entry_id"] == "old"


def test_entry_without_id_uses_link_and_without_either_is_skipped():
    body = (b'<?xml version="1.0"?><rss version="2.0"><channel><title>T</title>'
            b'<item><title>Linked</title><link>https://news.example.org/a</link></item>'
            b'<item><title>Orphan</title></item></channel></rss>')
    result = rss.collect_feed(SPEC, None, fetch=_fetch(body=body))
    assert [(i.entry_id, i.title) for i in result.items] == [("https://news.example.org/a", "Linked")]


def test_missing_or_bad_date_is_none():
    body = (b'<?xml version="1.0"?><rss version="2.0"><channel><title>T</title>'
            b'<item><guid>1</guid><title>No date</title></item>'
            b'<item><guid>2</guid><title>Bad date</title><pubDate>yesterday-ish</pubDate></item></channel></rss>')
    result = rss.collect_feed(SPEC, None, fetch=_fetch(body=body))
    assert [i.published for i in result.items] == [None, None]


def test_source_spec_from_source():
    source = Source(id=uuid.uuid4(), name="BBC World", source_class="NEWS", adapter_name="rss",
                    allowed_domains=["bbci.co.uk"], config={"url": SPEC.url, "max_items": 50})
    spec = SourceSpec.from_source(source)
    assert spec == SourceSpec(name="BBC World", adapter="rss", url=SPEC.url, allowed_domains=["bbci.co.uk"],
                              options={"max_items": 50})


def test_source_spec_falls_back_to_rss_url():
    source = Source(name="Old", source_class="NEWS", adapter_name="rss", allowed_domains=["feeds.bbci.co.uk"], config={"rss_url": SPEC.url})
    assert SourceSpec.from_source(source).url == SPEC.url


def test_source_spec_without_url_raises():
    source = Source(name="None", source_class="NEWS", adapter_name="rss", allowed_domains=[], config={})
    with pytest.raises(ValueError, match="None"):
        SourceSpec.from_source(source)


def test_registry_maps_rss_to_contract_adapter():
    assert ADAPTERS["rss"] is rss.collect_feed


def test_legacy_adapter_names_still_supported():
    from backend.app.services.adapter_registry import ADAPTERS as LEGACY, supported
    assert {"rss", "http", "api"} <= set(LEGACY)
    assert all(supported(name) for name in ADAPTERS)


def test_default_fetch_is_polite():
    import inspect
    from backend.app.collectors.polite import polite_fetch
    assert inspect.signature(rss.collect_feed).parameters["fetch"].default is polite_fetch


def test_default_chain_refuses_loopback():
    """Integration (offline): with no stub, collect_feed -> polite_fetch -> http_client.fetch, whose SSRF guard
    refuses a loopback address before any request is made."""
    spec = SourceSpec(name="Local", adapter="rss", url="http://127.0.0.1/rss.xml", allowed_domains=[], options={})
    with pytest.raises(ValueError, match="blocked address"):
        rss.collect_feed(spec, None)


def test_empty_challenge_response_is_invalid():
    """A bot challenge (seen live: ReliefWeb answers 202 with an empty body) is reported, never parsed or bypassed."""
    with pytest.raises(InvalidFeed):
        rss.collect_feed(SPEC, None, fetch=_fetch(body=b"", status=202, content_type="text/html"))
