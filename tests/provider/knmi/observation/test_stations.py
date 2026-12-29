# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The stations of KNMI, read from its EDR API (GH-3928, GH-4008).

`GET /collections/{collection}/locations` lists the 77 stations with their name, position, height, type and WIGOS
identifier, and no dates. What keeps a station that has closed out of a listing for a window (GH-4008: Soesterberg,
closed
in 2008, was the second nearest station to De Bilt in a listing for 2026) is read from the API too: the stations that
are
not in the list of those open now, and the last monthly value of each, three requests of the quota in all.
"""

from __future__ import annotations

import datetime as dt
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

import polars as pl
import pytest

from tests.provider.knmi.observation import catalogue
from tests.provider.knmi.observation.edr_stub import EdrStub, World
from wetterdienst.exceptions import (
    CredentialRejectedError,
    DownloadError,
    NoInternetError,
    ProviderRateLimitError,
)
from wetterdienst.metadata.resolution import Resolution
from wetterdienst.provider.knmi.observation import api, edr
from wetterdienst.provider.knmi.observation import stations as stations_module
from wetterdienst.provider.knmi.observation.api import KnmiObservationRequest
from wetterdienst.settings import Settings
from wetterdienst.util.network import File

if TYPE_CHECKING:
    from pathlib import Path

UTC = dt.UTC
NOW = dt.datetime(2026, 11, 12, 12, 30, tzinfo=UTC)
KEY = "knmi-edr-key-for-test-9f3a"
ALL = list(catalogue.LOCATIONS)
FOG = {"06233"}
#: the stations a resolution cannot have: the fog stations are only in the 10-minute data, block 78 not in the
#: annual, and
#: Soesterberg (closed in 2008) not in the 10-minute data that begins in 2012
NOT_IN = {
    "10_minutes": {"06265"},
    "hourly": FOG,
    "daily": FOG,
    "monthly": FOG,
    "annual": FOG | {"78871", "78990"},
}


@pytest.fixture(autouse=True)
def _pinned_now(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(api, "_now", lambda: NOW)


def _closed_worlds(edr_server: EdrStub, *, valkenburg: bool = True) -> None:
    """Serve the monthly and the daily values of the closed stations as the real API has them (2026-11-12).

    Soesterberg: the last monthly value is June 2008 (stamped 2008-07-01), the last daily one is of 2008-11-16 (the last
    month has none: a month needs its days). F16-A: July 2020 and 2020-08-30. Valkenburg: April 2016 and 2016-05-02.
    """
    monthly = World.generated(Resolution.MONTHLY, ["06265"], dt.datetime(2007, 8, 1, tzinfo=UTC), 12)
    monthly.cells.update(World.generated(Resolution.MONTHLY, ["06206"], dt.datetime(2019, 9, 1, tzinfo=UTC), 12).cells)
    daily = World.generated(Resolution.DAILY, ["06265"], dt.datetime(2008, 7, 2, tzinfo=UTC), 139)
    daily.cells.update(World.generated(Resolution.DAILY, ["06206"], dt.datetime(2020, 8, 2, tzinfo=UTC), 30).cells)
    if valkenburg:
        monthly.cells.update(
            World.generated(Resolution.MONTHLY, ["06210"], dt.datetime(2015, 7, 1, tzinfo=UTC), 11).cells
        )
        daily.cells.update(World.generated(Resolution.DAILY, ["06210"], dt.datetime(2016, 5, 2, tzinfo=UTC), 2).cells)
    edr_server.worlds[edr.COLLECTION_BY_RESOLUTION[Resolution.MONTHLY]] = monthly
    edr_server.worlds[edr.COLLECTION_BY_RESOLUTION[Resolution.DAILY]] = daily


@pytest.fixture
def closed(edr_server: EdrStub) -> EdrStub:
    """Serve the stations that have closed, as KNMI's list has them: the list of those open now leaves them out."""
    edr_server.closed = dict(catalogue.ENDS)
    _closed_worlds(edr_server)
    return edr_server


def _request(tmp_path: Path, *resolutions: str, key: str | None = KEY, **kwargs: object) -> KnmiObservationRequest:
    return KnmiObservationRequest(
        parameters=[(resolution, "data") for resolution in resolutions],
        settings=Settings(auth={"knmi_edr": key} if key else {}, cache_dir=tmp_path / "cache"),
        **kwargs,
    )


