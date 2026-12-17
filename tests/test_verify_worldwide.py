"""Live verification report for worldwide sources (live news map Task 6b), tested offline with stub adapters."""

import json
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.collectors.types import AdapterResult, FeedItem, HttpError, InvalidFeed
from backend.app.db.database import Base
from backend.app.db.models import Source
from scripts import verify_worldwide_sources
from scripts.verify_worldwide_sources import VerifyReport, verify


def _item(n):
    return FeedItem(entry_id=str(n), title=f"t{n}", url=None, published=None, summary="", author=None, point=None, raw={})


def _ok(n=3):
    return lambda spec, checkpoint, **_: AdapterResult(None, [_item(i) for i in range(n)], {}, {}, False)


def _raise(error):
    def adapter(spec, checkpoint, **_):
        raise error
    return adapter


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


def _add(db, registry_id, source_class, adapter, scope="WORLDWIDE", enabled=True):
    db.add(Source(name=registry_id, registry_id=registry_id, source_class=source_class, adapter_name=adapter,
                  scope=scope, enabled=enabled, allowed_domains=["example.org"],
                  config={"url": f"https://example.org/{registry_id}"}))
    db.commit()


def test_counted_excludes_alerts_and_government(db):
    for n in range(3):
        _add(db, f"news-{n}", "NEWS", "ok")
    _add(db, "forum-down", "FORUM", "down")
    _add(db, "gdacs", "ALERT", "ok")
    _add(db, "pib", "GOVERNMENT", "ok")
    report = verify(db, adapters={"ok": _ok(), "down": _raise(HttpError(503))})
    assert report.counted == 3
    rows = {row["registry_id"]: row for row in report.rows}
    assert rows["forum-down"] == {"registry_id": "forum-down", "source_class": "FORUM", "adapter": "down",
                                  "delivered": False, "items": 0, "error": "HttpError: HTTP 503"}
    assert rows["gdacs"]["delivered"] and rows["pib"]["delivered"]


def test_only_enabled_worldwide_sources_checked(db):
    _add(db, "watch", "NEWS", "ok", scope="WATCHLIST")
    _add(db, "off", "NEWS", "ok", enabled=False)
    _add(db, "on", "NEWS", "ok")
    assert [row["registry_id"] for row in verify(db, adapters={"ok": _ok()}).rows] == ["on"]


def test_empty_feed_is_not_delivered(db):
    _add(db, "quiet", "BLOG", "empty")
    row = verify(db, adapters={"empty": _ok(0)}).rows[0]
    assert row["delivered"] is False and row["items"] == 0 and row["error"] == "no items"


def test_invalid_feed_and_unknown_adapter_reported(db):
    _add(db, "html", "NEWS", "bad")
    _add(db, "mystery", "NEWS", "nope")
    rows = {row["registry_id"]: row for row in verify(db, adapters={"bad": _raise(InvalidFeed("not a feed"))}).rows}
    assert rows["html"]["error"] == "InvalidFeed: not a feed"
    assert rows["mystery"]["error"] == "unknown adapter 'nope'"


def test_cli_writes_artifact_and_exit_code(db, tmp_path, monkeypatch):
    for n in range(2):
        _add(db, f"news-{n}", "NEWS", "rss")
    monkeypatch.setattr(verify_worldwide_sources, "ADAPTERS", {"rss": _ok()})
    monkeypatch.setattr(verify_worldwide_sources, "SessionLocal", lambda: _NoClose(db))
    fixed = datetime(2026, 12, 17, 12, tzinfo=timezone.utc)
    assert verify_worldwide_sources.main(["--out-dir", str(tmp_path), "--minimum", "2"], now=fixed) == 0
    assert verify_worldwide_sources.main(["--out-dir", str(tmp_path), "--minimum", "3"], now=fixed) == 1
    report = json.loads((tmp_path / "worldwide_sources_2026-12-17.json").read_text())
    assert report["counted"] == 2 and report["minimum"] == 3 and len(report["rows"]) == 2


def test_report_type():
    assert VerifyReport(rows=[], counted=0) == VerifyReport(rows=[], counted=0)


class _NoClose:
    def __init__(self, session):
        self._session = session

    def __enter__(self):
        return self._session

    def __exit__(self, *exc):
        return False
