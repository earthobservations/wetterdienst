# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tests for DWD observation meta index creation."""

import datetime as dt
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

import polars as pl
import pytest
from polars.testing import assert_frame_equal

from tests.nginx_stub import serving
from wetterdienst import Settings
from wetterdienst.exceptions import DownloadError, MetaFileFormatError, MetaFileNotFoundError
from wetterdienst.metadata.period import Period
from wetterdienst.model.metadata import DatasetModel
from wetterdienst.model.request import shape_stations_frame
from wetterdienst.provider.dwd.observation import metaindex
from wetterdienst.provider.dwd.observation.api import DwdObservationRequest
from wetterdienst.provider.dwd.observation.fileindex import DescriptionFileMissingError
from wetterdienst.provider.dwd.observation.metadata import DwdObservationMetadata
from wetterdienst.provider.dwd.observation.metaindex import (
    _create_csv_line,
    _read_meta_df,
    _read_meta_df_urban,
    _station_rows,
    create_meta_index_for_climate_observations,
)
from wetterdienst.util import network
from wetterdienst.util.network import File


@pytest.mark.remote
def test_meta_index_creation_success(default_settings: Settings) -> None:
    """Test the creation of a meta index for historical climate data."""
    # Existing combination of parameters
    meta_index = create_meta_index_for_climate_observations(
        dataset=DwdObservationMetadata.daily.climate_summary,
        period=Period.HISTORICAL,
        settings=default_settings,
    ).collect()
    assert not meta_index.is_empty()


@pytest.mark.remote
def test_meta_index_1mph_creation(default_settings: Settings) -> None:
    """Test the creation of a meta-index for 1-minute precipitation historical data."""
    # the list as the core hands it out: the reader leaves the typing of the columns to it
    meta_index_1mph = shape_stations_frame(
        create_meta_index_for_climate_observations(
            dataset=DwdObservationMetadata.minute_1.precipitation,
            period=Period.HISTORICAL,
            settings=default_settings,
        ).collect(),
        columns=DwdObservationRequest._base_columns,  # noqa: SLF001
        provider="DwdObservationRequest",
    )
    assert meta_index_1mph.filter(pl.col("station_id").eq("00003")).row(0) == (
        (
            "1_minute",
            "precipitation",
            "00003",
            dt.datetime(1993, 6, 30, 0, 0, tzinfo=ZoneInfo("UTC")),
            dt.datetime(2012, 4, 4, 0, 0, tzinfo=ZoneInfo("UTC")),
            50.7827,
            6.0941,
            202.00,
            "Aachen",
            "Nordrhein-Westfalen",
            None,
            None,
            None,
        )
    )


def test_create_csv_line() -> None:
    """Test the creation of a CSV line from a list of strings."""
    assert (
        _create_csv_line(["00001", "19370101", "19860630", "478", "47.8413", "8.8493", "Aach", "Baden-Württemberg"])
        == "00001,19370101,19860630,478,47.8413,8.8493,Aach,Baden-Württemberg"
    )
    assert (
        _create_csv_line(
            ["00126", "19791101", "20101130", "330", "49.5447", "10.2213", "Uffenheim", "(Schulstr.)", "Bayern"],
        )
        == "00126,19791101,20101130,330,49.5447,10.2213,Uffenheim (Schulstr.),Bayern"
    )
    assert (
        _create_csv_line(
            ["00102", "19980101", "20240514", "0", "53.8633", "8.1275", "Leuchtturm", "Alte", "Weser", "Niedersachsen"],
        )
        == "00102,19980101,20240514,0,53.8633,8.1275,Leuchtturm Alte Weser,Niedersachsen"
    )
    assert (
        _create_csv_line(
            [
                "00197",
                "19900801",
                "20240514",
                "365",
                "51.3219",
                "9.0558",
                "Arolsen-Volkhardinghausen,",
                "Bad",
                "Hessen",
            ],
        )
        == """00197,19900801,20240514,365,51.3219,9.0558,"Arolsen-Volkhardinghausen, Bad",Hessen"""
    )
    assert (
        _create_csv_line(
            ["01332", "19660701", "20240514", "471", "48.4832", "12.7241", "Falkenberg,Kr.Rottal-Inn", "Bayern"],
        )
        == """01332,19660701,20240514,471,48.4832,12.7241,"Falkenberg,Kr.Rottal-Inn",Bayern"""
    )


