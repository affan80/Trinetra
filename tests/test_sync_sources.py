"""Registry → database sync (live news map Task 3): upsert by registry id, never delete, validate before writing."""

from pathlib import Path

import pytest
import yaml
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.db.database import Base
from backend.app.db.models import Source
from scripts import sync_sources
from scripts.sync_sources import SyncReport, sync

REAL_REGISTRY = Path(__file__).resolve().parents[1] / "config" / "source_registry.yaml"


def _entry(id_, name, **extra):
    row = {"id": id_, "name": name, "source_class": "NEWS", "base_url": f"https://{name.lower()}.example.org/",
           "allowed_domains": [f"{name.lower()}.example.org"], "enabled": True, "preferred_adapter": "RSS",
           "discover_rss": True}
    row.update(extra)
    return row


def _write(tmp_path, entries):
    path = tmp_path / "registry.yaml"
    path.write_text(yaml.safe_dump({"sources": entries}, sort_keys=False), encoding="utf-8")
    return path


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


def _source(db, registry_id):
    return db.scalar(select(Source).where(Source.registry_id == registry_id))


FEEDS = [
    _entry("SRC-A", "Alpha", rss_urls=["https://alpha.example.org/rss.xml"], scope="WORLDWIDE"),
    _entry("SRC-B", "Bravo", rss_urls=["https://bravo.example.org/feed/"]),
    _entry("SRC-C", "Charlie", preferred_adapter="WEB", discover_rss=False),
]


def test_sync_creates_then_is_idempotent(db, tmp_path):
    path = _write(tmp_path, FEEDS)
    assert sync(db, path) == SyncReport(created=3, updated=0, unchanged=0)
    assert sync(db, path) == SyncReport(created=0, updated=0, unchanged=3)
    assert db.scalar(select(func.count()).select_from(Source)) == 3


def test_sync_sets_fields(db, tmp_path):
    sync(db, _write(tmp_path, FEEDS))
    alpha = _source(db, "SRC-A")
    assert (alpha.name, alpha.source_class, alpha.adapter_name, alpha.scope, alpha.poll_interval_s, alpha.enabled) == \
        ("Alpha", "NEWS", "rss", "WORLDWIDE", 600, True)
    assert alpha.config["url"] == "https://alpha.example.org/rss.xml"
    assert alpha.config["rss_urls"] == ["https://alpha.example.org/rss.xml"]
    assert alpha.config["base_url"] == "https://alpha.example.org/"
    charlie = _source(db, "SRC-C")
    assert (charlie.scope, charlie.adapter_name, charlie.config.get("url")) == ("WATCHLIST", "web", None)


def test_sync_updates_changed_scope(db, tmp_path):
    sync(db, _write(tmp_path, FEEDS))
    changed = [dict(FEEDS[0]), dict(FEEDS[1], scope="WORLDWIDE"), dict(FEEDS[2])]
    assert sync(db, _write(tmp_path, changed)) == SyncReport(created=0, updated=1, unchanged=2)
    assert _source(db, "SRC-B").scope == "WORLDWIDE"


def test_sync_disables_removed_entry_without_deleting(db, tmp_path):
    sync(db, _write(tmp_path, FEEDS))
    assert sync(db, _write(tmp_path, FEEDS[:2])) == SyncReport(created=0, updated=1, unchanged=2)
    charlie = _source(db, "SRC-C")
    assert charlie is not None and charlie.enabled is False
    assert sync(db, _write(tmp_path, FEEDS[:2])) == SyncReport(created=0, updated=0, unchanged=3)


def test_sync_rejects_unknown_adapter(db, tmp_path):
    bad = FEEDS + [_entry("SRC-BAD", "Delta", adapter="carrier-pigeon", rss_urls=["https://delta.example.org/rss"])]
    with pytest.raises(ValueError, match="SRC-BAD"):
        sync(db, _write(tmp_path, bad))
    assert db.scalar(select(func.count()).select_from(Source)) == 0  # validated before anything is written


def test_worldwide_entry_needs_a_contract_adapter(db, tmp_path):
    web = [_entry("SRC-W", "Whiskey", preferred_adapter="WEB", scope="WORLDWIDE")]
    with pytest.raises(ValueError, match="SRC-W"):
        sync(db, _write(tmp_path, web))


def test_worldwide_entry_needs_a_url(db, tmp_path):
    with pytest.raises(ValueError, match="SRC-U"):
        sync(db, _write(tmp_path, [_entry("SRC-U", "Uniform", scope="WORLDWIDE")]))


def test_unknown_scope_rejected(db, tmp_path):
    with pytest.raises(ValueError, match="SRC-S"):
        sync(db, _write(tmp_path, [_entry("SRC-S", "Sierra", scope="GALAXY", rss_urls=["https://sierra.example.org/r"])]))


def test_poll_interval_floor(db, tmp_path):
    fast = [_entry("SRC-F", "Foxtrot", scope="WORLDWIDE", poll_interval_s=5, rss_urls=["https://foxtrot.example.org/r"])]
    with pytest.raises(ValueError, match="SRC-F"):
        sync(db, _write(tmp_path, fast))


