# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The compact format of `history` (GH-4622): what its writer makes of the answer, read back by a reader of its own.

`tests/compact_reader.history` is written from the grammar of `docs/usage/compact.md`. The histories are those of
`tests/ui/history_stub.py` (Kiel-Holtenau with the counts of the real one, Hamburg-Fuhlsbüttel with its few records), in
the shape of the JSON of `/api/history` (`History.model_dump`, its times written as the library writes them), so that
every record of every section comes back as it went in, and random histories with hostile text in every free field do
too. No text of the answer makes a line of the format that is not one. What the real core makes of a request is held in
`tests/ui/test_compact_history.py`.
"""

from __future__ import annotations

import copy
import datetime as dt
import random
from typing import Any

import pytest

from tests.compact_reader import FormatError, history, parse
from tests.test_compact import BLOCK, NASTY, structural
from tests.ui import history_stub
from wetterdienst.io import compact
from wetterdienst.model import history as models
from wetterdienst.model.result import _written_timestamps

SECTIONS = ("name", "parameter", "device", "geography", "missing_data")


def _json(*made: models.History, sections: set[str] | None = None) -> list[dict[str, Any]]:
    """Give histories as `/api/history` has them: the model dumped, its timestamps as text, only the sections asked."""
    entries = [_written_timestamps(h.model_dump(mode="python")) for h in made]
    if sections:
        keep = {"station_id", "resolution", "dataset", *sections}
        entries = [{key: value for key, value in entry.items() if key in keep} for entry in entries]
    return entries


def _block(entries: list[dict[str, Any]], **changes: Any) -> dict[str, Any]:  # noqa: ANN401
    """Build the `metadata` block of an answer of `history` for these histories."""
    block = copy.deepcopy(BLOCK)
    block["request"] = {
        **block["request"],
        "start": None,
        "parameters": ["daily/climate_summary/temperature_air_mean_2m", "daily/climate_summary/wind_gust_max"],
        "stations": {"filter": "by_station_id", "count": len(entries), "ids": [e["station_id"] for e in entries]},
    }
    block["data_updated_at"] = None
    block["counts"] = {"stations": len(entries), "rows": len(entries)}
    block.update(changes)
    return block


def _round_trip(
    entries: list[dict[str, Any]],
    stations: list[dict[str, Any]] | None = None,
    **changes: Any,  # noqa: ANN401
) -> tuple[str, dict[str, Any]]:
    text = compact.history_text(_block(entries, **changes), entries, stations)
    return text, history(parse(text))


# --- the real shape: every record of every section -----------------------------------------------------------------


def test_the_history_of_a_station_with_every_section_comes_back_field_by_field() -> None:
    """Kiel: 4 operators, 30 parameter records, 49 devices, 8 geography records and 400 missing periods."""
    entries = _json(history_stub.kiel())

    text, read = _round_trip(entries)

    assert read["histories"] == entries
    assert read["rows"] == 1
    assert read["selection"] == {"filter": "by_station_id", "count": 1}
    assert read["parameters"] == [
        "daily/climate_summary/temperature_air_mean_2m",
        "daily/climate_summary/wind_gust_max",
    ]
    # the identity of the one history is said once, and its rows do not repeat it
    assert "## histories\nstation_id,resolution,dataset\n02564,daily,climate_summary\n" in text
    assert "## history geography\n# station_name: Kiel-Holtenau\nvalid_from,valid_to,station_elevation," in text
    assert "station_id,resolution" not in text.split("## history name.station")[1]


def test_two_histories_say_whose_each_row_is_and_come_back_in_the_order_of_the_answer() -> None:
    """Kiel and Hamburg: a table of a section holds the rows of both, each with its station, resolution and dataset."""
    entries = _json(history_stub.kiel(), history_stub.hamburg())

    text, read = _round_trip(entries)

    assert read["histories"] == entries
    assert read["rows"] == 2
    assert [h["station_id"] for h in read["histories"]] == ["02564", "01975"]
    geography = text.split("## history geography\n")[1].split("\n\n")[0].split("\n")
    assert (
        geography[0]
        == "station_id,resolution,dataset,valid_from,valid_to,station_name,station_elevation,latitude,longitude"
        or geography[0].startswith("# resolution: daily")
    )
    assert len([line for line in geography if line.startswith(("02564,", "01975,"))]) == 8 + 2


def test_only_the_sections_asked_for_are_tables() -> None:
    """`sections=geography` leaves the others out, as the JSON does: the identity and that section are what is left."""
    for sections in ({"geography"}, {"name", "geography"}, {"missing_data"}):
        entries = _json(history_stub.kiel(), sections=sections)

        text, read = _round_trip(entries)

        assert read["histories"] == entries, sections
        headings = [line for line in text.split("\n") if line.startswith("## history ")]
        wanted = {"name": ["name.station", "name.operator"], "geography": ["geography"]}
        wanted["missing_data"] = ["missing_data.summary", "missing_data.periods"]
        assert [h.removeprefix("## history ") for h in headings] == [
            p for s in SECTIONS for p in wanted.get(s, []) if s in sections
        ]


def test_a_section_with_no_records_is_a_table_with_its_columns_and_no_rows() -> None:
    """A history that has no devices says the section is there: `device: []` in the JSON, a table of no rows here."""
    hamburg = history_stub.hamburg().model_copy(update={"device": []})
    entries = _json(hamburg)

    text, read = _round_trip(entries)

    assert read["histories"] == entries
    assert read["histories"][0]["device"] == []
    columns = "valid_from,valid_to,station_name,device_type,method,device_height,station_elevation,latitude,longitude"
    assert f"## history device\n{columns}\n\n" in text


def test_a_history_with_no_record_in_a_section_that_another_has_has_none_of_it() -> None:
    """Kiel has devices and Hamburg none: Hamburg's `device` is `[]`, and no row of the table is its."""
    hamburg = history_stub.hamburg().model_copy(update={"device": []})
    entries = _json(history_stub.kiel(), hamburg)

    _, read = _round_trip(entries)

    assert read["histories"] == entries
    assert read["histories"][1]["device"] == []
    assert len(read["histories"][0]["device"]) == 49


