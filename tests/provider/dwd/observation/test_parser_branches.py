# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Each branch of the parser of one DWD product file, so that one that is changed is told (GH-4942).

The values of the datasets are held by `test_parser.py` and `test_api_data.py`; these are the conditions that no file
there meets, on payloads made for them.
"""

from __future__ import annotations

import datetime as dt
from io import BytesIO
from typing import TYPE_CHECKING

import polars as pl
import pytest

from wetterdienst import Period
from wetterdienst.provider.dwd.observation import DwdObservationMetadata as Metadata
from wetterdienst.provider.dwd.observation import parser
from wetterdienst.provider.dwd.observation.download import ProductFile
from wetterdienst.provider.dwd.observation.parser import parse_climate_observations_data
from wetterdienst.util.network import File
from wetterdienst.util.response_warnings import SkipCause

if TYPE_CHECKING:
    from wetterdienst.model.metadata import DatasetModel


def _file(payload: str | bytes, url: str = "") -> File:
    content = payload.encode("utf8") if isinstance(payload, str) else payload
    return File(url=url, content=BytesIO(content), status=200)


def _parse(dataset: DatasetModel, payload: str | bytes, period: Period = Period.RECENT, url: str = "") -> pl.DataFrame:
    return parse_climate_observations_data(files=[_file(payload, url)], dataset=dataset, period=period).collect()


def test_a_file_that_was_not_downloaded_is_no_frame() -> None:
    """Its content is the error of the download."""
    file = File(url="", content=FileNotFoundError("gone"), status=404)
    df = parse_climate_observations_data(files=[file], dataset=Metadata.daily.climate_summary, period=Period.RECENT)
    assert df.collect().shape == (0, 0)


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (pl.exceptions.SchemaError, "could not be parsed and is skipped"),
        (ValueError, "is None and is skipped"),
    ],
)
def test_a_file_whose_scan_is_refused_is_noted_and_left_out(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, error: type[Exception], message: str
) -> None:
    """Polars is made to refuse it, as the scan of no file here does."""

    def refuse(**_: object) -> None:
        raise error

    told = []
    monkeypatch.setattr(parser.pl, "scan_csv", refuse)
    monkeypatch.setattr(parser, "note_skipped_download", told.append)
    assert _parse(Metadata.daily.climate_summary, "").shape == (0, 0)
    assert told == [SkipCause.UNPARSEABLE]
    assert message in caplog.text


def test_a_file_is_read_as_latin_1_and_only_once() -> None:
    """A file that is parsed again, as one of the cache, is not decoded a second time."""
    file = _file(b"STATIONS_ID;MESS_DATUM;TMK;eor\n1;20240101;\xfc;eor\n")
    for _ in range(2):
        df = parse_climate_observations_data(
            files=[file], dataset=Metadata.daily.climate_summary, period=Period.RECENT
        ).collect()
        assert df.get_column("tmk").to_list() == ["\xfc"]


def test_padding_is_stripped_from_the_values() -> None:
    """DWD pads its fields with spaces."""
    df = _parse(Metadata.daily.climate_summary, "STATIONS_ID;MESS_DATUM; TMK;eor\n  1;20240101;   2.5;eor\n")
    assert df.row(0, named=True) == {
        "station_id": "1",
        "timestamp": dt.datetime(2024, 1, 1, tzinfo=dt.UTC),
        "tmk": "2.5",
        "tmk__raw": None,
    }


def test_no_text_is_kept_of_a_sentinel_of_a_column_that_is_no_parameter() -> None:
    """A station column and a quality column are cleaned, and have no `__raw` beside them."""
    df = _parse(
        Metadata.daily.climate_summary,
        "STATIONS_ID;MESS_DATUM;STATIONSHOEHE;QN_3;TMK;eor\n1;20240101;-999;-999;-999;eor\n",
    )
    assert sorted(column for column in df.columns if column.endswith("__raw")) == ["tmk__raw"]
    assert df.row(0, named=True)["elevation"] is None
    assert df.row(0, named=True)["qn_3"] is None


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("WRTR", "9"),  # the unknown form of the hourly precipitation
        ("   D", "990"),  # the variable direction of the hourly wind
        ("DD_10", "990"),  # and of the 10 minute wind
        ("DD", "0"),  # the code of no direction of the hourly synoptic wind
        ("DK_TER", "16"),  # the rose point of the subdaily wind
    ],
)
def test_a_rule_of_one_dataset_is_not_applied_to_another(column: str, value: str) -> None:
    """A column of the same name elsewhere is left as it is."""
    df = _parse(Metadata.daily.climate_summary, f"STATIONS_ID;MESS_DATUM;{column};eor\n1;20240101;{value};eor\n")
    assert df.get_column(column.strip().lower()).to_list() == [value]


def test_a_wind_file_without_a_rose_point_is_read() -> None:
    """Only a column the file has is turned into degrees."""
    df = _parse(Metadata.subdaily.wind, "STATIONS_ID;MESS_DATUM;FK_TER;eor\n1;202401010600;3;eor\n")
    assert df.get_column("fk_ter").to_list() == ["3"]
    assert "dk_ter" not in df.columns


def test_a_calm_of_one_dataset_is_not_applied_to_another() -> None:
    """A 0 beside a speed of 0 is a calm only where the dataset says so."""
    df = _parse(Metadata.daily.climate_summary, "STATIONS_ID;MESS_DATUM;D;F;eor\n1;20240101;0;0;eor\n")
    assert df.get_column("d").to_list() == ["0"]


def test_a_wind_file_without_a_speed_keeps_its_direction_0() -> None:
    """Without the speed beside it a 0 is not told to be a calm."""
    df = _parse(Metadata.hourly.wind, "STATIONS_ID;MESS_DATUM;D;eor\n1;2024010100;0;eor\n")
    assert df.get_column("d").to_list() == ["0"]


@pytest.mark.parametrize(
    ("dataset", "column"),
    [
        (Metadata.minute_1.precipitation, "rs_01"),
        (Metadata.minute_5.precipitation, "rs_05"),
    ],
)
def test_a_recent_minute_file_has_the_columns_of_the_historical_one(dataset: DatasetModel, column: str) -> None:
    """The gauges that only the historical files tell apart are there and empty."""
    missing = [
        parameter.name_original for parameter in dataset.parameters if parameter.name.endswith(("_droplet", "_rocker"))
    ]
    assert missing
    df = _parse(dataset, f"STATIONS_ID;MESS_DATUM;{column};eor\n1;202401010000;0.1;eor\n")
    for name in missing:
        assert df.get_column(name).to_list() == [None]


def test_a_historical_5_minute_file_keeps_its_gauges() -> None:
    """Its columns of the droplet and the rocker are read, not replaced by empty ones."""
    dataset = Metadata.minute_5.precipitation
    columns = [
        parameter.name_original for parameter in dataset.parameters if parameter.name.endswith(("_droplet", "_rocker"))
    ]
    header = ";".join(column.upper() for column in columns)
    payload = f"STATIONS_ID;MESS_DATUM;{header};eor\n1;202401010000;0.1;0.2;eor\n"
    df = _parse(dataset, payload, Period.HISTORICAL)
    assert df.select(columns).row(0) == ("0.1", "0.2")


def _extreme(name: str, column: str, quality: int, value: str) -> File:
    payload = f"STATIONS_ID;MESS_DATUM;QN_8;{column};eor\n1;2024010100;{quality};{value};eor\n"
    return _file(payload, f"https://example.org/produkt_{name}_1.txt")


def test_the_two_wind_extreme_files_keep_their_own_quality() -> None:
    """Each file calls it `QN_8`; the two are told by their name and are put side by side."""
    df = parse_climate_observations_data(
        files=[
            _extreme("fx_stunde_FX3", "FX_911_3", 3, "7.5"),
            _extreme("fx_stunde_FX6", "FX_911_6", 5, "8.5"),
        ],
        dataset=Metadata.subdaily.wind_extreme,
        period=Period.RECENT,
    ).collect()
    assert df.select("qn_8_3", "fx_911_3", "qn_8_6", "fx_911_6").rows() == [("3", "7.5", "5", "8.5")]


def test_a_wind_extreme_file_of_neither_kind_is_refused() -> None:
    """There is no quality column to name it for."""
    with pytest.raises(ValueError, match="expected FX3 or FX6"):
        parse_climate_observations_data(
            files=[_extreme("other", "FX_911_3", 3, "7.5")],
            dataset=Metadata.subdaily.wind_extreme,
            period=Period.RECENT,
        ).collect()


@pytest.mark.parametrize(
    ("dataset", "count", "end"),
    [
        (Metadata.monthly.climate_summary, "MO_N", "20240131"),
        (Metadata.annual.climate_summary, "JA_N", "20241231"),
    ],
)
def test_a_monthly_or_annual_file_is_stamped_by_its_first_day(dataset: DatasetModel, count: str, end: str) -> None:
    """The last day of the period is not a column of the values."""
    df = _parse(dataset, f"STATIONS_ID;MESS_DATUM_BEGINN;MESS_DATUM_ENDE;{count};eor\n1;20240101;{end};5.0;eor\n")
    assert "end_date" not in df.columns
    assert df.get_column("timestamp").to_list() == [dt.datetime(2024, 1, 1, tzinfo=dt.UTC)]


def test_a_sun_file_without_true_solar_time_is_flagged_nowhere() -> None:
    """A file that comes without the metadata of an archive names no span."""
    df = _parse(Metadata.hourly.sun, "STATIONS_ID;MESS_DATUM;SD_SO;eor\n1;2024010100;60.0;eor\n")
    assert df.get_column("woz").to_list() == [False]


def test_only_the_parameters_the_file_has_get_flags_of_their_stamps() -> None:
    """The quality level gets none, and no more does a parameter of the dataset that the file is without."""
    file = ProductFile(
        url="",
        content=BytesIO(b"STATIONS_ID;MESS_DATUM;QN_9;TT_TU;eor\n1;1970010100;3;1.0;eor\n"),
        status=200,
    )
    df = parse_climate_observations_data(
        files=[file], dataset=Metadata.hourly.temperature_air, period=Period.HISTORICAL
    ).collect()
    assert [column for column in df.columns if column.startswith(("mez_", "local_mean_time"))] == [
        "mez_md__tt_tu",
        "mez_batch__tt_tu",
        "local_mean_time__tt_tu",
    ]


def test_a_file_of_a_dataset_without_mez_stamps_gets_no_flags_of_them() -> None:
    """Not even one that comes with what its archive says."""
    file = ProductFile(url="", content=BytesIO(b"STATIONS_ID;MESS_DATUM;TMK;eor\n1;19700101;1.0;eor\n"), status=200)
    df = parse_climate_observations_data(
        files=[file], dataset=Metadata.daily.climate_summary, period=Period.HISTORICAL
    ).collect()
    assert [column for column in df.columns if column.startswith(("mez_", "local_mean_time"))] == []
