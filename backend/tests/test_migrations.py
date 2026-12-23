"""Alembic migration tests (issue #45; baseline for #47).

The migration chain must build exactly the schema the models describe, and every step must be reversible.
SQLite always runs. PostgreSQL runs when TEST_POSTGRES_URL points at an empty, disposable database, for example
``postgresql+psycopg://user@localhost:5433/trinetra_test``.
"""
import asyncio
import os
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text

from backend.app.core.config import settings
from backend.app.db.base import Base
import backend.app.db.models  # noqa: F401  (registers every table on Base.metadata)

INI = Path(__file__).resolve().parents[1] / "alembic.ini"


@pytest.fixture(params=["sqlite", "postgresql"])
def database_url(request, tmp_path, monkeypatch):
    if request.param == "sqlite":
        url = f"sqlite:///{tmp_path / 'migrations.db'}"
    else:
        url = os.getenv("TEST_POSTGRES_URL")
        if not url:
            pytest.skip("TEST_POSTGRES_URL not set")
    monkeypatch.setattr(settings, "database_url", url)
    yield url
    engine = create_engine(url)
    with engine.begin() as connection:  # leave the database empty for the next run
        if engine.dialect.name == "postgresql":
            connection.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    engine.dispose()


def _config():
    return Config(str(INI))


def _tables(url):
    engine = create_engine(url)
    try:
        return set(inspect(engine).get_table_names()) - {"alembic_version"}
    finally:
        engine.dispose()


def _diff(url):
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            return compare_metadata(MigrationContext.configure(connection), Base.metadata)
    finally:
        engine.dispose()


def test_upgrade_head_builds_exactly_the_model_schema(database_url):
    command.upgrade(_config(), "head")
    assert _tables(database_url) == set(Base.metadata.tables)
    assert _diff(database_url) == []


def test_every_revision_downgrades_cleanly(database_url):
    config = _config()
    command.upgrade(config, "head")
    revisions = [r.revision for r in ScriptDirectory.from_config(config).walk_revisions()]
    for revision in revisions:  # newest first: step down one revision at a time
        command.downgrade(config, "-1")
    assert _tables(database_url) == set()
    command.upgrade(config, "head")  # and the chain re-applies after a full downgrade
    assert _diff(database_url) == []
    assert revisions, "no migrations found"


def test_app_startup_does_not_create_schema_when_disabled(tmp_path, monkeypatch):
    from backend.app import main

    url = f"sqlite:///{tmp_path / 'startup.db'}"
    engine = create_engine(url)
    monkeypatch.setattr(main, "engine", engine)
    monkeypatch.setattr(settings, "auto_create_schema", False)

    async def run():
        async with main.lifespan(main.app):
            pass

    asyncio.run(run())
    assert set(inspect(engine).get_table_names()) == set()


def test_auto_create_schema_defaults_to_sqlite_only():
    from backend.app.core.config import default_auto_create_schema

    assert default_auto_create_schema("sqlite:///./trinetra.db") is True
    assert default_auto_create_schema("postgresql+psycopg://u:p@db/trinetra") is False


