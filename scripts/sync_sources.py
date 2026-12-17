#!/usr/bin/env python3
"""Sync config/source_registry.yaml into the `sources` table (live news map Task 3).

    python -m scripts.sync_sources [--registry PATH]

- Upserts by `registry_id` (the YAML `id`). A database source with the same name and no registry id is adopted.
- Never deletes. A source whose id has left the YAML is disabled.
- Never re-enables: a source disabled in the database (by an operator, or by the worker after a robots block or
  repeated refusals) stays disabled even if the YAML says `enabled: true`. Re-enable on purpose with `--enable ID`.
- Name conflicts (an entry renamed onto a name another row holds) fail before anything is written; swaps within the
  YAML are fine.
- Validates the whole file first; one bad entry means nothing is written. Errors name the entry id.

Registry fields read here, all optional except `id` and `name`:
- `scope`: `WATCHLIST` (default) or `WORLDWIDE` (polled continuously, visible to every signed-in user).
- `adapter`: a key of `collectors.registry.ADAPTERS`; defaults to `preferred_adapter` in lower case.
  WATCHLIST sources may also use the legacy `web`, `http` and `api` names.
- `url`: the adapter endpoint for API adapters; otherwise the first of `rss_urls` is used.
- `poll_interval_s`: seconds between polls, at least 60 (default 600).
- `options`: adapter options, merged into `config`.
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.collectors.registry import ADAPTERS
from backend.app.db.database import SessionLocal
from backend.app.db.models import Source
from scripts.verify_feeds import on_allowed_domain

DEFAULT_REGISTRY = Path(__file__).resolve().parents[1] / "config" / "source_registry.yaml"
SCOPES = {"WATCHLIST", "WORLDWIDE"}
LEGACY_ADAPTERS = {"rss", "web", "http", "api"}
DEFAULT_POLL_S = 600
MIN_POLL_S = 60
FIELDS = ("name", "source_class", "adapter_name", "allowed_domains", "enabled", "scope", "poll_interval_s", "config")


@dataclass(frozen=True)
class SyncReport:
    created: int
    updated: int
    unchanged: int
    kept_disabled: int = 0  # sources the YAML would enable but that stay disabled (also counted above)


def _values(entry: dict) -> dict:
    """The Source columns one registry entry describes. Raises ValueError naming the entry."""
    entry_id = entry.get("id")
    if not entry_id or not entry.get("name"):
        raise ValueError(f"registry entry {entry_id or entry.get('name') or '?'}: id and name are required")

    def fail(reason: str):
        raise ValueError(f"registry entry {entry_id}: {reason}")

    scope = entry.get("scope", "WATCHLIST")
    if scope not in SCOPES:
        fail(f"unknown scope {scope!r}")
    adapter = (entry.get("adapter") or entry.get("preferred_adapter") or "rss").lower()
    allowed = set(ADAPTERS) if scope == "WORLDWIDE" else set(ADAPTERS) | LEGACY_ADAPTERS
    if adapter not in allowed:
        fail(f"unknown adapter {adapter!r} for a {scope} source")
    rss_urls = list(entry.get("rss_urls") or [])
    url = entry.get("url") or (rss_urls[0] if rss_urls else None)
    if scope == "WORLDWIDE" and not url:
        fail("a WORLDWIDE source needs `url` or `rss_urls`")
    try:
        poll = int(entry.get("poll_interval_s", DEFAULT_POLL_S))
    except (TypeError, ValueError):
        fail("poll_interval_s must be an integer")
    if poll < MIN_POLL_S:
        fail(f"poll_interval_s must be at least {MIN_POLL_S}")

    domains = list(dict.fromkeys(entry.get("allowed_domains") or []))
    for endpoint in ([url] if url else []) + rss_urls:
        if not on_allowed_domain(endpoint, domains):
            fail(f"{endpoint} is outside allowed_domains")
        host = (urlsplit(endpoint).hostname or "").lower()
        if host not in domains:  # the SSRF allowlist matches exact hosts
            domains.append(host)

    config = {"base_url": entry.get("base_url"), "discover_rss": bool(entry.get("discover_rss", False))}
    if rss_urls:
        config["rss_urls"] = rss_urls
    config.update(entry.get("options") or {})
    if url:
        config["url"] = url
    return {"name": entry["name"], "source_class": entry.get("source_class", "OTHER"), "adapter_name": adapter,
            "allowed_domains": domains, "enabled": bool(entry.get("enabled", True)), "scope": scope,
            "poll_interval_s": poll, "config": config}


def _load(registry_path: Path) -> dict[str, dict]:
    data = yaml.safe_load(Path(registry_path).read_text(encoding="utf-8")) or {}
    planned: dict[str, dict] = {}
    names: dict[str, str] = {}
    for entry in data.get("sources", []):
        values = _values(entry)
        if entry["id"] in planned:
            raise ValueError(f"registry entry {entry['id']}: duplicate id")
        if values["name"] in names:
            raise ValueError(f"registry entry {entry['id']}: name {values['name']!r} already used by {names[values['name']]}")
        planned[entry["id"]] = values
        names[values["name"]] = entry["id"]
    return planned


def sync(db: Session, registry_path: Path, *, enable: set[str] | frozenset[str] = frozenset()) -> SyncReport:
    planned = _load(registry_path)  # validate the file before touching the database
    sources = list(db.scalars(select(Source)))
    by_registry = {s.registry_id: s for s in sources if s.registry_id}
    by_name = {s.name: s for s in sources}

    targets: dict[str, Source | None] = {}
    for registry_id, values in planned.items():
        row = by_registry.get(registry_id)
        if row is None:
            holder = by_name.get(values["name"])
            row = holder if holder is not None and holder.registry_id is None else None  # adopt an unregistered row
        targets[registry_id] = row
    moving = {id(row) for row in targets.values() if row is not None}
    for registry_id, values in planned.items():  # every name conflict is found before any write
        holder = by_name.get(values["name"])
        if holder is not None and holder is not targets[registry_id] and id(holder) not in moving:
            owner = holder.registry_id or "an unregistered source"
            raise ValueError(f"registry entry {registry_id}: name {values['name']!r} is already held by {owner}")

    renamed = [(row, planned[rid]["name"]) for rid, row in targets.items() if row is not None and row.name != planned[rid]["name"]]
    for row, _ in renamed:  # two steps, so swapping names inside the YAML never trips the unique index
        row.name = f"__sync_rename__{row.id}"
    db.flush()
    for row, name in renamed:
        row.name = name

    created = updated = unchanged = kept_disabled = 0
    renamed_rows = {id(row) for row, _ in renamed}
    for registry_id, values in planned.items():
        source = targets[registry_id]
        if source is None:
            db.add(Source(registry_id=registry_id, **values))
            created += 1
            continue
        values = dict(values)
        if values["enabled"] and not source.enabled and registry_id not in enable:
            values["enabled"] = False
            kept_disabled += 1
        changes = {key: value for key, value in values.items() if key != "name" and getattr(source, key) != value}
        if source.registry_id != registry_id:
            changes["registry_id"] = registry_id
        for key, value in changes.items():
            setattr(source, key, value)
        if changes or id(source) in renamed_rows:
            updated += 1
        else:
            unchanged += 1
    for registry_id, source in by_registry.items():
        if registry_id in planned:
            continue
        if source.enabled:
            source.enabled = False
            updated += 1
        else:
            unchanged += 1
    db.commit()
    return SyncReport(created=created, updated=updated, unchanged=unchanged, kept_disabled=kept_disabled)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--registry", default=str(DEFAULT_REGISTRY))
    parser.add_argument("--enable", action="append", default=[], metavar="ID",
                        help="re-enable this registry id even though it is disabled in the database (repeatable)")
    args = parser.parse_args(argv)
    with SessionLocal() as db:
        try:
            report = sync(db, Path(args.registry), enable=set(args.enable))
        except ValueError as error:
            print(f"sync_sources: {error}", file=sys.stderr)
            return 1
    print(f"created={report.created} updated={report.updated} unchanged={report.unchanged} "
          f"kept_disabled={report.kept_disabled}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
