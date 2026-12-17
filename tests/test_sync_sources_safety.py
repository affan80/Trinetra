"""#115: a sync never re-enables a disabled source, and name conflicts fail cleanly before anything is written."""

import pytest
import yaml
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.db.database import Base
from backend.app.db.models import Source
from scripts import sync_sources
from scripts.sync_sources import sync


def _entry(id_, name, **extra):
    host = f"{id_.lower()}.example.org"
    row = {"id": id_, "name": name, "source_class": "NEWS", "base_url": f"https://{host}/", "allowed_domains": [host],
           "enabled": True, "preferred_adapter": "RSS", "rss_urls": [f"https://{host}/rss"], "scope": "WORLDWIDE"}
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


def _get(db, registry_id):
    return db.scalar(select(Source).where(Source.registry_id == registry_id))


def test_sync_never_reenables_a_disabled_source(db, tmp_path):
    path = _write(tmp_path, [_entry("A", "Alpha")])
    sync(db, path)
    _get(db, "A").enabled = False  # an operator, or the worker after a robots block
    db.commit()
    report = sync(db, path)
    assert _get(db, "A").enabled is False
    assert report.kept_disabled == 1 and report.updated == 0


def test_enable_option_reenables_on_purpose(db, tmp_path):
    path = _write(tmp_path, [_entry("A", "Alpha")])
    sync(db, path)
    _get(db, "A").enabled = False
    db.commit()
    sync(db, path, enable={"A"})
    assert _get(db, "A").enabled is True


def test_yaml_can_still_disable(db, tmp_path):
    sync(db, _write(tmp_path, [_entry("A", "Alpha")]))
    sync(db, _write(tmp_path, [_entry("A", "Alpha", enabled=False)]))
    assert _get(db, "A").enabled is False


def test_rename_onto_a_name_held_by_another_row_is_a_value_error(db, tmp_path):
    db.add(Source(name="Legacy Feed", source_class="NEWS", adapter_name="rss", allowed_domains=[], config={}))
    db.commit()
    sync(db, _write(tmp_path, [_entry("A", "Alpha")]))
    with pytest.raises(ValueError, match="A.*Legacy Feed"):
        sync(db, _write(tmp_path, [_entry("A", "Legacy Feed")]))
    assert _get(db, "A").name == "Alpha"


def test_name_swap_within_the_yaml_succeeds(db, tmp_path):
    sync(db, _write(tmp_path, [_entry("A", "Alpha"), _entry("B", "Bravo")]))
    report = sync(db, _write(tmp_path, [_entry("A", "Bravo"), _entry("B", "Alpha")]))
    assert (_get(db, "A").name, _get(db, "B").name) == ("Bravo", "Alpha")
    assert report.updated == 2


def test_name_taken_by_a_retired_registry_entry_is_a_value_error(db, tmp_path):
    sync(db, _write(tmp_path, [_entry("A", "Alpha"), _entry("B", "Bravo")]))
    with pytest.raises(ValueError, match="B.*Alpha"):
        sync(db, _write(tmp_path, [_entry("B", "Alpha")]))  # A left the YAML but its row (and name) remain


def test_cli_reports_name_conflict(db, tmp_path, monkeypatch, capsys):
    db.add(Source(name="Legacy Feed", source_class="NEWS", adapter_name="rss", allowed_domains=[], config={}))
    db.commit()
    sync(db, _write(tmp_path, [_entry("A", "Alpha")]))

    class NoClose:
        def __enter__(self): return db
        def __exit__(self, *exc): return False

    monkeypatch.setattr(sync_sources, "SessionLocal", NoClose)
    assert sync_sources.main(["--registry", str(_write(tmp_path, [_entry("A", "Legacy Feed")]))]) == 1
    assert "Legacy Feed" in capsys.readouterr().err