def test_read_meta_df_names_the_columns_of_a_headerless_table() -> None:
    """Test that the station list is read into the columns it is documented to have.

    The rows are rebuilt as headerless CSV, and polars names such columns from ``column_1`` in
    version 1 and from ``column_0`` in version 2, so the names are set rather than taken.
    """
    content = (
        "Stations_id von_datum bis_datum Stationshoehe geoBreite geoLaenge Stationsname Bundesland\n"
        "----------- --------- --------- ------------- --------- --------- ----------- ----------\n"
        "00001 19370101 19860630 478 47.8413 8.8493 Aach Baden-Württemberg\n"
        "00044 20070401 20260724 44 52.9336 8.2370 Großenkneten Niedersachsen\n"
    ).encode("latin-1")
    df = _read_meta_df(File(url="https://example.invalid/list.txt", content=BytesIO(content), status=200)).collect()
    assert df.columns == [
        "station_id",
        "start_timestamp",
        "end_timestamp",
        "elevation",
        "latitude",
        "longitude",
        "name",
        "region",
    ]
    assert df.row(1) == ("00044", "20070401", "20260724", "44", "52.9336", "8.2370", "Großenkneten", "Niedersachsen")


_HEAD = (
    "Stations_id von_datum bis_datum Stationshoehe geoBreite geoLaenge Stationsname Bundesland Abgabe",
    (
        "----------- --------- --------- ------------- --------- --------- ----------------------------------------- "
        "---------- ------"
    ),
)
# rows of `KL_Tageswerte_Beschreibung_Stationen.txt` of `recent` (2026-12-28), up to the end of the region, and
# what followed each on a line of its own
_ROWS = (
    (
        (
            "00001 19370101 19860630            478     47.8413    8.8493 Aach                                     "
            "Baden-Württemberg"
        ),
        "DWD, Wetterdienst",
    ),
    (
        (
            "00044 19690101 20261227             44     52.9336    8.2370 Großenkneten                             "
            "Niedersachsen"
        ),
        "DWD",
    ),
    (
        (
            "20327 19480101 19951231            870     47.9394    8.1933 Titisee-Neustadt-Neustadt                "
            "Baden-Württemberg"
        ),
        "DWD, Meteorologischer Dienst der DDR, Wetterdienst",
    ),
)


def _file_of(lines: list[str], width: int = 1000) -> File:
    content = "".join(f"{line.ljust(width) if i > 1 else line}\r\n" for i, line in enumerate(lines))
    return File(url="https://example.invalid/list.txt", content=BytesIO(content.encode("latin-1")), status=200)


def _old_form() -> list[str]:
    return [*_HEAD, *(f"{row.ljust(143)}Frei" for row, _ in _ROWS)]


@pytest.mark.parametrize("urban", [False, True])
@pytest.mark.parametrize(
    "lines",
    [
        # the form of 2026-12-28: the operators on a line of their own, then a blank one
        [*_HEAD, *(line for row, operators in _ROWS for line in (row, operators, ""))],
        # the operators in their column, behind the region
        [*_HEAD, *(f"{row.ljust(143)}{operators}" for row, operators in _ROWS)],
        # a continuation that starts with a number is no station
        [*_HEAD, *(line for row, _ in _ROWS for line in (row, "2 Wetterdienste", ""))],
    ],
)
def test_read_meta_df_operators_in_the_last_column(lines: list[str], *, urban: bool) -> None:
    """A list that names the operators where it said `Frei` reads as the old form does (GH-5217).

    The names of the rows have no blank, which the reader of climate_urban would not keep together.
    """
    expected = _read_meta_df(_file_of(_old_form()), urban=urban).collect()
    assert expected.get_column("station_id").to_list() == ["00001", "00044", "20327"]
    assert expected.get_column("region").to_list() == ["Baden-Württemberg", "Niedersachsen", "Baden-Württemberg"]
    assert_frame_equal(_read_meta_df(_file_of(lines), urban=urban).collect(), expected)


