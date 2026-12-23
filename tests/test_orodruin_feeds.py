"""Orodruin's news feeds in the source registry (#99). Each was verified live with scripts/verify_feeds.py on
2026-12-23 before it was added; feeds already in the registry were merged rather than duplicated."""
from pathlib import Path

import pytest
import yaml

REGISTRY = Path(__file__).resolve().parents[1] / "config" / "source_registry.yaml"
SOURCES = yaml.safe_load(REGISTRY.read_text(encoding="utf-8"))["sources"]
BY_ID = {source["id"]: source for source in SOURCES}

ADDED = {  # id: (language, feed URL)
    "SRC-WW-LE-MONDE": ("fr", "https://www.lemonde.fr/rss/une.xml"),
    "SRC-WW-RFI": ("fr", "https://www.rfi.fr/fr/rss"),
    "SRC-WW-RFI-MOYEN-ORIENT": ("fr", "https://www.rfi.fr/fr/moyen-orient/rss"),
    "SRC-WW-RFI-AFRIQUE": ("fr", "https://www.rfi.fr/fr/afrique/rss"),
    "SRC-WW-FRANCE24-FR": ("fr", "https://www.france24.com/fr/rss"),
    "SRC-WW-FRANCE24-AR": ("ar", "https://www.france24.com/ar/rss"),
    "SRC-WW-EURONEWS-FR": ("fr", "https://fr.euronews.com/rss"),
    "SRC-WW-ANADOLU-AGENCY": ("en", "https://www.aa.com.tr/en/rss/default?cat=live"),
    "SRC-WW-JERUSALEM-POST": ("en", "https://www.jpost.com/rss/rssfeedsheadlines.aspx"),
    "SRC-WW-AL-JAZEERA-ARABIC": ("ar", "https://www.aljazeera.net/aljazeerarss/a7c186be-1baa-4bd4-9d80-a84db769f779/73d0e1b4-532f-45ef-b135-bfdff8b8cab9"),
    "SRC-WW-SKY-NEWS-ARABIA": ("ar", "https://www.skynewsarabia.com/rss"),
    "SRC-WW-THE-HACKER-NEWS": ("en", "https://feeds.feedburner.com/TheHackersNews"),
    "SRC-WW-DARK-READING": ("en", "https://www.darkreading.com/rss.xml"),
    "SRC-WW-SECURITYWEEK": ("en", "https://www.securityweek.com/feed/"),
    "SRC-WW-INFOSECURITY-MAGAZINE": ("en", "https://www.infosecurity-magazine.com/rss/news/"),
    "SRC-WW-GBHACKERS": ("en", "https://gbhackers.com/feed/"),
}
# Refused on 2026-12-23: Al-Monitor answered 403; Times of Israel's robots.txt disallows our agent.
REFUSED = ("https://www.al-monitor.com/rss", "https://www.timesofisrael.com/feed/")


@pytest.mark.parametrize("source_id", sorted(ADDED))
def test_verified_feed_is_a_worldwide_rss_source(source_id):
    source = BY_ID[source_id]
    language, url = ADDED[source_id]
    assert (source["scope"], source["adapter"], source["enabled"], source["url"]) == ("WORLDWIDE", "rss", True, url)
    assert source["language"] == [language]
    assert source["source_class"] in ("NEWS", "BLOG")


def test_refused_feeds_are_not_in_the_registry():
    urls = {source.get("url") for source in SOURCES} | {url for source in SOURCES for url in source.get("rss_urls") or []}
    assert not urls & set(REFUSED)


def test_no_two_worldwide_sources_poll_the_same_feed():
    urls = [source["url"] for source in SOURCES if source.get("scope") == "WORLDWIDE" and source.get("url")]
    assert len(urls) == len(set(urls))
