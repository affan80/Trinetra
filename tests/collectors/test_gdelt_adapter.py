"""GDELT 2.0 export adapter (#95). The fixture is a real export slice recorded on 2026-12-23 (20261223064500,
912 events, 161 articles) with the lastupdate.txt that listed it."""

import io
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import pytest

from backend.app.collectors.adapters import gdelt
from backend.app.collectors.registry import ADAPTERS
from backend.app.collectors.types import HttpError, InvalidFeed, SourceSpec
from backend.app.security.http_client import FetchResult

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "gdelt"
SLICE = (FIXTURES / "20261223064500.export.CSV.zip").read_bytes()
LASTUPDATE = (FIXTURES / "lastupdate.txt").read_bytes()
LASTUPDATE_URL = "http://data.gdeltproject.org/gdeltv2/lastupdate.txt"
SLICE_URL = "http://data.gdeltproject.org/gdeltv2/20261223064500.export.CSV.zip"
SPEC = SourceSpec("GDELT 2.0 events", "gdelt", LASTUPDATE_URL, ["data.gdeltproject.org"], {})
LEAD_URL = "https://www.christianpost.com/voices/nigerias-christians-are-still-dying-is-washington-distracted.html"


def _fetch(responses: dict):
    """A fetch stub: url -> (status, content_type, body). Unknown URLs are 404, raised as polite_fetch does."""
    calls = []

    def fetch(url, allowed_domains, *, headers=None, **_):
        calls.append(url)
        status, content_type, body = responses.get(url, (404, "text/html", b"not found"))
        if status >= 400:
            raise HttpError(status)
        return FetchResult(url, url, status, content_type, {}, body, [])

    fetch.calls = calls
    return fetch


def _lastupdate(size=len(SLICE), md5="0133e740eff85c98d0f2812a26f7b870", url=SLICE_URL) -> bytes:
    return f"{size} {md5} {url}\n67991 0766 http://data.gdeltproject.org/gdeltv2/x.mentions.CSV.zip\n".encode()


def _zip(rows: list[list[str]], name="slice.export.CSV") -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(name, "".join("\t".join(row) + "\n" for row in rows))
    return buffer.getvalue()


def _row(event_id: str, *, url="https://example.org/a", mentions="1", geo_type="4", fullname="Kabul, Kabul, Afghanistan",
         lat="34.5", lon="69.2", root="18", actor1=("AFG", "AFGHANISTAN"), actor2=("", "")) -> list[str]:
    row = [""] * 61
    row[0], row[1], row[59], row[60] = event_id, "20261223", "20261223064500", url
    row[5], row[6] = actor1
    row[15], row[16] = actor2
    row[26], row[28], row[29], row[31] = root + "0", root, "4", mentions
    row[51], row[52], row[53], row[56], row[57] = geo_type, fullname, "AF", lat, lon
    return row


def _collect(lastupdate=LASTUPDATE, body=SLICE, checkpoint=None):
    fetch = _fetch({LASTUPDATE_URL: (200, "text/plain", lastupdate), SLICE_URL: (200, "application/zip", body)})
    return gdelt.collect(SPEC, checkpoint, fetch=fetch), fetch


def test_registered():
    assert ADAPTERS["gdelt"] is gdelt.collect


def test_recorded_slice_gives_one_item_per_article_with_every_event():
    result, fetch = _collect()
    assert fetch.calls == [LASTUPDATE_URL, SLICE_URL]
    assert result.fetch.body == SLICE  # the slice itself is the evidence
    assert len(result.items) == 161
    assert sum(len(item.raw["events"]) for item in result.items) == 912
    assert result.checkpoint_after["last_export_url"] == SLICE_URL


def test_lead_event_sets_title_point_and_time():
    result, _ = _collect()
    item = next(item for item in result.items if item.entry_id == LEAD_URL)
    assert item.url == LEAD_URL
    assert item.title == "Fight: MILITARY – ISLAMIC (Sokoto, Sokoto, Nigeria)"
    assert item.point == (13.0609, 5.23902)
    assert (item.point_precision, item.point_name) == ("CITY", "Sokoto, Sokoto, Nigeria")
    assert item.published == datetime(2026, 12, 23, 6, 45, tzinfo=timezone.utc)
    assert len(item.raw["events"]) == 16
    lead = item.raw["events"][0]
    assert lead["global_event_id"] == 1339349922 and lead["num_mentions"] == 10
    assert lead["event_root_label"] == "Fight" and lead["quad_label"] == "Material Conflict"


