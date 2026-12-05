# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The compact format of `issues` (GH-4622): what its writer makes of the answer, read back by a reader of its own.

`tests/compact_reader.issues` is written from the grammar of `docs/usage/compact.md`. Answers are built by hand, in the
shape of the JSON of `/api/issues` (the `metadata` block and the list of the runs), so that every kind of run (a whole
hour, a time with seconds, a long list), an empty answer and every hostile text of a provider (a licence, a credit line,
a station id, a warning) comes back as it went in, and no text of the answer makes a line of the format that is not one.
What the real core makes of its stub listings is held in `tests/ui/test_compact_issues.py`.
"""

from __future__ import annotations

import datetime as dt
import json
import random
from typing import Any

import pytest

from tests.compact_reader import FormatError, issues, parse, warning_parts
from tests.test_compact import NASTY, structural
from wetterdienst.io import compact
from wetterdienst.util.datetime import format_timestamp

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
    "url": "https://opendata.dwd.de/weather/local_forecasts/mos/",
    "license": {
        "spdx_id": "CC-BY-4.0",
        "name": "Creative Commons Attribution 4.0 International",
        "url": "https://creativecommons.org/licenses/by/4.0/",
    },
    "attribution": "Source: Deutscher Wetterdienst",
}
#: the runs of MOSMIX-L of Hamburg-Fuhlsbüttel, as the library writes them: UTC, microseconds, `+00:00`
RUNS = [
    format_timestamp(dt.datetime(2026, 12, 4, 15, tzinfo=dt.UTC)),
    format_timestamp(dt.datetime(2026, 12, 4, 21, tzinfo=dt.UTC)),
    format_timestamp(dt.datetime(2026, 12, 5, 3, tzinfo=dt.UTC)),
    format_timestamp(dt.datetime(2026, 12, 5, 9, tzinfo=dt.UTC)),
]


def _block(
    runs: list[str],
    *,
    station: str = "10147",
    provider: dict[str, Any] | None = None,
    warnings: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build the `metadata` block of an answer of `issues` for these runs, as `issues_metadata` dumps it."""
    return {
        "api_version": "1",
        "schema_version": "1",
        "retrieved_at": "2026-12-05T09:44:31.642674+00:00",
        "data_updated_at": None,
        "provider": provider or DWD,
        "producer": PRODUCER,
        "processing_note": "Processed by wetterdienst: the provider's data was reshaped into a uniform table.",
        "request": {
            "provider": "dwd",
            "network": "mosmix",
            "parameters": [],
            "periods": [],
            "start": None,
            "end": None,
            "stations": {"filter": "by_station_id", "count": 1, "ids": [station]},
        },
        "counts": {"stations": 1, "rows": len(runs)},
        "crs": {"name": "WGS 84", "code": "EPSG:4326"},
        "warnings": warnings or [],
    }


def _round_trip(block: dict[str, Any], runs: list[str]) -> tuple[str, dict[str, Any]]:
    """Write an answer as compact text and read it back."""
    text = compact.issues_text(block, runs)
    return text, issues(parse(text))


def _holds(block: dict[str, Any], runs: list[str], read: dict[str, Any]) -> None:
    """Hold the text read back to the JSON field by field: the runs, the counts, the block."""
    provider = block["provider"]
    license_ = provider["license"]
    assert read["issues"] == runs
    assert read["rows"] == len(runs)
    # the provider's English name and its network, as the JSON's block has them
    request = block["request"]
    assert read["provider"] == f"{provider['name_english']} ({request['provider']}/{request['network']})"
    assert read["station"] == ",".join(block["request"]["stations"]["ids"])
    assert read["counts"] == block["counts"]
    assert read["processing"] == block["processing_note"]
    assert read["attribution"] == (provider["attribution"] or "none stated")
    assert read["source"] == provider["url"]
    assert read["producer"] == {key: block["producer"][key] for key in ("name", "version", "doi")}
    assert (read["api_version"], read["schema_version"]) == (block["api_version"], block["schema_version"])
    assert read["retrieved"] == "2026-12-05T09:44Z"
    assert read["warnings"] == [(w["code"], w["message"]) for w in block["warnings"]]
    if license_ is None:
        assert read["license"] == "not stated by the provider"
    else:
        # the URL of the terms is written where there is one
        assert read["license"] == (license_["spdx_id"] or license_["name"]) + (
            f" {license_['url']}" if license_["url"] else ""
        )