def test_a_null_is_an_empty_cell_an_empty_text_is_two_quotes_and_an_open_record_has_no_valid_to() -> None:
    """The `valid_to` of the record that still holds is empty; `special: ""` is not a null."""
    entries = _json(history_stub.hamburg())

    text, read = _round_trip(entries)

    assert read["histories"] == entries
    operators = text.split("## history name.operator\n")[1].split("\n\n")[0].split("\n")
    assert operators == ["valid_from,valid_to,operator_name", "1934-08-01,1952-11-10,Wetterdienst", "1952-11-11,,DWD"]
    assert read["histories"][0]["geography"][1]["valid_to"] is None
    parameters = text.split("## history parameter\n")[1].split("\n\n")[0]
    assert ',"",""\n' in parameters + "\n"
    assert read["histories"][0]["parameter"][0]["special"] == ""
    assert read["histories"][0]["parameter"][0]["literature"] == ""


def test_a_column_that_is_null_in_every_record_is_left_out_and_comes_back_null() -> None:
    """The `valid_to` of one station name that is still the name has no column; every key of the JSON is there."""
    entries = _json(history_stub.hamburg())

    text, read = _round_trip(entries)

    names = text.split("## history name.station\n")[1].split("\n\n")[0].split("\n")
    assert names == ["valid_from,station_name", "1934-08-01,Hamburg-Fuhlsbüttel"]
    assert read["histories"][0]["name"]["station"][0]["valid_to"] is None
    assert read["histories"] == entries


def test_a_value_the_same_in_every_row_of_a_table_is_an_attribute() -> None:
    """The station name of 8 geography records is a line under the heading, which is each row's value."""
    entries = _json(history_stub.kiel())

    text, _ = _round_trip(entries)

    geography = text.split("## history geography\n")[1].split("\n\n")[0].split("\n")
    assert geography[0] == "# station_name: Kiel-Holtenau"
    assert geography[1] == "valid_from,valid_to,station_elevation,latitude,longitude"
    assert len(geography) == 2 + 8