def _stations(tmp_path: Path, *resolutions: str) -> pl.DataFrame:
    return _request(tmp_path, *resolutions).all().df


def _paths(server: EdrStub) -> list[str]:
    return [
        urlsplit(path).path.rsplit("/", 1)[-1] + ("?" + urlsplit(path).query[:9] if "?" in path else "")
        for path in server.asked()
    ]


@pytest.mark.parametrize("resolution", NOT_IN)
@pytest.mark.usefixtures("closed")
def test_the_stations_of_a_resolution_are_those_of_the_list_that_have_data(tmp_path: Path, resolution: str) -> None:
    """A station is listed for a resolution unless its dataset cannot hold it: fog stations, closed before it began."""
    listed = _stations(tmp_path, resolution).get_column("station_id").to_list()
    assert listed == [station for station in ALL if station not in NOT_IN[resolution]]


@pytest.mark.parametrize("resolution", ["hourly", "daily", "monthly", "annual"])
@pytest.mark.usefixtures("closed")
def test_a_station_that_has_only_history_is_listed(tmp_path: Path, resolution: str) -> None:
    """Valkenburg (closed 2016) and Soesterberg (2008) have history, and no latest data lists them (GH-4008)."""
    assert {"06210", "06265"} <= set(_stations(tmp_path, resolution).get_column("station_id"))


@pytest.mark.usefixtures("closed")
def test_a_station_closed_before_the_10_minute_data_began_is_not_one_of_them(tmp_path: Path) -> None:
    """The 10-minute data starts in 2012: Valkenburg (closed 2016) is in it, Soesterberg (2008) cannot be."""
    listed = set(_stations(tmp_path, "10_minutes").get_column("station_id"))
    assert "06210" in listed
    assert "06265" not in listed


@pytest.mark.usefixtures("closed")
def test_every_station_has_its_wigos_identifier_a_position_and_a_height_with_its_sign(tmp_path: Path) -> None:
    """`wigos_id` is the `id` of the list, `station_id` the WMO number (`wmoId`), the height keeps its sign."""
    df = _stations(tmp_path, "10_minutes")
    rows = {row["station_id"]: row for row in df.iter_rows(named=True)}
    assert rows["06260"]["wigos_id"] == "0-20000-0-06260"
    assert rows["06233"]["wigos_id"] == "0-528-0-06233"
    assert (rows["06260"]["name"], rows["06260"]["latitude"], rows["06260"]["longitude"]) == (
        "De Bilt",
        52.0989,
        5.1797,
    )
    assert rows["06240"]["elevation"] == -3.87
    assert rows["06344"]["elevation"] == -5.14
    assert rows["78990"]["longitude"] == -68.2758
    assert {row["resolution"] for row in rows.values()} == {"10_minutes"}


@pytest.mark.usefixtures("closed")
def test_a_closed_station_ends_with_its_last_day_with_a_value_and_no_station_has_a_start(tmp_path: Path) -> None:
    """`end_timestamp` is the end of the last day with a value of a closed station, null for an open one.

    `start_timestamp` is null: the start of a station in KNMI's catalogue is not the first day of its data (Schiphol's
    station starts in 1990 and its daily values in 1951), and `/locations?datetime=` leaves it out of a window in 1960.
    The last month of a station has no monthly value, so the end is not that of the last monthly value: Soesterberg's is
    June 2008 and its daily values run to 2008-11-16 (`2008-11-17`, the end of that day).
    """
    df = _stations(tmp_path, "daily")
    assert df.get_column("start_timestamp").null_count() == df.height
    ends = dict(df.select("station_id", "end_timestamp").iter_rows())
    assert ends["06265"] == dt.datetime(2008, 11, 17, tzinfo=UTC)
    assert ends["06206"] == dt.datetime(2020, 8, 31, tzinfo=UTC)
    assert ends["06210"] == dt.datetime(2016, 5, 3, tzinfo=UTC)
    assert [station for station, end in ends.items() if end is not None] == ["06206", "06210", "06265"]
    assert df.schema["end_timestamp"] == pl.Datetime("us", "UTC")


