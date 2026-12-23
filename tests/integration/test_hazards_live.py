"""Live check of the hazard adapters (#96) against the real providers, through the hardened client.

Opt-in (four requests; FIRMS only when FIRMS_MAP_KEY is set):

    TRINETRA_LIVE_SOURCES=1 PYTHONPATH=. python -m pytest tests/integration/test_hazards_live.py -q
"""
import os
from pathlib import Path

import pytest
import yaml

from backend.app.collectors.registry import ADAPTERS
from backend.app.collectors.types import SourceSpec

REGISTRY = Path(__file__).resolve().parents[2] / "config" / "source_registry.yaml"
SOURCES = {s["adapter"]: s for s in yaml.safe_load(REGISTRY.read_text())["sources"]
           if s.get("adapter") in ("usgs", "gdacs", "eonet", "firms")}

pytestmark = pytest.mark.skipif(os.getenv("TRINETRA_LIVE_SOURCES") != "1", reason="set TRINETRA_LIVE_SOURCES=1 to poll live")


def _spec(adapter):
    source = SOURCES[adapter]
    return SourceSpec(name=source["name"], adapter=adapter, url=source["url"], allowed_domains=source["allowed_domains"],
                      options={})


@pytest.mark.parametrize("adapter", ["usgs", "gdacs", "eonet"])
def test_alert_source_delivers_exact_points(adapter):
    result = ADAPTERS[adapter](_spec(adapter), {})
    assert result.items, f"{adapter} delivered no items"
    assert all(item.point and -90 <= item.point[0] <= 90 and -180 <= item.point[1] <= 180 for item in result.items)
    assert all(item.published is not None and item.published.tzinfo is not None for item in result.items)


@pytest.mark.skipif(not os.getenv("FIRMS_MAP_KEY"), reason="FIRMS_MAP_KEY not set")
def test_firms_delivers_detections():
    from backend.app.collectors.adapters.firms import parse_detections
    result = ADAPTERS["firms"](_spec("firms"), {})
    assert os.environ["FIRMS_MAP_KEY"] not in result.fetch.requested_url
    assert parse_detections(result.fetch.body)