# --- what the text is -------------------------------------------------------------------------------------------------


def test_the_runs_of_a_station_are_one_table_of_one_column_and_the_header_says_whose_they_are() -> None:
    """The text, whole: the header of the other tools, the station, the counts and the versions, then the runs."""
    text = compact.issues_text(_block(RUNS), RUNS)

    assert text == (
        "# wetterdienst-compact/1 issues\n"
        "# provider: German Weather Service (dwd/mosmix)\n"
        "# license: CC-BY-4.0 https://creativecommons.org/licenses/by/4.0/\n"
        "# attribution: Source: Deutscher Wetterdienst\n"
        "# source: https://opendata.dwd.de/weather/local_forecasts/mos/\n"
        "# processing: Processed by wetterdienst: the provider's data was reshaped into a uniform table.\n"
        "# time: UTC\n"
        "# retrieved: 2026-12-05T09:44Z\n"
        "# producer: wetterdienst 0.203.0, doi 10.5281/zenodo.3960624\n"
        "# station: 10147\n"
        "# counts: stations=1 rows=4\n"
        "# api_version: 1\n"
        "# schema_version: 1\n"
        "# warnings: none\n"
        "\n"
        "## issues\n"
        "issue\n"
        "2026-12-04T15:00Z\n"
        "2026-12-04T21:00Z\n"
        "2026-12-05T03:00Z\n"
        "2026-12-05T09:00Z\n"
        "\n"
        "# end rows=4\n"
    )


def test_every_run_comes_back_as_the_instant_the_json_has() -> None:
    """The text is the minute, and the JSON's `.000000+00:00` is not lost: the reader gives the same instant."""
    block = _block(RUNS)

    _, read = _round_trip(block, RUNS)

    assert read["issues"] == RUNS
    assert all(run.endswith(":00:00.000000+00:00") for run in read["issues"])


def test_a_time_with_seconds_or_a_fraction_keeps_them() -> None:
    """A run that is not on the hour (the writer writes the seconds only where there are some) is the instant it is."""
    runs = [
        format_timestamp(dt.datetime(2026, 12, 5, 3, 30, tzinfo=dt.UTC)),
        format_timestamp(dt.datetime(2026, 12, 5, 3, 30, 15, tzinfo=dt.UTC)),
        format_timestamp(dt.datetime(2026, 12, 5, 3, 30, 15, 250000, tzinfo=dt.UTC)),
    ]

    text, read = _round_trip(_block(runs), runs)

    assert read["issues"] == runs
    assert parse(text).tables[0].rows == [["2026-12-05T03:30Z"], ["2026-12-05T03:30:15Z"], ["2026-12-05T03:30:15.25Z"]]


def test_a_time_in_another_zone_is_written_in_utc() -> None:
    """The JSON of the library is UTC; a run with another offset is converted, as the header says `time: UTC`."""
    runs = ["2026-12-05T04:00:00.000000+01:00"]

    text, read = _round_trip(_block(runs), runs)

    assert "\n2026-12-05T03:00Z\n" in text
    assert read["issues"] == ["2026-12-05T03:00:00.000000+00:00"]


def test_an_answer_with_no_run_has_the_table_with_its_column_and_no_row() -> None:
    """An empty list is told as an empty table, so that it is no answer that is missing a part."""
    text, read = _round_trip(_block([]), [])

    assert "\n## issues\nissue\n\n# end rows=0\n" in text
    assert read["issues"] == []
    assert read["rows"] == 0
    assert read["counts"] == {"stations": 1, "rows": 0}