@pytest.mark.parametrize(
    "lines",
    [
        # a station's row that is cut off
        [*_HEAD, _ROWS[0][0], "00044 19690101 20261227"],
        # a continuation that starts like an id
        [*_HEAD, _ROWS[0][0], "12345 Wetterdienst", ""],
        # no row of a station
        [*_HEAD, "DWD, Wetterdienst"],
        # an id without its zeros and no dates, which is a station all the same
        [*_HEAD, _ROWS[0][0], "44 44 52.9336 8.2370 Titisee"],
        # a line break before the region, which would shift the fields
        [*_HEAD, "00044 19690101 20261227 44 52.9336 8.2370 Titisee", "Neustadt Hessen Frei"],
        # the same behind a name of two words, which only the columns show
        [*_HEAD, _ROWS[0][0].split("Aach")[0] + "Aach (Landeplatz)", "Baden-Württemberg"],
    ],
)
def test_read_meta_df_fails_on_a_row_it_cannot_read(lines: list[str]) -> None:
    """A station is not left out, nor read with empty fields, without a word (GH-5217)."""
    with pytest.raises(MetaFileFormatError):
        _read_meta_df(_file_of(lines))


@pytest.mark.parametrize("cut", ["00044 19690101 20261227", "12345 Wetterdienst", "00044"])
def test_station_rows_need_coordinates_and_a_name(cut: str) -> None:
    """The check of the rows that climate_urban and derived share with the climate lists (GH-5217)."""
    with pytest.raises(MetaFileFormatError):
        _station_rows([*(f"{line}\n".encode() for line in _HEAD), f"{cut}\n".encode()])


def test_read_meta_df_urban() -> None:
    """climate_urban station lists are parsed by content, tolerating blank date/region fields.

    The two leading lines are the header and its dashes ruler and are dropped. Data rows vary in
    token count because von_datum/bis_datum and (for the 10-minute lists) the trailing
    Bundesland/Abgabe fields are frequently left blank.
    """
    raw_lines = [
        b"Stations_id von_datum bis_datum Stationshoehe geoBreite geoLaenge Stationsname Bundesland Abgabe\n",
        b"----------- --------- --------- ------------- --------- --------- ----------- ---------- ------\n",
        # 10-minute row: blank dates and blank region
        b"13667 269 48.0006 7.8342 Freiburg-Mitte\n",
        # dates present, region still blank
        b"00399 20040701 20260724 100 52.5447 13.4046 Berlin-Alexanderplatz\n",
        # full hourly row: dates, region and a trailing "Frei" Abgabe marker
        b"13667 20080101 20260724 269 48.0006 7.8342 Freiburg-Mitte Baden-Wuerttemberg Frei\n",
        # blank line is skipped
        b"\n",
    ]
    df = _read_meta_df_urban(raw_lines).collect()
    assert df.rows() == [
        ("13667", "", "", "269", "48.0006", "7.8342", "Freiburg-Mitte", ""),
        ("00399", "20040701", "20260724", "100", "52.5447", "13.4046", "Berlin-Alexanderplatz", ""),
        ("13667", "20080101", "20260724", "269", "48.0006", "7.8342", "Freiburg-Mitte", "Baden-Wuerttemberg"),
    ]


