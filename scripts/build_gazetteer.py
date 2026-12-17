#!/usr/bin/env python3
"""Build backend/app/geo/data/gazetteer.json.gz from GeoNames files you downloaded yourself.

    python -m scripts.build_gazetteer --cities cities15000.zip --countries countryInfo.txt \\
        --shapes shapes_simplified_low.json.zip [--out backend/app/geo/data/gazetteer.json.gz]

Inputs come from https://download.geonames.org/export/dump/ (CC BY 4.0). That host's robots.txt disallows automated
clients, so this script never downloads: fetch the three files by hand, then run it. It writes SOURCE.md next to the
output with the build date, input hashes and the licence notice.

Country points are the area-weighted centroid of each country's largest polygon in the GeoNames shapes file (the
mainland, not an overseas island). Demonyms and aliases come from backend/app/geo/data/demonyms.tsv.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import re
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parents[1] / "backend" / "app" / "geo" / "data"
DEFAULT_OUT = DATA_DIR / "gazetteer.json.gz"
DEFAULT_DEMONYMS = DATA_DIR / "demonyms.tsv"
_ALTERNATE = re.compile(r"[A-Z][A-Za-z .'\-]*[A-Za-z]")


def _read_text(path: Path) -> str:
    path = Path(path)
    if path.suffix == ".zip":
        with zipfile.ZipFile(path) as archive:
            members = [name for name in archive.namelist() if not name.endswith("/") and "readme" not in name.lower()]
            if len(members) != 1:
                raise ValueError(f"{path}: expected one data file, found {members}")
            return archive.read(members[0]).decode("utf-8")
    return path.read_text(encoding="utf-8")


def _alternates(raw: str, name: str, ascii_name: str) -> list[str]:
    keep = []
    for alt in raw.split(","):
        alt = alt.strip()
        if (len(alt) >= 4 and alt.isascii() and not alt.isupper() and _ALTERNATE.fullmatch(alt)
                and alt not in (name, ascii_name) and alt not in keep):
            keep.append(alt)
    return keep


def _cities(text: str) -> list[list]:
    rows = []
    for line in text.splitlines():
        cols = line.split("\t")
        if len(cols) < 19:
            continue
        rows.append([int(cols[0]), cols[1], cols[2], cols[8], round(float(cols[4]), 5), round(float(cols[5]), 5),
                     int(cols[14] or 0), _alternates(cols[3], cols[1], cols[2])])
    return rows


def _ring_area_centroid(ring: list) -> tuple[float, float, float]:
    area = cx = cy = 0.0
    for (x0, y0), (x1, y1) in zip(ring, ring[1:]):
        cross = x0 * y1 - x1 * y0
        area += cross
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    area /= 2
    if area == 0:
        xs, ys = [p[0] for p in ring], [p[1] for p in ring]
        return 0.0, sum(xs) / len(xs), sum(ys) / len(ys)
    return abs(area), cx / (6 * area), cy / (6 * area)


def _centroids(text: str) -> dict[int, tuple[float, float]]:
    """geonameid -> (lat, lon) of the largest polygon's centroid."""
    out = {}
    for line in text.splitlines()[1:]:
        if "\t" not in line:
            continue
        gid, geojson = line.split("\t", 1)
        geometry = json.loads(geojson)
        polygons = geometry["coordinates"] if geometry["type"] == "MultiPolygon" else [geometry["coordinates"]]
        area, lon, lat = max(_ring_area_centroid(polygon[0]) for polygon in polygons)
        out[int(gid)] = (round(lat, 5), round(lon, 5))
    return out


def _aliases(path: Path) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        code, _, names = line.partition("\t")
        out.setdefault(code.strip(), []).extend(n.strip() for n in names.split(",") if n.strip())
    return out


def build(cities_path: Path, countries_path: Path, shapes_path: Path, demonyms_path: Path = DEFAULT_DEMONYMS) -> dict:
    centroids = _centroids(_read_text(shapes_path))
    aliases = _aliases(demonyms_path)
    countries = []
    for line in _read_text(countries_path).splitlines():
        if not line or line.startswith("#"):
            continue
        cols = line.split("\t")
        code, name, gid = cols[0], cols[4], int(cols[16]) if cols[16] else None
        lat, lon = centroids.get(gid, (None, None))
        countries.append([code, name, gid, lat, lon, aliases.get(code, [])])
    return {"version": 1, "cities": _cities(_read_text(cities_path)), "countries": countries}


def _sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cities", required=True)
    parser.add_argument("--countries", required=True)
    parser.add_argument("--shapes", required=True)
    parser.add_argument("--demonyms", default=str(DEFAULT_DEMONYMS))
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args(argv)
    data = build(Path(args.cities), Path(args.countries), Path(args.shapes), Path(args.demonyms))
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    buffer = io.BytesIO()
    with gzip.GzipFile(fileobj=buffer, mode="wb", mtime=0) as archive:  # mtime=0: same input, same bytes
        archive.write(payload)
    out.write_bytes(buffer.getvalue())
    inputs = "\n".join(f"| `{Path(p).name}` | {Path(p).stat().st_size} | `{_sha256(p)}` |"
                       for p in (args.cities, args.countries, args.shapes))
    (out.parent / "SOURCE.md").write_text(f"""# Gazetteer source

Place names: GeoNames (geonames.org), licensed CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/).
Built {datetime.now(timezone.utc).date().isoformat()} by `scripts/build_gazetteer.py` from files downloaded by hand from
https://download.geonames.org/export/dump/ (its robots.txt disallows automated clients).

| Input | Bytes | sha256 |
|---|---|---|
{inputs}

Output `{out.name}`: {len(data['cities'])} cities, {len(data['countries'])} countries, {out.stat().st_size} bytes,
sha256 `{_sha256(out)}`.

Changes made: only English/ASCII alternate names of at least four letters are kept (no airport codes); country
points are the centroid of each country's largest polygon; demonyms and aliases are TRINETRA's own
(`demonyms.tsv`).
""", encoding="utf-8")
    print(f"cities={len(data['cities'])} countries={len(data['countries'])} bytes={out.stat().st_size} out={out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