@pytest.mark.usefixtures("closed")
def test_the_end_of_a_closed_station_is_a_day_later_at_10_minutes_and_hourly(tmp_path: Path) -> None:
    """The finer data runs past the last day of the daily collection: F16-A has 10-minute values 12 hours after it.

    So the end of the hourly and the 10-minute listing is a day after that of the daily one, which keeps the station in
    a window that starts then even with no buffer (`station_end_tolerance_days=0`); the daily, monthly and annual ones
    are the end of the last day.
    """
    from wetterdienst.model.request import limit_to_window  # noqa: PLC0415

    daily = dict(_stations(tmp_path, "daily").select("station_id", "end_timestamp").iter_rows())
    assert daily["06206"] == dt.datetime(2020, 8, 31, tzinfo=UTC)
    for resolution in ("hourly", "10_minutes"):
        ends = dict(_stations(tmp_path, resolution).select("station_id", "end_timestamp").iter_rows())
        assert ends["06206"] == dt.datetime(2020, 9, 1, tzinfo=UTC)
        assert ends["06210"] == dt.datetime(2016, 5, 4, tzinfo=UTC)
    start, end = dt.datetime(2020, 9, 1, tzinfo=UTC), dt.datetime(2020, 9, 10, tzinfo=UTC)
    finer = _stations(tmp_path, "hourly")
    coarser = _stations(tmp_path, "daily")
    assert "06206" in limit_to_window(finer, start, end, 0).get_column("station_id").to_list()
    assert "06206" not in limit_to_window(coarser, start, end, 0).get_column("station_id").to_list()


def test_a_closed_station_without_a_value_has_no_end(edr_server: EdrStub, tmp_path: Path) -> None:
    """A closed station that the API holds no monthly value of has no end, and so is not cut from any window."""
    edr_server.closed = dict(catalogue.ENDS)
    _closed_worlds(edr_server, valkenburg=False)
    ends = dict(_stations(tmp_path, "daily").select("station_id", "end_timestamp").iter_rows())
    assert ends["06210"] is None
    assert ends["06265"] == dt.datetime(2008, 11, 17, tzinfo=UTC)


def test_a_closed_station_with_no_daily_value_after_its_last_month_ends_with_that_month(
    edr_server: EdrStub, tmp_path: Path
) -> None:
    """Hoofdplaat on 2026-11-12: monthly values to 2016-01, and none of the days after: the end is that month's."""
    edr_server.closed = {"06210": dt.datetime(2016, 5, 3, tzinfo=UTC)}
    edr_server.worlds[edr.COLLECTION_BY_RESOLUTION[Resolution.MONTHLY]] = World.generated(
        Resolution.MONTHLY, ["06210"], dt.datetime(2015, 7, 1, tzinfo=UTC), 11
    )
    ends = dict(_stations(tmp_path, "daily").select("station_id", "end_timestamp").iter_rows())
    assert ends["06210"] == dt.datetime(2016, 5, 1, tzinfo=UTC)


@pytest.mark.usefixtures("closed")
def test_a_listing_for_a_window_in_2026_leaves_out_the_stations_closed_long_before(tmp_path: Path) -> None:
    """The nearest three to De Bilt for January 2026 do not include Soesterberg (closed 2008) or Valkenburg (2016).

    The rank listing is cut to the window as the stations route is (`limit_stations_to_window`, GH-3026): without an
    end a closed station was kept, and was the nearest after De Bilt.
    """
    from wetterdienst.ui.core import limit_stations_to_rank, limit_stations_to_window  # noqa: PLC0415

    request = _request(
        tmp_path, "hourly", start=dt.datetime(2026, 1, 1, tzinfo=UTC), end=dt.datetime(2026, 1, 31, tzinfo=UTC)
    )
    ranked = request.filter_by_rank(latlon=(52.0989, 5.1797), rank=3)
    assert ranked.df.get_column("station_id").to_list()[:2] == ["06260", "06265"]  # nearest, with no window
    cut = limit_stations_to_rank(limit_stations_to_window(ranked)).df.get_column("station_id").to_list()
    assert len(cut) == 3
    assert not {"06265", "06210", "06206"} & set(cut)
    assert cut[0] == "06260"