@pytest.mark.parametrize("geo_type,precision", [("1", "COUNTRY"), ("2", "COUNTRY"), ("3", "CITY"), ("4", "CITY"), ("5", "COUNTRY")])
def test_precision_from_actiongeo_type(geo_type, precision):
    result, _ = _collect(*_slice([_row("1", geo_type=geo_type)]))
    assert result.items[0].point_precision == precision


def test_event_without_actiongeo_has_no_point():
    result, _ = _collect(*_slice([_row("1", geo_type="0", fullname="", lat="", lon="")]))
    assert result.items[0].point is None
    assert result.items[0].title == "Assault: AFGHANISTAN"


def test_lead_is_most_mentioned_then_lowest_id():
    rows = [_row("7", mentions="3", fullname="A, A, X"), _row("5", mentions="9", fullname="B, B, X"),
            _row("6", mentions="9", fullname="C, C, X")]
    result, _ = _collect(*_slice(rows))
    assert result.items[0].point_name == "B, B, X"
    assert [event["global_event_id"] for event in result.items[0].raw["events"]] == [5, 6, 7]


def test_short_and_bad_rows_are_skipped():
    rows = [_row("1"), ["2", "20261223"], _row("not-a-number", url="https://example.org/b")]
    result, _ = _collect(*_slice(rows))
    assert [item.entry_id for item in result.items] == ["https://example.org/a"]


def test_unchanged_slice_is_not_modified_and_not_downloaded():
    result, fetch = _collect(checkpoint={"last_export_url": SLICE_URL})
    assert result.not_modified and result.items == []
    assert fetch.calls == [LASTUPDATE_URL]


def test_md5_mismatch_is_invalid():
    with pytest.raises(InvalidFeed, match="MD5"):
        _collect(lastupdate=_lastupdate(md5="0" * 32))


def test_declared_size_over_cap_is_refused_before_download():
    with pytest.raises(InvalidFeed, match="too large"):
        result, fetch = _collect(lastupdate=_lastupdate(size=gdelt.MAX_SLICE_BYTES + 1))


def test_uncompressed_size_over_cap_is_refused(monkeypatch):
    monkeypatch.setattr(gdelt, "MAX_UNCOMPRESSED_BYTES", 1000)
    with pytest.raises(InvalidFeed, match="uncompressed"):
        _collect(*_slice([_row(str(n)) for n in range(50)]))


def test_not_a_zip_is_invalid():
    with pytest.raises(InvalidFeed, match="ZIP"):
        _collect(*_slice_bytes(b"<html>maintenance</html>"))


def test_lastupdate_without_export_is_invalid():
    with pytest.raises(InvalidFeed, match="export"):
        _collect(lastupdate=b"<html>not the file list</html>")


def test_backfill_walks_back_fifteen_minutes_per_slice_and_skips_missing():
    older = "http://data.gdeltproject.org/gdeltv2/20261223063000.export.CSV.zip"
    fetch = _fetch({LASTUPDATE_URL: (200, "text/plain", LASTUPDATE), SLICE_URL: (200, "application/zip", SLICE),
                    older: (200, "application/zip", _zip([_row("1", url="https://example.org/older")]))})
    results, failures = gdelt.backfill(SPEC, hours=1, fetch=fetch)
    assert fetch.calls == [LASTUPDATE_URL, SLICE_URL, older,
                           "http://data.gdeltproject.org/gdeltv2/20261223061500.export.CSV.zip",
                           "http://data.gdeltproject.org/gdeltv2/20261223060000.export.CSV.zip"]
    assert [len(result.items) for result in results] == [161, 1]
    assert [url.rsplit("/", 1)[1] for url, _ in failures] == ["20261223061500.export.CSV.zip", "20261223060000.export.CSV.zip"]
    assert all(isinstance(error, HttpError) for _, error in failures)


def _slice(rows):
    return _slice_bytes(_zip(rows))


def _slice_bytes(body: bytes):
    import hashlib
    return _lastupdate(size=len(body), md5=hashlib.md5(body).hexdigest()), body
