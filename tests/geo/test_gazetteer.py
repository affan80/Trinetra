"""Gazetteer build and matching (live news map Task 7), offline against GeoNames-format fixtures."""

import gzip
import json
from pathlib import Path

import pytest

from backend.app.geo.gazetteer import Gazetteer, Place, load_gazetteer
from scripts.build_gazetteer import build, main as build_main

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "geo"
DATA = Path(__file__).resolve().parents[2] / "backend" / "app" / "geo" / "data"


@pytest.fixture(scope="module")
def built():
    return build(FIX / "cities15000.txt", FIX / "countryInfo.txt", FIX / "shapes_simplified_low.txt", DATA / "demonyms.tsv")


@pytest.fixture(scope="module")
def gaz(built):
    return Gazetteer.from_data(built, stoplist=Gazetteer.read_stoplist(DATA / "stoplist.txt"))


def names(gaz, text):
    return [name for _, _, name in gaz.find_all(text)]


def test_lookup_new_delhi(gaz):
    place = gaz.lookup("new delhi")[0]
    assert place.country_code == "IN" and place.kind == "CITY"
    assert abs(place.latitude - 28.61) < 0.1 and abs(place.longitude - 77.21) < 0.1


def test_lookup_sorted_by_population(gaz):
    assert [p.country_code for p in gaz.lookup("Hyderabad")] == ["IN", "PK"]


def test_lookup_unknown_is_empty(gaz):
    assert gaz.lookup("Atlantis") == []


def test_longest_match_first(gaz):
    assert gaz.find_all("New Delhi police") == [(0, 9, "New Delhi")]


def test_stoplist_word_ignored(gaz):
    assert names(gaz, "a Nice day in Paris") == ["Paris"]


def test_common_word_cities_need_a_capital_letter(gaz):
    """'police' in running text is not Police, Poland (and Police is on the stoplist anyway)."""
    assert names(gaz, "Delhi Police arrest man") == ["Delhi"]


def test_countries_and_demonyms(gaz):
    assert gaz.countries_in("Pakistani and Indian officials") == ["PK", "IN"]


def test_country_names_and_dedup(gaz):
    assert gaz.countries_in("India and Pakistan; India again") == ["IN", "PK"]


def test_short_caps_alias_is_case_sensitive(gaz):
    assert gaz.countries_in("US troops leave") == ["US"]
    assert gaz.countries_in("tell us more") == []
    assert gaz.countries_in("U.S. envoy") == ["US"]


def test_possessive_is_matched(gaz):
    assert gaz.countries_in("Haiti's capital") == ["HT"]
    assert names(gaz, "Kabul's airport") == ["Kabul"]


def test_whole_words_only(gaz):
    assert names(gaz, "Romeo and Juliet") == []
    assert names(gaz, "Rome and Juliet") == ["Rome"]


def test_diacritics_and_ascii_names(gaz):
    assert names(gaz, "Floods in São Paulo") == ["São Paulo"]
    assert names(gaz, "Floods in Sao Paulo") == ["Sao Paulo"]
    assert names(gaz, "Gangs in Port-au-Prince") == ["Port-au-Prince"]


def test_english_alternate_names(gaz):
    assert gaz.lookup("Bombay")[0].name == "Mumbai"


def test_airport_codes_and_short_alternates_dropped(gaz):
    assert gaz.lookup("DEL") == [] and gaz.lookup("BOM") == []


def test_country_centroid_uses_largest_polygon(gaz):
    india = gaz.country("IN")
    assert isinstance(india, Place) and india.kind == "COUNTRY" and india.name == "India"
    assert abs(india.latitude - 22.0) < 0.01 and abs(india.longitude - 79.0) < 0.01  # not pulled toward the islands


def test_country_unknown_is_none(gaz):
    assert gaz.country("ZZ") is None


def test_build_records_counts(built):
    assert built["version"] == 1
    assert len(built["cities"]) == 15 and len(built["countries"]) == 9


def test_cli_writes_gz_and_source_md(tmp_path, monkeypatch):
    out = tmp_path / "gazetteer.json.gz"
    assert build_main(["--cities", str(FIX / "cities15000.txt"), "--countries", str(FIX / "countryInfo.txt"),
                       "--shapes", str(FIX / "shapes_simplified_low.txt"), "--out", str(out)]) == 0
    data = json.loads(gzip.decompress(out.read_bytes()))
    assert len(data["cities"]) == 15
    source = (tmp_path / "SOURCE.md").read_text()
    assert "CC BY 4.0" in source and "cities15000.txt" in source and "sha256" in source
    gaz = load_gazetteer(out)
    assert gaz.lookup("Kabul")[0].country_code == "AF"


def test_cli_accepts_zip_inputs(tmp_path):
    import zipfile
    cities_zip, shapes_zip = tmp_path / "cities15000.zip", tmp_path / "shapes_simplified_low.json.zip"
    with zipfile.ZipFile(cities_zip, "w") as z:
        z.write(FIX / "cities15000.txt", "cities15000.txt")
    with zipfile.ZipFile(shapes_zip, "w") as z:
        z.write(FIX / "shapes_simplified_low.txt", "shapes_simplified_low.json")
    out = tmp_path / "g.json.gz"
    assert build_main(["--cities", str(cities_zip), "--countries", str(FIX / "countryInfo.txt"),
                       "--shapes", str(shapes_zip), "--out", str(out)]) == 0
    assert load_gazetteer(out).country("FR").name == "France"


def test_find_countries_returns_spans(gaz):
    text = "Talks between India and Pakistan"
    spans = gaz.find_countries(text)
    assert [(text[a:b], code) for a, b, code in spans] == [("India", "IN"), ("Pakistan", "PK")]


def test_hyphenated_compound_matches_its_parts(gaz):
    assert gaz.countries_in("India-Pakistan talks") == ["IN", "PK"]
    assert names(gaz, "Delhi-Mumbai corridor") == ["Delhi", "Mumbai"]


def test_hyphenated_city_still_matches_whole(gaz):
    assert names(gaz, "Port-au-Prince airport reopens") == ["Port-au-Prince"]
