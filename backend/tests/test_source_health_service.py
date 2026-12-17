"""source_health_service.record on a source with no health row yet (found while fixing #119)."""
import uuid

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.db.database import Base
from backend.app.db.models import Source, SourceHealth
from backend.app.services.source_health_service import record


def test_first_failure_creates_row_with_one_failure():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        source = Source(id=uuid.uuid4(), name="Feed", source_class="NEWS", adapter_name="rss")
        db.add(source); db.commit()
        record(db, source.id, False, "ROBOTS_BLOCKED")
        record(db, source.id, False, "ROBOTS_BLOCKED")
        row = db.scalar(select(SourceHealth).where(SourceHealth.source_id == source.id))
        assert (row.state, row.consecutive_failures, row.last_error) == ("UNHEALTHY", 2, "ROBOTS_BLOCKED")
        record(db, source.id, True)
        assert (row.state, row.consecutive_failures, row.last_error) == ("HEALTHY", 0, None)
