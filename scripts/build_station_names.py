# Copyright (C) 2018-2026, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Build the files that `wetterdienst.provider.dwd.station_names` writes the station names with (GH-5105).

Sources, read when the script runs; the date goes into the header of each file:

- the station catalogues of DWD's MOSMIX and DMO (https://opendata.dwd.de), the names to write;
- the station lists of DWD's observations (https://opendata.dwd.de), whose names are written properly;
- GeoNames (https://www.geonames.org, CC BY 4.0), the static dump files ``cities500.zip`` (unpacked),
  ``alternateNamesV2.zip`` and ``countryInfo.txt`` of https://download.geonames.org/export/dump/, fetched once by
  hand into the folder given with ``--geonames``. Nothing of GeoNames is fetched by the script or by the library.

    uv run python scripts/build_station_names.py --geonames ~/geonames --report ~/report

``--report`` also writes every name before and after (``names.csv``) and the doubtful cases (``doubtful.csv``), which
are for a person to read before the new files are committed. `HAND_WORDS` and `HAND_NAMES` hold what a person has
decided; a finding in the report is fixed there or in the rules, never in the built files.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import math
import re
import unicodedata
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import polars as pl

from wetterdienst import Wetterdienst
from wetterdienst.provider.dwd import catalogue, station_names
from wetterdienst.provider.dwd.dmo import api as dmo_api
from wetterdienst.provider.dwd.station_names import fold_word, write_case

OUTPUT = Path(station_names.__file__).parent
# the catalogues cut a name at this many characters
CUT_AT = 20
OBSERVATION_DATASETS = (
    "daily/climate_summary",
    "daily/precipitation_more",
    "hourly/temperature_air",
    "hourly/wind",
    "10_minutes/temperature_air",
    "annual/climate_summary",
)

# Words of the German-speaking area that DWD's observation names do not spell, or spell in two ways. Checked one by
# one; a word that is written without an umlaut (Moers, Uelzen, Baesweiler) is not listed. Cut words
# (``Klä`` of ``Kläranlage``) are listed where only one spelling can follow.
HAND_WORDS = """
Allgäuer Baeckermüh Bäckermüh Bökenför Braunersgrün Bruckmühl Brünn Bünde Bürg Bürgstadt Bürstadt Cronhüt
Damüls Darß Dörenthe Domäne Dülmen Dürabuch Dürrnbachhorn Dürrweitzsch Elbemündung Galtür Göhl Gösgen
Gossensaß Gräfendor Großberghofen Großenlach Großenstein Großer Großglockner Großl Großmackenstedt
Großsägmühle Großschön Großweil Großziegenfeld Grüppenbühren Güdderath Gütsch Güttingen Hänchen Hanekenfähr
Hochsölden Höchstadt Höllengogel Höllgraben Hörmoos Hörnle Hörnli Hörschel Hohenpeiß Holzbüttgen
Holzschlägermatte Hürth Hüttenbus Jävenitz Käbschütztal Kannenbäcker Kindelbrück Kitzbühel Klä Klära Kläranl
Kläranla Kläranlag Köfering Köflach Köllit Königs Königss Könneren För Kü Öste Öster Köschinger Köslau
Kötschach Köttensd Kottmarhäuser Kremsmünster Kühmoos Kühroint Künzing Küste Lägern Laßnitzhöhe Lemförde
Lörrach Lösterbach Lüb Lüdge Lünne Mäkel Mandlesmü Marienhöhe Marköbel Meiß Meißen Möhlin Möhne Mönchpfiffel
Möslarnalm Moseltalbrücke Mühlb Mühleberg Mühlhaus Mühlleiten Naabbrücke Niedergräf Nördlingen Oberägeri
Österreich Österrei Ostönner Ottenhöfen Plöckenstein Plötzkau Pölten Pösing Pürschling Röckersbühl Rödelsee
Roßla Rübenbe Rücken Rüdersdorf Rüdighei Rünenberg Rüsselsheim Saalebrücke Säntis Salmünste Schäferh Schärding
Schmittenhöhe Schmölln Schnö Schöffelding Schöllkrippen Schönborner Schönbrun Schönes Schönteichen
Schrödelstein Schülp Schüpfheim Schwäb Söllitz Söllmnitz Spindlermühle Steinbeißen Straßburg Stünze Südl
Südlohn Swinemünde Tänikon Trübpl Türnitz Überwas Universität Untergrö Vöh Wädenswl Wartsteinhütte Weißenturm
Weißingen Wißkirchen Würenlingen Zürich
"""

# Names a person has decided, by station and by the catalogue's name of it
HAND_NAMES: dict[tuple[str, str], str] = {}

# The letters each language writes beyond ASCII; an accent from another language of a place is not taken
ALPHABETS = {
    "bs": "čćđšž",
    "ca": "àçéèíïòóúü",
    "cs": "áčďéěíňóřšťúůýž",
    "da": "æøåé",
    "de": "äöüß",
    "es": "áéíóúñü",
    "et": "äöõüšž",
    "eu": "ñ",
    "fi": "åäöšž",
    "fr": "àâæçéèêëîïôœùûüÿ",
    "gl": "áéíóúñü",
    "hr": "čćđšž",
    "hu": "áéíóöőúüű",
    "is": "áðéíóúýþæö",
    "it": "àèéìíîòóù",
    "lt": "ąčęėįšųūž",
    "lv": "āčēģīķļņšūž",
    "mt": "ċġħż",
    "nl": "éëïóöü",
    "no": "æøåé",
    "pl": "ąćęłńóśźż",
    "pt": "áâãàçéêíóôõú",
    "ro": "ăâîșțşţ",
    "sk": "áäčďéíĺľňóôŕšťúýž",
    "sl": "čšž",
    "sq": "çë",
    "sr": "čćđšž",
    "sv": "åäöé",
    "tr": "çğıİöşüâîû",
}
# the official languages taken of a country with more than one; of every other country the first one
LANGUAGES = {
    "BE": ("nl", "fr", "de"),
    "CH": ("de", "fr", "it"),
    "ES": ("es", "ca", "eu", "gl"),
    "FI": ("fi", "sv"),
    "IT": ("it", "de"),
    "LU": ("fr", "de"),
    "ME": ("sr",),
    "NO": ("no",),
}
# where a language of a country is spoken in some of its regions only, by GeoNames' admin1 code: a name of
# another region's language is another name of the place (Brügge for Brugge, Vitòria for Vitoria)
REGIONS = {
    ("BE", "VLG"): ("nl",),
    ("BE", "WAL"): ("fr", "de"),
    ("BE", "BRU"): ("nl", "fr"),
    ("CA", "10"): ("fr",),
    ("ES", "07"): ("es", "ca"),
    ("ES", "56"): ("es", "ca"),
    ("ES", "60"): ("es", "ca"),
    ("ES", "58"): ("es", "gl"),
    ("ES", "59"): ("es", "eu"),
    ("ES", "32"): ("es", "eu"),
    ("IT", "17"): ("it", "de"),
}
# Romanian writes a comma below, GeoNames often the cedilla
_COMMA_BELOW = str.maketrans("şţŞŢ", "șțȘȚ")
# where DWD also writes ``oe`` for ``ö`` and ``ø``, as for the German umlaut
SPELLED_OUT = {"DK", "FI", "IS", "NO", "SE"}
GENERIC_WORDS = frozenset(
    [
        "aero",
        "airport",
        "base",
        "cabo",
        "cape",
        "isla",
        "int",
        "intl",
        "lake",
        "monte",
        "mount",
        "nord",
        "norte",
        "port",
        "puerto",
        "saint",
        "san",
        "santa",
        "sud",
        "sur",
    ]
)
_PLAIN = str.maketrans({"ø": "o", "đ": "d", "ð": "d", "ł": "l", "ħ": "h", "\u0131": "i", "æ": "ae", "œ": "oe"})


def plain(text: str) -> str:
    """Fold to lower-case letters without accents."""
    decomposed = unicodedata.normalize("NFKD", text.casefold().translate(_PLAIN))
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def distance(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Distance in km, good enough within a few hundred km."""
    x = math.radians(b[1] - a[1]) * math.cos(math.radians(a[0]))
    return 6371 * math.hypot(x, math.radians(b[0] - a[0]))


class Grid:
    """Points by position, to find the ones near a station."""

    def __init__(self) -> None:
        self.cells: defaultdict[tuple[int, int], list] = defaultdict(list)

    def add(self, latitude: float, longitude: float, item: object) -> None:
        self.cells[int(latitude // 0.5), int(longitude // 0.5)].append(((latitude, longitude), item))

    def near(self, position: tuple[float, float], km: float) -> list[tuple[float, object]]:
        row, column = int(position[0] // 0.5), int(position[1] // 0.5)
        reach = 1 + int(km / (55 * max(math.cos(math.radians(position[0])), 0.15)))
        found = []
        for i in (-1, 0, 1):
            for j in range(-reach, reach + 1):
                for point, item in self.cells.get((row + i, column + j), []):
                    if (d := distance(position, point)) <= km:
                        found.append((d, item))
        return sorted(found, key=lambda entry: entry[0])


@dataclass
class Place:
    geonameid: str
    name: str
    country: str
    admin1: str
    population: int
    # names in a language of the country: name, language, preferred
    local: list[tuple[str, str, bool]] = field(default_factory=list)


def read_catalogues() -> list[tuple[str, str, float, float]]:
    """Every station of MOSMIX and DMO by id and the catalogue's own name, with its position."""
    # the names as DWD writes them: without the writing this script builds the files for
    catalogue.write_station_names = dmo_api.write_station_names = lambda df: df
    frames = [
        Wetterdienst.resolve("dwd", network)(parameters=[parameters]).all().df
        for network, parameters in (("mosmix", "hourly/small"), ("dmo", "hourly/icon"), ("dmo", "hourly/icon_eu"))
    ]
    df = pl.concat(frames).select("station_id", "name", "latitude", "longitude").drop_nulls("name")
    return df.unique(["station_id", "name"], keep="first").sort("station_id", "name").rows()


def read_observation_names() -> list[tuple[str, str, float, float]]:
    """The stations of DWD's observations, one row each."""
    frames = [
        Wetterdienst.resolve("dwd", "observation")(parameters=[parameters], periods=["historical", "recent"])
        .all()
        .df.select("station_id", "name", "latitude", "longitude")
        for parameters in OBSERVATION_DATASETS
    ]
    return pl.concat(frames).drop_nulls("name").unique("station_id", keep="first").sort("station_id").rows()


def read_places(folder: Path) -> tuple[Grid, dict[str, tuple[str, ...]]]:
    """The places of GeoNames with their names in the languages of their country."""
    languages = {}
    for line in (folder / "countryInfo.txt").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            columns = line.split("\t")
            codes = [code.split("-")[0] for code in columns[15].split(",") if code]
            languages[columns[0]] = LANGUAGES.get(columns[0], tuple(codes[:1]))
    languages["NO"] = ("no",)
    places: dict[str, Place] = {}
    grid = Grid()
    with (folder / "cities500.txt").open(encoding="utf-8") as handle:
        for line in handle:
            columns = line.rstrip("\n").split("\t")
            place = Place(columns[0], columns[1], columns[8], columns[10], int(columns[14] or 0))
            places[place.geonameid] = place
            grid.add(float(columns[4]), float(columns[5]), place)
    aliases = {"nb": "no", "nn": "no"}
    with zipfile.ZipFile(folder / "alternateNamesV2.zip") as archive, archive.open("alternateNamesV2.txt") as raw:
        for line in io.TextIOWrapper(raw, encoding="utf-8"):
            columns = line.rstrip("\n").split("\t")
            place = places.get(columns[1])
            language = aliases.get(columns[2], columns[2])
            # no colloquial and no historic names
            if place is None or language not in languages.get(place.country, ()) or "1" in columns[6:8]:
                continue
            place.local.append((columns[3], language, columns[4] == "1"))
    return grid, languages


def words_of(names: list[tuple[str, str, float, float]]) -> list[str]:
    """The words with an umlaut or ``ß`` that the names of the observations spell in one way only, and the hand's."""
    spellings: defaultdict[str, set[str]] = defaultdict(set)
    for _, name, _, _ in names:
        for word in re.findall(r"[^\W\d_]+", name):
            spellings[fold_word(word)].add(word.lower())
    words = {}
    for folded, forms in spellings.items():
        if len(forms) == 1 and len(folded) > 2:
            form = next(iter(forms))
            if set(form) & set("äöüß"):
                words[folded] = form[0].upper() + form[1:]
    words.update({fold_word(word): word for word in HAND_WORDS.split()})
    return sorted(words.values(), key=fold_word)


def key(name: str, *, spelled: bool) -> str:
    """A name as two catalogues can be compared: capitals, umlauts spelled out or dropped, spaces at marks gone."""
    text = fold_word(name) if spelled else plain(name).upper()
    return " ".join(re.sub(r"\s*([^\w\s])\s*", r"\1", text).split())


def from_observation(
    name: str,
    position: tuple[float, float],
    observations: Grid,
) -> tuple[str | None, str]:
    """The name of the same station in DWD's observation list, and why it is doubtful, if it is."""
    near = [
        (d, re.sub(r" +(?=-)", "", " ".join(other.split())))
        for d, other in observations.near(position, 10)
        if other != other.upper()
    ]
    same = [
        (d, other)
        for d, other in near
        if key(name, spelled=True) in (key(other, spelled=True), key(other, spelled=False))
    ]
    if not same and len(name) >= CUT_AT:
        same = [
            (d, other) for d, other in near if d <= 5 and key(other, spelled=True).startswith(key(name, spelled=True))
        ]
    if not same:
        return None, ""
    distinct = list(dict.fromkeys(other for _, other in same))
    doubt = f"observation names differ: {' | '.join(distinct)}" if len(distinct) > 1 else ""
    if same[0][0] > 5:
        doubt = doubt or f"observation station {same[0][0]:.1f} km away"
    return distinct[0], doubt


def align(written: str, candidate: str, *, spelled_out: bool) -> str | None:
    """Put the accents of a candidate onto the written words, letter by letter; None where the letters differ."""
    letters = [char for char in candidate if char.isalnum()]
    result = []
    index = 0
    for char in letters:
        forms = [plain(char)]
        if spelled_out and char.lower() in "öø":
            forms.insert(0, "oe")
        if spelled_out and char.lower() == "ä":
            forms.insert(0, "ae")
        while index < len(written) and not written[index].isalnum():
            result.append(written[index])
            index += 1
        for form in forms:
            if plain(written[index : index + len(form)]) == form and len(written[index : index + len(form)]) == len(
                form
            ):
                result.append(char.upper() if written[index].isupper() else char.lower())
                index += len(form)
                break
        else:
            return None
    if any(char.isalnum() for char in written[index:]):
        return None
    return "".join(result) + written[index:]


def variants(name: str) -> list[str]:
    """A name of a place as DWD may write it."""
    short = re.sub(r"^Saint(e?)\b", r"St\1", name)
    return [name] if short == name else [name, short]


def accented(
    run: str,
    position: tuple[float, float],
    places: Grid,
    languages: dict[str, tuple[str, ...]],
) -> tuple[str | None, str]:
    """The run of words with the accents of a place of that name nearby, and why it is doubtful, if it is."""
    found: list[tuple[int, str, str]] = []  # population, the run written as the place writes it, place
    plain_places: list[int] = []
    for _, place in places.near(position, 20):
        language = languages.get(place.country, ())
        if place.country == "ES":
            language = ("es",)
        elif place.country == "IT":
            language = ("it",)
        language = REGIONS.get((place.country, place.admin1), language)
        alphabet = set("".join(ALPHABETS.get(code, "") for code in language))
        if not alphabet:
            continue
        forms: dict[str, int] = {}
        veto = False
        names = [(name, preferred) for name, code, preferred in place.local if code in language]
        for name, preferred in [(place.name, False), *names]:
            for variant in variants(name.translate(_COMMA_BELOW) if place.country in ("MD", "RO") else name):
                # a letter of the alphabet as it is, else its small form: `İ` lowers to two code points
                letters = {char if char in alphabet else char.lower() for char in variant}
                if not {char for char in letters if not char.isascii()} <= alphabet:
                    continue
                written = align(run, variant, spelled_out=place.country in SPELLED_OUT)
                if written is None:
                    continue
                if written.isascii():
                    veto = veto or preferred
                else:
                    forms[written] = max(forms.get(written, 0), 2 if preferred else 1 if name == place.name else 0)
        if veto or not forms:
            if veto or align(run, place.name, spelled_out=False) is not None:
                plain_places.append(place.population)
            continue
        best = max(forms.values())
        found += [
            (place.population, form, f"{place.name}, {place.country}") for form, rank in forms.items() if rank == best
        ]
    if not found:
        return None, ""
    distinct = sorted({form for _, form, _ in found})
    if len(distinct) > 1:
        return None, f"places write it in several ways: {' | '.join(distinct)}"
    population = max(entry[0] for entry in found)
    if plain_places and max(plain_places) > population:
        return None, f"a bigger place nearby writes it without accents: {distinct[0]} left as {run}"
    return distinct[0], f"a place nearby writes it without accents, taken: {distinct[0]}" if plain_places else ""


def from_geonames(
    raw: str,
    written: str,
    position: tuple[float, float],
    places: Grid,
    languages: dict[str, tuple[str, ...]],
) -> tuple[str, list[str]]:
    """The written name with the accents of GeoNames, the longest runs of words first."""
    tokens = re.findall(r"[^\W_]+(?:'[^\W_]+)*|.", written)
    words = [index for index, token in enumerate(tokens) if token[0].isalnum()]
    # the last word of a cut name may be a piece of a word
    if len(raw) >= CUT_AT:
        words = words[:-1]
    taken: set[int] = set()
    doubts = []
    for length in range(len(words), 0, -1):
        for start in range(len(words) - length + 1):
            run_words = words[start : start + length]
            if taken.intersection(run_words):
                continue
            first, last = run_words[0], run_words[-1]
            run = "".join(tokens[first : last + 1])
            if sum(char.isalpha() for char in run) < 4 or (length == 1 and run.lower() in GENERIC_WORDS):
                continue
            # an English name of a city (``Mexico City``) is left as it is
            if "".join(tokens[last + 1 : last + 3]) == " City":
                continue
            new, doubt = accented(run, position, places, languages)
            if doubt:
                doubts.append(doubt)
            if new is not None:
                tokens[first : last + 1] = [new, *[""] * (last - first)]
                taken.update(run_words)
    return "".join(tokens), doubts


def write_file(path: Path, header: str, body: str) -> None:
    today = dt.datetime.now(dt.UTC).date().isoformat()
    path.write_text(
        f"# {header}\n# Built by scripts/build_station_names.py on {today}; do not edit.\n{body}", encoding="utf-8"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", maxsplit=1)[0])
    parser.add_argument("--geonames", type=Path, required=True, help="folder with the GeoNames dump files")
    parser.add_argument("--report", type=Path, help="folder for names.csv and doubtful.csv")
    args = parser.parse_args()

    stations = read_catalogues()
    observation_names = read_observation_names()
    places, languages = read_places(args.geonames)
    observations = Grid()
    for _, name, latitude, longitude in observation_names:
        observations.add(latitude, longitude, name)

    write_file(
        OUTPUT / station_names.WORDS_FILE,
        "Words of German station names, from the names of DWD's observation stations and checked by hand.",
        "".join(f"{word}\n" for word in words_of(observation_names)),
    )
    station_names._words.cache_clear()

    rows = []
    report = []
    doubtful = []
    for station_id, raw, latitude, longitude in stations:
        position = (latitude, longitude)
        default = write_case(raw, latitude, longitude)
        name, rule = default, "words" if default != write_case(raw, None, None) else "case"
        nearest = places.near(position, 50)
        country = nearest[0][1].country if nearest else ""
        observed, doubt = from_observation(raw, position, observations)
        # a doubt about which station it is does not matter where the rules alone write the same
        doubts = [doubt] if doubt and observed != default else []
        if (station_id, raw) in HAND_NAMES:
            name, rule = HAND_NAMES[station_id, raw], "hand"
        elif observed is not None:
            name, rule = observed, "observation"
        elif country != "DE":
            accents, found = from_geonames(raw, default, position, places, languages)
            doubts += found
            if accents != default:
                name, rule = accents, "geonames"
        if name == raw:
            rule = "unchanged"
        if name != default:
            rows.append((station_id, raw, name, rule))
        if len(raw) >= CUT_AT and rule != "observation":
            doubts.append("cut at 20 characters and not completed")
        if any(mark in raw for mark in "?_&"):
            doubts.append("odd character in the catalogue's name")
        report.append((station_id, raw, name, rule, country, latitude, longitude))
        doubtful += [(station_id, raw, name, rule, country, doubt) for doubt in doubts]

    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(("station_id", "dwd_name", "name", "rule"))
    writer.writerows(rows)
    write_file(
        OUTPUT / station_names.TABLE_FILE,
        "Station names from DWD's observation lists (rule observation) and with accents from GeoNames "
        "(https://www.geonames.org, CC BY 4.0, rule geonames).",
        buffer.getvalue(),
    )

    if args.report:
        args.report.mkdir(parents=True, exist_ok=True)
        for file_name, header, content in (
            ("names.csv", ("station_id", "before", "after", "rule", "country", "latitude", "longitude"), report),
            ("doubtful.csv", ("station_id", "before", "after", "rule", "country", "why"), doubtful),
        ):
            with (args.report / file_name).open("w", encoding="utf-8", newline="") as handle:
                writer = csv.writer(handle)
                writer.writerow(header)
                writer.writerows(content)
    print(Counter(entry[3] for entry in report), "rows in the table:", len(rows), "doubts:", len(doubtful))


if __name__ == "__main__":
    main()
