"""Operator integrity check for stored evidence (issue #45).

Re-reads every original and derived object, re-hashes it and compares with the SHA-256 recorded in PostgreSQL.
Read-only. Exit code 0 when everything matches, 1 when anything is mismatched, missing or unreadable.

    python -m scripts.verify_evidence [--object-root /var/lib/trinetra/raw]

See docs/architecture/evidence/operations.md.
"""
import argparse
import json
import sys

from backend.app.services.evidence_service import verify_all


def exit_code(report: dict) -> int:
    return 1 if report["mismatch"] or report["missing"] or report["unreadable"] else 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--object-root", help="local object volume (default: RAW_OBJECT_ROOT, or MinIO if configured)")
    args = parser.parse_args(argv)

    from backend.app.db.database import SessionLocal
    from backend.app.services.object_store import ObjectStore

    with SessionLocal() as db:
        report = verify_all(db, ObjectStore(args.object_root))
    print(json.dumps(report, indent=2))
    return exit_code(report)


__all__ = ["exit_code", "main", "verify_all"]

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
