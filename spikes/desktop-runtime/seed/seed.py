"""Seed a spike database: one ANALYST, one watchlist with a location, 1,000 canonical records.

Usage: python spikes/desktop-runtime/seed/seed.py --db sqlite:///spike.db
Prints the watchlist id. Reuses the user and source if present; always adds a fresh watchlist.
"""
import argparse
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from sqlalchemy import create_engine, select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from backend.app.core.security import hash_password  # noqa: E402
from backend.app.db.database import Base  # noqa: E402
from backend.app.db.models import (  # noqa: E402
    CanonicalRecord, Location, QualityStatus, RecordQuality, Role, Source, User,
    Watchlist, WatchlistLocation, WatchlistStatus,
)

EMAIL = "spike-analyst@example.com"
PASSWORD = "spike-password-123"
RECORD_COUNT = 1000


def seed(db_url: str) -> str:
    engine = create_engine(db_url)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        user = db.scalar(select(User).where(User.email == EMAIL))
        if not user:
            user = User(email=EMAIL, password_hash=hash_password(PASSWORD), role=Role.ANALYST)
            db.add(user)
        source = db.scalar(select(Source).where(Source.name == "Spike feed"))
        if not source:
            source = Source(name="Spike feed", source_class="NEWS", adapter_name="rss")
            db.add(source)
        db.flush()
        watchlist = Watchlist(name="Spike watchlist", objective="Desktop runtime spike",
                              status=WatchlistStatus.ACTIVE, created_by=user.id)
        location = Location(name="Spike site", latitude=50.45, longitude=30.52, location_type="REGION")
        db.add_all([watchlist, location])
        db.flush()
        db.add(WatchlistLocation(watchlist_id=watchlist.id, location_id=location.id))
        base = datetime(2026, 1, 1, tzinfo=timezone.utc)
        for i in range(RECORD_COUNT):
            rid = f"spike-{watchlist.id.hex[:8]}-{i:04d}"
            db.add(CanonicalRecord(
                record_id=rid, evidence_id=f"ev-{rid}", source_id=source.id, watchlist_id=watchlist.id,
                record_type="ARTICLE", title=f"Spike evidence record {i}",
                canonical_url=f"https://example.com/spike/{i}", published_at=base + timedelta(minutes=i)))
            db.add(RecordQuality(record_id=rid, status=QualityStatus.VALID,
                                 quality_score=round(0.5 + (i % 50) / 100, 2), quality_version="spike"))
        db.commit()
        return str(watchlist.id)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True, help="SQLAlchemy database URL")
    print(seed(parser.parse_args().db))
