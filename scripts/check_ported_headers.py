#!/usr/bin/env python3
"""Check that every file ported from Orodruin keeps its AGPL header and names its upstream path (#94, epic #93).

`NOTICE` lists ported files under a `## Ported files` heading, one per line:

    - <path in TRINETRA> <- <path in Orodruin>

Each listed file must exist and, within its first 10 lines, contain `AGPL-3.0` and
`Ported from orodruin@<commit>:<path in Orodruin>`. Exits 1 and lists offenders otherwise.
"""
import re
import sys
from pathlib import Path

ORODRUIN_COMMIT = "a8ae00997c6b5ae762ac91f6f72eaee86880ba64"
HEADER_PREFIX = f"Ported from orodruin@{ORODRUIN_COMMIT[:7]}:"
ENTRY = re.compile(r"^-\s+(\S+)\s+<-\s+(\S+)\s*$")


def ported_files(root: Path) -> list[tuple[str, str]]:
    """(local path, upstream path) pairs from the `## Ported files` section of NOTICE."""
    entries = []
    in_section = False
    for line in (root / "NOTICE").read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            in_section = line.strip() == "## Ported files"
            continue
        match = ENTRY.match(line.strip())
        if in_section and match:
            entries.append((match.group(1), match.group(2)))
    return entries


def missing_headers(root: Path) -> list[str]:
    """Local paths listed in NOTICE that are absent or lack the AGPL and port header."""
    missing = []
    for local, upstream in ported_files(root):
        path = root / local
        if not path.is_file():
            missing.append(local)
            continue
        head = "\n".join(path.read_text(encoding="utf-8", errors="replace").splitlines()[:10])
        if "AGPL-3.0" not in head or f"{HEADER_PREFIX}{upstream}" not in head:
            missing.append(local)
    return missing


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    missing = missing_headers(root)
    for local in missing:
        print(f"missing AGPL/port header: {local}", file=sys.stderr)
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