@pytest.mark.usefixtures("closed")
def test_a_window_a_closed_station_has_data_in_keeps_it_and_one_after_it_leaves_it_out(tmp_path: Path) -> None:
    """Soesterberg has daily values to 2008-11-16 (its last monthly one is June 2008): listed for them, not for 2009."""
    from wetterdienst.ui.core import limit_stations_to_window  # noqa: PLC0415

    def kept(start: dt.datetime, end: dt.datetime) -> list[str]:
        request = _request(tmp_path, "daily", start=start, end=end)
        return limit_stations_to_window(request.all()).df.get_column("station_id").to_list()

    assert "06265" in kept(dt.datetime(2008, 11, 1, tzinfo=UTC), dt.datetime(2008, 11, 16, tzinfo=UTC))
    assert "06265" in kept(dt.datetime(2008, 6, 15, tzinfo=UTC), dt.datetime(2008, 7, 10, tzinfo=UTC))
    assert "06265" not in kept(dt.datetime(2009, 1, 1, tzinfo=UTC), dt.datetime(2009, 1, 31, tzinfo=UTC))


@pytest.mark.usefixtures("closed")
def test_an_hourly_window_a_closed_station_has_data_in_keeps_it(tmp_path: Path) -> None:
    """F16-A has daily values to 2020-08-30 (monthly to July 2020): an hourly listing for 2020-08-10 to 20 has it."""
    from wetterdienst.ui.core import limit_stations_to_window  # noqa: PLC0415

    request = _request(
        tmp_path, "hourly", start=dt.datetime(2020, 8, 10, tzinfo=UTC), end=dt.datetime(2020, 8, 20, tzinfo=UTC)
    )
    assert "06206" in limit_stations_to_window(request.all()).df.get_column("station_id").to_list()


@pytest.mark.usefixtures("closed")
def test_a_station_that_starts_after_its_catalogue_does_not_vanish_from_an_old_window(tmp_path: Path) -> None:
    """Schiphol (catalogue 1990, data 1951) is listed for a window in 1960, which `/locations?datetime=` would not."""
    from wetterdienst.ui.core import limit_stations_to_window  # noqa: PLC0415

    request = _request(
        tmp_path, "daily", start=dt.datetime(1960, 1, 1, tzinfo=UTC), end=dt.datetime(1960, 1, 31, tzinfo=UTC)
    )
    assert "06240" in limit_stations_to_window(request.all()).df.get_column("station_id").to_list()