def test_read_meta_df_urban_rejects_malformed_rows() -> None:
    """A row that breaks the content assumptions fails loudly instead of shifting every field."""
    header = [
        b"Stations_id von_datum bis_datum Stationshoehe geoBreite geoLaenge Stationsname Bundesland\n",
        b"----------- --------- --------- ------------- --------- --------- ----------- ----------\n",
    ]
    # fewer than two decimal tokens (truncated coordinates)
    with pytest.raises(MetaFileFormatError):
        _read_meta_df_urban([*header, b"13667 269 48.0006 Freiburg-Mitte\n"]).collect()
    # a decimal-valued height would otherwise be mis-read as latitude
    with pytest.raises(MetaFileFormatError):
        _read_meta_df_urban([*header, b"13667 269.5 48.0006 7.8342 Freiburg-Mitte\n"]).collect()


def test_missing_meta_file_skipped(default_settings: Settings) -> None:
    """When a period's meta file is absent, the period is skipped and the request returns empty."""
    with patch(
        "wetterdienst.provider.dwd.observation.api.create_meta_index_for_climate_observations",
        side_effect=MetaFileNotFoundError("No meta file found"),
    ):
        request = DwdObservationRequest(
            parameters=DwdObservationMetadata.minute_10.precipitation,
            settings=default_settings,
        ).all()
        assert request.df.is_empty()


_HEADER = (
    "Stations_id von_datum bis_datum Stationshoehe geoBreite geoLaenge Stationsname Bundesland Abgabe\r\n"
    "----------- --------- --------- ------------- --------- --------- ------------ ---------- ------\r\n"
)
_DATES = dict.fromkeys(("station_id", "start_timestamp", "end_timestamp"), pl.String)
_1_MINUTE = "https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/1_minute/precipitation/"


def _list(*stations: str) -> bytes:
    """Make a description of the stations, each given as ``<id> <name>``."""
    rows = [
        f"{station.split()[0]} 19930630 20260623 202 50.7827 6.0941 {station.split()[1]} Sachsen Frei\r\n"
        for station in stations
    ]
    return (_HEADER + "".join(rows)).encode("latin-1")


def _serve_lists(
    monkeypatch: pytest.MonkeyPatch,
    historical: dict[str, bytes | None],
    stations_with_files: list[str],
    recent: bytes | None,
) -> list[str]:
    """Stand in for the 1 minute directories, and give the list the downloads are noted in.

    ``historical`` is the description of each directory below ``historical/`` (``""`` beside them), None where a year
    has files and no description.
    """
    name = "ein_hist_rr_Beschreibung_Stationen.txt"
    files: dict[str, bytes] = {}
    for directory, content in historical.items():
        if content is not None:
            files[f"{_1_MINUTE}historical/{directory}/{name}".replace("//" + name, "/" + name)] = content
    for station_id in stations_with_files:
        name = (
            station_id
            if station_id.endswith(".zip")
            else f"1minutenwerte_nieder_{station_id}_19930701_19930731_hist.zip"
        )
        files[f"{_1_MINUTE}historical/1993/{name}"] = b""
    if recent is not None:
        files[f"{_1_MINUTE}recent/ein_min_rr_Beschreibung_Stationen.txt"] = recent
    else:
        files[f"{_1_MINUTE}recent/1minutenwerte_nieder_00001_akt.zip"] = b""

    def _file_index(url: str, **_: object) -> pl.LazyFrame:
        urls = [file_url for file_url in files if file_url.startswith(url)]
        return pl.LazyFrame({"filename": [file_url.rsplit("/", 1)[-1] for file_url in urls], "url": urls})

    downloads: list[str] = []

    def _download_file(url: str, **_: object) -> File:
        downloads.append(url.removeprefix(_1_MINUTE))
        return File(url=url, content=BytesIO(files[url]), status=200)

    monkeypatch.setattr(metaindex, "_create_file_index_for_dwd_server", _file_index)
    monkeypatch.setattr(metaindex, "download_file", _download_file)
    return downloads


