from datetime import datetime, timezone

import pytest

from services.ingestion.scraper.discovery import UrlCandidate
from services.ingestion.scraper.discovery import run_discovery
from services.ingestion.scraper.discovery.connectors import GdeltConnector
from services.ingestion.scraper.discovery.leads import LeadSink, lead_from_candidate
from services.ingestion.scraper.discovery.run_discovery import DEFAULT_CONNECTORS, DiscoveryRunner
from services.ingestion.scraper.policy import SourceRegistry
from services.storage.shared.url_frontier import FrontierResult
from tests.scraper.test_registry_yaml import yaml_source
from tests.scraper.test_scrapers import FakeDedupe, FakeResponse, FakeSession


class RecordingFrontier:
    def __init__(self):
        self.urls = []

    def enqueue(self, candidate):
        self.urls.append(candidate.url)
        return FrontierResult(True, "enqueued", candidate.to_dict())


class FakeLeadSink:
    def __init__(self):
        self.leads, self.seen = [], set()

    def push(self, lead):
        if lead["url"] in self.seen:
            return False
        self.seen.add(lead["url"])
        self.leads.append(lead)
        return True


def gdelt_returning(monkeypatch, urls, calls=None):
    def factory(**kwargs):
        session = FakeSession([FakeResponse(data={"articles": [
            {"url": u, "title": "T", "domain": "d", "seendate": "20261214T000000Z"} for u in urls]})
            for _ in range(20)])
        if calls is not None:
            calls.append(session)
        return GdeltConnector(session=session, rate_limit_seconds=0, **kwargs)
    monkeypatch.setattr(run_discovery, "GdeltConnector", factory)


def runner(**kw):
    registry = SourceRegistry.from_yaml_dicts([yaml_source(discovery_queries=["registry q"])])
    return DiscoveryRunner(registry=registry, frontier=kw.pop("frontier", RecordingFrontier()),
                           lead_sink=kw.pop("lead_sink", FakeLeadSink()), **kw)


def test_listed_and_subdomain_go_to_frontier_unlisted_to_leads(monkeypatch):
    gdelt_returning(monkeypatch, ["https://x.example/a", "https://edition.x.example/b", "https://other.example/c"])
    r = runner(query_source=lambda: [])  # one query: the registry's
    summary = r.run(connector_names=["gdelt"])
    assert r.frontier.urls == ["https://x.example/a", "https://edition.x.example/b"]
    assert [lead["url"] for lead in r.lead_sink.leads] == ["https://other.example/c"]
    assert summary["leads"] == 1 and summary["enqueued"] == 2


def test_same_unlisted_url_twice_is_one_lead(monkeypatch):
    gdelt_returning(monkeypatch, ["https://other.example/c"])
    r = runner(query_source=lambda: ['"navy"'])  # two queries, same answer
    summary = r.run(connector_names=["gdelt"])
    assert summary["leads"] == 1 and summary["lead_duplicates"] == 1


def test_watchlist_failure_is_recorded_and_registry_queries_still_run(monkeypatch):
    calls = []
    gdelt_returning(monkeypatch, [], calls)

    def broken():
        raise RuntimeError("db down")
    summary = runner(query_source=broken).run(connector_names=["gdelt"])
    assert [e["code"] for e in summary["errors"]] == ["watchlist_query_failed"]
    assert calls[0].calls[0]["params"]["query"] == "registry q"


def test_dry_run_previews_leads_without_pushing(monkeypatch):
    gdelt_returning(monkeypatch, ["https://other.example/c"])
    r = runner(query_source=lambda: [])
    summary = r.run(connector_names=["gdelt"], dry_run=True)
    assert r.lead_sink.leads == [] and summary["leads_preview"][0]["url"] == "https://other.example/c"


def test_query_cap(monkeypatch):
    calls = []
    gdelt_returning(monkeypatch, [], calls)
    monkeypatch.setenv("DISCOVERY_MAX_QUERIES", "2")
    runner(query_source=lambda: ['"a"', '"b"', '"c"']).run(connector_names=["gdelt"])
    assert [c["params"]["query"] for c in calls[0].calls] == ['"a"', '"b"']


def test_lead_shape():
    c = UrlCandidate(url="https://o.example/c", discovered_from="gdelt", query="q",
                     metadata={"title": "T", "domain": "o.example", "published_at": "p", "language": "English", "source_country": "India"})
    lead = lead_from_candidate(c, datetime(2026, 12, 14, 1, 2, 3, tzinfo=timezone.utc))
    assert lead == {"item_type": "news_lead", "url": "https://o.example/c", "title": "T", "domain": "o.example",
                    "published_at": "p", "language": "English", "source_country": "India", "query": "q",
                    "discovered_from": "gdelt", "discovered_at": "2026-12-14T01:02:03Z"}


class FakeRedisList:
    def __init__(self):
        self.lists = {}

    def lpush(self, key, *values):
        self.lists.setdefault(key, [])[:0] = list(reversed(values))
        return len(self.lists[key])

    def ltrim(self, key, start, end):
        self.lists[key] = self.lists.get(key, [])[start:end + 1]


class FakeListQueue:
    def __init__(self):
        self.redis, self.key = FakeRedisList(), "osint:queue:news_leads"

    def push(self, item):
        return self.redis.lpush(self.key, item)


class TtlDedupe(FakeDedupe):
    def __init__(self):
        super().__init__()
        self.ttls = []

    def is_new_url(self, url, source="global", ttl_seconds=None):
        self.ttls.append((source, ttl_seconds))
        return super().is_new_url(url, source, ttl_seconds)


def test_lead_sink_caps_and_dedupes():
    queue, dedupe = FakeListQueue(), TtlDedupe()
    sink = LeadSink(queue=queue, dedupe=dedupe, cap=2)
    assert [sink.push({"url": f"https://o.example/{i}"}) for i in range(3)] == [True, True, True]
    assert len(queue.redis.lists[queue.key]) == 2
    assert sink.push({"url": "https://o.example/0"}) is False
    assert dedupe.ttls[0] == ("gdelt_lead", 604800)


def test_gdelt_is_on_by_default():
    assert "gdelt" in DEFAULT_CONNECTORS
