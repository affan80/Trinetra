"""Hazard adapters (#96): USGS earthquakes, GDACS alerts, NASA EONET events and NASA FIRMS fire detections, each
parsed from a recorded real response (tests/fixtures/hazards/README.md)."""
import copy
import csv
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from backend.app.collectors.adapters import eonet, firms, gdacs, usgs
from backend.app.collectors.types import CollectorError, InvalidFeed, NotConfigured, RobotsDisallowed, SourceSpec
from backend.app.security.http_client import FetchResult

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "hazards"
USGS_URL = "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/2.5_day.geojson"
GDACS_URL = "https://www.gdacs.org/gdacsapi/api/events/geteventlist/EVENTS4APP"
EONET_URL = "https://eonet.gsfc.nasa.gov/api/v3/events?status=open&limit=500"
FIRMS_URL = "https://firms.modaps.eosdis.nasa.gov/api/area/csv/{MAP_KEY}/VIIRS_NOAA20_NRT/world/1"
KEY = "0123456789abcdef0123456789abcdef"


def stub(body: bytes, content_type="application/json", calls=None):
    def fetch(url, allowed_domains, *, headers=None, **kwargs):
        if calls is not None:
            calls.append((url, kwargs))
        return FetchResult(url, url, 200, content_type, {}, body, [])
    return fetch


def spec(adapter, url, domains):
    return SourceSpec(name=adapter, adapter=adapter, url=url, allowed_domains=domains, options={})


def collect(module, url, domains, body, content_type="application/json"):
    return module.collect(spec(module.__name__.rsplit(".", 1)[1], url, domains), {}, fetch=stub(body, content_type))


# --- USGS -------------------------------------------------------------------------------------------------------------

USGS_BODY = (FIX / "usgs_2.5_day.geojson").read_bytes()


def test_usgs_lat_lon_order():
    item = collect(usgs, USGS_URL, ["earthquake.usgs.gov"], USGS_BODY).items[0]
    assert item.point == (38.2509994506836, -119.423500061035)  # GeoJSON is [lon, lat, depth]
    assert (item.point_precision, item.point_name) == ("EXACT", "17 km W of Bridgeport, CA")


def test_usgs_ms_timestamp_utc():
    item = collect(usgs, USGS_URL, ["earthquake.usgs.gov"], USGS_BODY).items[0]
    assert item.published == datetime(2026, 12, 23, 6, 42, 34, 220000, tzinfo=timezone.utc)  # time 1798008154220 ms


def test_usgs_item_fields():
    items = collect(usgs, USGS_URL, ["earthquake.usgs.gov"], USGS_BODY).items
    assert len(items) == 30
    item = items[0]
    assert (item.entry_id, item.title, item.url) == ("nc75482696", "M 2.7 - 17 km W of Bridgeport, CA",
                                                     "https://earthquake.usgs.gov/earthquakes/eventpage/nc75482696")
    assert "Magnitude 2.65 md" in item.summary and "depth 10.3 km" in item.summary


def test_usgs_alert_level_in_summary():
    item = next(i for i in collect(usgs, USGS_URL, ["earthquake.usgs.gov"], USGS_BODY).items if i.entry_id == "us7000u7xj")
    assert item.point == (64.6137, -17.7905)
    assert "PAGER alert: green" in item.summary


def test_usgs_skips_features_without_a_valid_point():
    data = json.loads(USGS_BODY)
    data["features"][0]["geometry"] = None
    data["features"][1]["geometry"]["coordinates"] = [200.0, 95.0, 1.0]  # off the globe
    items = collect(usgs, USGS_URL, ["earthquake.usgs.gov"], json.dumps(data).encode()).items
    assert len(items) == 28 and {"nc75482696"} & {i.entry_id for i in items} == set()


def test_usgs_wrong_shape_is_invalid_feed():
    with pytest.raises(InvalidFeed):
        collect(usgs, USGS_URL, ["earthquake.usgs.gov"], b'{"features": "nope"}')


# --- GDACS ------------------------------------------------------------------------------------------------------------

GDACS_BODY = (FIX / "gdacs_events4app.json").read_bytes()


def test_gdacs_point_alert_level_and_episode():
    items = collect(gdacs, GDACS_URL, ["www.gdacs.org"], GDACS_BODY).items
    assert len(items) == 41
    item = items[0]
    assert item.entry_id == "EQ1583930-1754000"  # each episode (an update of the event) is its own entry
    assert item.title == "Earthquake in Panama (Green alert)"
    assert item.point == (7.406, -80.3572)
    assert (item.point_precision, item.point_name) == ("EXACT", "Panama")
    assert item.url == "https://www.gdacs.org/report.aspx?eventid=1583930&episodeid=1754000&eventtype=EQ"
    assert "Magnitude 4.7M, Depth:10km" in item.summary


def test_gdacs_naive_dates_are_utc():
    item = collect(gdacs, GDACS_URL, ["www.gdacs.org"], GDACS_BODY).items[0]
    assert item.published == datetime(2026, 12, 23, 5, 24, 22, tzinfo=timezone.utc)  # datemodified: when the episode was issued