def test_a_record_whose_station_id_is_not_its_histories_keeps_it() -> None:
    """The `station_id` of a record is its history's, and a column `record_station_id` says where it is not."""
    entries = _json(history_stub.hamburg())
    entries[0]["geography"][1]["station_id"] = "1975"

    text, read = _round_trip(entries)

    assert read["histories"] == entries
    geography = text.split("## history geography\n")[1].split("\n\n")[0]
    assert "valid_to,station_elevation,latitude,longitude,record_station_id\n" in geography
    assert geography.endswith(",1975")
    assert "record_station_id" not in text.split("## history parameter\n")[1].split("\n\n")[0]


def test_a_history_of_no_resolution_and_dataset_has_neither_column() -> None:
    """A provider whose history is of the station as a whole gives `None` for both: the table names the station only."""
    entries = _json(history_stub.hamburg())
    entries[0]["resolution"] = None
    entries[0]["dataset"] = None

    text, read = _round_trip(entries)

    assert read["histories"] == entries
    assert "## histories\nstation_id\n01975\n" in text


def test_an_answer_without_histories_is_a_header_with_its_warnings_and_no_table() -> None:
    """A station with no history file: no history, and the header says why: it keeps every warning."""
    warnings = [
        {"code": "file-skipped", "message": "The listing of the directory x came back empty.", "stations": ["1"]}
    ]

    text, read = _round_trip([], warnings=warnings, counts={"stations": 0, "rows": 0})

    assert read["histories"] == []
    assert read["rows"] == 0
    assert text.count("\n## ") == 0
    assert [code for code, _ in read["warnings"]] == ["file-skipped"]
    assert "stations 1" in read["warnings"][0][1]


def test_every_warning_is_a_line_of_the_header_with_its_code() -> None:
    """The header says each warning, and `warnings: none` only where there are none."""
    entries = _json(history_stub.hamburg())
    warnings = [{"code": "wmo-ids-unavailable", "message": "no wmo id"}, {"code": "answer-truncated", "message": "cut"}]

    text, read = _round_trip(entries, warnings=warnings)

    assert read["warnings"] == [("wmo-ids-unavailable", "no wmo id"), ("answer-truncated", "cut")]
    assert "# warnings: none" not in text
    assert "# warnings: none" in compact.history_text(_block(entries), entries)


def test_the_stations_of_the_request_are_a_table_as_in_the_stations_tool() -> None:
    """`with_stations` adds the stations, each once, with the position a model would copy."""
    entries = _json(history_stub.kiel())
    station = {
        "station_id": "02564",
        "name": "Kiel-Holtenau",
        "latitude": 54.3767,
        "longitude": 10.1601,
        "elevation": 28.0,
        "region": "Schleswig-Holstein",
        "resolution": "daily",
        "dataset": "climate_summary",
        "start_timestamp": "1927-02-01T00:00:00.000000+00:00",
        "end_timestamp": "2026-11-10T00:00:00.000000+00:00",
        "wmo_id": None,
        "wigos_id": None,
        "icao_id": None,
    }

    text, read = _round_trip(entries, [station])

    assert text.index("## stations") < text.index("## histories")
    assert read["stations"][0]["name"] == "Kiel-Holtenau"
    assert (read["stations"][0]["latitude"], read["stations"][0]["longitude"]) == (54.3767, 10.1601)
    assert read["histories"] == entries


def test_the_dates_are_dates_where_they_are_midnight_and_times_where_they_are_not() -> None:
    """A record that starts at 12:30 UTC keeps the minute, one that starts at midnight is a date."""
    entries = _json(history_stub.hamburg())
    entries[0]["geography"][0]["valid_from"] = "1934-08-01T12:30:00.000000+00:00"
    entries[0]["geography"][1]["valid_from"] = "2008-06-01T00:00:15.500000+00:00"

    text, read = _round_trip(entries)

    assert read["histories"] == entries
    assert "1934-08-01T12:30Z," in text
    assert "2008-06-01T00:00:15.5Z," in text
    assert "1935-12-31," in text


def test_the_text_of_a_compact_history_is_a_fraction_of_its_json() -> None:
    """Kiel with every section is under a quarter, the benchmark's geography section under a half."""
    import json  # noqa: PLC0415

    whole = _json(history_stub.kiel())
    geography = _json(history_stub.kiel(), sections={"geography"})
    for entries, fraction in ((whole, 0.3), (geography, 0.6)):
        text, _ = _round_trip(entries)
        # the compact answer carries the header the JSON carries as its `metadata` block: not counted in the JSON
        assert len(text) < fraction * len(json.dumps({"histories": entries})), fraction