def test_the_time_line_is_there_because_the_answer_holds_instants() -> None:
    """The runs are instants, so the answer says in which zone: `time: UTC`, as `values` does."""
    parsed = parse(compact.issues_text(_block(RUNS), RUNS))

    assert parsed.get("time") == "UTC"
    assert parsed.get("retrieved", "").endswith("Z")


def test_the_reader_refuses_an_answer_of_instants_that_names_no_zone() -> None:
    """The reader holds the writer to the grammar: no `time` line, and it is no answer."""
    text = compact.issues_text(_block(RUNS), RUNS).replace("# time: UTC\n", "")

    with pytest.raises(FormatError, match=r"time: UTC"):
        issues(parse(text))


def test_every_warning_is_a_line_of_the_header_with_its_whole_text() -> None:
    """One `warning <code>` line each, in the order of the JSON, and no `warnings: none` beside them."""
    warnings = [
        {
            "code": "unknown-station",
            "message": "No station with station_id 99999 for DWD MOSMIX-L; no run.",
            "stations": ["99999"],
        },
        {"code": "other-warning", "message": "second, with a comma"},
    ]
    block = _block([], station="99999", warnings=warnings)

    text, read = _round_trip(block, [])

    parsed = parse(text)
    assert parsed.get("warnings") is None
    assert [(code, warning_parts(line)[0]) for code, line in read["warnings"]] == [
        (w["code"], w["message"]) for w in warnings
    ]
    # the station is in the message, so it is not said again after it
    assert warning_parts(read["warnings"][0][1])[2] == []


def test_a_warning_that_names_stations_its_message_does_not_say_has_them_after_it() -> None:
    """As in every tool: `message [stations a,b]`."""
    block = _block(
        [], warnings=[{"code": "station-skipped", "message": "A station was skipped", "stations": ["a", "b"]}]
    )

    _, read = _round_trip(block, [])

    assert warning_parts(read["warnings"][0][1]) == ("A station was skipped", None, ["a", "b"])


def test_a_provider_with_no_licence_and_no_credit_says_so() -> None:
    """As for `values`: `not stated by the provider` and `none stated`."""
    provider = {**DWD, "license": None, "attribution": None}

    _, read = _round_trip(_block(RUNS, provider=provider), RUNS)

    assert read["license"] == "not stated by the provider"
    assert read["attribution"] == "none stated"


def test_a_licence_with_no_identifier_is_named_by_its_name() -> None:
    """The SPDX identifier where there is one, the name where there is none."""
    provider = {**DWD, "license": {"spdx_id": None, "name": "DL-DE/BY-2.0", "url": "https://example.com/dl"}}

    _, read = _round_trip(_block(RUNS, provider=provider), RUNS)

    assert read["license"] == "DL-DE/BY-2.0 https://example.com/dl"


def test_the_end_line_counts_the_runs_and_the_text_ends_with_one_newline() -> None:
    """`# end rows=N` is the number of rows of the table, which is `counts.rows` of the block."""
    text = compact.issues_text(_block(RUNS), RUNS)

    assert text.endswith("\n# end rows=4\n")
    assert not text.endswith("\n\n")
    assert parse(text).end == "rows=4"


def test_a_long_list_is_a_row_each_and_about_half_the_json_list() -> None:
    """The list is the table: 24 runs of one station are 24 rows, in the order they were given, at half the JSON's."""
    start = dt.datetime(2026, 12, 4, 10, tzinfo=dt.UTC)
    runs = [format_timestamp(start + dt.timedelta(hours=hour)) for hour in range(24)]

    text, read = _round_trip(_block(runs), runs)

    assert read["issues"] == runs
    assert len(parse(text).tables[0].rows) == 24
    # a run is 17 characters and a newline in the text, and 34 in the JSON with its quotes and a comma
    rows = text.split("## issues\nissue\n")[1].split("\n\n")[0]
    in_json = json.dumps(runs, separators=(",", ":"))
    assert len(rows) == 24 * 18 - 1
    assert len(rows) < 0.55 * len(in_json)


