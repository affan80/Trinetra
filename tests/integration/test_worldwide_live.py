"""Live check: at least 50 distinct NEWS/BLOG/FORUM worldwide sources deliver items (live news map Task 6b).

Opt-in, because it polls every worldwide source once (about 60 requests, one minute):

    TRINETRA_LIVE_SOURCES=1 PYTHONPATH=. python -m pytest tests/integration/test_worldwide_live.py -q
"""
import os
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.app.db.database import Base
from scripts.sync_sources import sync
from scripts.verify_worldwide_sources import DEFAULT_MINIMUM, verify

REGISTRY = Path(__file__).resolve().parents[2] / "config" / "source_registry.yaml"

pytestmark = pytest.mark.skipif(os.getenv("TRINETRA_LIVE_SOURCES") != "1", reason="set TRINETRA_LIVE_SOURCES=1 to poll live")


def test_at_least_50_worldwide_sources_deliver(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'live.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        sync(db, REGISTRY)
        report = verify(db)
    failing = [f"{row['registry_id']}: {row['error']}" for row in report.rows if not row["delivered"]]
    assert report.counted >= DEFAULT_MINIMUM, f"counted {report.counted}; failing: {failing}"