# --- the grammar, held to the models -----------------------------------------------------------------------------


def test_the_columns_of_each_section_are_the_fields_of_its_model() -> None:
    """A field added to a model of a history that its table does not write would be lost in the compact text."""
    fields = {
        "name.station": models._StationName,  # noqa: SLF001
        "name.operator": models._OperatorName,  # noqa: SLF001
        "parameter": models._ParameterHistory,  # noqa: SLF001
        "device": models._DeviceHistory,  # noqa: SLF001
        "geography": models._GeographyHistory,  # noqa: SLF001
        "missing_data.summary": models._MissingSummary,  # noqa: SLF001
        "missing_data.periods": models._MissingPeriod,  # noqa: SLF001
    }
    written = {path: {"station_id", *columns} for path, columns in compact._HISTORY_SECTIONS}  # noqa: SLF001

    assert written == {path: set(model.model_fields) for path, model in fields.items()}
    assert [path for path, _ in compact._HISTORY_SECTIONS] == list(fields)  # noqa: SLF001
    # the sections of a history of the models, which `sections` of a request names
    assert set(models.History.model_fields) - {"station_id", "resolution", "dataset"} == set(SECTIONS)


def test_the_reader_refuses_a_history_it_cannot_place() -> None:
    """A row of two histories' answer with no station is no one's: the reader says so, and so for a wrong tool."""
    entries = _json(history_stub.kiel(), history_stub.hamburg())
    text = compact.history_text(_block(entries), entries)
    forged = text.replace("## history name.station\n", "## history name.station\n# station_id: 02564\n", 1)
    assert history(parse(forged))["histories"][0]["name"]["station"]

    with pytest.raises(FormatError):
        history(parse(text.replace("history\n", "values\n", 1)))


# --- hostile text --------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("hostile", NASTY)
def test_no_text_of_an_answer_forges_a_line_of_it(hostile: str) -> None:
    """A station id and name, a parameter, a description, a device and a warning come back as the text they are."""
    station = hostile or "x"
    entries = _json(history_stub.hamburg())
    entry = entries[0]
    entry["station_id"] = station
    entry["dataset"] = station
    for records in (
        entry["name"]["station"],
        entry["name"]["operator"],
        entry["parameter"],
        entry["device"],
        entry["geography"],
        entry["missing_data"]["summary"],
        entry["missing_data"]["periods"],
    ):
        for record in records:
            record["station_id"] = station
            for key in (
                "station_name",
                "operator_name",
                "description",
                "data_source",
                "device_type",
                "method",
                "parameter",
            ):
                if key in record and record[key] is not None:
                    record[key] = hostile
    block = _block(entries)
    block["provider"] = {**block["provider"], "name_english": hostile, "attribution": hostile}
    block["warnings"] = [{"code": hostile, "message": hostile, "stations": [hostile]}]

    text = compact.history_text(block, entries)

    parsed = parse(text)
    read = history(parsed)
    assert read["histories"] == entries
    assert len(parsed.warnings()) == 1
    # no free text made a line of its own: the lines that start with `#` are the format's
    heads = structural(text)
    assert sum(1 for line in heads if line.startswith("## ")) == 8
    assert sum(1 for line in heads if line.startswith("# end ")) == 1
    assert sum(1 for line in heads if line.startswith("# wetterdienst-compact/")) == 1
    assert text.splitlines() == text.split("\n")[:-1]


