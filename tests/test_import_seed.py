"""#114: `import_source_registry.py --seed` must not corrupt sources that sync_sources manages."""

import sys

import pytest
import yaml
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import backend.app.db.database as database
from backend.app.db.database import Base
from backend.app.db.models import Source
from scripts import import_source_registry
from scripts.sync_sources import sync

HN = {"id": "SRC-WW-HACKER-NEWS", "name": "Hacker News", "sector": ["FORUM"], "source_class": "FORUM",
      "base_url": "https://news.ycombinator.com/", "allowed_domains": ["hn.algolia.com"], "enabled": True,
      "preferred_adapter": "API", "fallback_adapter": "NONE", "language": ["en"], "country": [], "priority": "MEDIUM",
      "discover_rss": False, "robots_policy": "CHECK", "auth_type": "NONE", "scope": "WORLDWIDE", "adapter": "hackernews",
      "url": "https://hn.algolia.com/api/v1/search_by_date?tags=story&hitsPerPage=50"}


@pytest.fixture
def engine():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return engine


def test_seed_keeps_synced_worldwide_sources_intact(engine, tmp_path, monkeypatch):
    doc = tmp_path / "registry.md"
    doc.write_text("## News\n- [Example News](https://news.example.org/)\n", encoding="utf-8")
    manifest = tmp_path / "source_registry.yaml"
    manifest.write_text(yaml.safe_dump({"sources": [HN]}, sort_keys=False), encoding="utf-8")
    with Session(engine) as db:
        sync(db, manifest)
        before = db.scalar(select(Source).where(Source.registry_id == HN["id"]))
        before = (before.adapter_name, before.config, before.scope, before.enabled, before.poll_interval_s)

    monkeypatch.setattr(database, "SessionLocal", sessionmaker(bind=engine))
    monkeypatch.setattr(sys, "argv", ["import_source_registry.py", str(doc), "--output", str(manifest), "--seed"])
    import_source_registry.main()

    with Session(engine) as db:
        hn = db.scalar(select(Source).where(Source.registry_id == HN["id"]))
        assert (hn.adapter_name, hn.config, hn.scope, hn.enabled, hn.poll_interval_s) == before
        news = db.scalar(select(Source).where(Source.name == "Example News"))
        assert news is not None and news.registry_id is not None  # markdown entries are seeded through the same path
        assert db.scalar(select(Source).where(Source.name == "Hacker News")) is hn  # no duplicate row
