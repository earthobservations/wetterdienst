# Copyright (C) 2018-2026, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Build the file of the other names of places that the search by station name reads (GH-5106).

The source is GeoNames (https://www.geonames.org, CC BY 4.0): the static dump files ``cities500.zip`` (unpacked),
``alternateNamesV2.zip`` and ``countryInfo.txt`` of https://download.geonames.org/export/dump/, fetched once by hand
into the folder given with ``--geonames``. Nothing of GeoNames is fetched by the script or by the library. The date the
script runs is written into the header of the file.

    uv run python scripts/build_place_names.py --geonames ~/geonames

Taken are the places of at least `MIN_POPULATION` people that go by more than one name in Latin letters, or by one
that is spelled in two ways: the name of GeoNames, the English and German names, and those in the first two languages
of the country. Former names are kept
(Alma-Ata, Bombay, Danzig), since catalogues use them; colloquial ones are not.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import gzip
import io
import unicodedata
import zipfile
from pathlib import Path

from wetterdienst.util import place_names
from wetterdienst.util.names import fold_name
from wetterdienst.util.place_names import words

OUTPUT = Path(place_names.__file__).parent / place_names.PLACES_FILE
MIN_POPULATION = 1000


def is_latin(name: str) -> bool:
    return all(not char.isalpha() or "LATIN" in unicodedata.name(char, "") for char in name)


def other_names(names: list[str]) -> list[str]:
    """Return the names that the matching tells apart: each adds a folded form the ones before it do not have."""
    kept, seen = [], set()
    for name in names:
        if len(name) < 3 or not is_latin(name) or any(char.isdigit() or char == "|" for char in name):
            continue
        forms = {words(form) for form in fold_name(name)}
        if not forms <= seen:
            kept.append(name)
            seen |= forms
    # one name with two spellings is enough: ``Zürich`` folds to ``zurich`` and ``zuerich``
    return kept if len(seen) > 1 else []


def read_places(folder: Path) -> list[tuple[float, float, int, list[str]]]:
    languages = {}
    for line in (folder / "countryInfo.txt").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            columns = line.split("\t")
            local = [code.split("-")[0] for code in columns[15].split(",") if code][:2]
            languages[columns[0]] = {"en", "de", *local}
    places = {}
    with (folder / "cities500.txt").open(encoding="utf-8") as handle:
        for line in handle:
            columns = line.rstrip("\n").split("\t")
            population = int(columns[14] or 0)
            if population >= MIN_POPULATION:
                position = (float(columns[4]), float(columns[5]))
                places[columns[0]] = (position, population, columns[8], [columns[1]])
    with zipfile.ZipFile(folder / "alternateNamesV2.zip") as archive, archive.open("alternateNamesV2.txt") as raw:
        for line in io.TextIOWrapper(raw, encoding="utf-8"):
            columns = line.rstrip("\n").split("\t")
            place = places.get(columns[1])
            # no colloquial names
            if place is not None and columns[2] in languages.get(place[2], {"en", "de"}) and columns[6] != "1":
                place[3].append(columns[3])
    rows = []
    for (latitude, longitude), population, _, names in places.values():
        kept = other_names(names)
        if kept:
            rows.append((round(latitude, 2), round(longitude, 2), population, kept))
    return sorted(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", maxsplit=1)[0])
    parser.add_argument("--geonames", type=Path, required=True, help="folder with the GeoNames dump files")
    args = parser.parse_args()

    rows = read_places(args.geonames)
    buffer = io.StringIO()
    today = dt.datetime.now(dt.UTC).date().isoformat()
    buffer.write("# Names of places from GeoNames (https://www.geonames.org), CC BY 4.0.\n")
    buffer.write(f"# Built by scripts/build_place_names.py on {today}; do not edit.\n")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(("latitude", "longitude", "population", "names"))
    writer.writerows((*row[:3], "|".join(row[3])) for row in rows)
    # no time of writing in the header of the archive, so that the same input gives the same bytes
    OUTPUT.write_bytes(gzip.compress(buffer.getvalue().encode(), 9, mtime=0))
    print(f"{len(rows)} places, {OUTPUT.stat().st_size} bytes")


if __name__ == "__main__":
    main()
