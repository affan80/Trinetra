"""Deterministic placer (live news map Task 8, spec §7.3), against the GeoNames-format fixtures."""
from pathlib import Path

import pytest

from backend.app.geo.gazetteer import Gazetteer
from backend.app.geo.placer import PLACER_VERSION, Placement, place
from scripts.build_gazetteer import build

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "geo"
DATA = Path(__file__).resolve().parents[2] / "backend" / "app" / "geo" / "data"


@pytest.fixture(scope="module")
def gaz():
    built = build(FIX / "cities15000.txt", FIX / "countryInfo.txt", FIX / "shapes_simplified_low.txt", DATA / "demonyms.tsv")
    return Gazetteer.from_data(built, stoplist=Gazetteer.read_stoplist(DATA / "stoplist.txt"))


def test_feed_point_wins(gaz):
    p = place("Delhi police arrest man", "SRINAGAR, Dec 17 — ...", (12.5, -45.25), gaz)
    assert (p.method, p.precision, p.latitude, p.longitude) == ("FEED_COORDINATES", "EXACT", 12.5, -45.25)
    assert p.geonames_id is None and p.placer_version == PLACER_VERSION == "gazetteer-1"


def test_dateline_srinagar(gaz):
    p = place("Curfew eased after protests", "SRINAGAR, Dec 17 — Authorities in Delhi said ...", None, gaz)
    assert (p.place_name, p.country_code, p.method, p.precision) == ("Srinagar", "IN", "DATELINE", "CITY")
    assert abs(p.latitude - 34.08565) < 1e-6 and p.geonames_id is not None


def test_dateline_hyphenated_city_with_agency(gaz):
    p = place("Gang violence spreads", "PORT-AU-PRINCE (AP) – Armed groups ...", None, gaz)
    assert (p.place_name, p.method) == ("Port-au-Prince", "DATELINE")


def test_dateline_in_title_when_summary_has_none(gaz):
    p = place("KABUL - Talks resume", "Officials met on Tuesday.", None, gaz)
    assert (p.place_name, p.method) == ("Kabul", "DATELINE")


def test_capitalised_first_word_is_not_a_dateline(gaz):
    p = place("Mumbai, Delhi brace for rain", "", None, gaz)  # not all caps: a title match, not a dateline
    assert (p.place_name, p.method) == ("Mumbai", "TITLE")


def test_first_title_match_wins(gaz):
    p = place("Delhi police arrest man from Mumbai", "", None, gaz)
    assert (p.place_name, p.method, p.precision) == ("Delhi", "TITLE", "CITY")


def test_multi_word_name_first(gaz):
    assert place("New Delhi hosts summit", "", None, gaz).place_name == "New Delhi"


def test_summary_used_when_title_has_none(gaz):
    p = place("Floods force thousands from homes", "Rescue teams reached Herat on Monday.", None, gaz)
    assert (p.place_name, p.country_code, p.method) == ("Herāt", "AF", "SUMMARY")


def test_country_tiebreak(gaz):
    p = place("Hyderabad blast, Pakistan police say", "", None, gaz)
    assert (p.place_name, p.country_code) == ("Hyderabad", "PK")


def test_country_tiebreak_from_summary(gaz):
    p = place("Hyderabad blast", "Police in Sindh province, Pakistan, said ...", None, gaz)
    assert p.country_code == "PK"


def test_population_tiebreak(gaz):
    p = place("Hyderabad metro opens new line", "", None, gaz)
    assert (p.place_name, p.country_code) == ("Hyderabad", "IN")


def test_country_only(gaz):
    p = place("India–Pakistan talks resume", "", None, gaz)
    assert (p.country_code, p.method, p.precision) == ("IN", "TITLE", "COUNTRY")
    assert p.geonames_id == gaz.country("IN").geonames_id is not None
    assert p.place_name == "India" and p.latitude is not None and p.longitude is not None