def test_upgrade_and_downgrade_keep_existing_evidence(database_url):
    """Upgrade path: a database holding evidence at the baseline keeps every row through 0002 and back."""
    import uuid

    config = _config()
    command.upgrade(config, "0001_layer1")
    engine = create_engine(database_url)
    source_id, job_id, raw_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    hex_ = (lambda u: u.hex) if engine.dialect.name == "sqlite" else str
    with engine.begin() as connection:
        if engine.dialect.name == "postgresql":  # seed rows only: skip the job/plan/profile FK chain
            connection.execute(text("SET LOCAL session_replication_role = replica"))
        connection.execute(text("INSERT INTO sources (id, name, source_class, adapter_name, enabled, allowed_domains, "
                                "config, rate_limit_per_minute, cooldown_seconds, created_at, updated_at) VALUES "
                                "(:id, 'Feed', 'NEWS', 'rss', true, '[]', '{}', 60, 0, CURRENT_TIMESTAMP, "
                                "CURRENT_TIMESTAMP)"), {"id": hex_(source_id)})
        connection.execute(text("INSERT INTO raw_objects (id, evidence_id, job_id, source_id, source_url, final_url, "
                                "adapter_type, object_uri, sha256, content_type, content_length, http_status, "
                                "retrieved_at, malware_status, collector_version, created_at) VALUES (:id, 'EV-KEEP', "
                                ":job, :source, 'https://x', 'https://x', 'RSS', 'file:///x', :sha, 'text/plain', 1, "
                                "200, CURRENT_TIMESTAMP, 'NOT_SCANNED', 'v1', CURRENT_TIMESTAMP)"),
                           {"id": hex_(raw_id), "job": hex_(job_id), "source": hex_(source_id), "sha": "a" * 64})
    command.upgrade(config, "head")
    command.downgrade(config, "0001_layer1")
    with engine.connect() as connection:
        row = connection.execute(text("SELECT evidence_id, sha256 FROM raw_objects")).one()
    engine.dispose()
    assert tuple(row) == ("EV-KEEP", "a" * 64)


def test_database_created_by_create_all_is_adopted_by_stamping_the_baseline(database_url):
    """Deployments before #45 built their schema with create_all at startup and have no alembic_version table.
    The documented adoption path is `alembic stamp 0001_layer1` followed by `alembic upgrade head`."""
    config = _config()
    command.upgrade(config, "0001_layer1")  # the create_all schema of that time is exactly the 0001 baseline
    engine = create_engine(database_url)
    with engine.begin() as connection:
        connection.execute(text("DROP TABLE alembic_version"))
    engine.dispose()
    command.stamp(config, "0001_layer1")
    command.upgrade(config, "head")
    assert _diff(database_url) == []


def test_upgrade_of_an_unstamped_existing_database_explains_how_to_adopt_it(database_url):
    engine = create_engine(database_url)
    Base.metadata.create_all(engine, tables=[Base.metadata.tables["users"]])
    engine.dispose()
    with pytest.raises(RuntimeError, match="alembic -c backend/alembic.ini stamp 0001_layer1"):
        command.upgrade(_config(), "head")


def test_unstamped_database_with_the_full_current_schema_is_told_to_stamp_head(database_url):
    """A database auto-created from the current models already has derived_artefacts: stamping 0001 would fail."""
    engine = create_engine(database_url)
    Base.metadata.create_all(engine)
    engine.dispose()
    with pytest.raises(RuntimeError, match="stamp head"):
        command.upgrade(_config(), "head")
    command.stamp(_config(), "head")
    assert _diff(database_url) == []


@pytest.mark.parametrize("value,expected", [("1", True), ("yes", True), ("TRUE", True), ("on", True),
                                            ("0", False), ("false", False), ("no", False)])
def test_auto_create_schema_override_accepts_common_boolean_spellings(value, expected):
    from backend.app.core.config import parse_auto_create_schema

    assert parse_auto_create_schema(value, "postgresql+psycopg://db/x") is expected
    assert parse_auto_create_schema(value, "sqlite:///x.db") is expected


def test_auto_create_schema_rejects_unknown_values():
    from backend.app.core.config import parse_auto_create_schema

    with pytest.raises(ValueError):
        parse_auto_create_schema("maybe", "sqlite:///x.db")
    assert parse_auto_create_schema(None, "sqlite:///x.db") is True


WORLDWIDE_COLUMNS = {"scope", "registry_id", "poll_interval_s", "next_poll_at", "consecutive_failures"}


def _columns(url, table):
    engine = create_engine(url)
    try:
        return {c["name"]: c for c in inspect(engine).get_columns(table)}
    finally:
        engine.dispose()


