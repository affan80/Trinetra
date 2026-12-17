#!/usr/bin/env python3
"""Poll every enabled WORLDWIDE source once, live, and report which deliver items (live news map Task 6b).

    python -m scripts.sync_sources && python -m scripts.verify_worldwide_sources [--minimum 50]

Writes artifacts/worldwide_sources_<UTC date>.json (git-ignored) and exits 1 when fewer than `--minimum` distinct
NEWS, BLOG or FORUM sources delivered. Alerts and government sources are reported but not counted.
Each request goes through polite_fetch: robots.txt, Retry-After and the hardened client. Nothing is stored.
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.collectors.registry import ADAPTERS
from backend.app.collectors.types import SourceSpec
from backend.app.db.database import SessionLocal
from backend.app.db.models import Source

COUNTED_CLASSES = {"NEWS", "BLOG", "FORUM"}
DEFAULT_MINIMUM = 50


@dataclass
class VerifyReport:
    rows: list[dict]
    counted: int


def _check(source: Source, adapters: dict) -> dict:
    row = {"registry_id": source.registry_id, "source_class": source.source_class, "adapter": source.adapter_name,
           "delivered": False, "items": 0, "error": None}
    adapter = adapters.get(source.adapter_name)
    if adapter is None:
        row["error"] = f"unknown adapter {source.adapter_name!r}"
        return row
    try:
        result = adapter(SourceSpec.from_source(source), None)
    except Exception as error:  # every failure is a report row, never a crash: this is a survey
        row["error"] = f"{error.__class__.__name__}: {error}"
        return row
    row["items"] = len(result.items)
    row["delivered"] = bool(result.items)
    if not result.items:
        row["error"] = "no items"
    return row


def verify(db: Session, *, adapters: dict | None = None) -> VerifyReport:
    adapters = ADAPTERS if adapters is None else adapters
    sources = db.scalars(select(Source).where(Source.scope == "WORLDWIDE", Source.enabled.is_(True))
                         .order_by(Source.registry_id)).all()
    rows = [_check(source, adapters) for source in sources]
    counted = len({row["registry_id"] for row in rows if row["delivered"] and row["source_class"] in COUNTED_CLASSES})
    return VerifyReport(rows=rows, counted=counted)


def main(argv: list[str] | None = None, *, now: datetime | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--minimum", type=int, default=DEFAULT_MINIMUM)
    parser.add_argument("--out-dir", default="artifacts")
    args = parser.parse_args(argv)
    now = now or datetime.now(timezone.utc)
    with SessionLocal() as db:
        report = verify(db, adapters=ADAPTERS)
    out = Path(args.out_dir) / f"worldwide_sources_{now.date().isoformat()}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"checked_at": now.isoformat(), "minimum": args.minimum, **asdict(report)}, indent=1),
                   encoding="utf-8")
    for row in report.rows:
        status = f"{row['items']} items" if row["delivered"] else row["error"]
        print(f"{row['registry_id']:<40} {row['source_class']:<10} {row['adapter']:<11} {status}")
    print(f"counted={report.counted} minimum={args.minimum} report={out}")
    return 0 if report.counted >= args.minimum else 1


if __name__ == "__main__":
    sys.exit(main())
