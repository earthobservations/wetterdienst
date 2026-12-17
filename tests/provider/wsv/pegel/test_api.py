# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tests for WSV Pegelonline, in particular its per-station source units."""

import datetime as dt
import json
import re

import polars as pl
import pytest

from wetterdienst import Options
from wetterdienst.exceptions import NoInternetError
from wetterdienst.provider.wsv.pegel import WsvPegelRequest
from wetterdienst.provider.wsv.pegel.api import _SOURCE_UNIT_FACTORS
from wetterdienst.util.network import File

# WSV is read by a window (`date_required`), and the reader refuses a request without one (GH-3562); the readings these
# tests serve are of no date in particular
WINDOW = {"start": "2000-01-01", "end": "2100-01-01"}


def test_wsv_source_unit_factors_are_identity_for_the_declared_unit() -> None:
    """Test that every scaled parameter leaves the unit it is declared in untouched.

    The factors convert a station's own unit to the unit declared in the metadata, so the declared
    unit must map to 1.0. A factor other than 1.0 there would rescale the majority of stations,
    which is the failure this whole mechanism exists to prevent, only inverted.
    """
    metadata = WsvPegelRequest.metadata
    declared = {
        parameter.name_original: parameter.unit
        for resolution in metadata
        for dataset in resolution
        for parameter in dataset.parameters
    }
    # the source's spelling of each declared unit; a declared unit missing here is a KeyError
    # rather than a silent skip, so this cannot go stale unnoticed
    unit_names = {
        "centimeter": "cm",
        "meter_per_second": "m/s",
        "microsiemens_per_centimeter": "µS/cm",
        "nephelometric_turbidity": "NTU",
        "second": "s",
    }
    for name_original, factors in _SOURCE_UNIT_FACTORS.items():
        source_unit = unit_names[declared[name_original]]
        assert source_unit in factors, f"{name_original}: no source unit matches the declared unit"
        assert factors[source_unit] == 1.0, f"{name_original}: {source_unit} is the declared unit but is scaled"


def test_wsv_source_unit_factors_convert_the_other_units_correctly() -> None:
    """Test the factors that actually rescale, which the identity check above cannot reach.

    A typo in one of these is the failure mode this whole mechanism exists to prevent, and it would
    be invisible: the value is simply wrong by a power of ten at the minority of stations.
    """
    expected = {
        "W": {"cm": 1.0, "m+NN": 100.0, "m+PNP": 100.0},  # metres above a datum -> centimetres
        "LF": {"µS/cm": 1.0, "mS/cm": 1000.0},  # 1 mS == 1000 µS
        "VA": {"m/s": 1.0, "cm/s": 0.01},
        "SIGH": {"cm": 1.0, "m": 100.0},
        "MAXH": {"cm": 1.0, "m": 100.0},
        "TP": {"s": 1.0, "1/100s": 0.01},  # hundredths of a second -> seconds
        "TR": {"NTU": 1.0, "FNU": 1.0, "TE/F": 1.0},  # one formazin scale under three names
    }
    assert expected == _SOURCE_UNIT_FACTORS


@pytest.mark.remote
def test_wsv_wave_height_comes_back_in_metres() -> None:
    """Test that wave height is returned in one unit regardless of what the station publishes.

    Pegelonline publishes significant wave height in m at MELLUMPLATE and cm at LT ALTE WESER. The
    metadata declares centimetre, so the metre station used to come back around 100x too small --
    0.07-1.32 next to 12.66-280.6 for the same quantity, both labelled cm. The default unit is metres now
    (GH-3702), so the same figures read 0.0007-0.0132 next to 0.1266-2.806 if that were wrong.

    Asked of each station's own values rather than by comparing the two. Comparing them assumed the
    same sea at both, and they do not carry the same window: MELLUMPLATE had 98 readings over 1.6
    days against LT ALTE WESER's 14 347 over ten, so their means were taken over different weather
    and differed by 10.5x -- against an assertion of less than 10 -- while over the window they
    share the ratio was 4.6x. That failed on every CI job for days without a unit being wrong
    (GH-1968).

    The bounds separate the two readings of the same number rather than describe the sea. A median
    of 9.5 cm at MELLUMPLATE is 0.095 m, and read as centimetres it would be 0.00095, so the threshold
    sits at 0.01, near the geometric middle of the hundredfold this exists to catch; the ceiling
    catches the same mistake inverted, centimetres read as metres, which would put that station's
    median in the thousands. No sea state moves a median across either.
    """
    request = WsvPegelRequest(parameters=[("1_minute", "data", "wave_height_significant")], **WINDOW)
    df = request.all().values().all().df.drop_nulls("value")
    assert not df.is_empty(), "no wave height data at any station"
    # every station offering the parameter, so a station added or dropped upstream is covered
    # without naming ids here; one that stops publishing drops out rather than failing this
    medians = df.group_by("station_id").agg(pl.col("value").median().alias("median"))
    for row in medians.iter_rows(named=True):
        assert 0.01 <= row["median"] <= 20, (
            f"{row['station_id']}: median wave height {row['median']} is not a figure in metres"
        )


@pytest.mark.remote
def test_wsv_wave_period_is_seconds() -> None:
    """Test that wave period comes back as a duration in seconds.

    It was declared with a `wave_period` unit whose symbol was `1/s`, a frequency, and the source
    publishes seconds at one station and hundredths of a second at another.
    """
    df = (
        WsvPegelRequest(parameters=[("1_minute", "data", "wave_period")], **WINDOW)
        .all()
        .values()
        .all()
        .df.drop_nulls("value")
    )
    assert not df.is_empty(), "no wave period data at any station"
    # asked of every station offering the parameter rather than of two named ones, so that a station
    # upstream stops publishing -- MELLUMPLATE's wave height has been stale for days -- without
    # failing a test about units
    medians = df.group_by("station_id").agg(pl.col("value").median().alias("median"))
    for row in medians.iter_rows(named=True):
        # wind waves on the German North Sea coast run a few seconds; hundredths would read in
        # the hundreds and a frequency would be far below one
        assert 1 < row["median"] < 20, f"{row['station_id']}: implausible wave period {row['median']}"


