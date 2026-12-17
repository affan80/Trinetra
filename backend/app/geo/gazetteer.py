"""Offline gazetteer: GeoNames cities (population >= 15,000) and countries, for place-name matching.

Place names: GeoNames (geonames.org), CC BY 4.0. The data file is built by scripts/build_gazetteer.py and checked
in; nothing here touches the network.

Matching rules (live news map spec §7.3):
- whole words, longest name first, non-overlapping, in text order;
- a match must start with a capital letter in the text (proper noun), so running text such as "police" or "nice"
  never matches; names on the stoplist never match as cities;
- all-caps aliases of up to four letters (US, UK, UAE, U.S.) match only when written in capitals;
- a trailing possessive ('s) is ignored: "Kabul's" matches Kabul;
- a hyphenated word is tried whole first ("Port-au-Prince"), then part by part ("India-Pakistan", "Israel-Hamas").
"""
from __future__ import annotations

import gzip
import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal

DATA_DIR = Path(__file__).resolve().parent / "data"
DEFAULT_PATH = DATA_DIR / "gazetteer.json.gz"
STOPLIST_PATH = DATA_DIR / "stoplist.txt"
MAX_NAME_WORDS = 6

_WORD = re.compile(r"[^\W\d_]+(?:[-'’][^\W\d_]+)*")
_HYPHEN_PART = re.compile(r"[^-]+")
_SEPARATOR = re.compile(r"\s+|\.\s*")  # what may sit between the words of one name: "New Delhi", "U.S.", "St. Louis"


@dataclass(frozen=True)
class Place:
    geonames_id: int | None
    name: str
    country_code: str
    latitude: float
    longitude: float
    population: int
    kind: Literal["CITY", "COUNTRY"]


def _tokens(text: str) -> list[tuple[int, int, str]]:
    out = []
    for match in _WORD.finditer(text):
        start, end, word = match.start(), match.end(), match.group()
        if len(word) > 2 and word[-2] in "'’" and word[-1] in "sS":
            end, word = end - 2, word[:-2]
        out.append((start, end, word))
    return out


def normalize(name: str) -> str:
    return " ".join(word.lower() for _, _, word in _tokens(name))


def _is_short_caps(alias: str) -> bool:
    letters = "".join(ch for ch in alias if ch.isalpha())
    return 0 < len(letters) <= 4 and letters.isupper()


class Gazetteer:
    def __init__(self, cities: list[Place], city_names: dict[str, list[int]], countries: dict[str, Place | None],
                 country_names: dict[str, tuple[str, bool]], stoplist: set[str]):
        self._cities = cities
        self._city_names = city_names
        self._countries = countries
        self._country_names = country_names
        self._stoplist = stoplist

    # --- construction ------------------------------------------------------------------------------------------

    @staticmethod
    def read_stoplist(path: Path = STOPLIST_PATH) -> set[str]:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
        return {normalize(line) for line in lines if line.strip() and not line.lstrip().startswith("#")}

    @classmethod
    def from_data(cls, data: dict, stoplist: set[str] | None = None) -> "Gazetteer":
        cities: list[Place] = []
        city_names: dict[str, list[int]] = {}
        for gid, name, ascii_name, cc, lat, lon, population, alternates in data["cities"]:
            index = len(cities)
            cities.append(Place(gid, name, cc, lat, lon, population, "CITY"))
            for variant in {name, ascii_name, *alternates}:
                key = normalize(variant)
                if key and index not in city_names.setdefault(key, []):
                    city_names[key].append(index)
        for indices in city_names.values():
            indices.sort(key=lambda i: -cities[i].population)
        countries: dict[str, Place | None] = {}
        country_names: dict[str, tuple[str, bool]] = {}
        for cc, name, gid, lat, lon, aliases in data["countries"]:
            countries[cc] = Place(gid, name, cc, lat, lon, 0, "COUNTRY") if lat is not None and lon is not None else None
            for alias in [name, *aliases]:
                key = normalize(alias)
                if key:
                    country_names.setdefault(key, (cc, _is_short_caps(alias)))
        return cls(cities, city_names, countries, country_names, stoplist or set())

    # --- queries -----------------------------------------------------------------------------------------------

    def lookup(self, name: str) -> list[Place]:
        """Cities with this name or alternate name, largest population first."""
        return [self._cities[i] for i in self._city_names.get(normalize(name), [])]

    def country(self, country_code: str) -> Place | None:
        return self._countries.get(country_code)

    def find_all(self, text: str) -> list[tuple[int, int, str]]:
        """Spans of known city names: (start, end, matched text), longest first, non-overlapping, in text order."""
        return [(start, end, text[start:end]) for start, end, _ in
                self._scan(text, lambda key, words: key in self._city_names and key not in self._stoplist)]

    def find_countries(self, text: str) -> list[tuple[int, int, str]]:
        """Spans of country names, aliases and demonyms: (start, end, ISO2 code), in text order."""
        def known(key: str, words: list[str]) -> bool:
            entry = self._country_names.get(key)
            return entry is not None and (not entry[1] or all(word.isupper() for word in words))

        return [(start, end, self._country_names[key][0]) for start, end, key in self._scan(text, known)]

    def countries_in(self, text: str) -> list[str]:
        """ISO2 codes of countries named in the text (names, aliases, demonyms), in order of first appearance."""
        codes: list[str] = []
        for _, _, code in self.find_countries(text):
            if code not in codes:
                codes.append(code)
        return codes

    def _scan(self, text: str, accept) -> list[tuple[int, int, str]]:
        tokens = _tokens(text)
        found, i = [], 0
        while i < len(tokens):
            matched = False
            if tokens[i][2][:1].isupper():
                for n in range(min(MAX_NAME_WORDS, len(tokens) - i), 0, -1):
                    window = tokens[i:i + n]
                    if any(not _SEPARATOR.fullmatch(text[a[1]:b[0]]) for a, b in zip(window, window[1:])):
                        continue
                    words = [word for _, _, word in window]
                    key = " ".join(word.lower() for word in words)
                    if accept(key, words):
                        found.append((window[0][0], window[-1][1], key))
                        i += n
                        matched = True
                        break
            if not matched:
                start, end, word = tokens[i]
                if "-" in word:  # no match as a whole: try "India-Pakistan" as "India" and "Pakistan"
                    tokens[i:i + 1] = [(start + m.start(), start + m.end(), m.group()) for m in _HYPHEN_PART.finditer(word)]
                    continue
                i += 1
        return found


@lru_cache(maxsize=4)
def load_gazetteer(path: Path = DEFAULT_PATH, stoplist_path: Path = STOPLIST_PATH) -> Gazetteer:
    data = json.loads(gzip.decompress(Path(path).read_bytes()))
    return Gazetteer.from_data(data, stoplist=Gazetteer.read_stoplist(stoplist_path))
