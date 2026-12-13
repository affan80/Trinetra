import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.db.database import Base
from backend.app.db.enums import KeywordKind, Priority, WatchlistStatus
from backend.app.db.models import User, Watchlist, WatchlistKeyword
from services.ingestion.scraper.discovery.connectors import GdeltConnector
from services.ingestion.scraper.discovery.queries import build_queries, watchlist_queries, watchlist_query
from tests.scraper.test_scrapers import FakeResponse, FakeSession


@pytest.fixture
def db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'wl.db'}")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    user = User(email=f"{uuid.uuid4().hex}@example.test", password_hash="x")
    session.add(user)
    session.flush()
    t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)

    def watchlist(name, priority, status, include, exclude=(), minutes=0):
        wl = Watchlist(name=name, priority=priority, status=status, created_by=user.id,
                       created_at=t0 + timedelta(minutes=minutes))
        wl.keywords = [WatchlistKeyword(value=v, kind=KeywordKind.INCLUDE) for v in include] + \
                      [WatchlistKeyword(value=v, kind=KeywordKind.EXCLUDE) for v in exclude]
        session.add(wl)

    watchlist("low", Priority.LOW, WatchlistStatus.ACTIVE, ["l"], minutes=1)
    watchlist("critical", Priority.CRITICAL, WatchlistStatus.ACTIVE, ["c"], ["noise"], minutes=2)
    watchlist("draft", Priority.HIGH, WatchlistStatus.DRAFT, ["h"], minutes=3)
    watchlist("no-include", Priority.HIGH, WatchlistStatus.ACTIVE, [], ["x"], minutes=4)
    session.commit()
    yield session
    session.close()


def test_watchlist_query_shapes():
    assert watchlist_query([], ["x"]) is None
    assert watchlist_query(["navy"], []) == '"navy"'
    assert watchlist_query(["navy", "coast guard"], ["film"]) == '("navy" OR "coast guard") -"film"'
    assert watchlist_query(['say "hi"'], []) == '"say hi"'


def test_build_queries_order_dedupe_cap():
    assert build_queries(["A", "b"], ["a", "c"], ["d"], cap=3) == ["A", "b", "c"]


def test_watchlist_queries_active_only_priority_order(db):
    assert watchlist_queries(db) == ['"c" -"noise"', '"l"']


def test_gdelt_plain_text_answer_is_an_error():
    r = GdeltConnector(session=FakeSession([FakeResponse(data=ValueError("x"), text="Your query was too short")]),
                       rate_limit_seconds=0, retries=0).discover("q")
    assert r.candidates == [] and r.errors[0].code == "invalid_json"


def test_gdelt_endpoint_and_timespan(monkeypatch):
    monkeypatch.setenv("GDELT_ENDPOINT", "http://127.0.0.1:1/gdelt")
    s = FakeSession([FakeResponse(data={"articles": []})])
    GdeltConnector(session=s, rate_limit_seconds=0).discover("q")
    assert s.calls[0]["url"] == "http://127.0.0.1:1/gdelt" and s.calls[0]["params"]["timespan"] == "1d"


def test_gdelt_default_spacing_is_five_seconds(monkeypatch):
    monkeypatch.delenv("GDELT_RATE_LIMIT_SECONDS", raising=False)
    monkeypatch.delenv("DISCOVERY_RATE_LIMIT_SECONDS", raising=False)
    assert GdeltConnector().rate_limit_seconds == 5.0