@pytest.mark.remote
def test_wsv_flow_direction_is_a_bearing() -> None:
    """Test that the direction of the water current is reported in degrees.

    Pegelonline gives `R` the unit `MGN`, which WSV confirmed to mean degrees from magnetic north (0 to 359),
    the direction the current flows towards. It had been read as a magnetic quantity and declared as
    magnetic field strength in A/m.
    """
    # the core drops null rows and nulls a value outside 0 to 360, which would leave an empty frame that reads as a
    # silence: both are kept here, so that a series that reads as null, or as numbers out of range, fails
    options = Options(drop_nulls=False, plausibility="soft")
    stations = WsvPegelRequest(parameters=[("5_minutes", "data", "flow_direction")], options=options, **WINDOW).all()
    # the listing still names the gauge that publishes `R` every 5 minutes: a renamed series or another interval is
    # a failure, not a silence
    assert not stations.df.is_empty()
    df = stations.values().all().df
    # one gauge publishes `R` (D1 HANSKALBSAND OBERFLAECHE, 71160198, on 2026-12-17) and the endpoint answers the last
    # 10 days unless asked for more: a gauge that has been silent for 10 days (it was, since 2026-12-07) answers `[]`,
    # which says nothing of the unit. `test_wsv_flow_direction_is_read_as_the_values_the_source_gives` holds the
    # reading offline
    if df.is_empty():
        pytest.skip("the gauge that publishes a flow direction reported nothing in the last 10 days")
    series = df.get_column("value").drop_nulls()
    assert not series.is_empty()
    assert series.min() >= 0
    assert series.max() <= 360


def test_wsv_flow_direction_is_read_as_the_values_the_source_gives(monkeypatch: pytest.MonkeyPatch) -> None:
    """The direction of the current (`R`, unit `MGN`) is passed on as the bearing in degrees the source gives (GH-4835).

    WSV confirmed `MGN` to mean degrees from magnetic north, 0 to 359, the direction the current flows towards. The
    live gauge that publishes it (71160198, 5 minutes) gave 0.1 to 359.8 over 31 days (read 2026-12-17), so the values
    are not rescaled. This holds that on the days the gauge is silent too, which the live test
    `test_wsv_flow_direction_is_a_bearing` cannot.
    """
    from io import BytesIO  # noqa: PLC0415

    from wetterdienst.provider.wsv.pegel import api  # noqa: PLC0415

    listing = json.dumps(
        [
            {
                "number": "71160198",
                "shortname": "D1 HANSKALBSAND OBERFLAECHE",
                "km": 1.0,
                "latitude": 53.9,
                "longitude": 8.9,
                "water": {"shortname": "TEST"},
                "timeseries": [
                    {
                        "shortname": "R",
                        "longname": "RICHTUNGSTROM",
                        "unit": "MGN",
                        "equidistance": 5,
                        "characteristicValues": [],
                    },
                ],
            },
        ],
    ).encode()
    measurements = [
        {"timestamp": "2026-12-07T12:35:00+01:00", "value": 0.1},
        {"timestamp": "2026-12-07T12:40:00+01:00", "value": 96.04},
        {"timestamp": "2026-12-07T12:45:00+01:00", "value": 359.8},
    ]

    def _download(**kwargs: object) -> File:
        url = str(kwargs["url"])
        body = json.dumps(measurements).encode() if url.endswith("measurements.json") else listing
        return File(url=url, content=BytesIO(body), status=200)

    monkeypatch.setattr(api, "download_file", _download)

    df = WsvPegelRequest(parameters=[("5_minutes", "data", "flow_direction")], **WINDOW).all().values().all().df

    assert df.sort("timestamp").get_column("value").to_list() == [0.1, 96.04, 359.8]
    assert df.get_column("parameter").unique().to_list() == ["flow_direction"]


@pytest.mark.remote
def test_wsv_stage_is_scaled_for_metre_gauges() -> None:
    """Test that gauges publishing water level in metres are scaled to the unit of the reader, then to metres.

    Most gauges publish cm above gauge zero, but 67 series have no gauge zero and publish metres above
    sea level, which used to be reported unscaled as centimetres -- 56.5 where the true figure is 5650.
    The default unit is metres now (GH-3702): 56.5 m, and 5650 would be centimetres left unconverted.
    The datum still differs between the two groups; `gauge_zero` in the station metadata says which.
    """
    stations = WsvPegelRequest(parameters=[("1_minute", "data", "stage")], **WINDOW).filter_by_station_id("27800090")
    series = stations.values().all().df.get_column("value").drop_nulls()
    assert not series.is_empty()
    # metres above sea level for this canal gauge: tens of metres, where thousands would be centimetres
    assert 10 < series.mean() < 200


@pytest.mark.remote
def test_wsv_multiple_parameters_with_missing_data() -> None:
    """Test that requesting several parameters works when one of them has no data for the station.

    Concatenating an empty frame with a populated one used to raise
    `polars.exceptions.ShapeError: unable to append to a DataFrame of width 6 with a DataFrame of
    width 0`.
    """
    request = WsvPegelRequest(
        parameters=[("1_minute", "data", p) for p in ("wave_period", "flow_direction", "wave_height_significant")],
        **WINDOW,
    )
    df = request.filter_by_station_id("9460041").values().all().df
    # flow_direction has no data at this station while the other two do, which is the whole point:
    # the empty one must not take the populated ones down with it
    assert not df.is_empty()
    assert "wave_height_significant" in df.get_column("parameter").unique().to_list()