def test_gdacs_cyclone_alert():
    item = next(i for i in collect(gdacs, GDACS_URL, ["www.gdacs.org"], GDACS_BODY).items if i.raw["eventtype"] == "TC")
    assert item.title == "Tropical Cyclone ZITA-26 (Green alert)"
    assert "Tropical Storm (maximum wind speed of 130 km/h)" in item.summary


def test_gdacs_feature_without_point_is_skipped():
    data = json.loads(GDACS_BODY)
    data["features"][0]["geometry"] = {"type": "Polygon", "coordinates": []}
    assert len(collect(gdacs, GDACS_URL, ["www.gdacs.org"], json.dumps(data).encode()).items) == 40


# --- EONET ------------------------------------------------------------------------------------------------------------

EONET_BODY = (FIX / "eonet_open.json").read_bytes()


def test_eonet_newest_point_even_when_served_as_rss():
    items = collect(eonet, EONET_URL, ["eonet.gsfc.nasa.gov"], EONET_BODY, content_type="application/rss+xml").items
    assert len(items) == 42
    item = items[0]
    assert item.entry_id == "EONET_27376@2026-12-22T18:00:00Z"  # a new position is a new entry
    assert item.title == "Tropical Cyclone 08P (Severe Storms)"
    assert item.point == (-11.6, -148.0) and item.point_precision == "EXACT"
    assert item.published == datetime(2026, 12, 22, 18, 0, tzinfo=timezone.utc)
    assert item.url == "https://www.metoc.navy.mil/jtwc/products/sh0827.tcw#EONET_27376@2026-12-22T18:00:00Z"
    assert "55.0 kts" in item.summary


def test_eonet_event_without_source_links_to_eonet():
    data = json.loads(EONET_BODY)
    data["events"][0]["sources"] = []
    item = collect(eonet, EONET_URL, ["eonet.gsfc.nasa.gov"], json.dumps(data).encode()).items[0]
    assert item.url == "https://eonet.gsfc.nasa.gov/api/v3/events/EONET_27376#EONET_27376@2026-12-22T18:00:00Z"


def test_eonet_url_is_unique_per_event_position():
    """Feed ingest skips a URL it has seen: a storm's next position, or two icebergs citing one shared CSV, must each
    keep their own URL (the fragment still opens the source page)."""
    data = json.loads(EONET_BODY)
    storm = data["events"][0]
    storm["geometry"].append({"date": "2026-12-23T00:00:00Z", "type": "Point", "coordinates": [-149.0, -12.0]})
    moved = collect(eonet, EONET_URL, ["eonet.gsfc.nasa.gov"], json.dumps(data).encode()).items[0]
    assert moved.url.endswith("#EONET_27376@2026-12-23T00:00:00Z") and moved.point == (-12.0, -149.0)
    items = collect(eonet, EONET_URL, ["eonet.gsfc.nasa.gov"], EONET_BODY).items
    assert len({item.url for item in items}) == len(items)


def test_eonet_polygon_is_its_centroid_and_approximate():
    data = json.loads(EONET_BODY)
    event = copy.deepcopy(data["events"][0])
    event["geometry"] = [{"date": "2026-12-22T00:00:00Z", "type": "Polygon",
                          "coordinates": [[[10.0, 20.0], [12.0, 20.0], [12.0, 22.0], [10.0, 22.0], [10.0, 20.0]]]}]
    data["events"] = [event]
    item = collect(eonet, EONET_URL, ["eonet.gsfc.nasa.gov"], json.dumps(data).encode()).items[0]
    assert item.point == (21.0, 11.0)  # the closing vertex is not counted twice
    assert (item.point_precision, item.point_name) == ("CITY", "centre of the reported area")


# --- FIRMS ------------------------------------------------------------------------------------------------------------

VIIRS = (FIX / "firms_viirs_noaa20_south_asia_24h.csv").read_bytes()
MODIS = (FIX / "firms_modis_south_asia_24h.csv").read_bytes()


def test_firms_viirs_rows():
    detections = firms.parse_detections(VIIRS)
    assert len(detections) == 150
    first = detections[0]
    assert (first.latitude, first.longitude) == (22.03419, 94.77477)
    assert first.acquired_at == datetime(2026, 12, 22, 6, 31, tzinfo=timezone.utc)
    assert (first.satellite, first.instrument, first.confidence) == ("N20", "VIIRS", "nominal")
    assert (first.brightness, first.frp, first.daynight) == (332.43, 2.85, "D")
    assert first.key == "22.0342|94.7748|2026-12-22|0631|N20"
    assert {d.confidence for d in detections} == {"nominal", "low"}


