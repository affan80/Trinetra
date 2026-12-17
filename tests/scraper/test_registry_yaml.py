import yaml

from services.ingestion.scraper.policy import SourceRegistry


def yaml_source(**over):
    base = {"id": "SRC-X", "name": "X News", "sector": ["NEWS"], "source_class": "NEWS",
            "base_url": "https://www.x.example/", "allowed_domains": ["x.example", "www.x.example"],
            "enabled": True, "priority": "HIGH", "country": ["IN"], "robots_policy": "CHECK"}
    return {**base, **over}


def test_yaml_maps_fields():
    e = SourceRegistry.from_yaml_dicts([yaml_source(rss_urls=["https://x.example/rss"], discovery_queries=["q"])]).entries[0]
    assert (e.source_name, e.source_type, e.priority) == ("X News", "news", 80)
    assert e.allowed_domains == ["x.example", "www.x.example"]
    assert e.rss_urls == ["https://x.example/rss"] and e.discovery_queries == ["q"]
    assert e.country_tags == ["IN"] and e.topic_tags == ["news"] and e.robots_obey is True


def test_yaml_class_and_priority_maps():
    reg = SourceRegistry.from_yaml_dicts([
        yaml_source(id="A", source_class="BLOG", priority="LOW"),
        yaml_source(id="B", source_class="GOVERNMENT", priority="MEDIUM")])
    assert [(e.source_type, e.priority) for e in reg.entries] == [("blog", 40), ("web", 60)]


def test_yaml_disabled_source_is_not_enabled():
    reg = SourceRegistry.from_yaml_dicts([yaml_source(enabled=False)])
    assert reg.enabled_entries == []


def test_from_file_reads_yaml(tmp_path):
    p = tmp_path / "r.yaml"
    p.write_text(yaml.safe_dump({"sources": [yaml_source()]}))
    assert SourceRegistry.from_file(str(p)).entries[0].source_name == "X News"


def test_matches_url_uses_allowed_domains():
    e = SourceRegistry.from_yaml_dicts([yaml_source(allowed_domains=["x.example", "y.example"])]).entries[0]
    assert e.matches_url("https://news.y.example/a") and not e.matches_url("https://z.example/a")