def _insert_source(connection, engine, source_id, name="Feed"):
    hex_ = (lambda u: u.hex) if engine.dialect.name == "sqlite" else str
    connection.execute(text("INSERT INTO sources (id, name, source_class, adapter_name, enabled, allowed_domains, "
                            "config, rate_limit_per_minute, cooldown_seconds, created_at, updated_at) VALUES "
                            "(:id, :name, 'NEWS', 'rss', true, '[]', '{}', 60, 0, CURRENT_TIMESTAMP, "
                            "CURRENT_TIMESTAMP)"), {"id": hex_(source_id), "name": name})


def test_0003_upgrade_downgrade(database_url):
    config = _config()
    command.upgrade(config, "0003_worldwide_sources")
    assert WORLDWIDE_COLUMNS <= set(_columns(database_url, "sources"))
    jobs = _columns(database_url, "collection_jobs")
    assert jobs["plan_id"]["nullable"] and jobs["profile_id"]["nullable"]
    command.downgrade(config, "0002_derived_artefacts")
    assert not WORLDWIDE_COLUMNS & set(_columns(database_url, "sources"))
    jobs = _columns(database_url, "collection_jobs")
    assert not jobs["plan_id"]["nullable"] and not jobs["profile_id"]["nullable"]


def test_0003_existing_sources_default_watchlist(database_url):
    import uuid

    config = _config()
    command.upgrade(config, "0002_derived_artefacts")
    engine = create_engine(database_url)
    with engine.begin() as connection:
        _insert_source(connection, engine, uuid.uuid4())
    command.upgrade(config, "0003_worldwide_sources")
    with engine.connect() as connection:
        row = connection.execute(text("SELECT scope, registry_id, poll_interval_s, next_poll_at, "
                                      "consecutive_failures FROM sources")).one()
    engine.dispose()
    assert tuple(row) == ("WATCHLIST", None, 600, None, 0)


def test_0003_registry_id_is_unique(database_url):
    import uuid
    from sqlalchemy.exc import IntegrityError

    command.upgrade(_config(), "0003_worldwide_sources")
    engine = create_engine(database_url)
    with engine.begin() as connection:
        _insert_source(connection, engine, uuid.uuid4(), "A")
        _insert_source(connection, engine, uuid.uuid4(), "B")
        connection.execute(text("UPDATE sources SET registry_id = 'bbc-world' WHERE name = 'A'"))
    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            connection.execute(text("UPDATE sources SET registry_id = 'bbc-world' WHERE name = 'B'"))
    engine.dispose()


def test_0003_downgrade_refuses_while_planless_jobs_exist(database_url):
    import uuid

    config = _config()
    command.upgrade(config, "0003_worldwide_sources")
    engine = create_engine(database_url)
    source_id = uuid.uuid4()
    hex_ = (lambda u: u.hex) if engine.dialect.name == "sqlite" else str
    with engine.begin() as connection:
        _insert_source(connection, engine, source_id)
        connection.execute(text("INSERT INTO collection_jobs (id, plan_id, profile_id, source_id, fingerprint, query, "
                                "language, status, attempts, payload, scheduled_at, created_at) VALUES (:id, NULL, "
                                "NULL, :source, :fp, '', '', 'SUCCEEDED', 0, '{}', CURRENT_TIMESTAMP, "
                                "CURRENT_TIMESTAMP)"), {"id": hex_(uuid.uuid4()), "source": hex_(source_id), "fp": "f" * 64})
    with pytest.raises(RuntimeError, match="plan-less collection jobs"):
        command.downgrade(config, "0002_derived_artefacts")
    assert WORLDWIDE_COLUMNS <= set(_columns(database_url, "sources"))  # nothing changed
    with engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM collection_jobs")).scalar() == 1
    engine.dispose()


PLACEMENT_COLUMNS = {"id", "record_id", "latitude", "longitude", "place_name", "country_code", "geonames_id", "method",
                     "precision", "evidence", "placer_version", "created_at"}