# --- hostile text -----------------------------------------------------------------------------------------------------


def _random_answer(seed: int) -> tuple[dict[str, Any], list[str]]:
    """Make an answer with hostile text in every free field: the terms, the station, the note, the warnings."""
    rnd = random.Random(4622_5 + seed)  # noqa: S311 - a seeded test of a format, no secret

    def text() -> str:
        return rnd.choice([*NASTY, "x", "Hamburg", "a, b", "é,ü"])

    def maybe(value: Any) -> Any:  # noqa: ANN401
        return rnd.choice([None, value])

    provider = {
        "provider": "dwd",
        "name_local": text(),
        "name_english": text(),
        "country": text(),
        "copyright": text(),
        "url": text(),
        "license": {
            "spdx_id": rnd.choice([None, "CC-BY-4.0", "CC0-1.0"]),
            "name": text() or "n",
            "url": text(),
        }
        if rnd.random() < 0.7
        else None,
        "attribution": maybe(text()),
    }
    start = dt.datetime(2026, 1, 1, tzinfo=dt.UTC) + dt.timedelta(minutes=rnd.randint(0, 400_000))
    runs = [
        format_timestamp(start + dt.timedelta(hours=6 * index, seconds=rnd.choice([0, 0, 17])))
        for index in range(rnd.randint(0, 9))
    ]
    block = _block(
        runs,
        station=text() or "x",
        provider=provider,
        warnings=[{"code": "some-warning", "message": text() or "m", "stations": []} for _ in range(rnd.randint(0, 3))],
    )
    block["processing_note"] = text() or "n"
    return block, runs


@pytest.mark.parametrize("seed", range(80))
def test_a_random_answer_with_hostile_text_in_every_field_reads_back_exactly(seed: int) -> None:
    """Random terms, stations, runs and warnings, a forged line included: all come back."""
    block, runs = _random_answer(seed)

    text, read = _round_trip(block, runs)

    _holds(block, runs, read)
    assert text.splitlines() == text.split("\n")[:-1]


@pytest.mark.parametrize("hostile", NASTY)
def test_no_text_of_an_answer_forges_a_line_of_it(hostile: str) -> None:
    """A station id, a licence, a credit line, a source, the note and a warning come back as the text they are."""
    word = hostile or "x"
    provider = {
        **DWD,
        "name_english": hostile,
        "attribution": hostile,
        "license": {"spdx_id": None, "name": word, "url": hostile},
        "url": hostile,
    }
    block = _block(RUNS, station=word, provider=provider, warnings=[{"code": "some-warning", "message": hostile}])
    block["processing_note"] = hostile

    text, read = _round_trip(block, RUNS)

    assert read["station"] == word
    # the provider's name is a free text of the provider's, whatever it holds
    assert read["provider"] == f"{hostile} (dwd/mosmix)"
    assert read["processing"] == hostile
    assert read["attribution"] == (hostile or "none stated")
    assert read["warnings"] == [("some-warning", hostile)]
    assert read["issues"] == RUNS
    parsed = parse(text)
    # every line that starts a structure is the format's: the first line, the header (counted), the heading, the end
    assert len(parsed.header) == len(text.split("\n\n")[0].split("\n")[1:])
    assert sum(1 for line in structural(text) if line.startswith("## ")) == 1
    assert sum(1 for line in structural(text) if line.startswith("# end ")) == 1
    assert sum(1 for line in structural(text) if line.startswith("# wetterdienst-compact/")) == 1
    assert text.splitlines() == text.split("\n")[:-1]