def _read_1_minute_historical(missing: list[tuple[str, set[str]]] | None = None) -> list[tuple[str, str]]:
    df = create_meta_index_for_climate_observations(
        dataset=DwdObservationMetadata.minute_1.precipitation,
        period=Period.HISTORICAL,
        settings=Settings(),
        on_missing_list=None
        if missing is None
        else lambda e, ids: missing.append((e.url.removeprefix(_1_MINUTE), set(ids))),
    ).collect()
    assert df.get_column("start_timestamp").dtype == pl.Datetime("us", "UTC")
    return df.select("station_id", "name").rows()


_NEWEST = "historical/2025/ein_hist_rr_Beschreibung_Stationen.txt"
_BEFORE = "historical/2024/ein_hist_rr_Beschreibung_Stationen.txt"
_RECENT = "recent/ein_min_rr_Beschreibung_Stationen.txt"


def test_the_1_minute_stations_are_those_of_the_newest_list_and_of_recent(monkeypatch: pytest.MonkeyPatch) -> None:
    """The newest year's list comes first, `recent` adds what only it has, and no older year is downloaded."""
    downloads = _serve_lists(
        monkeypatch,
        historical={"1993": _list("00001 Old"), "2024": _list("00001 Older"), "2025": _list("00001 New")},
        stations_with_files=["00001", "00002"],
        recent=_list("00001 Recent", "00002 OnlyRecent"),
    )

    assert _read_1_minute_historical() == [("00001", "New"), ("00002", "OnlyRecent")]
    assert downloads == [_NEWEST, _RECENT]


@pytest.mark.parametrize("newest_year", ["2025", "2026"])
def test_the_1_minute_stations_with_files_in_no_new_list_are_taken_from_the_year_before(
    monkeypatch: pytest.MonkeyPatch, newest_year: str
) -> None:
    """A list that is not complete yet loses no station, and one older list is read for it, not every one.

    A new year directory without a description is passed over (``2026``).
    """
    downloads = _serve_lists(
        monkeypatch,
        historical={
            "2023": _list("00003 TooOld"),
            "2024": _list("00001 Older", "00002 Left"),
            "2025": _list("00001 New"),
            newest_year: _list("00001 New"),
            **({"2026": None} if newest_year == "2025" else {}),
        },
        stations_with_files=["00001", "00002", "00003"],
        recent=_list("00004 Recent"),
    )

    stations = _read_1_minute_historical()

    before = "2024" if newest_year == "2025" else "2025"
    newest = f"historical/{newest_year}/ein_hist_rr_Beschreibung_Stationen.txt"
    assert downloads == [newest, _RECENT, f"historical/{before}/ein_hist_rr_Beschreibung_Stationen.txt"]
    expected = [("00001", "New"), ("00004", "Recent")]
    if newest_year == "2025":
        expected.insert(1, ("00002", "Left"))
    assert stations == expected


def test_a_list_beside_the_year_directories_is_read_only_where_no_year_has_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """5 minutes has a list at the root of `historical` too: the year's list comes before it."""
    downloads = _serve_lists(
        monkeypatch,
        historical={"": _list("00001 Root"), "2025": _list("00001 Year")},
        stations_with_files=["00001"],
        recent=_list("00001 Recent"),
    )
    assert _read_1_minute_historical() == [("00001", "Year")]
    assert downloads == [_NEWEST, _RECENT]

    downloads = _serve_lists(
        monkeypatch, historical={"": _list("00001 Root")}, stations_with_files=["00001"], recent=None
    )
    assert _read_1_minute_historical() == [("00001", "Root")]
    assert downloads == ["historical/ein_hist_rr_Beschreibung_Stationen.txt"]