def test_wsv_timeseries_meta_is_not_cached_when_the_listing_is_unreachable(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test that a failed station listing is retried rather than remembered as "nothing known".

    An empty mapping cached after a transient failure makes every lookup miss, which skips every
    scaled parameter for the lifetime of the process -- long after the listing came back.
    """
    from io import BytesIO  # noqa: PLC0415

    import polars as pl  # noqa: PLC0415

    from wetterdienst.model.result import StationsFilter, StationsResult  # noqa: PLC0415
    from wetterdienst.provider.wsv.pegel import api  # noqa: PLC0415
    from wetterdienst.provider.wsv.pegel.api import TimeseriesMeta, WsvPegelValues  # noqa: PLC0415
    from wetterdienst.util.network import File, NoInternetError  # noqa: PLC0415

    # deliberately not `.all()`: that eagerly downloads the 1.2 MB station listing, which would
    # make this a network test in all but the marker
    request = WsvPegelRequest(parameters=[("1_minute", "data", "stage")], **WINDOW)
    values = WsvPegelValues(
        sr=StationsResult(
            request=request,
            df=pl.DataFrame(),
            _df_all=pl.DataFrame(),
            _stations_filter=StationsFilter.ALL,
        ),
    )
    settings = request.settings

    monkeypatch.setattr(
        api,
        "download_file",
        lambda **kwargs: File(url=kwargs["url"], content=NoInternetError(), status=-1),
    )
    with pytest.raises(NoInternetError):
        values._timeseries_meta(settings)  # noqa: SLF001
    assert values._timeseries_meta_cache is None, "a failed listing must not be cached"  # noqa: SLF001

    listing = b'[{"number": "1", "timeseries": [{"shortname": "W", "unit": "cm", "equidistance": 15}]}]'
    monkeypatch.setattr(
        api,
        "download_file",
        lambda **kwargs: File(url=kwargs["url"], content=BytesIO(listing), status=200),
    )
    assert values._timeseries_meta(settings) == {  # noqa: SLF001
        ("1", "W"): TimeseriesMeta(unit="cm", equidistance=15),
    }


def test_wsv_every_parameter_is_described() -> None:
    """Test that expanding the descriptions over the resolutions actually reaches all of them.

    The parameter descriptions are declared once and keyed by resolution name, so they attach only
    to resolutions spelled the same way in both places. A resolution added to the provider but not
    to `_WSV_PEGEL_RESOLUTIONS` would leave a whole resolution's worth of parameters with the canonical
    sentence of their quantity in place of Pegelonline's, without anything failing.
    """
    from wetterdienst.metadata.source_descriptions import SOURCE_DESCRIPTIONS  # noqa: PLC0415

    # a parameter no table describes reads the canonical sentence of its quantity, which is a
    # description but not the source's, so the keys are what is checked
    described = SOURCE_DESCRIPTIONS["WsvPegelMetadata"]
    undescribed = sorted(
        f"{resolution.name}/{dataset.name}/{parameter.name}"
        for resolution in WsvPegelRequest.metadata
        for dataset in resolution
        for parameter in dataset.parameters
        if (resolution.name, dataset.name, parameter.name_original) not in described
    )
    assert not undescribed, f"parameters with no description: {undescribed}"
    # and the other way round: a description of a shortname no parameter declares (the three that no station served
    # were removed, GH-3242) is a row of the table nothing reads
    declared = {parameter.name_original for resolution in WsvPegelRequest.metadata for parameter in resolution["data"]}
    assert sorted({name for _, _, name in described} - declared) == []


def test_wsv_descriptions_state_raw_data_and_no_statistic() -> None:
    """Pegelonline serves "ungeprüfte Rohdaten" at the interval of each series and states no statistic.

    The descriptions read "average ... during time scale" and then "a reading" (GH-3136), which the source states
    of none of its series. Each one says what the source says -- unchecked raw data, one value per recording interval
    of the series.
    """
    statistic = re.compile(r"\b(average|mean|reading|instant\w*|aggregate\w*)\b", re.IGNORECASE)
    for resolution in WsvPegelRequest.metadata:
        for parameter in resolution["data"]:
            description = parameter.description
            assert not statistic.search(description), f"{resolution.name}/{parameter.name_original}: {description}"
            assert "unchecked raw data" in description, parameter.name_original
            assert "recording interval of the series" in description, parameter.name_original


def test_wsv_declares_no_parameter_that_no_station_serves_and_names_the_air_temperature_for_what_it_is() -> None:
    """`CL`, `NIEDERSCHLAG` and `NIEDERSCHLAGSINTENSITÄT` are gone and `LT` is `temperature_air` (GH-3242).

    `stations.json?timeseries=<shortname>` answered 0 stations for each of the three on 2026-10-21 (786 stations), so
    no request could return a value, and `LUFTTEMPERATUR` states no height, so the 2 m of `temperature_air_2m` was
    an assumption. The old air temperature name, and the one of 0.139.0, are refused with the new one named; the
    names of the three removed are unknown parameters.
    """
    from wetterdienst.exceptions import InvalidParameterError  # noqa: PLC0415

    for resolution in WsvPegelRequest.metadata:
        declared = {parameter.name_original: parameter.name for parameter in resolution["data"]}
        assert declared.keys().isdisjoint({"CL", "NIEDERSCHLAG", "NIEDERSCHLAGSINTENSITÄT"})
        assert declared["LT"] == "temperature_air"
        assert {"chloride_concentration", "precipitation_amount", "precipitation_intensity"}.isdisjoint(
            declared.values()
        )
        for old in ("temperature_air_2m", "temperature_air_mean_2m"):
            with pytest.raises(InvalidParameterError, match="It was renamed to 'temperature_air' in this dataset"):
                WsvPegelRequest(parameters=[(resolution.name, "data", old)])
        for gone in ("chloride_concentration", "precipitation_amount", "precipitation_intensity"):
            with pytest.raises(InvalidParameterError) as error:
                WsvPegelRequest(parameters=[(resolution.name, "data", gone)])
            assert "renamed" not in str(error.value)
        assert [
            p.name for p in WsvPegelRequest(parameters=[(resolution.name, "data", "temperature_air")]).parameters
        ] == ["temperature_air"]


def test_wsv_resolutions_are_the_intervals_the_service_publishes() -> None:
    """Test that the resolutions and the interval mapping cannot drift apart.

    The resolutions are built from `_EQUIDISTANCE_TO_RESOLUTION`, and the station list assigns a
    station to a resolution by looking its published `equidistance` up in the same mapping. An
    interval mapped to a resolution that is not declared would silently produce station rows under
    a resolution nothing can be requested for.
    """
    from wetterdienst.metadata.source_descriptions import _WSV_PEGEL_RESOLUTIONS  # noqa: PLC0415
    from wetterdienst.provider.wsv.pegel.api import _EQUIDISTANCE_TO_RESOLUTION  # noqa: PLC0415

    declared = [resolution.name for resolution in WsvPegelRequest.metadata]
    assert declared == list(_EQUIDISTANCE_TO_RESOLUTION.values())
    assert declared == list(_WSV_PEGEL_RESOLUTIONS)


@pytest.mark.remote
def test_wsv_station_mixing_intervals_serves_each_parameter_at_its_own_resolution() -> None:
    """Test that a station recording at two intervals does not report either under the other.

    PASSAU DONAU records stage every 15 minutes and air and water temperature every 60, so it is in
    the station list under both resolutions. Serving every requested parameter for both rows would
    label the 15-minute stage hourly, which is wrong for every reader downstream.
    """
    parameters = [
        (resolution, "data", parameter)
        for resolution in ("15_minutes", "hourly")
        for parameter in ("stage", "temperature_air")
    ]
    request = WsvPegelRequest(parameters=parameters, **WINDOW).filter_by_station_id("10091008")
    assert set(request.df.get_column("resolution")) == {"15_minutes", "hourly"}
    df = request.values().all().df
    served = {
        (row["resolution"], row["parameter"]) for row in df.select("resolution", "parameter").unique().rows(named=True)
    }
    assert served == {("15_minutes", "stage"), ("hourly", "temperature_air")}


def test_wsv_unmapped_equidistance_is_reported(
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Test that an interval no resolution covers is announced rather than silently dropped.

    A station recording at an interval absent from `_EQUIDISTANCE_TO_RESOLUTION` belongs to no
    resolution and so appears in no station list. That is the right outcome -- better than filing
    it under a neighbouring interval and misdescribing it -- but on its own it is indistinguishable
    from the station not existing, and the service adding a sixth interval is exactly the change
    that would need a new member in the mapping.
    """
    import logging  # noqa: PLC0415

    import polars as pl  # noqa: PLC0415

    from wetterdienst.provider.wsv.pegel import api  # noqa: PLC0415

    # the reporter remembers what it has already said, for the lifetime of the process
    monkeypatch.setattr(api, "_reported_equidistances", set())
    schema = {"timeseries": pl.List(pl.Struct({"equidistance": pl.Int64}))}
    unmapped = pl.DataFrame({"timeseries": [[{"equidistance": 15}, {"equidistance": 30}]]}, schema=schema)

    caplog.set_level(logging.WARNING)
    api._log_unmapped_equidistances(  # noqa: SLF001
        pl.DataFrame({"timeseries": [[{"equidistance": 15}], []]}, schema=schema),
    )
    assert not caplog.messages, "the five known intervals must not warn"

    api._log_unmapped_equidistances(unmapped)  # noqa: SLF001
    assert len(caplog.messages) == 1
    # only the unknown interval is named; 15 minutes has a resolution and is not a problem
    assert "[30]" in caplog.messages[0]

    # `_all` scans the whole listing on every call, and `filter_by_name`/`filter_by_rank` call it
    # twice, so repeating the warning per request would drown the one that carries the news
    api._log_unmapped_equidistances(unmapped)  # noqa: SLF001
    assert len(caplog.messages) == 1, "an interval already reported must not warn again"


def test_wsv_unmapped_equidistance_is_not_served_under_a_neighbouring_resolution(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Test that a timeseries at an unknown interval is skipped rather than mislabelled.

    The station list already omits such a station, so this is the second half of the same rule: a
    caller reaching the values class for it directly -- by station id, say -- must not get a
    30-minute series labelled as one of the five declared resolutions.
    """
    import polars as pl  # noqa: PLC0415

    from wetterdienst.model.result import StationsFilter, StationsResult  # noqa: PLC0415
    from wetterdienst.provider.wsv.pegel import api  # noqa: PLC0415
    from wetterdienst.provider.wsv.pegel.api import TimeseriesMeta, WsvPegelValues  # noqa: PLC0415

    request = WsvPegelRequest(parameters=[("15_minutes", "data", "stage")], **WINDOW)
    values = WsvPegelValues(
        sr=StationsResult(
            request=request,
            df=pl.DataFrame(),
            _df_all=pl.DataFrame(),
            _stations_filter=StationsFilter.ALL,
        ),
    )
    values._timeseries_meta_cache = {  # noqa: SLF001
        ("1", "W"): TimeseriesMeta(unit="cm", equidistance=30),
        ("2", "W"): TimeseriesMeta(unit="cm", equidistance=60),
    }

    def _fail(**kwargs: object) -> None:
        msg = f"skipped series must not be downloaded: {kwargs['url']}"
        raise AssertionError(msg)

    # the guard has to come before the request, or a skipped series still costs a round trip
    monkeypatch.setattr(api, "download_file", _fail)
    parameter = request.metadata["15_minutes"]["data"]["stage"]
    # 30 minutes maps to no resolution at all, 60 maps to one other than the requested one
    assert values._collect_station_parameter_or_dataset("1", parameter).is_empty()  # noqa: SLF001
    assert values._collect_station_parameter_or_dataset("2", parameter).is_empty()  # noqa: SLF001


def test_wsv_station_list_pairs_each_resolution_with_the_parameters_asked_for_there(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Test that a station qualifies on a requested pair, not on either half of one.

    Matching the requested parameters and the requested resolutions as two independent sets lets a
    station in on a combination nobody asked for. Requesting stage every 15 minutes and air
    temperature hourly used to list the four gauges that record air temperature every 15 minutes
    and no stage at all, purely because `15_minutes` and `LT` were each requested somewhere. Every
    one of them then cost a 404 for a stage series that does not exist and returned nothing.
    """
    from io import BytesIO  # noqa: PLC0415

    from wetterdienst.provider.wsv.pegel import api  # noqa: PLC0415

    def _station(number: str, timeseries: dict[str, int]) -> dict:
        return {
            "number": number,
            "shortname": number,
            "km": 1.0,
            "latitude": 50.0,
            "longitude": 10.0,
            "water": {"shortname": "TEST"},
            "timeseries": [
                {"shortname": shortname, "equidistance": equidistance, "characteristicValues": []}
                for shortname, equidistance in timeseries.items()
            ],
        }

    listing = json.dumps(
        [
            _station("matches-both", {"W": 15, "LT": 60}),
            _station("matches-stage-only", {"W": 15, "LT": 15}),
            _station("matches-neither", {"LT": 15, "WG": 15}),
            _station("stage-at-another-interval", {"W": 1}),
        ],
    ).encode()
    monkeypatch.setattr(
        api,
        "download_file",
        lambda **kwargs: File(url=kwargs["url"], content=BytesIO(listing), status=200),
    )

    df = (
        WsvPegelRequest(
            parameters=[("15_minutes", "data", "stage"), ("hourly", "data", "temperature_air")],
        )
        .all()
        .df
    )
    assert sorted(df.select("resolution", "station_id").rows()) == [
        # air temperature at 15 minutes is not the hourly air temperature that was asked for, and
        # stage at one minute is not the 15-minute stage
        ("15_minutes", "matches-both"),
        ("15_minutes", "matches-stage-only"),
        ("hourly", "matches-both"),
    ]


def test_wsv_a_timeseries_between_measurements_returns_no_data(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test that an empty measurements body yields no data rather than raising.

    Pegelonline answers `[]` with HTTP 200 for a timeseries it lists but holds no current
    measurements for, and `pl.read_json` reads that body as a frame with no columns at all -- so the
    rename of `timestamp` raised `ColumnNotFoundError` out of an ordinary `values.all()` whenever one
    station in the set was quiet (GH-1987). MELLUMPLATE answered that way for all three of its wave
    timeseries for days, which is how it was found.

    Asserted as an empty frame rather than as "does not raise", because the station dropping out is
    what the neighbouring guards do for no internet, a 404 and a timeseries the station never
    publishes, and what the wave tests' own comment relies on.
    """
    from io import BytesIO  # noqa: PLC0415

    from wetterdienst.provider.wsv.pegel import api  # noqa: PLC0415

    station = {
        "number": "quiet",
        "shortname": "quiet",
        "km": 1.0,
        "latitude": 50.0,
        "longitude": 10.0,
        "water": {"shortname": "TEST"},
        "timeseries": [{"shortname": "W", "equidistance": 15, "unit": "cm", "characteristicValues": []}],
    }
    listing = json.dumps([station]).encode()

    def _download(**kwargs: object) -> File:
        url = str(kwargs["url"])
        content = b"[]" if "/measurements.json" in url else listing
        return File(url=url, content=BytesIO(content), status=200)

    monkeypatch.setattr(api, "download_file", _download)

    values = WsvPegelRequest(parameters=[("15_minutes", "data", "stage")], **WINDOW).all().values().all()
    assert values.df.is_empty()


def test_wsv_station_list_names_the_vertical_datum_of_the_gauge_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test that ``gauge_zero_datum`` gives the datum ``gauge_zero`` is in, as Pegelonline publishes it.

    Pegelonline names the datum in the unit of the stage's gauge zero, and stations differ: on
    2026-10-01, 593 were in `m. ü. NHN`, 40 in the older `m. ü. NN`, the 8 Austrian Danube gauges in
    `m ü. A.`, Basel in `mü.M.`, and 95 had no gauge zero. Without the datum their altitudes look
    comparable where they are not.
    """
    from io import BytesIO  # noqa: PLC0415

    from wetterdienst.provider.wsv.pegel import api  # noqa: PLC0415

    def _station(number: str, gauge_zero: dict | None) -> dict:
        stage = {"shortname": "W", "equidistance": 15, "unit": "cm", "characteristicValues": []}
        if gauge_zero is not None:
            stage["gaugeZero"] = {**gauge_zero, "validFrom": "2019-11-01"}
        return {
            "number": number,
            "shortname": number,
            "km": 1.0,
            "latitude": 50.0,
            "longitude": 10.0,
            "water": {"shortname": "TEST"},
            "timeseries": [stage],
        }

    listing = json.dumps(
        [
            _station("nhn", {"unit": "m. ü. NHN", "value": 31.82}),
            _station("nn", {"unit": "m. ü. NN", "value": 4.97}),
            _station("austria", {"unit": "m ü. A.", "value": 235.98}),
            _station("none", None),
        ],
    ).encode()
    monkeypatch.setattr(
        api,
        "download_file",
        lambda **kwargs: File(url=kwargs["url"], content=BytesIO(listing), status=200),
    )

    df = WsvPegelRequest(parameters=[("15_minutes", "data", "stage")]).all().df

    assert {row[0]: row[1:] for row in df.select("station_id", "gauge_zero", "gauge_zero_datum").rows()} == {
        "nhn": (31.82, "m. ü. NHN"),
        "nn": (4.97, "m. ü. NN"),
        "austria": (235.98, "m ü. A."),
        "none": (None, None),
    }


def test_wsv_station_list_names_the_river_and_the_kilometre_on_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test that ``river`` and ``river_kilometer`` reach the station list, as Pegelonline publishes them (GH-2019).

    Pegelonline gives each station the river it is on (`water.shortname`, in upper case) and its
    position along it (`km`, null for 2 of the 786 stations on 2026-10-11, where it has none).
    `TimeseriesRequest.all()` keeps the columns a request declares, so a reader that builds them
    without declaring them loses them.
    """
    from io import BytesIO  # noqa: PLC0415

    from wetterdienst.provider.wsv.pegel import api  # noqa: PLC0415

    def _station(number: str, name: str, river: str, kilometre: float | None) -> dict:
        stage = {"shortname": "W", "equidistance": 15, "unit": "cm", "characteristicValues": []}
        return {
            "number": number,
            "shortname": name,
            "km": kilometre,
            "latitude": 50.0,
            "longitude": 10.0,
            "water": {"shortname": river, "longname": river},
            "timeseries": [stage],
        }

    listing = json.dumps(
        [
            _station("48300105", "CELLE", "ALLER", 1.74),
            _station("48700103", "MARKLENDORF", "ALLER", 38.47),
            _station("nokm", "NO KILOMETRE", "ELBE", None),
        ],
    ).encode()
    monkeypatch.setattr(
        api,
        "download_file",
        lambda **kwargs: File(url=kwargs["url"], content=BytesIO(listing), status=200),
    )

    df = WsvPegelRequest(parameters=[("15_minutes", "data", "stage")]).all().df

    assert df.select("station_id", "name", "river", "river_kilometer").rows() == [
        ("48300105", "CELLE", "ALLER", 1.74),
        ("48700103", "MARKLENDORF", "ALLER", 38.47),
        ("nokm", "NO KILOMETRE", "ELBE", None),
    ]


def test_wsv_a_failed_values_download_names_the_file(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test that a values download that timed out raises an error naming the file (GH-2507).

    A timeout's own message is empty, so raising the stored `FSTimeoutError` itself answered the
    REST API with a 500 and `{"detail": ""}`.
    """
    from fsspec.exceptions import FSTimeoutError  # noqa: PLC0415

    from wetterdienst.exceptions import DownloadError  # noqa: PLC0415

    _stub_values_download(monkeypatch, FSTimeoutError(), 408)

    with pytest.raises(DownloadError, match=r"Failed to download .*measurements\.json: FSTimeoutError") as caught:
        WsvPegelRequest(parameters=[("15_minutes", "data", "stage")], **WINDOW).all().values().all()
    assert isinstance(caught.value.__cause__, FSTimeoutError)


def test_wsv_a_values_download_that_is_missing_returns_no_data(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test that a 404 still gives an empty frame rather than an error."""
    _stub_values_download(monkeypatch, FileNotFoundError("gone"), 404)

    values = WsvPegelRequest(parameters=[("15_minutes", "data", "stage")], **WINDOW).all().values().all()
    assert values.df.is_empty()


def test_wsv_a_values_download_that_is_offline_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test that being offline raises `NoInternetError`, where a 404 is an empty frame (GH-2640)."""
    _stub_values_download(monkeypatch, NoInternetError("offline"), 503)

    with pytest.raises(NoInternetError):
        WsvPegelRequest(parameters=[("15_minutes", "data", "stage")], **WINDOW).all().values().all()


def test_wsv_a_scaled_reading_that_is_no_number_is_null_and_does_not_raise(monkeypatch: pytest.MonkeyPatch) -> None:
    """A cell of a gauge in metres above sea level that is a text is no reading: null, the others stay (GH-2627).

    The stage of such a gauge is scaled to centimetres, which multiplied the value column as a number, so one text
    among the readings made polars raise out of the whole station. The core reads a text as the number it writes and
    as null where it writes none, one debug line per frame says how many, and the scaling no longer decides it.
    """
    from io import BytesIO  # noqa: PLC0415

    from wetterdienst.provider.wsv.pegel import api  # noqa: PLC0415

    station = {
        "number": "garbled",
        "shortname": "garbled",
        "km": 1.0,
        "latitude": 50.0,
        "longitude": 10.0,
        "water": {"shortname": "TEST"},
        "timeseries": [{"shortname": "W", "equidistance": 15, "unit": "m+NN", "characteristicValues": []}],
    }
    listing = json.dumps([station]).encode()
    measurements = json.dumps(
        [
            {"timestamp": "2025-06-10T10:00:00+02:00", "value": "n/a"},
            {"timestamp": "2025-06-10T10:15:00+02:00", "value": 1.5},
            {"timestamp": "2025-06-10T10:30:00+02:00", "value": "2.5"},
        ]
    ).encode()

    def _download(**kwargs: object) -> File:
        url = str(kwargs["url"])
        content = measurements if "/measurements.json" in url else listing
        return File(url=url, content=BytesIO(content), status=200)

    monkeypatch.setattr(api, "download_file", _download)

    values = WsvPegelRequest(parameters=[("15_minutes", "data", "stage")], **WINDOW).all().values().all()
    assert values.df.sort("timestamp").get_column("value").to_list() == [1.5, 2.5]


def _stub_values_download(monkeypatch: pytest.MonkeyPatch, measurements: Exception, status: int) -> None:
    """Serve a one-station listing, and fail the measurements request with the given error."""
    from io import BytesIO  # noqa: PLC0415

    from wetterdienst.provider.wsv.pegel import api  # noqa: PLC0415

    station = {
        "number": "slow",
        "shortname": "slow",
        "km": 1.0,
        "latitude": 50.0,
        "longitude": 10.0,
        "water": {"shortname": "TEST"},
        "timeseries": [{"shortname": "W", "equidistance": 15, "unit": "cm", "characteristicValues": []}],
    }
    listing = json.dumps([station]).encode()

    def _download(**kwargs: object) -> File:
        url = str(kwargs["url"])
        if "/measurements.json" in url:
            return File(url=url, content=measurements, status=status)
        return File(url=url, content=BytesIO(listing), status=200)

    monkeypatch.setattr(api, "download_file", _download)


def test_wsv_visibility_and_reservoir_volume_come_back_as_published(monkeypatch: pytest.MonkeyPatch) -> None:
    """`SW` (SICHTWEITE, m) is `visibility` and `V` (VOLUMEN, m³) is `volume_reservoir` (GH-3242).

    Each is published by one station on the list of 2026-10-23 (786 stations), at its own interval: Herrendurchstich
    TRAVE every minute (19,963 m that day) and DIEMELTALSPERRE every 15 minutes (10.8 million m³). Neither unit is
    scaled, so the values come back as the source writes them, under the canonical names, and a station is listed
    only at the resolution it records the series at.
    """
    from io import BytesIO  # noqa: PLC0415

    from wetterdienst.provider.wsv.pegel import api  # noqa: PLC0415

    def _station(number: str, shortname: str, longname: str, unit: str, equidistance: int) -> dict:
        return {
            "number": number,
            "shortname": number,
            "km": 1.0,
            "latitude": 53.0,
            "longitude": 10.0,
            "water": {"shortname": "TEST"},
            "timeseries": [
                {
                    "shortname": shortname,
                    "longname": longname,
                    "unit": unit,
                    "equidistance": equidistance,
                    "characteristicValues": [],
                },
            ],
        }

    listing = json.dumps(
        [_station("sight", "SW", "SICHTWEITE", "m", 1), _station("dam", "V", "VOLUMEN", "m³", 15)],
    ).encode()
    measurements = {
        "sight": [
            {"timestamp": "2026-10-23T20:20:00+02:00", "value": 19963.0},
            {"timestamp": "2026-10-23T20:21:00+02:00", "value": 921.9},
        ],
        "dam": [
            {"timestamp": "2026-10-22T22:30:00+02:00", "value": 10831274.0},
            {"timestamp": "2026-10-22T22:45:00+02:00", "value": 10831274.0},
        ],
    }

    def _download(**kwargs: object) -> File:
        url = str(kwargs["url"])
        if "/measurements.json" in url:
            station_id = url.split("/stations/")[1].split("/", maxsplit=1)[0]
            return File(url=url, content=BytesIO(json.dumps(measurements[station_id]).encode()), status=200)
        return File(url=url, content=BytesIO(listing), status=200)

    monkeypatch.setattr(api, "download_file", _download)

    sight = WsvPegelRequest(parameters=[("1_minute", "data", "visibility")], **WINDOW).all().values().all().df
    assert sight.get_column("station_id").unique().to_list() == ["sight"]
    assert sight.get_column("parameter").unique().to_list() == ["visibility"]
    assert sight.sort("timestamp").get_column("value").to_list() == [19963.0, 921.9]

    volume = WsvPegelRequest(parameters=[("15_minutes", "data", "volume_reservoir")], **WINDOW).all().values().all().df
    assert volume.get_column("station_id").unique().to_list() == ["dam"]
    assert volume.get_column("parameter").unique().to_list() == ["volume_reservoir"]
    assert volume.get_column("value").to_list() == [10831274.0, 10831274.0]

    # a station is listed at the interval of the series and at no other
    assert WsvPegelRequest(parameters=[("15_minutes", "data", "visibility")]).all().df.is_empty()
    assert WsvPegelRequest(parameters=[("1_minute", "data", "volume_reservoir")]).all().df.is_empty()


def test_wsv_characteristic_levels_come_back_in_metres_beside_the_stage(monkeypatch: pytest.MonkeyPatch) -> None:
    """The characteristic levels of a station are in metres, the unit of `stage`, each from its own unit (GH-3752).

    Pegelonline lists them in the unit the value carries: `cm` at CELLE (MHW 412, HSW 310, as in the listing of
    2026-11-02), `m` for the `OBW` and `UBW` of a gauge in metres above sea level, which are no column. A value
    without a unit, or in one the reader does not know, is null, not a number of the wrong size.
    """
    from io import BytesIO  # noqa: PLC0415

    from wetterdienst.provider.wsv.pegel import api  # noqa: PLC0415

    def _station(number: str, characteristic_values: list[dict]) -> dict:
        return {
            "number": number,
            "shortname": number,
            "km": 1.0,
            "latitude": 50.0,
            "longitude": 10.0,
            "water": {"shortname": "TEST"},
            "timeseries": [
                {"shortname": "W", "equidistance": 15, "unit": "cm", "characteristicValues": characteristic_values}
            ],
        }

    in_cm = [
        {"shortname": "MHW", "value": 412.0, "unit": "cm"},
        {"shortname": "HSW", "value": 310.0, "unit": "cm"},
        {"shortname": "MNW", "value": 117.0, "unit": "cm"},
    ]
    other = [
        {"shortname": "MHW", "value": 4.12, "unit": "m"},
        {"shortname": "HSW", "value": 310.0},
        {"shortname": "MNW", "value": 117.0, "unit": "ft"},
    ]
    listing = json.dumps([_station("cm", in_cm), _station("other", other)]).encode()
    measurements = json.dumps([{"timestamp": "2025-06-10T10:00:00+02:00", "value": 150}]).encode()

    def _download(**kwargs: object) -> File:
        url = str(kwargs["url"])
        content = measurements if "/measurements.json" in url else listing
        return File(url=url, content=BytesIO(content), status=200)

    monkeypatch.setattr(api, "download_file", _download)

    request = WsvPegelRequest(parameters=[("15_minutes", "data", "stage")], **WINDOW)
    stations = request.all().df.sort("station_id")
    assert stations.select("station_id", "mhw", "hsw", "mnw", "m_i").rows() == [
        ("cm", 4.12, 3.1, 1.17, None),
        ("other", 4.12, None, None, None),
    ]
    # the stage of the gauge is in the same unit: 150 cm is 1.5 m, below the 4.12 m of the mean high water
    stage = request.filter_by_station_id("cm").values().all().df.get_column("value").to_list()
    assert stage == [1.5]


_NOW = dt.datetime(2026, 12, 17, 12, tzinfo=dt.UTC)


def _serve_and_record(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Serve a one-station listing and two readings, and give the list the measurements URLs are asked at."""
    from io import BytesIO  # noqa: PLC0415

    from wetterdienst.provider.wsv.pegel import api  # noqa: PLC0415

    station = {
        "number": "recent",
        "shortname": "recent",
        "km": 1.0,
        "latitude": 50.0,
        "longitude": 10.0,
        "water": {"shortname": "TEST"},
        "timeseries": [{"shortname": "W", "equidistance": 15, "unit": "cm", "characteristicValues": []}],
    }
    listing = json.dumps([station]).encode()
    measurements = json.dumps(
        [
            {"timestamp": "2026-12-16T12:00:00+01:00", "value": 100.0},
            {"timestamp": "2026-12-16T12:15:00+01:00", "value": 101.0},
        ]
    ).encode()
    asked: list[str] = []

    def _download(**kwargs: object) -> File:
        url = str(kwargs["url"])
        if "/measurements.json" in url:
            asked.append(url)
            return File(url=url, content=BytesIO(measurements), status=200)
        return File(url=url, content=BytesIO(listing), status=200)

    monkeypatch.setattr(api, "download_file", _download)
    monkeypatch.setattr(api, "_utc_now", lambda: _NOW)
    return asked


_URL = "https://pegelonline.wsv.de/webservices/rest-api/v2/stations/recent/W/measurements.json"


@pytest.mark.parametrize(
    ("start", "days"),
    [
        # the last day: 12 hours back and the margin of two hours is one day, not the 31 of the docs
        (dt.datetime(2026, 12, 17, tzinfo=dt.UTC), 1),
        # 24 hours back and the margin of two hours need a second day, or the first readings are cut
        (dt.datetime(2026, 12, 16, 12, tzinfo=dt.UTC), 2),
        (dt.datetime(2026, 12, 5, tzinfo=dt.UTC), 13),
        # the whole of what the service serves, and a window reaching further back than it
        (dt.datetime(2026, 11, 16, 10, tzinfo=dt.UTC), 31),
        (dt.datetime(2026, 11, 16, 9, tzinfo=dt.UTC), 31),
        (dt.datetime(2000, 1, 1, tzinfo=dt.UTC), 31),
        # a window that has not begun
        (dt.datetime(2026, 12, 20, tzinfo=dt.UTC), 1),
    ],
)
def test_wsv_days_to_ask_for_reach_back_to_the_start_of_the_window(
    monkeypatch: pytest.MonkeyPatch, start: dt.datetime, days: int
) -> None:
    """`n` of `start=P<n>D` is the days back to the window's start and two hours more, at least 1 and at most 31.

    The two hours are for the request's own time and for a service that counts days on its clock, where one is 23 or 25
    hours at a change of it; the readings before the window are cut after the download. Values are not cached, so each
    `n` is a download of its own size and not one more entry of a cache.
    """
    from wetterdienst.provider.wsv.pegel import api  # noqa: PLC0415

    monkeypatch.setattr(api, "_utc_now", lambda: _NOW)

    assert api._days_to_ask_for(start) == days  # noqa: SLF001


@pytest.mark.parametrize(
    ("start", "end", "days"),
    [
        # the last day downloads one day of the 15-minute series, 96 values, and not the 31 of the docs
        (dt.datetime(2026, 12, 17, tzinfo=dt.UTC), _NOW, 1),
        # a window in the past that still reaches into the 31 days asks for the days back to its start, and the
        # readings after its end are cut after the download
        (dt.datetime(2026, 12, 1, tzinfo=dt.UTC), dt.datetime(2026, 12, 3, tzinfo=dt.UTC), 17),
        (dt.datetime(2000, 1, 1, tzinfo=dt.UTC), _NOW, 31),
    ],
)
def test_wsv_asks_for_the_days_the_window_reaches_back(
    monkeypatch: pytest.MonkeyPatch, start: dt.datetime, end: dt.datetime, days: int
) -> None:
    """The measurements URL names the days back to the window's start, `start=P<n>D`, 31 at most (GH-4844).

    Pegelonline answers the last 10 days without it and serves 31 with `?start=P31D` (read 2026-12-17: `W` of
    BERLIN-PLÖTZENSEE OP, 960 values by default and 2,976 with P31D), so a window of days 11 to 31 back had no values.
    """
    asked = _serve_and_record(monkeypatch)

    WsvPegelRequest(parameters=[("15_minutes", "data", "stage")], start=start, end=end).all().values().all()

    assert asked == [f"{_URL}?start=P{days}D"]


def test_wsv_without_a_window_asks_for_all_31_days() -> None:
    """A request with no window (which the reader refuses, GH-3562: this is the fixture's) gets the 31 days promised."""
    from wetterdienst.provider.wsv.pegel.api import _days_to_ask_for  # noqa: PLC0415

    assert _days_to_ask_for(None) == 31


def test_wsv_a_window_that_ended_before_the_31_days_is_not_downloaded_and_says_so(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Nothing is asked for a window that ended before the 31 days read, and `parameter-without-rows` names it."""
    from wetterdienst.util.response_warnings import begin_response, recorded_warnings  # noqa: PLC0415

    asked = _serve_and_record(monkeypatch)
    start, end = dt.datetime(2026, 10, 1, tzinfo=dt.UTC), dt.datetime(2026, 10, 5, tzinfo=dt.UTC)

    begin_response()
    values = WsvPegelRequest(parameters=[("15_minutes", "data", "stage")], start=start, end=end).all().values().all()

    assert asked == []
    assert values.df.is_empty()
    (warning,) = [w for w in recorded_warnings() if w["code"] == "parameter-without-rows"]
    assert "in the last 31 days, which is as far back as it is read" in warning["message"]


def test_wsv_a_window_that_reaches_into_the_31_days_is_read_and_not_called_out_of_reach(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A window whose end is inside the 31 days is downloaded, and no warning blames the reach of the service."""
    from wetterdienst.util.response_warnings import begin_response, recorded_warnings  # noqa: PLC0415

    asked = _serve_and_record(monkeypatch)
    start, end = dt.datetime(2026, 12, 16, tzinfo=dt.UTC), dt.datetime(2026, 12, 17, tzinfo=dt.UTC)

    begin_response()
    values = WsvPegelRequest(parameters=[("15_minutes", "data", "stage")], start=start, end=end).all().values().all()

    assert asked == [f"{_URL}?start=P2D"]
    assert values.df.height == 2
    assert not [w for w in recorded_warnings() if "as far back as it is read" in w["message"]]


@pytest.mark.remote
def test_wsv_a_window_of_days_11_to_31_back_has_values() -> None:
    """A window that lies beyond the 10 days Pegelonline answers by default is read (GH-4844).

    Read on 2026-12-17: `W` of BERLIN-PLÖTZENSEE OP (586640) has 960 values without `start` (10 days), 2,976 with
    `start=P31D`; the gauge is a 15-minute one that has not been silent.
    """
    now = dt.datetime.now(dt.UTC)
    request = WsvPegelRequest(
        parameters=[("15_minutes", "data", "stage")],
        start=now - dt.timedelta(days=25),
        end=now - dt.timedelta(days=15),
    ).filter_by_station_id("586640")
    df = request.values().all().df
    assert df.height > 900
    assert df.get_column("timestamp").min() >= now - dt.timedelta(days=25)
    assert df.get_column("timestamp").max() <= now - dt.timedelta(days=15)


@pytest.mark.parametrize(
    ("end", "beyond"),
    [
        (dt.datetime(2026, 11, 16, 11, 59, tzinfo=dt.UTC), True),
        (dt.datetime(2026, 11, 16, 12, 1, tzinfo=dt.UTC), False),
        (dt.datetime(2026, 12, 17, tzinfo=dt.UTC), False),
        (None, False),
    ],
)
def test_wsv_a_window_is_beyond_reach_when_it_ended_31_days_before_now(
    monkeypatch: pytest.MonkeyPatch, end: dt.datetime | None, *, beyond: bool
) -> None:
    """The edge is now minus 31 days to the minute: a window ended a minute before it is not read, one after is."""
    from wetterdienst.provider.wsv.pegel import api  # noqa: PLC0415

    monkeypatch.setattr(api, "_utc_now", lambda: _NOW)

    assert api._is_beyond_reach(end) is beyond  # noqa: SLF001