def test_firms_area_api_letters_and_instrument_column():
    body = b"latitude,longitude,bright_ti4,scan,track,acq_date,acq_time,satellite,instrument,confidence,version,bright_ti5,frp,daynight\n" \
           b"-33.5,151.2,340.1,0.4,0.4,2026-12-22,15,N,VIIRS,h,2.0NRT,290.0,12.5,N\n"
    (detection,) = firms.parse_detections(body)
    assert (detection.confidence, detection.instrument, detection.daynight) == ("high", "VIIRS", "N")
    assert detection.acquired_at == datetime(2026, 12, 22, 0, 15, tzinfo=timezone.utc)  # acq_time 15 is 00:15


def test_firms_modis_confidence_mapped():
    detections = firms.parse_detections(MODIS)
    assert len(detections) == 121
    first = detections[0]
    assert (first.confidence, first.instrument, first.brightness) == ("nominal", "MODIS", 314.38)  # 66 of 100
    rows = list(csv.DictReader(MODIS.decode().splitlines()))
    expected = ["low" if int(r["confidence"]) < 30 else "high" if int(r["confidence"]) >= 80 else "nominal" for r in rows]
    assert [d.confidence for d in detections] == expected


def test_firms_rows_without_coordinates_are_skipped():
    body = VIIRS.decode().splitlines()
    body[1] = ",," + body[1].split(",", 2)[2]
    assert len(firms.parse_detections("\n".join(body).encode())) == 149


def test_firms_without_key_is_not_configured(monkeypatch):
    monkeypatch.delenv("FIRMS_MAP_KEY", raising=False)
    calls = []
    with pytest.raises(NotConfigured):
        firms.collect(spec("firms", FIRMS_URL, ["firms.modaps.eosdis.nasa.gov"]), {}, fetch=stub(VIIRS, "text/csv", calls))
    assert calls == []  # nothing fetched


def test_firms_key_is_used_but_never_kept(monkeypatch):
    monkeypatch.setenv("FIRMS_MAP_KEY", KEY)
    calls = []
    result = firms.collect(spec("firms", FIRMS_URL, ["firms.modaps.eosdis.nasa.gov"]), {},
                           fetch=stub(VIIRS, "text/csv", calls))
    assert calls[0][0] == FIRMS_URL.replace("{MAP_KEY}", KEY)
    assert calls[0][1].get("max_bytes") == firms.MAX_BYTES
    kept = json.dumps([result.fetch.requested_url, result.fetch.final_url, result.fetch.redirect_chain])
    assert KEY not in kept and "{MAP_KEY}" in result.fetch.requested_url
    assert result.items == [] and result.fetch.body == VIIRS  # detections are stored by the post-ingest hook


def test_firms_errors_never_carry_the_key(monkeypatch):
    monkeypatch.setenv("FIRMS_MAP_KEY", KEY)

    def refuse(url, allowed_domains, **_):
        raise RobotsDisallowed(url)

    with pytest.raises(RobotsDisallowed) as caught:
        firms.collect(spec("firms", FIRMS_URL, ["firms.modaps.eosdis.nasa.gov"]), {}, fetch=refuse)
    assert KEY not in str(caught.value)

    def explode(url, allowed_domains, **_):
        raise OSError(f"connection reset while reading {url}")

    with pytest.raises(CollectorError) as caught:
        firms.collect(spec("firms", FIRMS_URL, ["firms.modaps.eosdis.nasa.gov"]), {}, fetch=explode)
    assert KEY not in str(caught.value)


@pytest.mark.parametrize("body", [b"Invalid MAP_KEY.", b"<!DOCTYPE html><html>error</html>", b"latitude,longitude\n"])
def test_firms_rejected_or_wrong_body_is_invalid_feed(monkeypatch, body):
    monkeypatch.setenv("FIRMS_MAP_KEY", KEY)
    with pytest.raises(InvalidFeed) as caught:
        firms.collect(spec("firms", FIRMS_URL, ["firms.modaps.eosdis.nasa.gov"]), {}, fetch=stub(body, "text/csv"))
    assert KEY not in str(caught.value)


def test_firms_header_only_body_is_a_quiet_day(monkeypatch):
    monkeypatch.setenv("FIRMS_MAP_KEY", KEY)
    header = VIIRS.decode().splitlines()[0].encode() + b"\n"
    result = firms.collect(spec("firms", FIRMS_URL, ["firms.modaps.eosdis.nasa.gov"]), {}, fetch=stub(header, "text/csv"))
    assert firms.parse_detections(result.fetch.body) == []


def test_alert_levels_are_normalised_for_the_alert_feed():
    """#102 reads alert_level (green/yellow/orange/red) from the record; GDACS and USGS PAGER both set it."""
    gdacs_item = collect(gdacs, GDACS_URL, ["www.gdacs.org"], GDACS_BODY).items[0]
    assert gdacs_item.alert_level == "green"
    quakes = {i.entry_id: i for i in collect(usgs, USGS_URL, ["earthquake.usgs.gov"], USGS_BODY).items}
    assert (quakes["us7000u7xj"].alert_level, quakes["nc75482696"].alert_level) == ("green", None)
    assert collect(eonet, EONET_URL, ["eonet.gsfc.nasa.gov"], EONET_BODY).items[0].alert_level is None