@pytest.mark.usefixtures("closed")
def test_the_fog_type_is_compared_stripped_and_in_lower_case(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A change of the label's case or padding does not bring the fog stations into the validated datasets."""
    frame = catalogue.locations_frame("06233", "06260").with_columns(
        pl.when(pl.col("station_id") == "06233").then(pl.lit(" FOG Station ")).otherwise(pl.col("type")).alias("type")
    )
    monkeypatch.setattr(api, "read_stations", lambda *_args: frame)
    assert _stations(tmp_path, "hourly").get_column("station_id").to_list() == ["06260"]
    assert _stations(tmp_path, "10_minutes").get_column("station_id").to_list() == ["06233", "06260"]


@pytest.mark.usefixtures("closed")
def test_the_caribbean_stations_are_no_stations_of_the_annual_dataset(tmp_path: Path) -> None:
    """The annual collection answers 404 for block 78 (read 2026-11-12), the daily and monthly ones have data."""
    annual = set(_stations(tmp_path, "annual").get_column("station_id"))
    monthly = set(_stations(tmp_path, "monthly").get_column("station_id"))
    assert not {"78871", "78990"} & annual
    assert {"78871", "78990"} <= monthly


def test_the_stations_cost_the_lists_the_monthly_values_and_a_day_request_for_each_closed_station(
    closed: EdrStub, tmp_path: Path
) -> None:
    """Five resolutions: the list, the list of those open now, the monthly values of the closed stations, a day each.

    The daily values of each closed station (the last day of a station is not in its last month): 3 + 3 requests here.

    A second listing is served from the cache (12 hours for the two lists, a week for the dates).
    """
    _stations(tmp_path, "10_minutes", "hourly", "daily", "monthly", "annual")
    assert _paths(closed) == [
        "locations",
        "locations?datetime=",
        "0-20000-0-06206,0-20000-0-06210,0-20000-0-06265?datetime=",
        "0-20000-0-06206?datetime=",
        "0-20000-0-06210?datetime=",
        "0-20000-0-06265?datetime=",
    ]
    assert len(closed.asked()) == 6

    _stations(tmp_path, "hourly")

    assert len(closed.asked()) == 6


def test_with_no_station_closed_the_dates_are_not_asked_for(edr_server: EdrStub, tmp_path: Path) -> None:
    """Two requests where no station has closed (the list, and the list of those open now): no monthly request."""
    df = _stations(tmp_path, "daily")
    assert df.get_column("end_timestamp").null_count() == df.height
    assert _paths(edr_server) == ["locations", "locations?datetime="]


def test_a_list_that_cannot_be_read_is_a_download_error_and_is_not_kept(edr_server: EdrStub, tmp_path: Path) -> None:
    """A 200 that is no list of stations is raised (GH-5312), dropped from the cache and asked for again."""
    edr_server.locations_bodies.append(b"<html>maintenance</html>")
    with pytest.raises(DownloadError, match="no list of stations"):
        _stations(tmp_path, "daily")

    second = _stations(tmp_path, "daily")
    assert second.get_column("station_id").to_list() == [s for s in ALL if s not in FOG]


def test_a_refused_key_is_the_error_that_names_the_edr_key(edr_server: EdrStub, tmp_path: Path) -> None:
    """The list of the stations is the first request of a query: a key the gateway refuses is met there."""
    edr_server.key = "another-key"
    with pytest.raises(CredentialRejectedError, match="WD_AUTH__KNMI_EDR"):
        _stations(tmp_path, "daily")


def test_a_list_that_does_not_answer_is_a_download_error_and_no_empty_list(edr_server: EdrStub, tmp_path: Path) -> None:
    """A 5xx that the retries do not clear is not an answer: an empty list would read as a network with no stations."""
    edr_server.statuses.extend([500, 500, 500])
    with pytest.raises(DownloadError):
        _stations(tmp_path, "daily")


def test_a_list_of_the_open_stations_that_cannot_be_read_is_a_download_error(
    edr_server: EdrStub, tmp_path: Path
) -> None:
    """Without the open ones a closed station would be listed as open (GH-5313)."""
    edr_server.locations_bodies.extend([catalogue.locations_json(edr_server.listed), b"<html>maintenance</html>"])
    with pytest.raises(DownloadError, match="no list of stations"):
        _stations(tmp_path, "daily")


def test_dates_of_a_closed_station_that_cannot_be_read_are_a_download_error(closed: EdrStub, tmp_path: Path) -> None:
    """A list without the end of a closed station is in part (GH-5313)."""
    closed.raw = b"<html>maintenance</html>"
    with pytest.raises(DownloadError, match="no CoverageJSON"):
        _stations(tmp_path, "daily")


@pytest.mark.parametrize("status", [400, 413, 422])
def test_dates_that_are_refused_for_most_closed_stations_are_a_download_error(
    closed: EdrStub, tmp_path: Path, status: int
) -> None:
    """Then it is not the station, and the list would answer closed ones as open (GH-5313)."""
    closed.always = status
    with pytest.raises(DownloadError, match="most of the closed stations"):
        _stations(tmp_path, "daily")


def test_dates_that_are_refused_for_two_of_three_closed_stations_are_a_download_error(
    closed: EdrStub, tmp_path: Path
) -> None:
    """More than half is most: the third, which the API would answer, does not change that."""
    # the two lists, then the monthly values of the three at once and of the first two alone
    closed.statuses.extend([None, None, 400, 400, 400])
    with pytest.raises(DownloadError, match="most of the closed stations"):
        _stations(tmp_path, "daily")


#: the two lists, the monthly values of the three closed stations at once, then each alone: 06210, the second, refused
_REFUSES_06210 = [None, None, 400, None, 400]


@pytest.mark.parametrize(
    ("station", "first", "last", "warned"),
    [
        ("06206", dt.datetime(2020, 8, 2, tzinfo=UTC), dt.datetime(2020, 8, 20, tzinfo=UTC), []),
        ("06210", dt.datetime(2016, 5, 1, tzinfo=UTC), dt.datetime(2016, 5, 3, tzinfo=UTC), [["06210"]]),
    ],
)
def test_values_warn_of_refused_dates_only_where_the_station_is_asked_for(
    closed: EdrStub, tmp_path: Path, station: str, first: dt.datetime, last: dt.datetime, warned: list[list[str]]
) -> None:
    """The refusal of one station's dates says nothing of the values of another (GH-5313)."""
    closed.statuses.extend(_REFUSES_06210)
    result = _request(tmp_path, "daily", start=first, end=last).filter_by_station_id(station).values().all()
    assert not result.df.is_empty()
    assert [warning["stations"] for warning in result.warnings if warning["code"] == "file-skipped"] == warned


def test_a_rank_search_that_does_not_read_the_refused_station_does_not_warn(closed: EdrStub, tmp_path: Path) -> None:
    """The ranked list holds every station, the walk reads the nearest one with data only (GH-5313)."""
    closed.statuses.extend(_REFUSES_06210)
    request = _request(
        tmp_path, "daily", start=dt.datetime(2020, 8, 2, tzinfo=UTC), end=dt.datetime(2020, 8, 20, tzinfo=UTC)
    )
    *_, longitude, latitude = catalogue.LOCATIONS["06206"]
    ranked = request.filter_by_rank((latitude, longitude), rank=1)
    result = ranked.values().all()
    assert "06210" in ranked.df.get_column("station_id")
    assert result.df.get_column("station_id").unique().to_list() == ["06206"]
    assert not [warning for warning in result.warnings if warning["code"] == "file-skipped"]


def test_a_list_does_not_name_a_refused_station_that_it_does_not_hold(closed: EdrStub, tmp_path: Path) -> None:
    """A fog station is in the 10-minute list only (GH-5313)."""
    closed.closed["06233"] = closed.closed["06206"]
    # the two lists, the four closed stations at once, then each alone: the fog station, of another issuer, is the last
    closed.statuses.extend([None, None, 400, None, None, None, 400])
    result = _request(tmp_path, "daily").all()
    assert "06233" not in result.df.get_column("station_id")
    assert result.warnings == []


def test_a_filtered_station_list_does_not_warn_of_refused_dates(closed: EdrStub, tmp_path: Path) -> None:
    """Only the full list names such a station (GH-5313): a filter is what a values request selects with."""
    closed.statuses.extend(_REFUSES_06210)
    result = _request(tmp_path, "daily").filter_by_station_id("06210")
    assert result.df.get_column("end_timestamp").to_list() == [None]
    assert result.warnings == []


@pytest.mark.parametrize("status", [400, 413, 422])
@pytest.mark.parametrize("refused_at", ["monthly", "daily"])
def test_a_closed_station_whose_dates_are_refused_is_listed_without_its_end(
    closed: EdrStub, tmp_path: Path, status: int, refused_at: str
) -> None:
    """One station's refusal does not take the list down; a warning says whose end is missing (GH-5313)."""
    ends = dict(_request(tmp_path / "whole", "daily").all().df.select("station_id", "end_timestamp").iter_rows())
    closed.requests.clear()
    stations = list(catalogue.ENDS)
    # the lists of all and of the open stations, then the monthly values of the three closed stations
    if refused_at == "monthly":
        # their one request, then each alone: the second is refused
        closed.statuses.extend([None, None, status, None, status])
    else:
        # their one request, then the daily values of each: the second is refused
        closed.statuses.extend([None, None, None, None, status])
    result = _request(tmp_path, "daily").all()
    given = dict(result.df.select("station_id", "end_timestamp").iter_rows())
    refused = [station for station in stations if given[station] is None]
    assert len(refused) == 1
    assert given == ends | {refused[0]: None}
    (warning,) = result.warnings
    assert warning["code"] == "file-skipped"
    assert warning["stations"] == refused
    assert f"status {status}" in warning["message"]


@pytest.mark.parametrize(
    ("status", "error"),
    [(429, ProviderRateLimitError), (500, DownloadError), (503, DownloadError)],
)
@pytest.mark.parametrize("before", [2, 3])
def test_a_failure_for_the_dates_of_a_closed_station_fails_the_list(
    closed: EdrStub, tmp_path: Path, status: int, error: type[Exception], before: int
) -> None:
    """Only a refusal of a station is let go: a quota or a server error fails monthly and daily values alike."""
    closed.statuses.extend([None] * before + [status] * 20)
    with pytest.raises(error):
        _stations(tmp_path, "daily")


@pytest.mark.usefixtures("closed")
def test_no_connection_for_the_dates_of_a_closed_station_fails_the_list(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """As a server error does."""
    fetch = stations_module.fetch

    def fetch_without_data(url: str, *args: object) -> File:
        if "/locations/" not in url:
            return fetch(url, *args)
        return File(url=url, content=NoInternetError("no connection"), status=0)

    monkeypatch.setattr(stations_module, "fetch", fetch_without_data)
    with pytest.raises(NoInternetError):
        _stations(tmp_path, "daily")
