#!/usr/bin/env python3
"""Verify news feeds live before they go into config/source_registry.yaml.

A feed passes only if it answers 2xx, parses as RSS/Atom with at least one
entry, its final URL stays on the source's allowed domains, and robots.txt
allows it. Network script, run by hand; the checks themselves are unit-tested.

    python scripts/verify_feeds.py SRC-ID[=URL,URL] ... [--manifest PATH] [--write]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import feedparser
import yaml

USER_AGENT = "TrinetraOSINT/1.0"


def _host(url: str) -> str:
    host = (urlsplit(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def on_allowed_domain(url: str, allowed_domains: list[str]) -> bool:
    host = _host(url)
    for domain in allowed_domains:
        domain = domain.lower()
        domain = domain[4:] if domain.startswith("www.") else domain
        if host == domain or host.endswith("." + domain):
            return True
    return False


def verify_feed(status_code: int, final_url: str, body: bytes, allowed_domains: list[str]) -> tuple[bool, str]:
    if not 200 <= status_code < 300:
        return False, f"http_{status_code}"
    if not on_allowed_domain(final_url, allowed_domains):
        return False, "off_domain"
    parsed = feedparser.parse(body)
    if not parsed.version:
        return False, "not_a_feed"
    if not parsed.entries:
        return False, "empty_feed"
    return True, "ok"


def add_feeds(manifest: dict, source_id: str, urls: list[str]) -> dict:
    for source in manifest["sources"]:
        if source.get("id") == source_id:
            feeds = list(source.get("rss_urls") or [])
            feeds.extend(url for url in urls if url not in feeds)
            source["rss_urls"] = feeds
    return manifest


def robots_allows(url: str, allowed_domains: list[str]) -> bool:
    from backend.app.security.http_client import fetch

    parts = urlsplit(url)
    robots_url = f"{parts.scheme}://{parts.netloc}/robots.txt"
    try:
        response = fetch(robots_url, allowed_domains, max_bytes=512 * 1024)
    except Exception:
        return True  # no readable robots.txt: allowed, as Scrapy treats it
    if not 200 <= response.status_code < 300:
        return True
    parser = RobotFileParser()
    parser.parse(response.body.decode("utf-8", errors="ignore").splitlines())
    return parser.can_fetch(USER_AGENT, url)


def check(url: str, allowed_domains: list[str]) -> tuple[bool, str, int]:
    from backend.app.security.http_client import fetch

    if not robots_allows(url, allowed_domains):
        return False, "robots", 0
    try:
        response = fetch(url, allowed_domains, max_bytes=10 * 1024 * 1024)
    except Exception as error:  # off-domain redirects, DNS, TLS: reported, not fatal
        return False, f"error:{error.__class__.__name__}", 0
    ok, reason = verify_feed(response.status_code, response.final_url, response.body, allowed_domains)
    return ok, reason, len(feedparser.parse(response.body).entries) if ok else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("sources", nargs="+", help="SRC-ID or SRC-ID=URL,URL")
    parser.add_argument("--manifest", default="config/source_registry.yaml")
    parser.add_argument("--write", action="store_true", help="add passing feeds to the manifest's rss_urls")
    args = parser.parse_args(argv)

    manifest_path = Path(args.manifest)
    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    by_id = {source["id"]: source for source in manifest["sources"]}

    for spec in args.sources:
        source_id, _, given = spec.partition("=")
        source = by_id.get(source_id)
        if source is None:
            print(f"{source_id}  -  unknown_source  0")
            continue
        domains = [d for d in source.get("allowed_domains", []) if d]
        if given:
            urls = [u.strip() for u in given.split(",") if u.strip()]
        else:
            from backend.app.services.rss_discovery import discover
            try:
                urls = [feed["rss_url"] for feed in discover(source["base_url"], domains)]
            except Exception as error:
                print(f"{source_id}  {source['base_url']}  discovery_error:{error.__class__.__name__}  0")
                continue
            if not urls:
                print(f"{source_id}  {source['base_url']}  no_feed_found  0")
                continue
        passing = []
        for url in urls:
            ok, reason, entries = check(url, domains)
            print(f"{source_id}  {url}  {reason}  {entries}")
            if ok:
                passing.append(url)
        if args.write and passing:
            add_feeds(manifest, source_id, passing)

    if args.write:
        manifest_path.write_text(yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
