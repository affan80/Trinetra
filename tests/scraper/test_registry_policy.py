from services.ingestion.scraper.policy import SourcePolicy, SourceRegistry
from services.storage.shared.url_frontier import UrlFrontier
from tests.scraper.test_registry_yaml import yaml_source
from tests.scraper.test_scrapers import FakeDedupe, FakeQueue


def reg(*entries):
    return SourceRegistry.from_yaml_dicts(list(entries))


def test_listed_and_subdomain_allowed_unlisted_refused():
    p = SourcePolicy.from_registry(reg(yaml_source()))
    assert p.is_allowed("https://x.example/a") and p.is_allowed("https://edition.x.example/a")
    assert not p.is_allowed("https://other.example/a")


def test_disabled_source_not_allowed():
    assert not SourcePolicy.from_registry(reg(yaml_source(enabled=False))).is_allowed("https://x.example/a")


def test_empty_registry_allows_nothing():
    assert not SourcePolicy.from_registry(SourceRegistry([])).is_allowed("https://x.example/a")


def test_deny_list_wins(monkeypatch):
    monkeypatch.setenv("SCRAPER_DENY_DOMAINS", "x.example")
    assert not SourcePolicy.from_registry(reg(yaml_source())).is_allowed("https://x.example/a")


def test_frontier_default_policy_is_registry():
    f = UrlFrontier(queue=FakeQueue(), dedupe=FakeDedupe())
    assert f.enqueue({"url": "https://unlisted-host.example/a"}).reason == "source_policy_rejected"
    assert f.enqueue({"url": "https://books.toscrape.com/x"}).accepted


def test_frontier_spider_default_policy_is_registry():
    from services.ingestion.crawlers.spiders.frontier_spider import FrontierSpider
    from tests.scraper.test_scrapers import FakeFrontier
    spider = FrontierSpider(frontier=FakeFrontier())
    assert spider.source_policy.is_allowed("https://books.toscrape.com/x")
    assert not spider.source_policy.is_allowed("https://unlisted-host.example/a")