def test_the_1_minute_historical_stations_do_not_need_a_recent_list(monkeypatch: pytest.MonkeyPatch) -> None:
    """A `recent` directory without a description costs the stations of no historical list."""
    _serve_lists(
        monkeypatch,
        historical={"2024": _list("00003 Older"), "2025": _list("00001 New")},
        stations_with_files=["00001", "00002", "00003"],
        recent=None,
    )

    missing: list[tuple[str, set[str]]] = []
    assert _read_1_minute_historical(missing) == [("00001", "New"), ("00003", "Older")]
    assert missing == [("recent/", {"00002"})]


def test_no_description_in_any_historical_directory_names_the_stations_of_the_files(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The period is then skipped as any other without a description."""
    _serve_lists(monkeypatch, historical={}, stations_with_files=["00001"], recent=_list("00001 Recent"))

    with pytest.raises(DescriptionFileMissingError) as error:
        _read_1_minute_historical()

    assert error.value.station_ids == frozenset({"00001"})


def test_the_dates_of_a_list_are_widened_to_a_file_wholly_outside_them(monkeypatch: pytest.MonkeyPatch) -> None:
    """A start after the first file is moved to it, and an end before a later file to that file."""
    # the lists say 1993-06-30 to 2026-06-23: 00001 has files before and after, 00002 files that overlap both dates
    # (the start of one is moved to the first day of its file, the end of one is not)
    _serve_lists(
        monkeypatch,
        historical={"2025": _list("00001 A", "00002 B")},
        stations_with_files=[
            "1minutenwerte_nieder_00001_19920101_19920131_hist.zip",
            "1minutenwerte_nieder_00001_20270101_20270131_hist.zip",
            "1minutenwerte_nieder_00002_19930601_19930630_hist.zip",
            "1minutenwerte_nieder_00002_20260601_20260630_hist.zip",
        ],
        recent=None,
    )

    df = create_meta_index_for_climate_observations(
        dataset=DwdObservationMetadata.minute_1.precipitation, period=Period.HISTORICAL, settings=Settings()
    ).collect()

    assert [
        (station, start.date(), end.date())
        for station, start, end in df.select("station_id", "start_timestamp", "end_timestamp").iter_rows()
    ] == [
        ("00001", dt.date(1992, 1, 1), dt.date(2027, 1, 31)),
        ("00002", dt.date(1993, 6, 1), dt.date(2026, 6, 23)),
    ]


@pytest.mark.parametrize(
    "dataset", [DwdObservationMetadata.minute_1.precipitation, DwdObservationMetadata.minute_5.precipitation]
)
def test_the_historical_list_of_1_and_5_minutes_is_made_of_the_lists_by_year(
    monkeypatch: pytest.MonkeyPatch, dataset: DatasetModel
) -> None:
    """Both datasets have a directory per year below `historical`, and neither takes whichever list comes first."""
    asked: list[DatasetModel] = []

    def _lists_by_year(dataset: DatasetModel, _settings: Settings, _on_missing_list: object) -> pl.LazyFrame:
        asked.append(dataset)
        return pl.LazyFrame({"station_id": [], "start_timestamp": [], "end_timestamp": []}, schema=_DATES)

    monkeypatch.setattr(metaindex, "_create_meta_index_for_lists_by_year", _lists_by_year)

    create_meta_index_for_climate_observations(dataset=dataset, period=Period.HISTORICAL, settings=Settings())

    assert asked == [dataset]


def test_a_recent_list_that_is_gone_is_done_without_and_the_listing_is_dropped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The listing kept for 12 hours may name a list DWD has renamed since; another failure is raised."""
    _serve_lists(
        monkeypatch,
        historical={"2025": _list("00001 New")},
        stations_with_files=["00001", "00002"],
        recent=_list("00001 R"),
    )
    download_file = metaindex.download_file
    failure: list[Exception] = [FileNotFoundError("gone")]

    def _download_file(url: str, **kwargs: object) -> File:
        if "/recent/" in url:
            return File(url=url, content=failure[0], status=404)
        return download_file(url=url, **kwargs)

    dropped: list[str] = []
    monkeypatch.setattr(metaindex, "download_file", _download_file)
    monkeypatch.setattr(metaindex, "forget_listing_of_missing_file", lambda url, *_: dropped.append(url))
    missing: list[tuple[str, set[str]]] = []

    assert _read_1_minute_historical(missing) == [("00001", "New")]
    assert missing == [("recent/", {"00002"})]
    assert dropped == [f"{_1_MINUTE}{_RECENT}"]

    failure[0] = TimeoutError()
    with pytest.raises(DownloadError):
        _read_1_minute_historical(missing)


def test_no_description_drops_the_listings_of_the_year_directories(monkeypatch: pytest.MonkeyPatch) -> None:
    """DWD uploads a description after the files, into a year directory whose listing is kept under its own URL."""
    _serve_lists(monkeypatch, historical={}, stations_with_files=["00001"], recent=None)
    dropped: list[str] = []
    monkeypatch.setattr(metaindex, "forget_listing_of_missing_file", lambda url, *_: dropped.append(url))
    monkeypatch.setattr(metaindex, "forget_description_missing", lambda *_: None)

    with pytest.raises(DescriptionFileMissingError):
        _read_1_minute_historical()

    assert dropped == [f"{_1_MINUTE}historical/1993/"]


@pytest.mark.parametrize(
    "content",
    [b"", _HEADER.encode("latin-1"), (_HEADER + "SP von_datum bis_datum\r\n").encode("latin-1")],
    ids=["no bytes", "the head alone", "a head of three lines alone"],
)
def test_a_list_that_names_no_station_is_passed_over(monkeypatch: pytest.MonkeyPatch, content: bytes) -> None:
    """A file DWD has begun is no list: the year before is read, and `recent` is done without as a missing one."""
    _serve_lists(
        monkeypatch,
        historical={"2024": _list("00001 Older"), "2025": content},
        stations_with_files=["00001", "00002"],
        recent=content,
    )
    missing: list[tuple[str, set[str]]] = []

    assert _read_1_minute_historical(missing) == [("00001", "Older")]
    assert missing == [("recent/", {"00002"})]


def test_no_list_that_names_a_station_is_as_no_list(monkeypatch: pytest.MonkeyPatch) -> None:
    """The period is then skipped as any other without a description."""
    _serve_lists(monkeypatch, historical={"2025": b""}, stations_with_files=["00001"], recent=None)
    monkeypatch.setattr(metaindex, "forget_listing_of_missing_file", lambda *_: None)
    monkeypatch.setattr(metaindex, "forget_description_missing", lambda *_: None)

    with pytest.raises(DescriptionFileMissingError):
        _read_1_minute_historical()


def test_a_year_list_that_is_gone_is_passed_over_and_the_listing_is_dropped(monkeypatch: pytest.MonkeyPatch) -> None:
    """The year before answers for a list the listing names and the server has not; another failure is raised."""
    _serve_lists(
        monkeypatch,
        historical={"2024": _list("00001 Older"), "2025": _list("00001 New")},
        stations_with_files=["00001"],
        recent=None,
    )
    download_file = metaindex.download_file
    failure: list[Exception] = [FileNotFoundError("gone")]

    def _download_file(url: str, **kwargs: object) -> File:
        if "/2025/" in url:
            return File(url=url, content=failure[0], status=404)
        return download_file(url=url, **kwargs)

    dropped: list[str] = []
    monkeypatch.setattr(metaindex, "download_file", _download_file)
    monkeypatch.setattr(metaindex, "forget_listing_of_missing_file", lambda url, *_: dropped.append(url))

    assert _read_1_minute_historical() == [("00001", "Older")]
    assert dropped == [f"{_1_MINUTE}{_NEWEST}"]

    failure[0] = TimeoutError()
    with pytest.raises(DownloadError):
        _read_1_minute_historical()


def test_the_cached_copy_of_a_list_that_names_no_station_is_dropped(tmp_path: Path) -> None:
    """A body caught while DWD was writing it would otherwise answer for 12 hours."""
    path = "/KL_Tageswerte_Beschreibung_Stationen.txt"
    network._unreadable_dropped.clear()  # noqa: SLF001
    with serving() as server:
        server.contents[path] = _HEADER.encode("latin-1")
        server.files.add(path)
        settings = Settings(cache_dir=str(tmp_path / "cache"))
        with pytest.raises(DescriptionFileMissingError):
            metaindex._read_station_list(f"{server.base}{path}", settings)  # noqa: SLF001

        server.contents[path] = _list("00001 Written")

        df = metaindex._read_station_list(f"{server.base}{path}", settings).collect()  # noqa: SLF001
    assert df.get_column("station_id").to_list() == ["00001"]


_NOW = "https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/5_minutes/precipitation/now/"


def _serve_now(monkeypatch: pytest.MonkeyPatch, files: dict[str, bytes | None]) -> None:
    """Stand in for the `now` directory: the names it lists, None for one the server answers with a 404."""

    def _file_index(url: str, **_: object) -> pl.LazyFrame:
        return pl.LazyFrame({"filename": list(files), "url": [f"{url}{name}" for name in files]})

    def _download_file(url: str, **_: object) -> File:
        content = files[url.removeprefix(_NOW)]
        if content is None:
            return File(url=url, content=FileNotFoundError("gone"), status=404)
        return File(url=url, content=BytesIO(content), status=200)

    monkeypatch.setattr(metaindex, "_create_file_index_for_dwd_server", _file_index)
    monkeypatch.setattr(metaindex, "download_file", _download_file)
    monkeypatch.setattr(metaindex, "forget_listing_of_missing_file", lambda *_: None)


def _read_now() -> list[tuple[str, str]]:
    return (
        create_meta_index_for_climate_observations(
            dataset=DwdObservationMetadata.minute_5.precipitation, period=Period.NOW, settings=Settings()
        )
        .collect()
        .select("station_id", "name")
        .rows()
    )


_MAIN = "5min_now_rr_Beschreibung_Stationen.txt"
_PARTNER = "5min_now_rr_Beschreibung_Stationen_partner.txt"


@pytest.mark.parametrize("names", [[_MAIN, _PARTNER], [_PARTNER, _MAIN]], ids=["main-first", "partner-first"])
def test_the_partner_list_is_read_with_the_main_one_which_wins(
    monkeypatch: pytest.MonkeyPatch, names: list[str]
) -> None:
    """A station of either is found, one of both has the main list's row, whichever is listed first (GH-5026)."""
    contents = {_MAIN: _list("00001 Main", "00002 Main"), _PARTNER: _list("00002 Partner", "00003 Partner")}
    _serve_now(monkeypatch, {name: contents[name] for name in names})

    assert _read_now() == [("00001", "Main"), ("00002", "Main"), ("00003", "Partner")]


@pytest.mark.parametrize("content", [None, b""], ids=["gone", "no bytes"])
def test_a_partner_list_that_cannot_be_read_is_done_without(
    monkeypatch: pytest.MonkeyPatch, content: bytes | None
) -> None:
    """The stations of the main list are not lost with it."""
    _serve_now(monkeypatch, {_MAIN: _list("00001 Main"), _PARTNER: content})

    assert _read_now() == [("00001", "Main")]


def test_a_leftover_list_is_read_only_where_there_is_no_other(monkeypatch: pytest.MonkeyPatch) -> None:
    """A `_` name, which sorts first, is DWD's leftover: the `now` extreme wind of the towns had one of July."""
    _serve_now(monkeypatch, {"_Beschreibung_Stationen.txt": _list("00001 Leftover"), _MAIN: _list("00001 Main")})
    assert _read_now() == [("00001", "Main")]

    _serve_now(monkeypatch, {"_Beschreibung_Stationen.txt": _list("00001 Leftover")})
    assert _read_now() == [("00001", "Leftover")]
