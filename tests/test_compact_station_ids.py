# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The compact format of `station_ids` (GH-4622): what its writer makes of the answer, read back by a reader of its own.

`tests/compact_reader.station_ids` is written from the grammar of `docs/usage/compact.md`. Answers are built by hand, in
the shape of the JSON of `/api/station-ids` (the `metadata` block and `StationIdSearchResult.to_dict()`), so that every
kind of row (an id that is null, a station that matched by an equivalence, a provider with no licence, a network that
failed) and every hostile text of a provider (a station's id and name, a licence, a warning, a message) comes back as it
went in, and no text of the answer makes a line of the format that is not one. What the real core makes of its stub
lists is held in `tests/ui/test_compact_station_ids.py`.
"""

from __future__ import annotations

import copy
import random
from typing import Any

import pytest

from tests.compact_reader import STATION_ID_KEYS, FormatError, id_words, parse, station_ids, warning_parts
from tests.test_compact import NASTY, structural
from wetterdienst.io import compact

PRODUCER = {
    "name": "wetterdienst",
    "version": "0.203.0",
    "repository": "https://github.com/earthobservations/wetterdienst",
    "documentation": "https://wetterdienst.readthedocs.io",
    "doi": "10.5281/zenodo.3960624",
}
DWD = {
    "provider": "dwd",
    "name_local": "Deutscher Wetterdienst",
    "name_english": "German Weather Service",
    "country": "Germany",
    "copyright": "© Deutscher Wetterdienst (DWD), Climate Data Center (CDC)",
    "url": "https://opendata.dwd.de/climate_environment/CDC/",
    "license": {
        "spdx_id": "CC-BY-4.0",
        "name": "Creative Commons Attribution 4.0 International",
        "url": "https://creativecommons.org/licenses/by/4.0/",
    },
    "attribution": "Source: Deutscher Wetterdienst",
}
NOAA = {
    "provider": "noaa",
    "name_local": "National Oceanic And Atmospheric Administration",
    "name_english": "National Oceanic And Atmospheric Administration",
    "country": "United States Of America",
    "copyright": "© NOAA, Global Historical Climatology Network",
    "url": "https://www.ncei.noaa.gov/pub/data/ghcn/daily/",
    "license": {
        "spdx_id": "CC0-1.0",
        "name": "Creative Commons Zero v1.0 Universal",
        "url": "https://creativecommons.org/publicdomain/zero/1.0/",
    },
    "attribution": "NOAA NCEI, Global Historical Climatology Network",
}


def _row(
    provider: str,
    network: str,
    station_id: str,
    name: str,
    **fields: Any,  # noqa: ANN401
) -> dict[str, Any]:
    """Give a row of the JSON, the way the core writes it: every key, a null for an id the station does not have."""
    return {
        "provider": provider,
        "network": network,
        "resolution": "daily",
        "dataset": "climate_summary",
        "station_id": station_id,
        "name": name,
        "latitude": 53.63,
        "longitude": 9.99,
        "elevation": 11.0,
        "wmo_id": "10147",
        "wigos_id": None,
        "icao_id": None,
        "matched_by": "wmo_id",
        "match": "direct",
        **fields,
    }


def _searched(provider: str, network: str, **fields: Any) -> dict[str, Any]:  # noqa: ANN401
    return {
        "provider": provider,
        "network": network,
        "resolution": "daily",
        "dataset": "data",
        "ids": ["wmo_id"],
        "status": "searched",
        "stations_with_ids": 0,
        "message": None,
        **fields,
    }


def _block(
    rows: list[dict[str, Any]],
    *,
    providers: list[dict[str, Any]] | None = None,
    searched: list[dict[str, Any]] | None = None,
    warnings: list[dict[str, Any]] | None = None,
    **request: Any,  # noqa: ANN401
) -> dict[str, Any]:
    """Build the `metadata` block of an answer of `station_ids` for these rows, as `StationIdsMetadata` dumps it."""
    searched = searched if searched is not None else [_searched("dwd", "observation", stations_with_ids=len(rows))]
    providers = providers if providers is not None else [DWD]
    return {
        "api_version": "1",
        "schema_version": "1",
        "retrieved_at": "2026-12-05T08:31:30.642674+00:00",
        "producer": PRODUCER,
        "processing_note": "Processed by wetterdienst: the stations were selected by the id searched for.",
        "request": {
            "wmo_id": ["10147"],
            "wigos_id": [],
            "icao_id": [],
            "provider": None,
            "network": None,
            "also_searched": {"wmo_id": [], "wigos_id": ["0-20000-0-10147"]},
            **request,
        },
        "counts": {
            "stations": len(rows),
            "stations_matched": len(rows),
            "providers": len(providers),
            "networks_searched": len(searched),
            "networks_answered": sum(1 for network in searched if network["status"] == "searched"),
        },
        "searched": searched,
        "providers": providers,
        "warnings": warnings or [],
    }


def _round_trip(block: dict[str, Any], rows: list[dict[str, Any]]) -> tuple[str, dict[str, Any]]:
    """Write an answer as compact text and read it back."""
    text = compact.station_ids_text(block, rows)
    return text, station_ids(parse(text))


def _holds(block: dict[str, Any], rows: list[dict[str, Any]], read: dict[str, Any]) -> None:
    """Hold the text read back to the JSON field by field: the block, the rows, the providers, the networks."""
    request = block["request"]
    assert read["request"] == {key: request[key] for key in ("wmo_id", "wigos_id", "icao_id", "provider", "network")}
    assert read["also_searched"] == request["also_searched"]
    assert read["counts"] == block["counts"]
    assert read["processing"] == block["processing_note"]
    assert read["producer"] == {key: block["producer"][key] for key in ("name", "version", "doi")}
    assert (read["api_version"], read["schema_version"]) == (block["api_version"], block["schema_version"])
    assert read["warnings"] == [(w["code"], w["message"]) for w in block["warnings"]]
    assert read["stations"] == [{key: row.get(key) for key in STATION_ID_KEYS} for row in rows]
    assert read["providers"] == block["providers"]
    assert read["searched"] == block["searched"]
    assert read["rows"] == len(rows)


HAMBURG_ROWS = [
    _row(
        "dwd",
        "mosmix",
        "10147",
        "HAMBURG-FU.",
        resolution="hourly",
        dataset="small",
        icao_id="EDDH",
        matched_by="icao_id",
    ),
    _row("dwd", "observation", "01975", "Hamburg-Fuhlsbüttel", match="equivalent"),
    _row("noaa", "ghcn", "GM000010147", "HAMBURG FUHLSBUETTEL", dataset="data", match="equivalent"),
]
HAMBURG_SEARCHED = [
    _searched("dwd", "observation", dataset="climate_summary", ids=["wmo_id", "wigos_id"], stations_with_ids=1),
    _searched("dwd", "mosmix", resolution="hourly", dataset="small", ids=["wmo_id", "icao_id"], stations_with_ids=1),
    _searched("noaa", "ghcn", stations_with_ids=1),
    _searched("knmi", "observation", ids=["wmo_id", "wigos_id"], stations_with_ids=0),
]


def _hamburg(**request: Any) -> tuple[dict[str, Any], list[dict[str, Any]]]:  # noqa: ANN401
    block = _block(
        HAMBURG_ROWS,
        providers=[DWD, NOAA],
        searched=HAMBURG_SEARCHED,
        **{"icao_id": ["EDDH"], "wmo_id": [], **request},
    )
    return block, copy.deepcopy(HAMBURG_ROWS)


# --- the shape ---------------------------------------------------------------------------------------------------


def test_the_answer_is_the_first_line_a_header_and_the_tables_in_this_order() -> None:
    """The stations, their providers and licences, the networks asked: and the end line counts the stations."""
    block, rows = _hamburg()

    text, read = _round_trip(block, rows)

    parsed = parse(text)
    assert text.startswith("# wetterdienst-compact/1 station_ids\n")
    assert [key for key, _ in parsed.header] == [
        "request",
        "also_searched",
        "counts",
        "processing",
        "producer",
        "retrieved",
        "api_version",
        "schema_version",
        "warnings",
    ]
    assert [table.heading for table in parsed.tables] == ["stations", "providers", "licenses", "searched"]
    assert parsed.end == "rows=3"
    _holds(block, rows, read)


def test_the_header_says_what_was_asked_in_the_words_of_a_call() -> None:
    """Ids are comma-separated lists, `key=a,b`, and the filters are words: what a model writes into the next call."""
    block, rows = _hamburg(wmo_id=["10147", "10381"], icao_id=["EDDH"], provider="dwd", network="observation")
    block["request"]["also_searched"] = {"wmo_id": ["10147"], "wigos_id": ["0-20000-0-10147", "0-20000-0-10381"]}

    text, read = _round_trip(block, rows)

    parsed = parse(text)
    assert parsed.get("request") == "wmo_id=10147,10381 icao_id=EDDH provider=dwd network=observation"
    assert parsed.get("also_searched") == "wmo_id=10147 wigos_id=0-20000-0-10147,0-20000-0-10381"
    assert parsed.get("counts") == "stations=3 stations_matched=3 providers=2 networks_searched=4 networks_answered=4"
    _holds(block, rows, read)


def test_an_equivalence_that_added_no_id_has_no_also_searched_line() -> None:
    """The line is there only where an id was searched besides the ones given."""
    block, rows = _hamburg()
    block["request"]["also_searched"] = {"wmo_id": [], "wigos_id": []}

    text, read = _round_trip(block, rows)

    assert parse(text).get("also_searched") is None
    _holds(block, rows, read)


def test_the_ids_of_a_station_stay_in_every_row_and_what_every_row_shares_is_an_attribute() -> None:
    """A model copies the ids out of the row: they are never lifted. `matched_by` and `match` are, as `dataset` is."""
    rows = [
        _row("dwd", "observation", "01975", "Hamburg-Fuhlsbüttel"),
        _row("dwd", "mosmix", "10147", "HAMBURG-FU.", icao_id="EDDH"),
    ]
    block = _block(rows, wmo_id=["10147"])

    text, read = _round_trip(block, rows)

    table = parse(text).table("stations")
    assert table.attribute("matched_by") == "wmo_id"
    assert table.attribute("match") == "direct"
    assert table.attribute("elevation_m") == "11"
    assert table.attribute("wmo_id") is None
    assert table.columns[:3] == ["provider", "network", "station_id"]
    assert "wmo_id" in table.columns
    assert [row[table.columns.index("wmo_id")] for row in table.rows] == ["10147", "10147"]
    # a key that is null in every row is no column: wigos_id
    assert "wigos_id" not in table.columns
    _holds(block, rows, read)


def test_the_provider_and_the_network_are_in_every_row_even_where_every_row_has_the_same() -> None:
    """A row is a station of a network: `provider` and `network` are never lifted into an attribute."""
    rows = [_row("dwd", "observation", "01975", "A"), _row("dwd", "observation", "01976", "B")]
    block = _block(rows)

    text, read = _round_trip(block, rows)

    table = parse(text).table("stations")
    assert table.attribute("provider") is None
    assert table.attribute("network") is None
    assert [row[:3] for row in table.rows] == [["dwd", "observation", "01975"], ["dwd", "observation", "01976"]]
    _holds(block, rows, read)


def test_a_station_of_a_list_without_a_position_has_empty_cells_and_reads_back_as_null() -> None:
    """A null is an empty cell; a name, an elevation, a latitude can each be null."""
    rows = [
        _row("dwd", "observation", "01975", "A", latitude=None, longitude=None, elevation=None),
        _row("noaa", "ghcn", "GM1", "B"),
    ]
    block = _block(rows, providers=[DWD, NOAA])

    _, read = _round_trip(block, rows)

    _holds(block, rows, read)
    assert read["stations"][0]["latitude"] is None
    assert read["stations"][1]["latitude"] == 53.63


def test_an_answer_with_no_station_is_a_header_the_networks_asked_and_no_table_of_stations() -> None:
    """No row means no listed station has the id: the header and `searched` still say what was asked."""
    block = _block([], providers=[], searched=[_searched("dwd", "observation"), _searched("dwd", "mosmix")])

    text, read = _round_trip(block, [])

    parsed = parse(text)
    assert [table.heading for table in parsed.tables] == ["searched"]
    assert parsed.end == "rows=0"
    _holds(block, [], read)


def test_a_provider_without_terms_or_a_credit_line_says_so() -> None:
    """A null licence is an empty cell; a null credit line too; both read back as null."""
    bare = {**DWD, "license": None, "attribution": None}
    block, rows = _hamburg()
    block["providers"] = [bare, NOAA]

    text, read = _round_trip(block, rows)

    _holds(block, rows, read)
    assert read["providers"][0]["license"] is None
    assert read["providers"][0]["attribution"] is None
    assert parse(text).table("licenses").rows[0][0] == "CC0-1.0"


def test_two_providers_with_one_licence_say_it_once() -> None:
    """The table of licences has each licence once, as in `providers`."""
    block, rows = _hamburg()
    block["providers"] = [DWD, {**NOAA, "license": DWD["license"]}]

    text, read = _round_trip(block, rows)

    assert [row[0] for row in parse(text).table("licenses").rows] == ["CC-BY-4.0"]
    _holds(block, rows, read)


def test_no_provider_has_no_providers_table() -> None:
    """An answer with no station names no provider, and has no licence to give."""
    block = _block([], providers=[])

    text, _ = _round_trip(block, [])

    assert [table.heading for table in parse(text).tables] == ["searched"]


# --- the networks asked ----------------------------------------------------------------------------------------


def test_a_network_that_failed_or_was_left_out_says_why_and_the_status_is_in_its_row() -> None:
    """`status` is lifted only where every row has it; a message is a column only where some network has one."""
    searched = [
        _searched("dwd", "observation", stations_with_ids=1),
        _searched("knmi", "observation", status="not-configured", stations_with_ids=None, message="no key"),
        _searched("noaa", "ghcn", status="failed", stations_with_ids=None, message="could not read, 503"),
        _searched(
            "imgw",
            "x",
            resolution=None,
            dataset=None,
            ids=[],
            status="failed",
            stations_with_ids=None,
            message="it cannot be imported on this server: the module 'x' is missing",
        ),
    ]
    warnings = [
        {"code": "network-failed", "message": "noaa/ghcn could not be read: 503"},
        {"code": "network-not-configured", "message": "knmi/observation needs a key"},
    ]
    rows = [_row("dwd", "observation", "01975", "A")]
    block = _block(rows, searched=searched, warnings=warnings)

    text, read = _round_trip(block, rows)

    parsed = parse(text)
    table = parsed.table("searched")
    assert table.attribute("status") is None
    assert "status" in table.columns
    assert "message" in table.columns
    assert [code for code, _ in parsed.warnings()] == ["network-failed", "network-not-configured"]
    assert parsed.get("warnings") is None
    _holds(block, rows, read)


def test_what_every_network_has_is_an_attribute_of_searched_and_a_column_that_is_null_is_left_out() -> None:
    """`status` of every row (`searched`) is one line, `message` null everywhere is no column."""
    block, rows = _hamburg()

    text, read = _round_trip(block, rows)

    table = parse(text).table("searched")
    assert table.attribute("status") == "searched"
    assert "message" not in table.columns
    assert table.columns[:2] == ["provider", "network"]
    assert [row[:2] for row in table.rows] == [[s["provider"], s["network"]] for s in HAMBURG_SEARCHED]
    _holds(block, rows, read)


def test_the_ids_a_list_fills_are_one_cell_joined_by_a_bar() -> None:
    """`wmo_id|wigos_id`: a closed set of words, as the continents of an extent."""
    block, rows = _hamburg()

    text, _ = _round_trip(block, rows)

    table = parse(text).table("searched")
    assert [row[table.columns.index("ids")] for row in table.rows] == [
        "wmo_id|wigos_id",
        "wmo_id|icao_id",
        "wmo_id",
        "wmo_id|wigos_id",
    ]


# --- warnings and the cut --------------------------------------------------------------------------------------


def test_every_warning_is_a_line_of_the_header_with_its_whole_text() -> None:
    """The note of a cut answer is one of them, as in every other tool."""
    note = "The answer was cut to stay within 40,000 characters: the first 12 of 400 stations are returned."
    block, rows = _hamburg()
    block["warnings"] = [
        {"code": "network-rate-limited", "message": "noaa/ghcn answered 429; retry after 30 s"},
        {"code": "answer-truncated", "message": note},
    ]

    text, read = _round_trip(block, rows)

    parsed = parse(text)
    assert parsed.warnings() == [
        ("network-rate-limited", "noaa/ghcn answered 429; retry after 30 s"),
        ("answer-truncated", note),
    ]
    assert f"\n# warning answer-truncated: {note}\n" in text
    _holds(block, rows, read)


def test_a_warning_that_names_stations_is_round_tripped_with_the_stations_it_names() -> None:
    """`station-file-unchecked` names the GHCN stations whose data file could not be checked: the text says them."""
    message = "the data file of a station of noaa/ghcn could not be checked, so its row is kept"
    block, rows = _hamburg()
    block["warnings"] = [
        {"code": "station-file-unchecked", "message": message, "stations": ["GM1", "GM2"]},
        {"code": "network-failed", "message": "dmi/observation could not be read", "stations": []},
    ]

    text, read = _round_trip(block, rows)

    parsed = parse(text)
    assert parsed.warnings() == [
        ("station-file-unchecked", f"{message} [stations GM1,GM2]"),
        ("network-failed", "dmi/observation could not be read"),
    ]
    assert [warning_parts(warning)[::2] for _, warning in read["warnings"]] == [
        (message, ["GM1", "GM2"]),
        ("dmi/observation could not be read", []),
    ]
    assert f"\n# warning station-file-unchecked: {message} [stations GM1,GM2]\n" in text
    # a message that already names its stations has no tail
    block["warnings"] = [{"code": "x", "message": "GM1 and GM2 were not checked", "stations": ["GM1", "GM2"]}]
    _, again = _round_trip(block, rows)
    assert again["warnings"] == [("x", "GM1 and GM2 were not checked")]


def test_a_warning_that_names_a_parameter_or_stations_says_them_as_the_other_tools_do() -> None:
    """`warning_text` is the one writer of a warning line."""
    block, rows = _hamburg()
    block["warnings"] = [{"code": "x", "message": "something", "stations": ["01975"], "parameter": "p"}]

    text, _ = _round_trip(block, rows)

    assert parse(text).warnings() == [("x", "something [parameter p; stations 01975]")]


# --- the reader ------------------------------------------------------------------------------------------------


def test_the_reader_refuses_what_a_writer_must_never_make() -> None:
    """Two tables of stations, a word it cannot place, the text of another tool."""
    block, rows = _hamburg()
    text = compact.station_ids_text(block, rows)
    with pytest.raises(FormatError):
        station_ids(parse(text.replace("station_ids\n", "stations\n", 1)))
    with pytest.raises(FormatError):
        station_ids(parse(text.replace("# request: icao_id=EDDH", "# request: icao_id=EDDH color=red", 1)))
    with pytest.raises(FormatError):
        id_words("icao_id=EDDH icao_id=EDDB")
    with pytest.raises(FormatError):
        id_words('icao_id="EDDH"x')


# --- hostile text ----------------------------------------------------------------------------------------------


def _random_answer(seed: int) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Make an answer with hostile text in every free field: ids, names, positions that are null, licences, messages."""
    rnd = random.Random(4622_0 + seed)  # noqa: S311 - a seeded test of a format, no secret

    def text() -> str:
        return rnd.choice([*NASTY, "plain text", "© A, B", "Źródłem"])

    def word() -> str:
        return rnd.choice([item for item in NASTY if item] + ["dwd", "x1"])

    def maybe(value: Any) -> Any:  # noqa: ANN401
        return rnd.choice([None, value])

    providers = []
    for index in range(rnd.randint(0, 3)):
        name = rnd.choice([f"p{index}", word() + str(index)])
        licensed = rnd.random() < 0.7
        providers.append(
            {
                "provider": name,
                "name_local": text(),
                "name_english": text(),
                "country": text(),
                "copyright": text(),
                "url": text(),
                "license": {
                    "spdx_id": rnd.choice([None, "CC-BY-4.0", "CC0-1.0"]),
                    "name": rnd.choice([text() or "n", "Creative Commons"]) + str(rnd.randint(0, 1)),
                    "url": text(),
                }
                if licensed
                else None,
                "attribution": maybe(text()),
            }
        )
    rows = []
    for _ in range(rnd.randint(0, 6)):
        rows.append(
            _row(
                word() + "p",
                word() + "n",
                text() or "x",
                maybe(text()),
                resolution=rnd.choice(["daily", word()]),
                dataset=rnd.choice(["data", word()]),
                latitude=maybe(rnd.choice([53.63, -12.5, 0.0, 1e-7])),
                longitude=maybe(rnd.choice([9.99, -170.25, 180.0])),
                elevation=maybe(rnd.choice([11.0, -3.5, 4000.0])),
                wmo_id=maybe(text() or "1"),
                wigos_id=maybe(text() or "1"),
                icao_id=maybe(text() or "1"),
                matched_by=rnd.choice(["wmo_id", "wigos_id", "icao_id"]),
                match=rnd.choice(["direct", "equivalent"]),
            )
        )
    searched = []
    for index in range(rnd.randint(1, 5)):
        failed = rnd.random() < 0.3
        searched.append(
            _searched(
                word() + "p",
                f"n{index}",
                resolution=maybe(word()),
                dataset=maybe(word()),
                ids=rnd.sample(["wmo_id", "wigos_id", "icao_id"], rnd.randint(0, 3)),
                status="failed" if failed else "searched",
                stations_with_ids=None if failed else rnd.randint(0, 5),
                message=text() if failed else None,
            )
        )
    block = _block(
        rows,
        providers=providers,
        searched=searched,
        warnings=[{"code": "network-failed", "message": text()} for _ in range(rnd.randint(0, 3))],
        wmo_id=[text() for _ in range(rnd.randint(0, 3))],
        wigos_id=[text() for _ in range(rnd.randint(0, 2))],
        icao_id=[text() for _ in range(rnd.randint(0, 2))],
        provider=maybe(word()),
        network=maybe(word()),
    )
    block["request"]["also_searched"] = {
        "wmo_id": [text() for _ in range(rnd.randint(0, 2))],
        "wigos_id": [text() for _ in range(rnd.randint(0, 2))],
    }
    block["processing_note"] = text()
    return block, rows


@pytest.mark.parametrize("seed", range(80))
def test_a_random_answer_with_hostile_text_in_every_field_reads_back_exactly(seed: int) -> None:
    """Random ids, names, nulls, licences, networks and warnings, a forged line included: all come back."""
    block, rows = _random_answer(seed)
    # a provider is told apart by its name in the table of licences' keys, and two stations by the row: the writer is
    # held to what the JSON can hold, which is what the test makes
    if len({provider["provider"] for provider in block["providers"]}) != len(block["providers"]):
        pytest.skip("two providers of one name")

    text, read = _round_trip(block, rows)

    _holds(block, rows, read)
    assert text.splitlines() == text.split("\n")[:-1]


@pytest.mark.parametrize("hostile", NASTY)
def test_no_text_of_an_answer_forges_a_line_of_it(hostile: str) -> None:
    """An id, a name, a licence, a credit line, a message and a warning come back as the text they are."""
    word = hostile or "x"
    provider = {
        **DWD,
        "name_english": hostile,
        "attribution": hostile,
        "license": {"spdx_id": None, "name": word, "url": hostile},
        "url": hostile,
    }
    rows = [_row("dwd", "observation", word, hostile, wmo_id=word, icao_id=word)]
    searched = [_searched("dwd", "observation", status="failed", stations_with_ids=None, message=hostile)]
    block = _block(
        rows,
        providers=[provider],
        searched=searched,
        warnings=[{"code": "network-failed", "message": hostile}],
        wmo_id=[word],
        icao_id=[word, "EDDH"],
    )
    block["processing_note"] = hostile

    text, read = _round_trip(block, rows)

    _holds(block, rows, read)
    parsed = parse(text)
    # every line that starts a structure is the format's: the first line, the header, the headings, the end line
    assert len(parsed.header) == len(text.split("\n\n")[0].split("\n")[1:])
    assert sum(1 for line in structural(text) if line.startswith("## ")) == 4
    assert sum(1 for line in structural(text) if line.startswith("# end ")) == 1
    assert sum(1 for line in structural(text) if line.startswith("# wetterdienst-compact/")) == 1
    assert text.splitlines() == text.split("\n")[:-1]


@pytest.mark.parametrize("hostile", ["EDD H", "A,B", '"quoted"', "x=y", "tab\there", "#", "é", "a b,c d"])
def test_an_id_with_a_space_a_comma_or_a_quote_is_a_json_string_in_the_request_line(hostile: str) -> None:
    """A word of the request is `key=a,b`: an id that could end a word or an item is quoted, and reads back."""
    block, rows = _hamburg(icao_id=[hostile, "EDDH"], wmo_id=[])

    text, read = _round_trip(block, rows)

    assert read["request"]["icao_id"] == [hostile, "EDDH"]
    line = next(line for line in text.splitlines() if line.startswith("# request: "))
    # one word for the key, whatever the ids hold
    assert line.count("icao_id=") == 1


def test_a_request_line_whose_ids_hold_a_backslash_is_a_json_string_as_a_whole_and_its_ids_are_again() -> None:
    """`text_value` quotes the line that could be misread, and the ids inside it are quoted by their own rule."""
    block, rows = _hamburg(icao_id=["back\\slash", "A B"], wmo_id=[])

    text, read = _round_trip(block, rows)

    assert read["request"]["icao_id"] == ["back\\slash", "A B"]
    line = next(line for line in text.splitlines() if line.startswith("# request: "))
    assert line.startswith('# request: "')