def test_api_url_and_options_go_into_config(db, tmp_path):
    api = [_entry("SRC-HN", "Hacker News", adapter="rss", scope="WORLDWIDE", source_class="FORUM",
                  url="https://hn.example.org/api", options={"max_items": 50}, allowed_domains=["hn.example.org"])]
    sync(db, _write(tmp_path, api))
    hn = _source(db, "SRC-HN")
    assert hn.config["url"] == "https://hn.example.org/api" and hn.config["max_items"] == 50


def test_feed_host_added_to_allowed_domains(db, tmp_path):
    """The SSRF allowlist matches exact hosts, so a feed on a subdomain of an allowed domain gets its host added."""
    entry = _entry("SRC-BBC", "BBC", allowed_domains=["bbc.co.uk", "www.bbc.co.uk", "bbci.co.uk"],
                   rss_urls=["https://feeds.bbci.co.uk/news/world/rss.xml"], scope="WORLDWIDE")
    sync(db, _write(tmp_path, [entry]))
    assert "feeds.bbci.co.uk" in _source(db, "SRC-BBC").allowed_domains


def test_off_domain_feed_rejected(db, tmp_path):
    entry = _entry("SRC-OFF", "Oscar", rss_urls=["https://evil.example.net/rss.xml"], scope="WORLDWIDE")
    with pytest.raises(ValueError, match="SRC-OFF"):
        sync(db, _write(tmp_path, [entry]))


def test_adopts_existing_source_by_name(db, tmp_path):
    db.add(Source(name="Alpha", source_class="NEWS", adapter_name="rss", allowed_domains=[], config={}))
    db.commit()
    report = sync(db, _write(tmp_path, FEEDS))
    assert report == SyncReport(created=2, updated=1, unchanged=0)
    assert db.scalar(select(func.count()).select_from(Source).where(Source.name == "Alpha")) == 1
    assert _source(db, "SRC-A").scope == "WORLDWIDE"


def test_real_registry_syncs(db):
    """Integration (offline): the committed registry passes validation and loads completely."""
    entries = yaml.safe_load(REAL_REGISTRY.read_text(encoding="utf-8"))["sources"]
    report = sync(db, REAL_REGISTRY)
    assert report.created == len(entries)
    assert sync(db, REAL_REGISTRY).unchanged == len(entries)


def test_cli(db, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sync_sources, "SessionLocal", lambda: _NoClose(db))
    assert sync_sources.main(["--registry", str(_write(tmp_path, FEEDS))]) == 0
    assert "created=3 updated=0 unchanged=0" in capsys.readouterr().out


def test_cli_reports_invalid_registry(db, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sync_sources, "SessionLocal", lambda: _NoClose(db))
    bad = [_entry("SRC-BAD", "Delta", adapter="carrier-pigeon")]
    assert sync_sources.main(["--registry", str(_write(tmp_path, bad))]) == 1
    assert "SRC-BAD" in capsys.readouterr().err


def test_import_keeps_registry_fields_across_rebuilds():
    from scripts.import_source_registry import carry_over
    rebuilt = carry_over([{"id": "SRC-A", "name": "Alpha"}],
                         [{"id": "SRC-A", "scope": "WORLDWIDE", "adapter": "rss", "poll_interval_s": 900,
                           "url": "https://a/api", "options": {"x": 1}, "rss_urls": ["https://a/rss"]}])
    assert rebuilt[0] == {"id": "SRC-A", "name": "Alpha", "rss_urls": ["https://a/rss"], "scope": "WORLDWIDE",
                          "adapter": "rss", "poll_interval_s": 900, "url": "https://a/api", "options": {"x": 1}}


class _NoClose:
    def __init__(self, session):
        self._session = session

    def __enter__(self):
        return self._session

    def __exit__(self, *exc):
        return False


def test_real_registry_syncs_into_migrated_database(tmp_path, monkeypatch):
    """Integration (offline): `alembic upgrade head`, then sync the committed registry, as a deployment would."""
    from alembic import command
    from alembic.config import Config
    from backend.app.core.config import settings

    url = f"sqlite:///{tmp_path / 'migrated.db'}"
    monkeypatch.setattr(settings, "database_url", url)
    command.upgrade(Config(str(Path(__file__).resolve().parents[1] / "backend" / "alembic.ini")), "head")
    engine = create_engine(url)
    with Session(engine) as session:
        report = sync(session, REAL_REGISTRY)
        assert report.created > 0
        assert session.scalar(select(func.count()).select_from(Source).where(Source.registry_id.is_not(None))) == report.created
    engine.dispose()


def test_import_keeps_worldwide_entries_missing_from_the_markdown():
    """Hand-maintained WORLDWIDE entries live only in the YAML; a rebuild from docs/source_registry.md keeps them."""
    from scripts.import_source_registry import keep_registry_only
    rebuilt = [{"id": "SRC-A", "name": "Alpha"}]
    existing = [{"id": "SRC-A", "name": "Alpha"},
                {"id": "SRC-WW-BBC", "name": "BBC World", "scope": "WORLDWIDE"},
                {"id": "SRC-GONE", "name": "Gone"}]
    assert [row["id"] for row in keep_registry_only(rebuilt, existing)] == ["SRC-A", "SRC-WW-BBC"]