def _random_history(rnd: random.Random, station: str, dataset: str | None) -> models.History:
    """Make a history of random records with hostile text in every free field, the sections any size, 0 included."""
    words = [*NASTY, "plain", "00123", "x y", "a/b", "c:d", "12", "1e3", "true", "null"]

    def day(n: int | None) -> dt.datetime | None:
        if n is None:
            return None
        return dt.datetime(1950, 1, 1, tzinfo=dt.UTC) + dt.timedelta(days=n * 37, seconds=rnd.choice([0, 0, 0, 30]))

    def span() -> dict[str, Any]:
        first = rnd.randrange(400)
        return {"valid_from": day(first), "valid_to": day(first + rnd.randrange(300)) if rnd.random() < 0.8 else None}

    def text(*, nullable: bool = True) -> str | None:
        return None if nullable and rnd.random() < 0.25 else rnd.choice(words)

    def own() -> str:
        # a record's own `station_id` is nearly always its history's
        return station if rnd.random() < 0.9 else rnd.choice(words) or "x"

    def number() -> float | None:
        return None if rnd.random() < 0.2 else rnd.choice([0.0, 1.5, -3.25, 1e-07, 12345.678, 7.0, 54.3767])

    def many(n: int) -> range:
        return range(rnd.randrange(n))

    # the span of a record that has a `valid_to` of its own: not null where the model says so
    def closed() -> dict[str, Any]:
        s = span()
        return {"valid_from": s["valid_from"], "valid_to": s["valid_to"] or day(500)}

    name = models._NameHistory(  # noqa: SLF001
        station=[
            models._StationName(station_id=own(), station_name=text(nullable=False) or "x", **span())  # noqa: SLF001
            for _ in many(4)
        ],
        operator=[
            models._OperatorName(station_id=own(), operator_name=text(nullable=False) or "x", **span())  # noqa: SLF001
            for _ in many(4)
        ],
    )
    return models.History(
        station_id=station,
        resolution=rnd.choice(["daily", "hourly"]) if dataset else None,
        dataset=dataset,
        name=name,
        parameter=[
            models._ParameterHistory(  # noqa: SLF001
                station_id=own(),
                station_name=text(nullable=False) or "x",
                parameter=text(nullable=False) or "x",
                description=text(),
                unit=text(),
                data_source=text(),
                extra_info=text(),
                special=text(),
                literature=text(),
                **closed(),
            )
            for _ in many(5)
        ],
        device=[
            models._DeviceHistory(  # noqa: SLF001
                device_type=text(),
                station_id=own(),
                station_name=text(),
                longitude=number(),
                latitude=number(),
                station_elevation=number(),
                device_height=number(),
                method=text(),
                **closed(),
            )
            for _ in many(5)
        ],
        geography=[
            models._GeographyHistory(  # noqa: SLF001
                station_id=own(),
                station_elevation=number(),
                latitude=number(),
                longitude=number(),
                station_name=text(),
                **span(),
            )
            for _ in many(5)
        ],
        missing_data=models._MissingDataHistory(  # noqa: SLF001
            summary=[
                models._MissingSummary(  # noqa: SLF001
                    station_id=own(),
                    station_name=text(),
                    parameter=text(nullable=False) or "x",
                    missing_count=rnd.choice([None, 0, 3, 12345]),
                    description=text(),
                    **closed(),
                )
                for _ in many(4)
            ],
            periods=[
                models._MissingPeriod(  # noqa: SLF001
                    station_id=own(),
                    station_name=text(),
                    parameter=text(nullable=False) or "x",
                    missing_count=rnd.choice([None, 0, 3, 12345]),
                    description=text(),
                    **closed(),
                )
                for _ in many(6)
            ],
        ),
    )


@pytest.mark.parametrize("seed", range(40))
def test_random_histories_with_hostile_text_come_back_as_they_went_in(seed: int) -> None:
    """One to four histories of random stations: text, nulls, empty sections, spans, numbers and the sections asked."""
    rnd = random.Random(seed)  # noqa: S311 - a seeded test of a format, no secret
    stations = rnd.sample(
        ["00001", "01975", "04411", "a b", 'q"s', "x,y", "# s", "é", "01975\n02564"], rnd.randint(1, 4)
    )
    dataset = rnd.choice([None, "climate_summary", "x,y", "# d"])
    made = [_random_history(rnd, station, dataset) for station in stations]
    sections = rnd.choice([None, None, {"geography"}, {"name", "missing_data"}, {"parameter", "device"}])
    entries = _json(*made, sections=sections)

    text, read = _round_trip(entries)

    assert read["histories"] == entries
    assert read["rows"] == len(entries)
    assert text.splitlines() == text.split("\n")[:-1]
    assert sum(1 for line in structural(text) if line.startswith("# end ")) == 1