def test_country_only_ascii_hyphen_and_summary(gaz):
    p = place("Border talks resume", "The India-Pakistan meeting was held on Monday.", None, gaz)
    assert (p.country_code, p.method, p.precision) == ("IN", "SUMMARY", "COUNTRY")


def test_demonym_gives_country(gaz):
    p = place("Afghan officials meet donors", "", None, gaz)
    assert (p.country_code, p.precision) == ("AF", "COUNTRY")


def test_stoplisted_city_not_used(gaz):
    p = place("Police say Nice weather helped Mobile crews", "", None, gaz)
    assert p.method == "UNPLACED"


def test_unplaced(gaz):
    p = place("Markets rally as rates hold", "Investors welcomed the decision.", None, gaz)
    assert p == Placement(None, None, None, None, None, "UNPLACED", None, "")


def test_evidence_is_span_with_context(gaz):
    p = place("Heavy rain in Mumbai disrupts trains", "", None, gaz)
    assert "Mumbai" in p.evidence and p.evidence == "Heavy rain in Mumbai disrupts trains"


def test_evidence_capped_200(gaz):
    title = "x" * 300 + " Mumbai " + "y" * 300
    p = place(title, "", None, gaz)
    assert p.place_name == "Mumbai" and len(p.evidence) <= 200 and "Mumbai" in p.evidence


def test_html_free_text_is_caller_job_but_entities_do_not_crash(gaz):
    p = place("Blast in Kabul&#8217;s centre &amp; outskirts", "<p>…</p>", None, gaz)
    assert p.place_name == "Kabul"


def test_deterministic(gaz):
    args = ("Delhi and Mumbai and Kabul", "PORT-AU-PRINCE — x", None, gaz)
    assert place(*args) == place(*args)


@pytest.mark.parametrize("title,summary,feed_point,method", [
    ("Quake felt widely", "", (-33.45, -70.66), "FEED_COORDINATES"),
    ("Curfew eased", "SRINAGAR, Dec 17 — ...", None, "DATELINE"),
    ("Delhi police arrest man", "", None, "TITLE"),
    ("Floods", "Rescue teams reached Herat.", None, "SUMMARY"),
    ("India–Pakistan talks resume", "", None, "TITLE"),
    ("Markets rally", "", None, "UNPLACED"),
])
def test_every_placement_kind_stores_as_a_record_placement(gaz, title, summary, feed_point, method):
    """Integration: placer output maps 1:1 onto the record_placements columns and satisfies its CHECK constraints."""
    from dataclasses import asdict

    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session

    from backend.app.db.database import Base
    from backend.app.db.models import CanonicalRecord, RecordPlacement

    placement = place(title, summary, feed_point, gaz)
    assert placement.method == method
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(CanonicalRecord(record_id="rec-1", evidence_id="EV-1", record_type="text", title=title))
        db.flush()
        db.add(RecordPlacement(record_id="rec-1", **asdict(placement)))
        db.commit()
        row = db.scalar(select(RecordPlacement))
        assert (row.method, row.precision, row.latitude, row.place_name, row.placer_version) == (
            placement.method, placement.precision, placement.latitude, placement.place_name, "gazetteer-1")


def test_feed_point_keeps_the_source_precision_and_place_name(gaz):
    """GDELT ActionGeo points are city or country centroids, not exact positions (#95)."""
    placement = place("Assault in Kabul", "", (34.5, 69.2), gaz, point_precision="CITY", point_name="Kabul, Kabul, Afghanistan")
    assert (placement.method, placement.precision, placement.place_name) == ("FEED_COORDINATES", "CITY", "Kabul, Kabul, Afghanistan")
    assert placement.evidence == "source location 'Kabul, Kabul, Afghanistan'"


def test_feed_point_rejects_unknown_precision(gaz):
    with pytest.raises(ValueError):
        place("t", "", (1.0, 2.0), gaz, point_precision="STREET")