def _insert_record(connection, engine, record_id="rec-1"):
    import uuid
    hex_ = (lambda u: u.hex) if engine.dialect.name == "sqlite" else str
    connection.execute(text("INSERT INTO canonical_records (id, record_id, evidence_id, record_type, title, plain_text, "
                            "processing_quality, content_blocks, created_at) VALUES (:id, :rid, 'EV-1', 'text', '', '', "
                            "'{}', '[]', CURRENT_TIMESTAMP)"), {"id": hex_(uuid.uuid4()), "rid": record_id})


def _insert_placement(connection, engine, **values):
    import uuid
    hex_ = (lambda u: u.hex) if engine.dialect.name == "sqlite" else str
    row = {"id": hex_(uuid.uuid4()), "record_id": "rec-1", "latitude": 34.08, "longitude": 74.8, "method": "DATELINE",
           "precision": "CITY", "evidence": "SRINAGAR, Dec 17", "placer_version": "gazetteer-1", **values}
    connection.execute(text("INSERT INTO record_placements (id, record_id, latitude, longitude, method, precision, "
                            "evidence, placer_version, created_at) VALUES (:id, :record_id, :latitude, :longitude, "
                            ":method, :precision, :evidence, :placer_version, CURRENT_TIMESTAMP)"), row)


def test_0004_upgrade_downgrade(database_url):
    config = _config()
    command.upgrade(config, "0004_record_placements")
    assert set(_columns(database_url, "record_placements")) == PLACEMENT_COLUMNS
    engine = create_engine(database_url)
    try:
        indexes = {ix["name"]: ix["column_names"] for ix in inspect(engine).get_indexes("record_placements")}
    finally:
        engine.dispose()
    assert indexes["ix_record_placements_record_id_created_at"] == ["record_id", "created_at"]
    command.downgrade(config, "0003_worldwide_sources")
    assert "record_placements" not in _tables(database_url)


@pytest.mark.parametrize("values", [
    {"method": "GUESSED"},
    {"precision": "STREET"},
    {"latitude": 91.0},
    {"longitude": -181.0},
    {"latitude": None},  # a point is both coordinates or neither
    {"method": "UNPLACED"},  # UNPLACED carries no point
])
def test_0004_rejects_invalid_placements(database_url, values):
    from sqlalchemy.exc import IntegrityError
    command.upgrade(_config(), "0004_record_placements")
    engine = create_engine(database_url)
    try:
        with engine.begin() as connection:
            _insert_record(connection, engine)
            _insert_placement(connection, engine)  # a valid row is accepted
        with pytest.raises(IntegrityError):
            with engine.begin() as connection:
                _insert_placement(connection, engine, **values)
    finally:
        engine.dispose()


def test_0004_accepts_unplaced_without_point(database_url):
    command.upgrade(_config(), "0004_record_placements")
    engine = create_engine(database_url)
    try:
        with engine.begin() as connection:
            _insert_record(connection, engine)
            _insert_placement(connection, engine, method="UNPLACED", precision=None, latitude=None, longitude=None,
                              evidence="")
    finally:
        engine.dispose()


def test_news_map_read_indexes_exist_at_head(database_url):
    """Review finding 1: the map's cluster lookups and newest-first ordering need indexes on PostgreSQL."""
    command.upgrade(_config(), "head")
    from sqlalchemy import create_engine, text
    engine = create_engine(database_url)  # the catalogue, not the inspector: SQLite cannot reflect expression indexes
    catalogue = ("SELECT indexname FROM pg_indexes" if engine.dialect.name == "postgresql"
                 else "SELECT name FROM sqlite_master WHERE type = 'index'")
    with engine.connect() as connection:
        names = set(connection.scalars(text(catalogue)))
    assert {"ix_duplicate_cluster_members_record_id", "ix_duplicate_clusters_representative_record_id",
            "ix_canonical_records_effective_time"} <= names
