# Copyright (C) 2018-2026, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Write the station names of DWD's forecast catalogues properly (GH-5105).

The catalogues of MOSMIX and DMO (POI reads MOSMIX's) write nearly all names in capitals, mostly without umlauts
or accents, and cut them at 20 characters. `write_station_names` writes them as names are written:

- A station that ``station_names.csv`` knows under this id *and* this very name of the catalogue gets the name of the
  table: the name of the same station in DWD's observation list (``GANGKOFEN (KLAERANLA`` -> ``Gangkofen
  (Kläranlage)``), or the accents of a place of GeoNames near it (``LODZ`` -> ``Łódź``). A station that DWD has since
  renamed is no longer the one of the row, and takes the next rule.
- Every other name only changes its case, and in the German-speaking area each word that ``station_name_words.txt``
  spells with an umlaut or ``ß`` is written as that list has it. A word that the list does not have keeps its letters:
  Moers, Uelzen and Aue have no umlaut.
- Codes and abbreviations (AFB, KKW, LUBW, ``H4``) stay as they are.

Both files are built by ``scripts/build_station_names.py``, which states their sources and the date they were read.
The GeoNames data (https://www.geonames.org) is licensed CC BY 4.0, see ``NOTICE.md``.
"""

from __future__ import annotations

import re
from functools import cache
from importlib.resources import files
from itertools import pairwise

import polars as pl

_PACKAGE = "wetterdienst.provider.dwd"
TABLE_FILE = "station_names.csv"
WORDS_FILE = "station_name_words.txt"

# A box around Germany, Austria and Switzerland, where the word list of the DWD's German names applies
_GERMAN_AREA = (45.8, 55.1, 5.8, 17.2)
# and the part of it that writes no `ß`
_SWITZERLAND = (45.8, 47.6, 5.9, 9.7)
# metropolitan France and its neighbours
_FRANCE = (41.3, 51.1, -5.2, 9.6)
# where a two-letter word at the end of a name is a state or province (``PHOENIX AZ.``, ``YAKIMA WA.``)
_NORTH_AMERICA = (24.0, 84.0, -170.0, -50.0)
_STATES = frozenset(
    [
        "AB",
        "AK",
        "AL",
        "AR",
        "AZ",
        "BC",
        "CA",
        "CO",
        "CT",
        "DE",
        "FL",
        "GA",
        "HI",
        "IA",
        "ID",
        "IL",
        "IN",
        "KS",
        "KY",
        "LA",
        "MA",
        "MB",
        "MD",
        "ME",
        "MI",
        "MN",
        "MO",
        "MS",
        "MT",
        "NB",
        "NC",
        "ND",
        "NE",
        "NF",
        "NH",
        "NJ",
        "NL",
        "NM",
        "NS",
        "NT",
        "NU",
        "NV",
        "NY",
        "OH",
        "OK",
        "ON",
        "OR",
        "PA",
        "PE",
        "QC",
        "RI",
        "SC",
        "SD",
        "SK",
        "TN",
        "TX",
        "UT",
        "VA",
        "VT",
        "WA",
        "WI",
        "WV",
        "WY",
        "YT",
    ]
)
# abbreviations that stay in capitals, also where they hold a vowel or a dot follows
_CODES = frozenset(
    [
        "AAB",
        "AAF",
        "AB",
        "AFB",
        "AFS",
        "AWS",
        "CGAS",
        "DLR",
        "DWD",
        "HKW",
        "IAP",
        "KKW",
        "LFW",
        "LUB",
        "LUBW",
        "LVG",
        "MCAS",
        "MCB",
        "MLH",
        "NAF",
        "NAS",
        "NDB",
        "PFB",
        "RAF",
        "RLP",
        "SE",
        "SWN",
        "TW",
        "UFS",
        "USAF",
        "USCG",
        "WHV",
        "WWV",
        "ZDF",
    ]
)
# abbreviations without a vowel that are written like words
_SHORTENED_WORDS = frozenset(["DR", "FLD", "FT", "GMND", "JR", "MT", "ST", "WLKP"])
_SPECIAL = {"SWIS": "SWIS", "INT'L": "Int'l"}
_ROMAN = frozenset(["II", "III", "IV", "VI", "VII", "VIII", "IX", "XII"])  # not XI, which is Chinese (``XI AN``)
_GERMAN_PARTICLES = frozenset(
    [
        "am",
        "an",
        "auf",
        "bei",
        "dem",
        "den",
        "der",
        "des",
        "die",
        "das",
        "im",
        "in",
        "ob",
        "ohne",
        "und",
        "von",
        "vor",
        "vorm",
        "unter",
        "zu",
        "zum",
        "zur",
    ]
)
# `la`, `le`, `las` and `los` only after one of these (``de la Palma``, but ``Puerto La Cruz``)
_PARTICLES = frozenset(
    ["da", "das", "de", "del", "der", "di", "do", "dos", "en", "na", "nad", "of", "pod", "sous", "upon", "van", "y"]
)
_ARTICLES = frozenset(["la", "las", "le", "les", "los"])
_ICAO_NAME = re.compile(r"E[DT][A-Z]{2}")
# `?` stands for a letter DWD could not write (``NAR?JAN-MAR``) and does not end a word
_TOKEN = re.compile(r"[^\W_]+(?:['?][^\W_]+)*|.", re.DOTALL)
_VOWELS = frozenset("AEIOUYÄÖÜÀÁÂÃÅÈÉÊËÌÍÎÏÒÓÔÕØÙÚÛ")


def _within(box: tuple[float, float, float, float], latitude: float | None, longitude: float | None) -> bool:
    if latitude is None or longitude is None:
        return False
    south, north, west, east = box
    return south <= latitude <= north and west <= longitude <= east


def fold_word(word: str) -> str:
    """Fold a word to the capitals without umlauts that the catalogues write: ``Groß`` -> ``GROSS``.

    >>> fold_word("Zürich"), fold_word("Groß")
    ('ZUERICH', 'GROSS')
    """
    return word.upper().replace("Ä", "AE").replace("Ö", "OE").replace("Ü", "UE").replace("ẞ", "SS")


@cache
def _words() -> dict[str, str]:
    text = files(_PACKAGE).joinpath(WORDS_FILE).read_text(encoding="utf-8")
    return {fold_word(line): line for line in text.splitlines() if line and not line.startswith("#")}


@cache
def _table() -> dict[tuple[str, str], str]:
    content = files(_PACKAGE).joinpath(TABLE_FILE).read_bytes()
    df = pl.read_csv(content, comment_prefix="#", infer_schema=False)
    return {
        (station_id, dwd_name): name
        for station_id, dwd_name, name in df.select("station_id", "dwd_name", "name").rows()
    }


def _capitalize(word: str) -> str:
    """Capitalize a word, keeping the letters after an apostrophe small but for ``L'Aquila`` and ``O'Higgins``."""
    parts = word.split("'")
    written = [parts[0].capitalize()]
    for previous, part in pairwise(parts):
        written.append(part.capitalize() if len(previous) == 1 else part.lower())
    text = "'".join(written)
    if len(text) > 3 and text.startswith("Mc"):
        text = "Mc" + text[2:].capitalize()
    return text


def _is_capitals(word: str) -> bool:
    """Say whether a word is written in capitals, an ``ß`` in it not counting (``WEIßENFELS``)."""
    return word.replace("ß", "").isupper()


class _Name:
    """One name of a catalogue, to be written token by token."""

    def __init__(self, name: str, latitude: float | None, longitude: float | None) -> None:
        self.tokens: list[str] = _TOKEN.findall(name)
        self.german = _within(_GERMAN_AREA, latitude, longitude)
        self.sharp_s = not _within(_SWITZERLAND, latitude, longitude)
        self.north_american = _within(_NORTH_AMERICA, latitude, longitude)
        self.french = _within(_FRANCE, latitude, longitude)
        self.written: list[str] = []

    def token(self, index: int) -> str:
        return self.tokens[index] if 0 <= index < len(self.tokens) else ""

    def write(self) -> str:
        for index, token in enumerate(self.tokens):
            self.written.append(self._write(index, token) if token[0].isalnum() else token)
        return "".join(self.written)

    def _previous_word(self) -> str:
        return next((token for token in reversed(self.written) if token[0].isalnum()), "")

    def _write(self, index: int, word: str) -> str:
        if any(char.isdigit() for char in word):
            # `GLOBAL1`, `ELTRA15`; `H4`, `NW-HR09` and `16N55W` are codes
            match = re.fullmatch(r"([^\W\d]{4,})(\d+)", word)
            return _capitalize(match[1]) + match[2] if match else word
        if not _is_capitals(word):
            # written by DWD already (``Kertajati``, ``wiesen``), but for a word such as ``WAEDENSwl``
            if word.islower() or word.istitle():
                return word
            word = word.upper()
        upper = word.upper()
        if upper in _SPECIAL:
            return _SPECIAL[upper]
        first = not any(token[0].isalnum() for token in self.tokens[:index])
        if self._is_code(index, upper, first=first):
            return upper
        if len(word) == 1:
            return self._letter(index, word, first=first)
        if not first and self._is_particle(index, word.lower()):
            return word.lower()
        return self._word(index, word, first=first)

    def _is_code(self, index: int, upper: str, *, first: bool) -> bool:
        """Say whether a word is a code, which stays in capitals."""
        previous, following = self.token(index - 1), self.token(index + 1)
        if upper in _CODES or upper in _ROMAN or (upper == "OF" and following == "-"):
            return True
        return (
            self.north_american
            and not first
            and upper in _STATES
            and previous in (" ", ",")
            and (following in ("", "/") or (following == "." and not self.token(index + 2)))
        )

    def _is_particle(self, index: int, particle: str) -> bool:
        """Say whether a word after the first is one that is written small (``ob der``, ``de la``)."""
        previous, following = self.token(index - 1), self.token(index + 1)
        if self.german and particle in _GERMAN_PARTICLES and previous in (" ", ".", "-") and following != "'":
            return True
        if previous not in (" ", "-") or following not in (" ", "-", "."):
            return False
        before = self._previous_word()
        # ``sur`` is "on" in France and "south" in Spanish (``Tenerife Sur``)
        return (
            particle in _PARTICLES
            or (particle == "sur" and self.french)
            or (particle in _ARTICLES and before in _PARTICLES)
        )

    def _word(self, index: int, word: str, *, first: bool) -> str:
        """Write a word that is no code, letter or particle."""
        upper = word.upper()
        if self.german:
            spelled = _words().get(fold_word(word))
            if spelled and ("ß" not in spelled or self.sharp_s):
                return spelled
        if self.token(index + 1) != "." and not _VOWELS.intersection(upper) and upper not in _SHORTENED_WORDS:
            return upper
        if "'" in word and not first:
            head, tail = word.split("'", 1)
            if head in ("D", "L"):  # ``Cortina d'Ampezzo``
                return f"{head.lower()}'{_capitalize(tail)}"
        return _capitalize(word)

    def _letter(self, index: int, letter: str, *, first: bool) -> str:
        """Write a single letter: the capital, but for ``a.d.``, ``o.d.``, ``b.`` and the like between words."""
        if first or not self.german or self.token(index + 1) != "." or self.token(index - 1) not in (" ", "."):
            return letter
        following = "".join(self.tokens[index + 2 : index + 4]).strip()
        if not following[:1].isalpha():
            return letter
        if (letter in "AIVO" and re.match(r"D\.", following)) or letter in "ABIV":
            return letter.lower()
        if letter == "D" and self._previous_word() in ("a", "i", "o", "v"):
            return "d"
        return letter


def write_case(name: str, latitude: float | None, longitude: float | None) -> str:
    """Write a name of the catalogue by the rules that need no table: the case, and the German words.

    >>> write_case("ROTHENBURG OB DER TA", 49.38, 10.18)
    'Rothenburg ob der Ta'
    >>> write_case("MOERS", 51.45, 6.62), write_case("BAD TOELZ", 47.76, 11.57)
    ('Moers', 'Bad Tölz')
    >>> write_case("UST'KAMCHATSK", 56.22, 162.47)
    "Ust'kamchatsk"
    """
    name = name.replace("&APOS;", "'")  # DMO writes the XML entity
    if _ICAO_NAME.fullmatch(name):
        return name
    return _Name(name, latitude, longitude).write()


def write_station_name(station_id: str, name: str, latitude: float | None, longitude: float | None) -> str:
    """Write the name of one station properly, by the table where it knows the station by this name."""
    return _table().get((station_id, name)) or write_case(name, latitude, longitude)


def write_station_names(df: pl.DataFrame) -> pl.DataFrame:
    """Write the ``name`` of a station catalogue properly, see the module's docstring."""
    if df.is_empty() or "name" not in df.columns:
        return df
    names = [
        None if name is None else write_station_name(station_id, name, latitude, longitude)
        for station_id, name, latitude, longitude in df.select(
            "station_id", "name", "latitude", "longitude"
        ).iter_rows()
    ]
    return df.with_columns(pl.Series("name", names, dtype=pl.String))
