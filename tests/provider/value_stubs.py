# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Stubs of what a source publishes for a reading it does not have, for `test_value_stubs.py` (GH-2615).

A stub is the response of the source for one station: a reading and, beside it, the way the source writes that it has
none, copied from a real file or worded as the source's own documentation words it. Standing in for the download, it
runs the provider's own reader and the framework's unit conversion, so a sentinel that survives the parser, or is
mapped to null only after the unit converter has had it, shows here without the network. The test checks that the
reading arrives, that the sentinel is nowhere in the values, and holds them to the physical range of their parameter
(`physical_ranges.py`).

A provider that is known to let a sentinel through says so with `leak`, the issue that tracks it. The test then
asserts that the sentinel *is* still in the output, so fixing the provider fails it, and the fix removes the `leak`.

A sentinel a reader maps to null (or to the value the source documents it to mean) is not lost: the value carries the
text the source wrote in `quality_flags`, as a last `raw:<text>` token (GH-2759). `tokens` names, per stub, each
(parameter, text, value) that has to arrive, with `drop_nulls=False` since the default drops the null rows; the test
holds every sentinel of `sentinels` to having one, so a reader that maps a sentinel and keeps no text fails it.

To hold another provider to this, add a stub to `STUBS`: serve what the source answers, write the missing value as the
source does, and name the parameter and value that must arrive. A network that has no stub is named in `NO_STUB` with
the reason, and `test_every_network_has_a_stub_or_a_reason` fails for one that is in neither.
"""

from __future__ import annotations

import bz2
import datetime as dt
import gzip
import json
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qs, urlparse

import polars as pl
import pytest

from tests.provider.hungaromet.observation import fixtures as hungaromet_fixtures
from wetterdienst import Options, Settings
from wetterdienst.metadata.period import Period
from wetterdienst.model.result import StationsFilter, StationsResult
from wetterdienst.provider.aemet.observation import AemetObservationRequest
from wetterdienst.provider.aemet.observation import api as aemet_api
from wetterdienst.provider.chmi.observation import ChmiObservationRequest
from wetterdienst.provider.chmi.observation import api as chmi_api
from wetterdienst.provider.dmi.observation import DmiObservationRequest
from wetterdienst.provider.dmi.observation import api as dmi_api
from wetterdienst.provider.dwd.derived import DwdDerivedRequest
from wetterdienst.provider.dwd.derived import api as dwd_derived_api
from wetterdienst.provider.dwd.dmo import DwdDmoRequest
from wetterdienst.provider.dwd.dmo import api as dwd_dmo_api
from wetterdienst.provider.dwd.mosmix import DwdMosmixRequest
from wetterdienst.provider.dwd.mosmix import api as dwd_mosmix_api
from wetterdienst.provider.dwd.observation import DwdObservationRequest
from wetterdienst.provider.dwd.observation import api as dwd_observation_api
from wetterdienst.provider.dwd.poi import DwdPoiRequest
from wetterdienst.provider.dwd.poi import api as dwd_poi_api
from wetterdienst.provider.dwd.pollen import DwdPollenRequest
from wetterdienst.provider.dwd.pollen import api as dwd_pollen_api
from wetterdienst.provider.dwd.pollen.metadata import POLLEN_TYPES
from wetterdienst.provider.dwd.road import api as dwd_road_api
from wetterdienst.provider.dwd.road.api import DwdRoadRequest
from wetterdienst.provider.dwd.swsmos import DwdSwsmosRequest
from wetterdienst.provider.dwd.swsmos import api as dwd_swsmos_api
from wetterdienst.provider.dwd.uvi import DwdUviRequest
from wetterdienst.provider.dwd.uvi import api as dwd_uvi_api
from wetterdienst.provider.eccc.observation import EcccObservationRequest
from wetterdienst.provider.eccc.observation import api as eccc_api
from wetterdienst.provider.fmi.observation import FmiObservationRequest
from wetterdienst.provider.fmi.observation import api as fmi_api
from wetterdienst.provider.geosphere.observation import GeosphereObservationRequest
from wetterdienst.provider.geosphere.observation import api as geosphere_api
from wetterdienst.provider.hungaromet.observation import HungaroMetObservationRequest
from wetterdienst.provider.ipma.observation import IpmaObservationRequest
from wetterdienst.provider.ipma.observation import api as ipma_api
from wetterdienst.provider.knmi.observation import KnmiObservationRequest
from wetterdienst.provider.meteofrance.observation import MeteoFranceObservationRequest
from wetterdienst.provider.meteofrance.observation import api as observation_api
from wetterdienst.provider.meteofrance.synop import MeteoFranceSynopRequest
from wetterdienst.provider.meteofrance.synop import api as synop_api
from wetterdienst.provider.meteoswiss.observation import MeteoswissObservationRequest
from wetterdienst.provider.meteoswiss.observation import api as meteoswiss_api
from wetterdienst.provider.metno.frost import MetnoFrostRequest
from wetterdienst.provider.metno.frost import api as frost_api
from wetterdienst.provider.metoffice.observation import MetOfficeObservationRequest
from wetterdienst.provider.metoffice.observation import api as metoffice_api
from wetterdienst.provider.noaa.ghcn import NoaaGhcnRequest
from wetterdienst.provider.noaa.ghcn import api as ghcn_api
from wetterdienst.provider.nrcs.snotel import NrcsSnotelRequest
from wetterdienst.provider.nrcs.snotel import api as nrcs_api
from wetterdienst.provider.nws.observation import NwsObservationRequest
from wetterdienst.provider.nws.observation import api as nws_api
from wetterdienst.provider.rmi.observation import RmiObservationRequest
from wetterdienst.provider.rmi.observation import api as rmi_api
from wetterdienst.provider.smhi.observation import SmhiObservationRequest
from wetterdienst.provider.smhi.observation import api as smhi_api
from wetterdienst.util.eccodes import bufr_is_available
from wetterdienst.util.network import File

if TYPE_CHECKING:
    from collections.abc import Callable

_UTC = dt.UTC


@dataclass(frozen=True)
class ValueStub:
    """The values a provider's reader gives for a stub of its source, and what they must and must not hold."""

    provider: str
    # `build(monkeypatch)` gives the values as a caller gets them, `build(monkeypatch, drop_nulls=False)` with the rows
    # that have no value kept
    build: Callable[..., pl.DataFrame]
    # a (canonical parameter, value) that has to arrive, so that the stub is no empty frame
    reading: tuple[str, float]
    # the numbers the source writes for a missing value, as the output would carry them; (parameter, value) where the
    # number is a sentinel for one parameter and a reading for another. None where the source writes a text that is no
    # number (`-`, `---`), which no unit conversion can turn into one
    sentinels: tuple[tuple[str, float], ...] = ()
    # the `raw:` tokens that have to arrive, as (canonical parameter, the text the source wrote, the value it was mapped
    # to: None for null). The text is verbatim: `-999`, not `-999.0`, wherever the source writes it so
    tokens: tuple[tuple[str, str, float | None], ...] = ()
    # the rows whose `quality_flags` the source's own flag leads, as (canonical parameter, value, the whole of
    # `quality_flags`: the flag as the source writes it, then `raw:` where a sentinel was mapped), served with the rows
    # that have no value kept: the flag of a reading comes next to its value, and a reading without one has none
    flagged: tuple[tuple[str, float | None, str | None], ...] = ()
    # the numbers a plausibility check rejects (mode `hard`) and keeps as `rejected:<checks>,raw:<text>`, as (canonical
    # parameter, the text the source wrote, the checks that rejected it joined with `+`): `tokens` names the same texts
    # for the `raw:` token, this the verdict before it (GH-3676). A reader that rejects a number the stub does not
    # name fails `test_a_rejected_number_names_the_check_that_rejected_it`
    verdicts: tuple[tuple[str, str, str], ...] = ()
    # the numbers a plausibility check finds suspect (mode `soft`) and keeps, as (canonical parameter, the value, the
    # checks joined with `+`): `quality_flags` ends with `suspect:<checks>` and has no `raw:` token
    suspects: tuple[tuple[str, float, str], ...] = ()
    # the modes the stub runs the reader in, as (check, mode): the defaults where a check is not named
    plausibility: tuple[tuple[str, str], ...] = ()
    # the issue that tracks a sentinel the provider lets through
    leak: str | None = None
    # an instant at which the source has no reading at all, so that the output has no row for it, whatever the unit
    empty_at: dt.datetime | None = None

    def __post_init__(self) -> None:
        """Have the reader run in the modes the stub names, through the environment its options are read from."""
        if not self.plausibility:
            return
        build = self.build
        modes = self.plausibility

        def build_with_modes(monkeypatch: pytest.MonkeyPatch, *args: Any, **kwargs: Any) -> pl.DataFrame:  # noqa: ANN401
            for check, mode in modes:
                monkeypatch.setenv(f"WD_TS_PLAUSIBILITY__{check.upper()}", mode)
            return build(monkeypatch, *args, **kwargs)

        object.__setattr__(self, "build", build_with_modes)


def serve(monkeypatch: pytest.MonkeyPatch, module: Any, bodies: dict[str, bytes | Callable[[str], bytes]]) -> None:  # noqa: ANN401
    """Make the downloads of a provider module answer with the given bodies, by a part of the url."""

    def download_file(*args: str, url: str | None = None, **_: object) -> File:
        url = url or args[0]
        for part, body in bodies.items():
            if part in url:
                content = body(url) if callable(body) else body
                return File(url=url, content=BytesIO(content), status=200)
        msg = f"the stub serves nothing for {url}"
        raise AssertionError(msg)

    monkeypatch.setattr(module, "download_file", download_file)


GHCNH_ATTRIBUTES = ("Measurement_Code", "Quality_Code", "Report_Type", "Source_Code", "Source_Station_ID")


def ghcnh_psv(station: str, columns: list[str], rows: list[tuple[str, dict[str, str]]]) -> bytes:
    """Write a GHCNh by-station file with a column per element and, beside each, its five attribute columns.

    NOAA writes `<element>_Measurement_Code`, `_Quality_Code`, `_Report_Type`, `_Source_Code` and `_Source_Station_ID`
    beside every element, in that order. A cell a row does not name is empty; a row names an attribute as
    `<element>_<attribute>` (`temperature_Quality_Code`), and a name that is in no column is an error, so that a typo
    cannot leave a stub testing nothing.
    """
    header = ["STATION", "DATE"] + [
        name for column in columns for name in (column, *(f"{column}_{attribute}" for attribute in GHCNH_ATTRIBUTES))
    ]
    for _, row in rows:
        unknown = set(row) - set(header)
        assert not unknown, f"the file has no column {sorted(unknown)}"
    lines = ["|".join(header)]
    lines += ["|".join([station, date, *[row.get(name, "") for name in header[2:]]]) for date, row in rows]
    return "\n".join(lines).encode("utf8")


GHCNH_INVENTORY_HEADER = "GHCNh_ID    YEAR    JAN   FEB   MAR   APR   MAY   JUN   JUL   AUG   SEP   OCT   NOV   DEC\n"


def ghcnh_inventory_row(station: str, year: int, reports: list[int]) -> str:
    """Write a row of `ghcnh-inventory.txt` as NOAA does: the id, the year and the number of reports of each month."""
    assert len(reports) == 12
    return f"{station} {year}" + f"{reports[0]:7d}" + "".join(f"{count:6d}" for count in reports[1:]) + "\n"


def ghcnh_inventory(stations: bytes | str, *, first_year: int = 1900, last_year: int = 2020) -> bytes:
    """Write `ghcnh-inventory.txt` with a record from `first_year` to the end of `last_year` for every listed station.

    For a test that is about something else than the start: the stations stay in every window after `first_year`
    (GH-4569).
    """
    text = stations.decode("utf8") if isinstance(stations, bytes) else stations
    ids = [line.split(",", 1)[0] for line in text.splitlines()[1:] if line.strip()]
    rows = [ghcnh_inventory_row(station, year, [10] * 12) for station in ids for year in (first_year, last_year)]
    return (GHCNH_INVENTORY_HEADER + "".join(rows)).encode("utf8")


def ghcnd_by_station(rows: list[tuple[str, str, str, str, str, str, str]]) -> bytes:
    """Write a GHCN daily by-station file of the AWS bucket (`csv.gz/by_station/<id>.csv.gz`): gzipped, no header.

    A row is `(id, date, element, value, m_flag, q_flag, s_flag)` and becomes
    `ID,YYYYMMDD,ELEMENT,DATA_VALUE,M_FLAG,Q_FLAG,S_FLAG,OBS_TIME` with the observation time left empty, which is what
    NOAA writes for most elements (in the NYC file it is set on PRCP, TMAX, TMIN and TOBS, not on SNOW; `OBS_TIME` of
    `readme-by_station.txt`). The value is
    the text of the file, in the tenths of the readme; a reading that is missing has no row.
    """
    lines = [",".join([*row, ""]) for row in rows]
    return gzip.compress(("\n".join(lines) + "\n").encode("utf8"))


def stations_result(
    request: Any,  # noqa: ANN401
    resolution: str,
    dataset: str,
    station_id: str,
    *,
    elevation: float | None = 100.0,
    country: str | None = None,
    position: tuple[float, float] = (50.0, 10.0),
    wigos_id: str | None = None,
) -> StationsResult:
    """Stand a station up rather than look it up, for a provider whose catalogue is not worth serving.

    The station lies at ``elevation`` m (none where the catalogue gives none), which the check of a station pressure
    reads (GH-3627). A ``country`` adds the column of that name, for a provider whose reader reads it (DMI, GH-3768).
    The ``position`` is its latitude and longitude, which the day length of the check ``relations`` reads (GH-3681). A
    ``wigos_id`` adds the column of that name, which `knmi/observation` asks its API by (GH-3928).
    """
    df = pl.DataFrame(
        [
            {
                "resolution": resolution,
                "dataset": dataset,
                "station_id": station_id,
                "start_timestamp": None,
                "end_timestamp": None,
                "latitude": position[0],
                "longitude": position[1],
                "elevation": elevation,
                "name": "Stub",
                **({"country": country} if country else {}),
                **({"wigos_id": wigos_id} if wigos_id else {}),
            }
        ],
        schema={
            "resolution": pl.String,
            "dataset": pl.String,
            "station_id": pl.String,
            "start_timestamp": pl.Datetime(time_zone="UTC"),
            "end_timestamp": pl.Datetime(time_zone="UTC"),
            "latitude": pl.Float64,
            "longitude": pl.Float64,
            "elevation": pl.Float64,
            "name": pl.String,
            **({"country": pl.String} if country else {}),
            **({"wigos_id": pl.String} if wigos_id else {}),
        },
    )
    return StationsResult(request=request, df=df, _df_all=df, _stations_filter=StationsFilter.BY_STATION_ID)


def _settings(**kwargs: Any) -> Settings:  # noqa: ANN401
    """Give the host settings of a stub: no cache, and whatever else the provider needs (a credential)."""
    return Settings(cache_disable=True, **kwargs)


def _options(drop_nulls: bool) -> Options:  # noqa: FBT001
    """Give the options of a stub: the rows without a value are dropped as by default, or kept to see their flags."""
    return Options(drop_nulls=drop_nulls)


def _day(year: int, month: int, day: int, hour: int = 0) -> dt.datetime:
    return dt.datetime(year, month, day, hour, tzinfo=_UTC)


def _ipma(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    stations = [
        {
            "geometry": {"type": "Point", "coordinates": [-9.1333, 38.7667]},
            "type": "Feature",
            "properties": {"idEstacao": 1200579, "localEstacao": "Lisboa (Geofísico)"},
        }
    ]
    # `(valor "-99.0" = nodata)` in every numeric field, and wind direction is a code of eight points.
    # A judgement left as a value (GH-3135): the feed of 2026-10-19 (130 stations at 12 UTC, median `radiacao`
    # 2,170 kJ/m2, the clear sky of that noon at 38.7 N about 2,600) has three stations above the extraterrestrial
    # 3,260 kJ/m2 of the hour: 6211217 (3,867), 6211213 (3,752) and 1200512 (3,257), and 6211217 reads 3,961 at
    # 13 UTC. That is a station that reads high, not a code, so the value is not touched. IPMA's open-data page lists
    # the files only and defines none of the fields. Read again on 2026-10-28 (the feed of 24 hours, 2,833 values of
    # about 130 stations): 6211217 (Viana do Castelo - Fonte Louça, 41.75 N) reads 2,551 kJ/m2 at 13 UTC, 1.23 times
    # the 2,082 of the median station and below the 2,850 the sky above holds; the 3,913 of mid October is out of the
    # window. Four stations are above the extraterrestrial radiation of the hour (computed from the position and the
    # time, either end of the hour): Portalegre (1200571, up to 1.27 times, 3,807 at 12 UTC), Paredes de Coura - Vascoes
    # (6211213, 1.24), Ponta Delgada (1200512, 1.23) and Castro Marim (1210867, 1,395 kJ/m2 at 07 UTC, before the sun
    # is up at 576, so a station on another clock). Not a unit: the median station is 0.73 of the extraterrestrial
    # value, a kJ/m2 per hour that fits, a sum of 10 minutes or a MJ/m2 would be off by 6 or 1,000, and the reader's
    # kJ/m2 to MJ/m2 is exact (2,551.2 becomes 2.5512). The documentation says "radiacao : radiacao solar (kJ/m2)"
    # beside "valor acumulado da hora" for `precAcumulada` and "media da hora" for `humidade` and `pressao`, so it names
    # no period for the radiation. A sensor that reads 20 to 27 % high is a fault the source documents no code for,
    # and the range check (5 MJ/m2 an hour) is not meant for it: left a value.
    # The feed read in full on 2026-10-21 (174 stations, 24 hours, 4,079 station hours; the Oct 19 feed again for
    # 203 stations) has the -99.0 in every field and nothing else that is a code: `intensidadeVento` and
    # `intensidadeVentoKM` are -99.0 in the same 415 hours (and agree to 0.04 km/h otherwise), the direction code 0
    # is 470 hours, of which 392 have no speed, 60 a speed of 0.0 and 18 a speed of 1 to 3 m/s, and the geojson of
    # the same station list (obs-surface.geojson) writes `descDirVento: "---"` for it (77 of 484 stations), where 1
    # and 9 are "N": a code of no direction, null whatever the speed. Station faults inside the physical range, left
    # values because the source documents no code for them: Olhao EPPO (1210881) reads 0.0 (once 0.1) in 47 of the
    # 48 hours of two feeds, Mertola (1210863) 0.0 in all 24 hours of 2026-10-20 11:00 to 2026-10-21 10:00 but up to
    # 1,305 kJ/m2 on 2026-10-19, and V.N. Cerveira (1210604) 0.0 at every noon read; five stations (Odemira Saboia
    # and Vila Nova de Milfontes, Aljezur Rogil, Silves Sao Marcos da Serra, Almodovar Pico do Mu) read 0.0 to 1.8
    # on both days against 1,500 to 2,200 kJ/m2 at their neighbours, which looks like a scale of 1,000 (MJ/m2) and
    # not a lack of sun; four stations (Tomar 1210724, Castro Marim 1210867, Madeira Santana 1210965 and Madeira
    # Areeiro 1210973) read 25 to 1,079 kJ/m2 at night
    reading = {
        "temperatura": 21.5,
        "humidade": 64.0,
        "pressao": 1015.2,
        "intensidadeVento": 3.1,
        "idDireccVento": 4,
        "precAcumulada": 0.0,
        "radiacao": 410.0,
    }
    feed = {
        "2026-10-10T12:00": {"1200579": reading},
        "2026-10-10T13:00": {"1200579": dict.fromkeys(reading, -99.0)},
        # code 0 is "sem rumo" (no direction), which the feed writes as the integer 0 (checked on the live feed), also
        # beside a wind that blows, as here
        "2026-10-10T14:00": {"1200579": {**reading, "idDireccVento": 0}},
        # codes 1 and 9 are north, which is 360 (GH-3135), never the 0 of a calm
        "2026-10-10T15:00": {"1200579": {**reading, "idDireccVento": 1}},
        "2026-10-10T16:00": {"1200579": {**reading, "idDireccVento": 9}},
    }
    serve(
        monkeypatch,
        ipma_api,
        {"stations.json": json.dumps(stations).encode("utf8"), "observations.json": json.dumps(feed).encode("utf8")},
    )
    request = IpmaObservationRequest(
        parameters=[("hourly", "data")],
        start=_day(2026, 10, 10, 11),
        end=_day(2026, 10, 10, 16),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    return request.filter_by_station_id("1200579").values().all().df


def _chmi_wind(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # the gust and its direction of Praha-Ruzyně (0-20000-0-11518), 27 to 29 September 1992, as the daily files write
    # them: the 28th has a gust of 0.0 beside the direction 0.0, a calm (GH-4979). CHMI has no other sentinel: a
    # missing value is an empty VALUE with the QUALITY 4 (meta4.csv: `Missing`; the daily T files of 14 stations have
    # 41,993 of 1,410,190 rows empty, all of them with QUALITY 4), no cell holds text that is no number, and the
    # extremes sampled of every element are readings (station 0-20000-0-11414, 2026-10-12)
    head = "STATION,ELEMENT,TIMEFUNC,DT,VALUE,FLAG,QUALITY,\n"
    days = ("1992-09-27", "1992-09-28", "1992-09-29")
    bodies = {
        f"-{element}.csv": (
            head
            + "".join(
                f"0-20000-0-11518,{element},00:00,{day}T00:00Z,{value},,0.0,\n"
                for day, value in zip(days, values, strict=True)
            )
        ).encode()
        for element, values in (("Fmax", ("6.1", "0.0", "12.2")), ("Dmax", ("100.0", "0.0", "20.0")))
    }
    serve(monkeypatch, chmi_api, bodies)
    request = ChmiObservationRequest(
        parameters=[("daily", "data", "wind_gust_max"), ("daily", "data", "wind_direction_gust_max")],
        start=_day(1992, 9, 27),
        end=_day(1992, 9, 29),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    return stations_result(request, "daily", "data", "0-20000-0-11518").values().all().df


def _hungaromet_wind(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # Fertőrákos (13711), the 10 minutes of 2026-01-29 19:00 to 19:40 as the file writes them: the mean wind of 19:10
    # to 19:40 is `-999` while the gust (`fx`) of 19:00 and its minute and second are there. A sentinel of the
    # source is a number `-999` in every column, which no reading of any of them can be
    hungaromet_fixtures.serve(monkeypatch)
    request = HungaroMetObservationRequest(
        parameters=[("10_minutes", "data", "wind_speed_mean"), ("10_minutes", "data", "wind_gust_max")],
        start=_day(2026, 1, 29, 19),
        end=dt.datetime(2026, 1, 29, 19, 40, tzinfo=_UTC),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    return request.filter_by_station_id("13711").values().all().df


def _hungaromet_rain(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # the gauge of Sopron Görbehalom (13600): the depth of the snow at 06:45 is `-3` (patches) on 2009-01-13 and 14,
    # `1` cm on the 15th and `-999` on 2008-01-01, where the station did not report one. `-1` to `-3` are codes
    hungaromet_fixtures.serve(monkeypatch)
    request = HungaroMetObservationRequest(
        parameters=[("daily", "rain", "snow_depth")],
        start=_day(2008, 1, 1),
        end=_day(2009, 1, 16),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    return request.filter_by_station_id("13600").values().all().df


def _nrcs_snotel(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # the AWDB API writes no sentinel: a value it has none of is an entry with the flag `M` and no `value`, as the
    # TOBS of 301:CA:SNTL on 2025-01-01 (flag M, origQcFlag M), and a day with no entry at all is no reading. The
    # values are as the daily data of Red Mountain Pass of 2026-12-12 are written (14.7 degF, qcFlag V, qaFlag P)
    stations = [
        {
            "stationTriplet": "713:CO:SNTL",
            "stationId": "713",
            "stateCode": "CO",
            "name": "Red Mountain Pass",
            "elevation": 11060.0,
            "latitude": 37.89,
            "longitude": -107.71,
            "dataTimeZone": -8.0,
            "beginDate": "1979-10-01 00:00",
            "endDate": "2100-01-01 00:00",
        }
    ]
    element = {"elementCode": "TOBS", "ordinal": 1, "durationName": "DAILY", "storedUnitCode": "degF"}
    values = [
        {"date": "2026-10-10", "value": 50.0, "qcFlag": "V", "qaFlag": "P", "origValue": 50.0, "origQcFlag": "V"},
        {"date": "2026-10-11", "qcFlag": "M", "qaFlag": "P", "origQcFlag": "M"},
        {"date": "2026-10-12", "value": 59.0, "qcFlag": "V", "qaFlag": "A", "origValue": 59.0, "origQcFlag": "V"},
    ]
    answer = [{"stationTriplet": "713:CO:SNTL", "data": [{"stationElement": element, "values": values}]}]
    serve(
        monkeypatch,
        nrcs_api,
        {"/stations": json.dumps(stations).encode("utf8"), "/data": json.dumps(answer).encode("utf8")},
    )
    request = NrcsSnotelRequest(
        parameters=[("daily", "temperature_air", "temperature_air")],
        start=_day(2026, 10, 10),
        end=_day(2026, 10, 13),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    return request.filter_by_station_id("713").values().all().df


def _dwd_observation(
    monkeypatch: pytest.MonkeyPatch,
    resolution: str,
    dataset: str,
    product: str,
    station_id: str = "00044",
    year: int = 2025,
    *,
    drop_nulls: bool = True,
    elevation: float | None = 100.0,
    position: tuple[float, float] = (50.0, 10.0),
    parameters: list[tuple[str, ...]] | None = None,
) -> pl.DataFrame:
    """Give the values of one station from a product file of DWD, as the parser and the framework make them.

    The station lies at ``elevation`` m, which the check of a station pressure and the day length of the check
    ``relations`` read (GH-3627, GH-3681), at ``position`` (latitude, longitude). ``parameters`` asks for some of the
    dataset's parameters (`("daily", "climate_summary", "temperature_air_max_2m")`) and not the whole of it.
    """
    monkeypatch.setattr(
        dwd_observation_api,
        "create_file_list_for_climate_observations",
        lambda *args, **kwargs: pl.Series(["https://example.invalid/produkt.zip"]),  # noqa: ARG005
    )
    monkeypatch.setattr(
        dwd_observation_api,
        "download_climate_observations_data",
        lambda *args, **kwargs: [  # noqa: ARG005
            File(url="https://example.invalid/produkt.txt", content=BytesIO(product.encode("latin-1")), status=200)
        ],
    )
    request = DwdObservationRequest(
        parameters=parameters or [(resolution, dataset)],
        periods={Period.RECENT},
        start=_day(year, 1, 1),
        end=_day(year, 12, 31),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    return (
        stations_result(request, resolution, dataset, station_id, elevation=elevation, position=position)
        .values()
        .all()
        .df
    )


def _dwd_daily_climate_summary(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # `missing_value=-999` in the description of every DWD dataset that states one, in every column
    columns = [
        "STATIONS_ID",
        "MESS_DATUM",
        "QN_3",
        "FX",
        "FM",
        "QN_4",
        "RSK",
        "RSKF",
        "SDK",
        "SHK_TAG",
        "NM",
        "VPM",
        "PM",
        "TMK",
        "UPM",
        "TXK",
        "TNK",
        "TGK",
    ]
    reading = [
        "44",
        "20250101",
        "10",
        "8.3",
        "3.2",
        "3",
        "0.0",
        "0",
        "0.0",
        "0",
        "7.3",
        "6.6",
        "1008.7",
        "2.9",
        "86.0",
        "4.0",
        "1.2",
        "0.8",
    ]
    missing = ["44", "20250102", "10", "-999", "-999", "3", *["-999"] * 12]
    # DWD pads every field, which is what makes a column text for the reader
    lines = [";".join(f"{cell:>8}" for cell in row) + ";eor" for row in (columns, reading, missing)]
    return _dwd_observation(monkeypatch, "daily", "climate_summary", "\n".join(lines) + "\n", drop_nulls=drop_nulls)


def _dwd_hourly_moisture(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # the description says `missing value = -999`; the files write -99.9
    # (stundenwerte_TF_03735_19490101_19511231_hist.zip, 1949-01-28 06:00; station 14006, 2025-01-05 01:00,
    # in stundenwerte_TF_14006_20201104_20251231_hist.zip). That file holds 995.9 in P_STD in all of its 44531 rows, the
    # pressure of a station without a barometer: the sheet ("Stundenwerte Luftdruck") says nothing of it, the core
    # judges a run of 72 hourly readings of one value (GH-2699), so the file is served with 500 rows. The constant that
    # changed once is two stretches, as at 00091 (977.1, then 977.6 from 2024-03-25) and 54 more files (GH-3139): the
    # second half of the rows write 996.4, which the file of 14006 does not, so that both stretches are runs. The air
    # temperature (-0.2) and the dew point (-0.9) of the 498 rows are one value each as well, and runs of the hourly
    # limits of the generic rule (24 readings and 48 at a step of tenths, GH-3681)
    rows = [
        "   14006;2025010500;    3;   4.6;   5.8;  -0.3;  995.9;  -0.1;  95.7;  -0.7;eor",
        "   14006;2025010501;    3; -99.9; -99.9; -99.9;  995.9;  -0.7; -99.9; -99.9;eor",
    ]
    start = dt.datetime(2025, 1, 5, 2, tzinfo=_UTC)
    rows += [
        f"   14006;{start + dt.timedelta(hours=hour):%Y%m%d%H};    3;   4.0;   5.0;  -0.5;"
        f"  {'995.9' if hour < 250 else '996.4'};  -0.2;  90.0;  -0.9;eor"
        for hour in range(498)
    ]
    product = (
        "STATIONS_ID;MESS_DATUM;QN_8;ABSF_STD;VP_STD;TF_STD;P_STD;TT_STD;RF_STD;TD_STD;eor\n" + "\n".join(rows) + "\n"
    )
    return _dwd_observation(monkeypatch, "hourly", "moisture", product, "14006", drop_nulls=drop_nulls)


def _dwd_hourly_temperature_air_spike(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # historical/stundenwerte_TU_01975_19500101_20241231_hist.zip (Hamburg-Fuhlsbuettel), read 2026-11-05: the hour of
    # 1997-10-07 02:00 writes 0.0 between 11.9 and 12.2 degrees C and a humidity of 89 %, quality level 10. No code, no
    # range, no run: the check `step` finds it, a spike of 11.9 K up and 12.2 K down in hours of 0.1 K steps (GH-3681)
    rows = [
        "    1975;1997100622;   10;  11.5;  90;eor",
        "    1975;1997100623;   10;  11.4;  92;eor",
        "    1975;1997100700;   10;  12.0;  89;eor",
        "    1975;1997100701;   10;  11.9;  89;eor",
        "    1975;1997100702;   10;   0.0;  89;eor",
        "    1975;1997100703;   10;  12.2;  90;eor",
        "    1975;1997100704;   10;  12.0;  90;eor",
        "    1975;1997100705;   10;  12.5;  91;eor",
    ]
    product = "STATIONS_ID;MESS_DATUM;QN_9;TT_TU;RF_TU;eor\n" + "\n".join(rows) + "\n"
    return _dwd_observation(
        monkeypatch, "hourly", "temperature_air", product, "01975", year=1997, drop_nulls=drop_nulls
    )


def _dwd_daily_climate_summary_mean_above_gust(
    monkeypatch: pytest.MonkeyPatch,
    drop_nulls: bool = True,  # noqa: FBT001, FBT002
) -> pl.DataFrame:
    # historical/tageswerte_KL_01048_19340101_20241231_hist.zip (Dresden-Klotzsche), read 2026-11-05: the day of
    # 1994-05-01 writes a mean wind of 4.9 m/s (FM, quality level 3) beside a highest gust of 4.8 m/s (FX): a gust is
    # not below the mean of its day, and neither value is a code or out of range, so `relations` flags both (GH-3681)
    columns = [
        "STATIONS_ID",
        "MESS_DATUM",
        "QN_3",
        "FX",
        "FM",
        "QN_4",
        "RSK",
        "RSKF",
        "SDK",
        "SHK_TAG",
        "NM",
        "VPM",
        "PM",
        "TMK",
        "UPM",
        "TXK",
        "TNK",
        "TGK",
    ]
    reading = [
        "1048",
        "19940501",
        "3",
        "4.8",
        "4.9",
        "10",
        "0.3",
        "6",
        "0.7",
        "0",
        "7.7",
        "7.8",
        "995.9",
        "7.1",
        "77.0",
        "16.6",
        "6.3",
        "4.9",
    ]
    lines = [";".join(f"{cell:>8}" for cell in row) + ";eor" for row in (columns, reading)]
    return _dwd_observation(
        monkeypatch, "daily", "climate_summary", "\n".join(lines) + "\n", "01048", year=1994, drop_nulls=drop_nulls
    )


def _dwd_daily_climate_summary_sunshine_beyond_the_day(
    monkeypatch: pytest.MonkeyPatch,
    drop_nulls: bool = True,  # noqa: FBT001, FBT002
) -> pl.DataFrame:
    # historical/tageswerte_KL_05792_19010801_20241231_hist.zip (the Zugspitze, 47.421 N, 10.9848 E, 2,956 m in the
    # station list), read 2026-11-05: the day of 1919-11-04 writes 11.0 hours of sunshine (SDK, quality level 5). The
    # sun was above the horizon of the summit for 10.28 hours that day (the horizon dipped 1.6 degrees), and 5 % more
    # is 10.79: no recorder shows more sunshine than the day has, so `relations` flags it (GH-3681). The sunshine, the
    # temperatures, the humidity, the pressure and the snow depth are the file's; the wind and the ground temperature,
    # which a file of 1919 does not have, are filled in
    columns = ["STATIONS_ID", "MESS_DATUM", "QN_3", "FX", "FM", "QN_4", "RSK", "RSKF", "SDK", "SHK_TAG", "NM", "VPM"]
    columns += ["PM", "TMK", "UPM", "TXK", "TNK", "TGK"]
    reading = ["5792", "19191104", "5", "6.0", "3.0", "5", "0.0", "0", "11.0", "70", "2.0", "1.6"]
    reading += ["698.5", "-8.0", "55.0", "-6.4", "-10.8", "-9.0"]
    lines = [";".join(f"{cell:>8}" for cell in row) + ";eor" for row in (columns, reading)]
    return _dwd_observation(
        monkeypatch,
        "daily",
        "climate_summary",
        "\n".join(lines) + "\n",
        "05792",
        year=1919,
        drop_nulls=drop_nulls,
        elevation=2956.0,
        position=(47.421, 10.9848),
    )


def _dwd_hourly_wind(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # historical/stundenwerte_FF_00003_19370101_20110331_hist.zip: the description says `missing value=-999`, the files
    # of 1975 to 1994 write 990 for a direction there is none of, and 0 for a calm (a speed of 0.0) beside 360 for north
    # of a "36-teilige Windrose", which has no point 0 (GH-2805). A 0 beside a wind that blows (1,447 of the 180,845
    # historical hours below 0.5 m/s) stays (GH-3222); the row of 1975-02-08 08:00 is worded by the stub
    product = (
        "STATIONS_ID;MESS_DATUM;QN_3;   F;   D;eor\n"
        "          3;1975101607;    5;   2.1;  250;eor\n"
        "          3;1975101608;    5;   1.3;  990;eor\n"
        "          3;1975020807;    5;   0.0;    0;eor\n"
        "          3;1975020808;    5;   0.4;    0;eor\n"
        "          3;1975010215;    5;   1.2;  360;eor\n"
    )
    return _dwd_observation(monkeypatch, "hourly", "wind", product, "00003", year=1975, drop_nulls=drop_nulls)


def _dwd_hourly_wind_synop(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # historical/stundenwerte_F_00003_19500401_20110401_hist.zip: "Windrichtung uml.,windstill DD=00" (DWD), so the 0 of
    # 1954-02-19 15:00 (beside 1.0 m/s) is no direction; 360 is north, as at 1954-01-04 00:00 (GH-2805)
    product = (
        "STATIONS_ID;MESS_DATUM;QN_8;  FF;  DD;eor\n"
        "          3;1954021915;    1;   1.0;   0;eor\n"
        "          3;1954010400;    1;   2.6; 360;eor\n"
    )
    return _dwd_observation(monkeypatch, "hourly", "wind_synop", product, "00003", year=1954, drop_nulls=drop_nulls)


def _dwd_subdaily_wind(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # historical/terminwerte_FK_00001_19370101_19860630_hist.zip: "Terminwerte der Windrichtung (32-teilige Windrose)",
    # whose 0 is a calm (Beaufort 0) and whose north is 32 (GH-2805, GH-2808): 24 is a west wind, 270 degrees. A 0
    # beside Beaufort 1 or 2 (798 of the 1,284 zeros of the recent files) stays, 0 degrees (GH-3222); the row of
    # 1937-01-01 21:00 is worded by the stub
    product = (
        "STATIONS_ID;MESS_DATUM;QN_4;DK_TER;FK_TER;eor\n"
        "          1;1937010107;    5;   0;   0;eor\n"
        "          1;1937010114;    5;  24;   3;eor\n"
        "          1;1937010121;    5;   0;   1;eor\n"
    )
    return _dwd_observation(monkeypatch, "subdaily", "wind", product, "00001", year=1937, drop_nulls=drop_nulls)


def _dwd_10_minutes_wind(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # historical/10minutenwerte_wind_01691_19931110_19991231_hist.zip, read 2026-10-12: station 01691 writes north as
    # 360 and as 0 (22:00 and 22:10 of 1993-11-15, at 5.0 and 6.1 m/s), so only the 0 beside a speed of 0.0 (1993-11-17
    # 04:20) is a calm (GH-2805)
    product = (
        "STATIONS_ID;MESS_DATUM;  QN;FF_10;DD_10;eor\n"
        "       1691;199311152200;    1;   5.0; 360;eor\n"
        "       1691;199311152210;    1;   6.1;   0;eor\n"
        "       1691;199311170420;    1;   0.0;   0;eor\n"
    )
    return _dwd_observation(monkeypatch, "10_minutes", "wind", product, "01691", year=1993, drop_nulls=drop_nulls)


def _dwd_10_minutes_urban_wind(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # climate_urban/10_minutes/wind/recent/10minutenwerte_FF_STADT_15818_akt.zip, read 2026-10-13: the sheet of the
    # dataset answers 404; all 20 zeros of the recent files and 51 of the historical ones come beside a speed of 0.00
    # (2025-04-28 18:30), and north is 360 (2025-04-12 06:20) (GH-2809)
    product = (
        "STATIONS_ID;MESS_DATUM;  QN;FF_ST_10;DD_ST_10;eor\n"
        "      15818;202504281830;    3;   0.00;   0;eor\n"
        "      15818;202504281820;    3;   0.10; 220;eor\n"
        "      15818;202504120620;    3;   0.50; 360;eor\n"
    )
    return _dwd_observation(monkeypatch, "10_minutes", "urban_wind", product, "15818", year=2025, drop_nulls=drop_nulls)


def _dwd_hourly_urban_wind(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # climate_urban/hourly/wind/recent/stundenwerte_wind_13667_akt.zip, read 2026-10-12 (the Berlin television tower,
    # 368 m): 1,288 zeros in 295,005 hours, none beside a speed of 0 and, in the 410 hours with the six 10 minute
    # values at hand, no sign of a calm or of north: the six directions are spread over the compass (13667, 2025-04-12
    # 04:00 UTC: 50, 110, 250, 260, 100 and 80 degrees). North is 360 (2018-09-23 01:00) (GH-2809)
    product = (
        "STATIONS_ID; MESS_DATUM; QUALITAETS_NIVEAU; STRUKTUR_VERSION; WINDGESCHWINDIGKEIT; WINDRICHTUNG; eor\n"
        "     13667;   2018061722;    2;0;  0.50;  0;eor\n"
        "     13667;   2018092301;    2;0;  0.40;360;eor\n"
    )
    return _dwd_observation(monkeypatch, "hourly", "urban_wind", product, "13667", year=2018, drop_nulls=drop_nulls)


def _dwd_10_minutes_urban_humidity_dropout(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # climate_urban/10_minutes/air_temperature/historical/10minutenwerte_TU_STADT_00399_20150701_20251231_hist.zip, read
    # 2026-11-03 (Berlin-Alexanderplatz): the description documents -999 only, and the file reads a relative humidity of
    # 0.00 % at 2023-03-16 17:40 UTC (quality 3) between 32.00 and 33.10 %, with the air at 7.4 C. The same file holds
    # no other humidity under 20 %; four more such dropouts lie at Dresden-Neustadt and Regensburg-Mitte (GH-3773)
    product = (
        "STATIONS_ID;MESS_DATUM;  QN;TT_ST_10;RF_ST_10;STRAHL_ST_10;TT5_ST_10;eor\n"
        "        399;202303161730;    3;   7.6;   32.00;  -999;   5.0;eor\n"
        "        399;202303161740;    3;   7.4;    0.00;  -999;   4.8;eor\n"
        "        399;202303161750;    3;   7.3;   33.10;  -999;   5.3;eor\n"
    )
    return _dwd_observation(
        monkeypatch, "10_minutes", "urban_temperature_air", product, "00399", year=2023, drop_nulls=drop_nulls
    )


def _dwd_hourly_urban_wind_below_zero(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # climate_urban/hourly/wind/recent/stundenwerte_wind_399_akt.zip, read 2026-10-30 (Berlin-Alexanderplatz): the
    # description documents -999 only, and the file reads -0.80 m/s at 2017-06-07 00:00 UTC (direction 70, quality 2),
    # the only negative speed of 84,848 rows, between 8.3 m/s at 2017-06-06 11:00 and 15.2 m/s at 2017-06-07 02:00. The
    # five other urban stations hold none. No wind has a speed below 0 (GH-3135)
    product = (
        "STATIONS_ID; MESS_DATUM; QUALITAETS_NIVEAU; STRUKTUR_VERSION; WINDGESCHWINDIGKEIT; WINDRICHTUNG; eor\n"
        "       399;   2017060611;    2;0;  8.30;140;eor\n"
        "       399;   2017060700;    2;0; -0.80; 70;eor\n"
        "       399;   2017060702;    2;0; 15.20;250;eor\n"
    )
    return _dwd_observation(monkeypatch, "hourly", "urban_wind", product, "00399", year=2017, drop_nulls=drop_nulls)


def _dwd_hourly_pressure_typo(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # lines 337312 to 337316 of produkt_p0_stunde_19490101_20251231_00433.txt in
    # stundenwerte_P0_00433_19490101_20251231_hist.zip, read 2026-10-30, as the file writes them: P0 reads 1093.3 hPa at
    # 1994-03-18 00:00 beside a P of 1009.4 (QN 1), where the station pressure of Berlin-Tempelhof (48 m) is a few
    # hPa below the one reduced to sea level, as the hours around it show; 1093.3 is above the highest sea level
    # pressure ever measured (1089.1 hPa, WMO table of 2025), and 85.8 hPa above the standard atmosphere at 48 m, where
    # the elevation check allows 75 hPa. Station 03032 reads 1098.2 (1991-06-21 18:00, P 1012.4) and 1099.3 (1995-11-15
    # 13:00, P 996.6) the same way: three one-digit typos in the 1.09 million rows of the two historical series
    # (GH-3135). They lie inside the 300 to 1100 hPa of the table of ranges, so the elevation check is the one that
    # finds them (GH-3681)
    product = (
        "STATIONS_ID;MESS_DATUM;QN_8;   P;  P0;eor\n"
        "        433;1994031722;    1; 1008.2; 1002.1;eor\n"
        "        433;1994031723;    1; 1008.4; 1002.3;eor\n"
        "        433;1994031800;    1; 1009.4; 1093.3;eor\n"
        "        433;1994031801;    1; 1010.0; 1003.9;eor\n"
        "        433;1994031802;    1; 1010.5; 1004.4;eor\n"
    )
    return _dwd_observation(
        monkeypatch, "hourly", "pressure", product, "00433", year=1994, drop_nulls=drop_nulls, elevation=48.0
    )


def _dwd_hourly_pressure_off_the_elevation(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # lines 341263 to 341265 of produkt_p0_stunde_19490101_20251231_00433.txt in
    # stundenwerte_P0_00433_19490101_20251231_hist.zip, read 2026-10-31, as the file writes them: Berlin-Tempelhof (48
    # m, where the standard atmosphere expects 1007.5 hPa) reads a P0 of 909.5 hPa at 1994-08-29 21:00 (QN 1) between
    # 1038.9 and 1009.6, a reading that is inside every bound of the world; the P of that hour is 1015.4. 1038.9 is 31
    # hPa from the expected pressure and stays. 00433 holds 2 readings of 333,581 further than 75 hPa from it, this and
    # the 1093.3 above, and 03032 (List auf Sylt, 25 m) 5 of 332,702: 910.1, 908.5, 795.0, 1098.2 and 1099.3 (GH-3627).
    # The margin below the standard atmosphere is 143 hPa at sea level (the 870 hPa of Typhoon Tip), since Hurricane
    # Irma read 917.4 hPa at 3 m, so this 909.5 (98 hPa below) and the two of 03032 (910.1, 908.5) are kept: the known
    # gap `elevation` leaves, which the check `step` flags (steps of 90 to 129 hPa in an hour, against 43 of Irma)
    product = (
        "STATIONS_ID;MESS_DATUM;QN_8;   P;  P0;eor\n"
        "        433;1994082920;    1; 1014.7; 1038.9;eor\n"
        "        433;1994082921;    1; 1015.4;  909.5;eor\n"
        "        433;1994082922;    1; 1015.5; 1009.6;eor\n"
    )
    return _dwd_observation(
        monkeypatch, "hourly", "pressure", product, "00433", year=1994, drop_nulls=drop_nulls, elevation=48.0
    )


def _dwd_hourly_pressure_zugspitze(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # lines 18097 and 19267 to 19270 of produkt_p0_stunde_19871101_20251231_05792.txt in
    # stundenwerte_P0_05792_19871101_20251231_hist.zip, read 2026-10-31, as the file writes them: the Zugspitze (2,956
    # m, where the standard atmosphere expects 705 hPa) reads a P0 of 713.0 hPa and then 908.6 at 1990-05-31 23:00, and
    # 968.6 at 1990-04-08 11:00, the highest of its file; P is -999 (no barometer reduced to sea level). The file holds
    # 12 readings of 323,911 further than 75 hPa from the expected pressure, 802.2 to 968.6, and none below 670.6;
    # see GH-3627
    product = (
        "STATIONS_ID;MESS_DATUM;QN_8;   P;  P0;eor\n"
        "       5792;1990040811;    1;   -999;  968.6;eor\n"
        "       5792;1990053121;    1;   -999;  713.0;eor\n"
        "       5792;1990053122;    1;   -999;  713.0;eor\n"
        "       5792;1990053123;    1;   -999;  908.6;eor\n"
        "       5792;1990060100;    1;   -999;  712.9;eor\n"
    )
    return _dwd_observation(
        monkeypatch, "hourly", "pressure", product, "05792", year=1990, drop_nulls=drop_nulls, elevation=2956.0
    )


def _dwd_10_minutes_urban_solar(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # climate_urban/10_minutes/solar/recent/10minutenwerte_SD_STADT_00399_akt.zip, read 2026-10-14: the sheet of the
    # parameter says "Minute", the values are fractions of an hour -- 0.17 (10/60 rounded) in 1257 rows, never more,
    # and 0.02 one minute -- so that a full-sun interval is 612 s, not 10.2 s (GH-2698); both columns write -999
    product = (
        "STATIONS_ID;MESS_DATUM;  QN;FG_ST_10;SD_ST_10;eor\n"
        "        399;202504120000;    3;     -999;  0.00;eor\n"
        "        399;202504121050;    3;     -999;  0.02;eor\n"
        "        399;202504121200;    3;     -999;  0.17;eor\n"
        "        399;202506182350;    3;     -999;-999;eor\n"
    )
    return _dwd_observation(
        monkeypatch, "10_minutes", "urban_solar", product, "00399", year=2025, drop_nulls=drop_nulls
    )


def _dwd_10_minutes_extreme_wind(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # historical/10minutenwerte_extrema_wind_00003_19930429_19991231_hist.zip: the direction of the gust is 0 beside a
    # gust of 0.0 (1993-04-28 12:30), a calm, and beside one of 4.1 m/s (1993-06-15 15:30), a north (GH-2805)
    product = (
        "STATIONS_ID;MESS_DATUM;  QN;FX_10;FNX_10;FMX_10;DX_10\n"
        "          3;199304281230;    1;   0.0;  -999;  -999;   0\n"
        "          3;199306151530;    1;   4.1;  -999;  -999;   0\n"
    )
    return _dwd_observation(
        monkeypatch, "10_minutes", "wind_extreme", product, "00003", year=1993, drop_nulls=drop_nulls
    )


def _dwd_hourly_weather_phenomena(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # station 01048, stundenwerte_WW_01048_19750701_20251231_hist.zip, 2022-08-01 05:00 to 09:00 (read 2026-10-15): the
    # station reports from the 0-99 table (21, 61) and from the 100-199 table (123, 100) within these five hours,
    # and `WW_Text` says "Wetter wurde nicht gemeldet" for the -1
    product = (
        "STATIONS_ID;MESS_DATUM;QN_8;  WW;WW_Text;eor\n"
        "       1048;2022080105;    3;  -1;Wetter wurde nicht gemeldet;eor\n"
        "       1048;2022080106;    3;  21;Regen, nicht gefrierend (nicht zur Zeit der Beobachtung): an der Station in "
        "der letzen Stunde, kein Schauercharakter;eor\n"
        "       1048;2022080107;    3;  61;Regen ohne Unterbrechungen: leicht;eor\n"
        "       1048;2022080108;    3; 123;Regen, nicht gefrierend (nicht zum Beobachtungszeitpunkt): an der "
        "Station in der letzten Stunde;eor\n"
        "       1048;2022080109;    3; 100;bei Bewölkung (> 0/8) zum Beobachtungstermin: keine signifikanten "
        "Wettererscheinungen beobachtet;eor\n"
    )
    return _dwd_observation(
        monkeypatch, "hourly", "weather_phenomena", product, "01048", year=2022, drop_nulls=drop_nulls
    )


def _dwd_hourly_precipitation(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # station 01048, stundenwerte_RR_01048_19950901_20251231_hist.zip (read 2026-10-16): the 9 of `WRTR` is DWD's
    # "Missing value, Type of precipitation unascertainable" (the English sheet), written 2021-07-09 17:00 beside a
    # height of 0.0 and, in the files read, mostly beside R1 = -999 (261 of 270 rows). A 6 is a liquid precipitation
    product = (
        "STATIONS_ID;MESS_DATUM;QN_8;  R1;RS_IND;WRTR;eor\n"
        "       1048;2021070915;    3;   0.4;   1;   6;eor\n"
        "       1048;2021070916;    3;   0.0;   0;   0;eor\n"
        "       1048;2021070917;    3;   0.0;   1;   9;eor\n"
    )
    return _dwd_observation(monkeypatch, "hourly", "precipitation", product, "01048", year=2021, drop_nulls=drop_nulls)


def _dwd_hourly_cloudiness(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # the -1 where the sky could not be seen, as the hourly cloud_type file of station 00003 writes it (43 times in
    # 2005, read 2026-10-12); the cloudiness file is worded after it
    product = (
        "STATIONS_ID;MESS_DATUM;QN_8;V_N_I;V_N;eor\n"
        "          3;2025040800;    3;    I;   4;eor\n"
        "          3;2025040801;    3;    I;  -1;eor\n"
    )
    return _dwd_observation(monkeypatch, "hourly", "cloudiness", product, "00003", drop_nulls=drop_nulls)


def _dwd_hourly_cloud_type(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # stundenwerte_CS_02014_19490101_20251231_hist.zip (read 2026-11-03, GH-3772): DWD's descriptions give -999 as the
    # missing value and no -1 for a cloud type, yet the files write -1 in V_S1_CS (and in the letters V_S1_CSA beside
    # it) 493 times at this station, in 1990 to 2005, beside an obscured first-layer cover V_S1_NS in all but two hours
    # (2003-03-23 09:00, 2003-09-17 20:00: a 7500 m layer of cover 1 or 2); across the four stations read it is 2,633
    # of 2,641. The rows are those of 1990-07-26 05:00, 06:00 and 08:00 of the file, whole.
    product = (
        "STATIONS_ID;MESS_DATUM;QN_8; V_N;V_N_I;V_S1_CS;V_S1_CSA;V_S1_HHS;V_S1_NS;V_S2_CS;V_S2_CSA;V_S2_HHS;V_S2_NS;"
        "V_S3_CS;V_S3_CSA;V_S3_HHS;V_S3_NS;V_S4_CS;V_S4_CSA;V_S4_HHS;V_S4_NS;eor\n"
        "       2014;1990072605;    1;   7;   P;   7;  ST;    30;   7;-999;-999;  -999;-999;"
        "-999;-999;  -999;-999;-999;-999;  -999;-999;eor\n"
        "       2014;1990072606;    1;  -1;   P;  -1;  -1;    30;  -1;-999;-999;  -999;-999;"
        "-999;-999;  -999;-999;-999;-999;  -999;-999;eor\n"
        "       2014;1990072608;    1;   1;   P;   8;  CU;   240;   1;-999;-999;  -999;-999;"
        "-999;-999;  -999;-999;-999;-999;  -999;-999;eor\n"
    )
    return _dwd_observation(monkeypatch, "hourly", "cloud_type", product, "02014", year=1990, drop_nulls=drop_nulls)


# the first row of klima-v2-1d/metadata/stations with the list's header, as Geosphere publishes it (read 2026-10-14)
_GEOSPHERE_STATIONS = (
    "id,Synopstationsnummer,Stationsname,Länge [°E],Breite [°N],Höhe [m],Startdatum,Enddatum,Bundesland,"
    "Sonnenschein,Globalstrahlung,Synop,Verknüpfungsnummer,Startdatum Teilzeitreihe,Enddatum Teilzeitreihe,"
    "zusammengesetzt\n"
    "1,,Aflenz,15.24069,47.54594,783.2,1983-05-01 00:00:00+00:00,2100-12-31 00:00:00+00:00,Steiermark,"
    "True,True,,,,,ja\n"
)


def _geosphere_daily(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    stations = _GEOSPHERE_STATIONS.encode()
    # klima-v2-1d: "-1=kein Niederschlag, 0=weniger als 1/10 mm" for rr, "-1=kein Schnee" for sh_manu
    # (checked on the live API for station 5904: rr is written -1.0, the whole-number sh_manu -1). Each parameter is
    # asked for with its `<parameter>_flag` (code list q21), which the source answers as a parameter of its own: the
    # 20 (manuell geprüft (unbekannt)) is what station 5904 has for its days of 2024-01 (read 2026-11-26); the null on
    # the third day of `sh_manu_flag` is made up, to show a reading without a flag
    series = {
        "rr": [0.3, -1.0, 0.0],
        "rr_flag": [20, 20, 20],
        "sh_manu": [4, -1, 2],
        "sh_manu_flag": [20, 20, None],
    }

    def data(url: str) -> bytes:
        names = parse_qs(urlparse(url).query)["parameters"][0].split(",")
        timestamps = ["2024-01-08T00:00+00:00", "2024-01-09T00:00+00:00", "2024-01-10T00:00+00:00"]
        parameters = {name: {"data": series[name]} for name in sorted(names)}
        body = {"timestamps": timestamps, "features": [{"properties": {"parameters": parameters}}]}
        return json.dumps(body).encode()

    serve(monkeypatch, geosphere_api, {"/metadata/stations": stations, "klima-v2-1d": data})
    request = GeosphereObservationRequest(
        parameters=[("daily", "data", "precipitation_amount"), ("daily", "data", "snow_depth_manual")],
        start=_day(2024, 1, 8),
        end=_day(2024, 1, 10),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    return request.filter_by_station_id("1").values().all().df


def _geosphere_daily_1991(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    stations = _GEOSPHERE_STATIONS.encode()
    # klima-v2-1d for station 5904, 1991-04-01 to 03 (as GH-4489 quotes it): the precipitation `rr` is [0.4, -1, 0.6]
    # and its flag `rr_flag` is null. The array holds no gap, so the source writes the code as the whole number -1,
    # where the same column of 2024 (`_geosphere_daily`) has a gap and writes -1.0: the `raw:` token is the text of
    # the response (GH-4489), not one text for the column
    series = {"rr": [0.4, -1, 0.6], "rr_flag": [None, None, None]}

    def data(url: str) -> bytes:
        names = parse_qs(urlparse(url).query)["parameters"][0].split(",")
        timestamps = ["1991-04-01T00:00+00:00", "1991-04-02T00:00+00:00", "1991-04-03T00:00+00:00"]
        parameters = {name: {"data": series[name]} for name in sorted(names)}
        body = {"timestamps": timestamps, "features": [{"properties": {"parameters": parameters}}]}
        return json.dumps(body).encode()

    serve(monkeypatch, geosphere_api, {"/metadata/stations": stations, "klima-v2-1d": data})
    request = GeosphereObservationRequest(
        parameters=[("daily", "data", "precipitation_amount")],
        start=_day(1991, 4, 1),
        end=_day(1991, 4, 3),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    return request.filter_by_station_id("1").values().all().df


def _geosphere_10min(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    stations = _GEOSPHERE_STATIONS.encode()
    # klima-v2-10min for station 5904, 2024-01-04 07:10 to 07:40 (read 2026-11-26): the precipitation `rr` is 0.0 at
    # each of them, and its flag `rr_flag` is 12 (automatisch geprüft (original)), 21 (manuell geprüft (verändert)), 22
    # (manuell geprüft (original)) and 12 again: a flag of its own for every reading
    series = {"rr": [0.0, 0.0, 0.0, 0.0], "rr_flag": [12, 21, 22, 12]}

    def data(url: str) -> bytes:
        names = parse_qs(urlparse(url).query)["parameters"][0].split(",")
        timestamps = [f"2024-01-04T07:{minute}+00:00" for minute in ("10", "20", "30", "40")]
        parameters = {name: {"data": series[name]} for name in sorted(names)}
        body = {"timestamps": timestamps, "features": [{"properties": {"parameters": parameters}}]}
        return json.dumps(body).encode()

    serve(monkeypatch, geosphere_api, {"/metadata/stations": stations, "klima-v2-10min": data})
    request = GeosphereObservationRequest(
        parameters=[("10_minutes", "data", "precipitation_amount")],
        start=_day(2024, 1, 4, 7),
        end=_day(2024, 1, 4, 8),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    return request.filter_by_station_id("1").values().all().df


def _geosphere_hourly(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    stations = _GEOSPHERE_STATIONS.encode()
    # klima-v2-1h for Aflenz, 2024-01-02 18:00 to 20:00 (read 2026-10-12): "Windrichtung [360°]" dd is [9, 0, 38] beside
    # the speed ff [0.3, 0.0, 0.5], the calm at 19:00 written 0; north is 360 (GH-2794). Their flags are 10 (automatisch
    # geprüft), as in the response (read 2026-11-26). The reduced pressure `pred` of that station is null all day and so
    # is its flag: a reading without a value has no flag to carry. The flag of `pred` is the one flag the metadata gives
    # no code list (every other flag is q21); the source gives it as it gives the others, and it is read the same way
    series = {
        "dd": [9, 0, 38],
        "dd_flag": [10, 10, 10],
        "ff": [0.3, 0.0, 0.5],
        "ff_flag": [10, 10, 10],
        "pred": [None, None, None],
        "pred_flag": [None, None, None],
    }

    def data(url: str) -> bytes:
        names = parse_qs(urlparse(url).query)["parameters"][0].split(",")
        timestamps = ["2024-01-02T18:00+00:00", "2024-01-02T19:00+00:00", "2024-01-02T20:00+00:00"]
        parameters = {name: {"data": series[name]} for name in sorted(names)}
        body = {"timestamps": timestamps, "features": [{"properties": {"parameters": parameters}}]}
        return json.dumps(body).encode()

    serve(monkeypatch, geosphere_api, {"/metadata/stations": stations, "klima-v2-1h": data})
    request = GeosphereObservationRequest(
        parameters=[
            ("hourly", "data", "wind_direction_mean"),
            ("hourly", "data", "wind_speed_mean"),
            ("hourly", "data", "pressure_air_sea_level"),
        ],
        start=_day(2024, 1, 2, 18),
        end=_day(2024, 1, 2, 20),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    return request.filter_by_station_id("1").values().all().df


def _ghcn_hourly(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # GHCNh_ACM00078861_por.psv, 1942-01-17 02:00: the direction reads 999 with the measurement code C (calm) and a
    # wind speed of 0.0; the documentation gives "000" for calm. 1942-01-28 14:00 reads 999 too, with no code and a
    # wind speed of 4.1 (the stub puts it on the 17th): no direction given. The documentation: "the most consistent
    # way to identify hours of missing data across the entire dataset is to test if the precipitation value is equal
    # to the special missing value of -9999"; the precipitation columns of the Antigua file are empty, so that row is
    # worded after the documentation
    # Read through the reader for six stations (summer 2023 and January 2024, 125,450 rows, GH-3135): no sentinel
    # beyond the two above and nothing outside the physical range. One fault of the source is left a value: at Sokoto
    # (NII0000DNSO) `station_level_pressure` reads exactly 100 hPa too high in 9 of 39 hours, a typo that stays inside
    # the range of a pressure, so no range and no sentinel can find it
    stations = (
        b"GHCN_ID,LATITUDE,LONGITUDE,ELEVATION,STATE,NAME,GSN,(US)HCN_(US)CRN,WMO_ID,ICAO,ISO_CODE\n"
        b"ACM00078861,17.1167,-61.7833,10.0,,COOLIDGE FIELD ANTIGUA,,,78861,,AG\n"
    )
    hourly = NoaaGhcnRequest(parameters=[("hourly", "data")], settings=_settings(), options=_options(drop_nulls))
    columns = [parameter.name_original for parameter in hourly.metadata["hourly"]["data"]]
    # `<element>_Quality_Code` beside each value (GH-2754): 1942-01-17 02:00 reads 1 for the temperature and for the
    # direction 999, so that the text of the sentinel follows the code. The file gives the direction the measurement
    # code C and source 220 too (GH-2925), which come between the two (`1,measurement:C,source:220,raw:999`)
    rows = [
        {
            "temperature": "23.5",
            "temperature_Quality_Code": "1",
            "wind_direction": "999",
            "wind_direction_Measurement_Code": "C",
            "wind_direction_Quality_Code": "1",
            "wind_direction_Source_Code": "220",
            "wind_speed": "0.0",
            "precipitation": "-9999",
        },
        {"temperature": "23.0", "wind_direction": "90", "wind_speed": "3.1", "precipitation": "0.2"},
        {"temperature": "24.0", "wind_direction": "999", "wind_speed": "4.1", "precipitation": "-9999"},
        # the reader maps `-None` to null in every column; this row pins that
        {"temperature": "-None", "wind_direction": "90", "wind_speed": "3.1", "precipitation": "0.2"},
        # "A direction of "000" is given for calm winds" (the documentation), which the files write 0 (GH-2794)
        {"temperature": "24.0", "wind_direction": "0", "wind_speed": "0.0", "precipitation": "0.0"},
        # the one 0 of USW00023174 and ASN00086282 beside a wind that blows (1.5 m/s, 1985) stays (GH-3222)
        {"temperature": "24.5", "wind_direction": "0", "wind_speed": "1.5", "precipitation": "0.0"},
    ]
    # JAI0000RJTD (Tokyo) writes a row dated `2026-04-03T24:00:00` on the third of nine months of 2026 (GH-4859), which
    # is no time of day and no reading of the midnights around it: it is left out, the answer keeps the other rows
    dated = [(f"1942-01-17T{hour:02d}:00:00", row) for hour, row in zip((2, 3, 14, 15, 16, 17), rows, strict=True)]
    body = ghcnh_psv("ACM00078861", columns, [*dated, ("1942-01-17T24:00:00", {"temperature": "0.7"})])
    serve(
        monkeypatch,
        ghcn_api,
        {"ghcnh-station-list": stations, "ghcnh-inventory": ghcnh_inventory(stations), "GHCNh_ACM00078861": body},
    )
    request = NoaaGhcnRequest(
        parameters=[("hourly", "data")],
        start=_day(1942, 1, 17),
        end=_day(1942, 1, 18),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    return request.filter_by_station_id("ACM00078861").values().all().df


def _pin_ghcn_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """Stand the clock of the station list in 2026, the running year of the stubbed inventories (GH-5438)."""
    monkeypatch.setattr(ghcn_api, "_utc_now", lambda: dt.datetime(2026, 6, 15, tzinfo=dt.UTC))


def _ghcn_daily_gusts(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    _pin_ghcn_clock(monkeypatch)
    # by_station/USW00014755.csv.gz of the AWS bucket (Mount Washington, NH, read 2026-11-18), the directions of the
    # peak gust (WDFG) and of the fastest 5-second wind (WDF5) with the speeds beside them, in the tenths of the readme.
    # The readme gives no code for a day without a direction, and the files write a 0 for it: 1958-03-09 has WDFG 0
    # beside WSFG 0, a calm, with no direction (GH-3648; 1,798 of the 1,799 zeros of WDFG in 9 station files are beside
    # a speed of 0). The 0 of 2002-08-29 is beside 12.5 m/s and stays, as the 123 zeros of WDF5 of 1998 to 2002 do,
    # beside 4.0 to 59.0 m/s. The file has no row for a reading that is missing (WDF5 and WSF5 on 1958-03-09)
    body = ghcnd_by_station(
        [
            ("USW00014755", "19580309", "WDFG", "0", "W", "", "X"),
            ("USW00014755", "19580309", "WSFG", "0", "", "", "X"),
            ("USW00014755", "19980404", "WDF5", "0", "", "", "W"),
            ("USW00014755", "19980404", "WDFG", "360", "", "", "X"),
            ("USW00014755", "19980404", "WSF5", "286", "", "", "W"),
            ("USW00014755", "19980404", "WSFG", "286", "", "", "X"),
            ("USW00014755", "20020829", "WDF5", "0", "", "", "W"),
            ("USW00014755", "20020829", "WDFG", "0", "", "", "X"),
            ("USW00014755", "20020829", "WSF5", "125", "", "", "W"),
            ("USW00014755", "20020829", "WSFG", "125", "", "", "X"),
        ]
    )
    stations = b"USW00014755  44.2703  -71.3033 1911.7 NH MOUNT WASHINGTON                                  \n"
    inventory = b"USW00014755  44.2703  -71.3033 WDFG 1948 2005\nUSW00014755  44.2703  -71.3033 WDF5 1998 2025\n"
    serve(
        monkeypatch,
        ghcn_api,
        {"ghcnd-stations": stations, "ghcnd-inventory": inventory, "by_station/USW00014755": body},
    )
    request = NoaaGhcnRequest(
        parameters=[
            ("daily", "data", "wind_direction_gust_max"),
            ("daily", "data", "wind_gust_max"),
            ("daily", "data", "wind_direction_gust_max_5sec"),
            ("daily", "data", "wind_gust_max_5sec"),
        ],
        start=_day(1958, 3, 9),
        end=_day(2002, 8, 29),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    return request.filter_by_station_id("USW00014755").values().all().df


def _ghcn_daily_gust_not_reported(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    _pin_ghcn_clock(monkeypatch)
    # by_station/CAN03031640.csv.gz of the AWS bucket (Claresholm, AB, source flag C, Environment Canada, read
    # 2026-11-18), the peak gust WSFG with its direction WDFG, in the readme's tenths of m/s and degrees. Environment
    # Canada does not report a gust below 31 km/h ("The stations do not report if less than 31 km/h", ECCC's
    # glossary), and the file writes 0 for it: 1955-01-01 has WSFG 0 beside WDFG 0, no gust and no direction (GH-3655;
    # 1,789 of the 7,940 WSFG of the station are 0, each beside a WDFG of 0, and the smallest above is 8.6 m/s, the 86
    # of 1955-04-06, which stays with its direction). The same holds at the 13 of 14 CAN stations read with a 0 in
    # WSFG; a 0 of another source is a gust of 0 (USW00013904: 11)
    body = ghcnd_by_station(
        [
            ("CAN03031640", "19550101", "WDFG", "0", "", "", "C"),
            ("CAN03031640", "19550101", "WSFG", "0", "", "", "C"),
            ("CAN03031640", "19550406", "WDFG", "250", "", "", "C"),
            ("CAN03031640", "19550406", "WSFG", "86", "", "", "C"),
        ]
    )
    stations = b"CAN03031640  50.0036 -113.6386 1009.0 AB CLARESHOLM                             71234\n"
    inventory = b"CAN03031640  50.0036 -113.6386 WDFG 1955 2026\nCAN03031640  50.0036 -113.6386 WSFG 1955 2026\n"
    serve(
        monkeypatch,
        ghcn_api,
        {"ghcnd-stations": stations, "ghcnd-inventory": inventory, "by_station/CAN03031640": body},
    )
    request = NoaaGhcnRequest(
        parameters=[("daily", "data", "wind_direction_gust_max"), ("daily", "data", "wind_gust_max")],
        start=_day(1955, 1, 1),
        end=_day(1955, 4, 6),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    return request.filter_by_station_id("CAN03031640").values().all().df


def _ghcn_daily(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    _pin_ghcn_clock(monkeypatch)
    # by_station/USS0054K01S.csv.gz of the AWS bucket (McNeil River, read 2026-11-18), AWDR with AWND beside it, in the
    # tenths of the readme: the 0 of 2023-12-20 is beside 0 and is a calm, with no direction (GH-3222); the 189 of the
    # day before is beside 0 too, and is a bearing. A 0 beside a wind that blows stays: tests/provider/noaa/ghcn. The
    # file has no row for a missing value (no -9999 in the 7 files read); the readme gives -9999 for the `.dly` only
    body = ghcnd_by_station(
        [
            ("USS0054K01S", "20231219", "AWDR", "189", "", "", "T"),
            ("USS0054K01S", "20231219", "AWND", "0", "", "", "T"),
            ("USS0054K01S", "20231220", "AWDR", "0", "", "", "T"),
            ("USS0054K01S", "20231220", "AWND", "0", "", "", "T"),
            # the readme's missing value of the `.dly` files, which the by_station files leave out as a row: none of
            # the 1.3 million values of 7 files read is one, so this row is made up (the reader maps it to null)
            ("USS0054K01S", "20231221", "AWND", "-9999", "", "", "T"),
        ]
    )
    stations = b"USS0054K01S  59.0800 -154.2800   42.7 AK MCNEIL RIVER SGS                                  \n"
    inventory = b"USS0054K01S  59.0800 -154.2800 AWDR 2019 2026\n"
    serve(
        monkeypatch,
        ghcn_api,
        {"ghcnd-stations": stations, "ghcnd-inventory": inventory, "by_station/USS0054K01S": body},
    )
    request = NoaaGhcnRequest(
        parameters=[("daily", "data", "wind_direction_mean"), ("daily", "data", "wind_speed_mean")],
        start=_day(2023, 12, 19),
        end=_day(2023, 12, 21),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    return request.filter_by_station_id("USS0054K01S").values().all().df


def _serve_meteofrance(
    monkeypatch: pytest.MonkeyPatch, resolution: str, dataset: str, title: str, rows: list[dict[str, str]]
) -> None:
    """Serve the one period file of a department, by the title of its resource, with these rows."""
    schema = list(observation_api._CLIMATE_SCHEMAS[resolution, dataset])  # noqa: SLF001
    lines = [";".join(schema)] + [";".join(row.get(column, "") for column in schema) for row in rows]
    body = gzip.compress("\n".join(lines).encode("utf8"))

    def download_file(*args: str, url: str | None = None, **_: object) -> File:
        url = url or args[0]
        listing = {"resources": [{"title": title, "url": f"https://static.data.gouv.fr/{title}.csv.gz"}]}
        return File(url=url, content=BytesIO(json.dumps(listing).encode("utf8")), status=200)

    def download_files(urls: list[str], **_: object) -> list[File]:
        return [File(url=url, content=BytesIO(body), status=200) for url in urls]

    monkeypatch.setattr(observation_api, "download_file", download_file)
    monkeypatch.setattr(observation_api, "download_files", download_files)


def _meteofrance_observation_hourly(
    monkeypatch: pytest.MonkeyPatch,
    dataset: str,
    parameters: list[str],
    *,
    drop_nulls: bool,
) -> pl.DataFrame:
    # HOR_departement_07_periode_2020-2024 of data.gouv.fr: the descriptions of the hourly dataset give N = 9 for a sky
    # that could not be seen, and the audit of GH-2720 found a wind direction of 0 beside FF = 0 (99.97 % of its zeros,
    # the rest beside a wind that blows, which stays, GH-3222) and 999 in six rows of 1965 to 1967; the rows are worded
    # by the stub, with the validation code beside each value
    hour = {"NUM_POSTE": "07005001", "QN": "1", "QDD": "1", "QFF": "1"}
    rows = [
        {**hour, "AAAAMMJJHH": "2024010100", "T": "2.1", "N": "4", "DD": "250", "FF": "3.0"},
        {**hour, "AAAAMMJJHH": "2024010101", "T": "2.0", "N": "9", "DD": "0", "FF": "0"},
        {**hour, "AAAAMMJJHH": "2024010102", "T": "1.9", "N": "5", "DD": "999", "FF": "2.0"},
        {**hour, "AAAAMMJJHH": "2024010103", "T": "1.8", "N": "5", "DD": "0", "FF": "1.0"},
    ]
    _serve_meteofrance(monkeypatch, "hourly", dataset, "HOR_departement_07_periode_2020-2024", rows)
    request = MeteoFranceObservationRequest(
        parameters=[("hourly", dataset, parameter) for parameter in parameters],
        start=_day(2024, 1, 1),
        end=_day(2024, 1, 1, 3),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    return stations_result(request, "hourly", dataset, "07005001").values().all().df


def _meteofrance_observation_daily(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # QUOT_departement_07_periode_2020-2024_RR-T-Vent: the daily DXI holds the code 0 (GH-2720), and the reader applies
    # 0 and 999 to it as to the hourly DD, so the stub adds the 999; the 400 is that of QUOT_departement_31 (31299001,
    # 2007-09-05: DXI = 400, FXI = 8.0, QDXI = 1, GH-2728), moved here; worded by the stub,
    # with the validation code beside each value. A 0 beside FXI = 0 (98.8 % of the zeros of DXI) is a calm, one beside
    # a gust that blows stays (GH-3222)
    day = {"NUM_POSTE": "07005001", "QDXI": "1", "QFXI": "1"}
    rows = [
        {**day, "AAAAMMJJ": "20240101", "TN": "-1.0", "DXI": "250", "FXI": "12.0"},
        {**day, "AAAAMMJJ": "20240102", "TN": "-0.5", "DXI": "0", "FXI": "0"},
        {**day, "AAAAMMJJ": "20240103", "TN": "0.5", "DXI": "999", "FXI": "5.0"},
        {**day, "AAAAMMJJ": "20240104", "TN": "1.5", "DXI": "400", "FXI": "8.0"},
        {**day, "AAAAMMJJ": "20240105", "TN": "2.5", "DXI": "0", "FXI": "6.0"},
    ]
    _serve_meteofrance(monkeypatch, "daily", "core", "QUOT_departement_07_periode_2020-2024_RR-T-Vent", rows)
    request = MeteoFranceObservationRequest(
        parameters=[
            ("daily", "core", "temperature_air_min_2m"),
            ("daily", "core", "wind_direction_gust_max"),
            ("daily", "core", "wind_gust_max"),
        ],
        start=_day(2024, 1, 1),
        end=_day(2024, 1, 5),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    return stations_result(request, "daily", "core", "07005001").values().all().df


def _meteofrance_observation_hourly_martinique(
    monkeypatch: pytest.MonkeyPatch,
    drop_nulls: bool = True,  # noqa: FBT001, FBT002
) -> pl.DataFrame:
    # HOR_departement_972_periode_2020-2024 of data.gouv.fr, read 2026-10-30, the rows of GROS-MORNE BOISLEZ (97212007,
    # 441 m) at 2021-05-10 12 h to 14 h FU as the file writes them: T, TN and TX of -20.0 with the validation code 9 in
    # Martinique, which lies at 14.4 to 14.9 degrees north and has no frost (GH-3135). The department 972 is the first
    # three digits of the id. RR1 0.4 of the next hour is the reading
    hour = {"NUM_POSTE": "97212007"}
    rows = [
        {**hour, "AAAAMMJJHH": "2021051012", "T": "-20.0", "QT": "9"},
        {
            **hour,
            "AAAAMMJJHH": "2021051013",
            "RR1": "0.0",
            "QRR1": "1",
            "T": "-20.0",
            "QT": "9",
            "TN": "-20.0",
            "QTN": "9",
            "HTN": "1201",
            "TX": "-20.0",
            "QTX": "9",
            "HTX": "1201",
        },
        {**hour, "AAAAMMJJHH": "2021051014", "RR1": "0.4", "QRR1": "1"},
    ]
    _serve_meteofrance(monkeypatch, "hourly", "core", "HOR_departement_972_periode_2020-2024", rows)
    request = MeteoFranceObservationRequest(
        parameters=[
            ("hourly", "core", "temperature_air_2m"),
            ("hourly", "core", "temperature_air_min_2m"),
            ("hourly", "core", "temperature_air_max_2m"),
            ("hourly", "core", "precipitation_amount"),
        ],
        start=_day(2021, 5, 10),
        end=_day(2021, 5, 11),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    return stations_result(request, "hourly", "core", "97212007").values().all().df


def _meteofrance_observation_hourly_mayotte(
    monkeypatch: pytest.MonkeyPatch,
    drop_nulls: bool = True,  # noqa: FBT001, FBT002
) -> pl.DataFrame:
    # H_985_latest-2025-2026.csv.gz of data.gouv.fr (HOR_departement_985_periode_2025-2026), the rows of VAHIBE_SAPC
    # (98511003, 222 m) at 2025-06-10 06 h to 08 h as the file writes them: at 07 h `TD` -4.5 (validation code 9) beside
    # `T` 23.8 and `U` 15 (code 9), between a `TD` of 20.0 with `U` 82 and one of 20.6 with `U` 79, in Mayotte, which
    # lies at 12.7 to 13.0 degrees south and has no frost (GH-3135, GH-3629). The humidity of the failed hygrometer is
    # null with the dew point and keeps `raw:15`
    hour = {"NUM_POSTE": "98511003"}
    rows = [
        {**hour, "AAAAMMJJHH": "2025061006", "T": "23.2", "QT": "1", "TD": "20.0", "QTD": "1", "U": "82", "QU": "1"},
        {**hour, "AAAAMMJJHH": "2025061007", "T": "23.8", "QT": "1", "TD": "-4.5", "QTD": "9", "U": "15", "QU": "9"},
        {**hour, "AAAAMMJJHH": "2025061008", "T": "24.5", "QT": "1", "TD": "20.6", "QTD": "1", "U": "79", "QU": "1"},
    ]
    _serve_meteofrance(monkeypatch, "hourly", "others", "HOR_departement_985_periode_2025-2026", rows)
    request = MeteoFranceObservationRequest(
        parameters=[
            ("hourly", "others", "temperature_dew_point_2m"),
            ("hourly", "others", "humidity_relative"),
        ],
        start=_day(2025, 6, 10),
        end=_day(2025, 6, 11),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    return stations_result(request, "hourly", "others", "98511003", elevation=222.0).values().all().df


def _meteofrance_observation_daily_guadeloupe(
    monkeypatch: pytest.MonkeyPatch,
    drop_nulls: bool = True,  # noqa: FBT001, FBT002
) -> pl.DataFrame:
    # QUOT_departement_971_periode_1950-2024_RR-T-Vent of data.gouv.fr, read 2026-10-30, the rows of ST-MARTIN
    # GRAND-CASE
    # (97127004, 5 m, 18.1 degrees north) at 2008-11-26, 27 and 29 as the file writes them: the daily mean of -10.9
    # with the validation code 9 after 25.4 of the 27th, in Guadeloupe (971), which has no frost (GH-3135). The
    # same file holds TNSOL -40.0 and TN50 -39.5 at two other stations, which the library does not offer
    day = {"NUM_POSTE": "97127004"}
    rows = [
        {**day, "AAAAMMJJ": "20081126", "TM": "25.6", "QTM": "1"},
        {**day, "AAAAMMJJ": "20081127", "TM": "25.4", "QTM": "1"},
        {**day, "AAAAMMJJ": "20081129", "TM": "-10.9", "QTM": "9"},
    ]
    _serve_meteofrance(monkeypatch, "daily", "core", "QUOT_departement_971_periode_1950-2024_RR-T-Vent", rows)
    request = MeteoFranceObservationRequest(
        parameters=[("daily", "core", "temperature_air_mean_2m")],
        start=_day(2008, 11, 26),
        end=_day(2008, 11, 30),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    return stations_result(request, "daily", "core", "97127004").values().all().df


def _meteofrance_observation_hourly_core(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    return _meteofrance_observation_hourly(
        monkeypatch,
        "core",
        ["temperature_air_2m", "wind_direction_mean_last_10min", "wind_speed_mean_last_10min"],
        drop_nulls=drop_nulls,
    )


def _meteofrance_observation_hourly_others(
    monkeypatch: pytest.MonkeyPatch,
    drop_nulls: bool = True,  # noqa: FBT001, FBT002
) -> pl.DataFrame:
    return _meteofrance_observation_hourly(monkeypatch, "others", ["cloud_cover_total"], drop_nulls=drop_nulls)


def _meteofrance_observation_hourly_irma(
    monkeypatch: pytest.MonkeyPatch,
    drop_nulls: bool = True,  # noqa: FBT001, FBT002
) -> pl.DataFrame:
    # HOR_departement_971 of data.gouv.fr (St-Barthelemy, 97123005, 3 m, where the standard atmosphere expects 1012.9
    # hPa): the `PSTAT` of Hurricane Irma on 2017-09-06 as the file writes them, all with the validation code 1: 990.9,
    # 977.1, 936.0 and 917.4 hPa at 03 h to 06 h and 960.4 at 07 h of the file's `AAAAMMJJHH` (the FU hours of the
    # department 971, 4 h behind UTC: 07 h to 11 h UTC), the eye 95.5 hPa below the standard atmosphere
    # (GH-3670, GH-3681). The elevation check keeps them: it allows a pressure down to the 870 hPa of Typhoon Tip at sea
    # level (143 hPa below). The last row is worded by the stub, the one-digit slip of Berlin-Tempelhof (1093.3 hPa,
    # GH-3627), which no hurricane reads and which lies 80 hPa above the standard atmosphere at 3 m. The files read on
    # 2026-11-01 hold no such reading (14.6 million `PSTAT`)
    hour = {"NUM_POSTE": "97123005", "QPSTAT": "1"}
    rows = [
        {**hour, "AAAAMMJJHH": "2017090603", "PSTAT": "990.9"},
        {**hour, "AAAAMMJJHH": "2017090604", "PSTAT": "977.1"},
        {**hour, "AAAAMMJJHH": "2017090605", "PSTAT": "936.0"},
        {**hour, "AAAAMMJJHH": "2017090606", "PSTAT": "917.4"},
        {**hour, "AAAAMMJJHH": "2017090607", "PSTAT": "960.4"},
        {**hour, "AAAAMMJJHH": "2017090608", "PSTAT": "1093.3"},
    ]
    _serve_meteofrance(monkeypatch, "hourly", "others", "HOR_departement_971_periode_2010-2019", rows)
    request = MeteoFranceObservationRequest(
        parameters=[("hourly", "others", "pressure_air_site")],
        start=_day(2017, 9, 6),
        end=_day(2017, 9, 7),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    return stations_result(request, "hourly", "others", "97123005", elevation=3.0).values().all().df


def _meteofrance_synop(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # synop_2024.csv.gz: ABBEVILLE 2024-01-01T18:00Z has rr6=-0.1 beside rr1=0.0, CHASSIRON 2024-01-03T06:00Z has n=101;
    # a calm is dd=0 beside ff=0 (3495 rows, all with ff=0) and north is dd=360 (3230 rows), as the WMO table has it;
    # the 400 is the file of 1996's own (14 rows, DUMONT D'URVILLE and EUROPA, dd=400 beside ff=1 or 2, GH-2873), here
    # moved to 07005 at 2024-01-01T23:00Z; tn12/tx12 are the 12 hour extremes of PARIS-MONTSOURIS (07156) at
    # 2026-10-27T06:00Z and 18:00Z in synop_2026.csv.gz, moved to 07005 and to 2024-01-02 (read 2026-10-28). The file
    # has no code for a missing reading: it is an empty field, which is what the reader nulls, and the 3-hourly steps
    # between the two (here 12:00Z) leave both columns empty. The documentation (Descriptif technique, 2026-04-20)
    # states no sentinel for them, and in the 2026 file they run from 242.65 to 316.75 K and 237.35 to 308.25 K
    schema = list(synop_api._SYNOP_CSV_SCHEMA)  # noqa: SLF001
    rows = [
        {
            "geo_id_wmo": "07005",
            "validity_time": "2024-01-01T18:00:00Z",
            "rr1": "0.0",
            "rr6": "-0.1",
            "n": "90",
            "dd": "0",
            "ff": "0",
        },
        {
            "geo_id_wmo": "07005",
            "validity_time": "2024-01-01T21:00:00Z",
            "rr1": "0.4",
            "rr6": "1.2",
            "n": "101",
            "dd": "360",
            "ff": "2",
        },
        {
            "geo_id_wmo": "07005",
            "validity_time": "2024-01-01T23:00:00Z",
            "dd": "400",
            "ff": "1",
        },
        # a 0 beside an `ff` of 1 to 8 m/s, as 32 rows of the 1996 file write it, stays (GH-3222); moved here
        {
            "geo_id_wmo": "07005",
            "validity_time": "2024-01-02T00:00:00Z",
            "dd": "0",
            "ff": "2",
        },
        # CAYENNE-MATOURY (81405) at 2026-07-01T00:00Z in synop_2026.csv.gz writes the maximum of the daytime into tn12
        # too: tx12 and tn12 303.75 K (30.6 C) beside t 298.55 K (25.4 C); moved here (GH-3540)
        {
            "geo_id_wmo": "07005",
            "validity_time": "2024-01-01T00:00:00Z",
            "t": "298.55",
            "tn12": "303.75",
            "tx12": "303.75",
        },
        {"geo_id_wmo": "07005", "validity_time": "2024-01-02T06:00:00Z", "tn12": "285.75", "tx12": "287.85"},
        {"geo_id_wmo": "07005", "validity_time": "2024-01-02T12:00:00Z", "t": "288.55"},
        {"geo_id_wmo": "07005", "validity_time": "2024-01-02T18:00:00Z", "tn12": "285.75", "tx12": "289.35"},
    ]
    lines = [";".join(schema)] + [";".join(row.get(column, "") for column in schema) for row in rows]
    serve(monkeypatch, synop_api, {"/data/OBS/SYNOP/synop_2024.csv.gz": gzip.compress("\n".join(lines).encode("utf8"))})
    request = MeteoFranceSynopRequest(
        parameters=[
            ("subdaily", "data", "precipitation_amount_last_1h"),
            ("subdaily", "data", "precipitation_amount_last_6h"),
            ("subdaily", "data", "cloud_cover_total"),
            ("subdaily", "data", "wind_direction_mean_last_10min"),
            ("subdaily", "data", "wind_speed_mean_last_10min"),
            ("subdaily", "data", "temperature_air_max_2m_last_12h"),
            ("subdaily", "data", "temperature_air_min_2m_last_12h"),
        ],
        start=_day(2024, 1, 1),
        end=_day(2024, 1, 3),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    return stations_result(request, "subdaily", "data", "07005").values().all().df


def _meteofrance_synop_impossible(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # rows of TROMELIN (61976, 7 m, 15.9 degrees south, one of the Iles Eparses, which have no frost, GH-3135) in
    # synop_2000.csv.gz, read 2026-10-30, as the file writes them (the columns the stub asks for and those beside
    # them): at 2000-03-20T09:00Z `t` 343.55 K (70.4 C) beside a `td` of 297.04 K; at 2000-06-01T18:00Z `t` 248.35 K
    # (-24.8 C) beside a `td` of 294.65 K and a `tx12` of 301.45 K; at 2000-07-06T00:00Z and 03:00Z a `td` of 252.05 and
    # 251.65 K beside an `u` of 4 % and `t` 296.75 K, and at 03:00Z an `rr1` of 800.0 mm, with the rows around them.
    # The `u` of 4 % is the failed hygrometer's, null with the `td` (GH-3629), the 76 to 87 % around it stay.
    # The file of 2000 holds 4 `t` above 60 C and 2 below 0 C, 4 `td` below 0 C and this `rr1` at TROMELIN. The 31
    # rows of `pres` (10,860 to 42,060 Pa) of the files of 1996, 2000, 2005, 2010 and 2015 are at other stations, and
    # the unit test of the synop reader serves them (GH-3135)
    schema = list(synop_api._SYNOP_CSV_SCHEMA)  # noqa: SLF001
    station = {"geo_id_wmo": "61976"}
    rows = [
        {
            **station,
            "validity_time": "2000-03-20T09:00:00Z",
            "pmer": "101210.0",
            "dd": "110",
            "ff": "8",
            "t": "343.55",
            "td": "297.04",
            "rr3": "0.0",
        },
        {
            **station,
            "validity_time": "2000-06-01T15:00:00Z",
            "pmer": "101690.0",
            "dd": "140",
            "ff": "7",
            "t": "298.54",
            "td": "294.04",
            "u": "76",
            "rr3": "0.0",
        },
        {
            **station,
            "validity_time": "2000-06-01T18:00:00Z",
            "pmer": "101820.0",
            "dd": "140",
            "ff": "8",
            "t": "248.35",
            "td": "294.65",
            "tx12": "301.45",
            "rr12": "0.0",
        },
        {
            **station,
            "validity_time": "2000-06-01T21:00:00Z",
            "dd": "140",
            "ff": "7",
            "t": "297.85",
            "td": "295.54",
            "u": "87",
            "pres": "101580",
        },
        {
            **station,
            "validity_time": "2000-07-05T21:00:00Z",
            "pmer": "101660.0",
            "dd": "80",
            "ff": "6",
            "t": "296.95",
            "td": "294.65",
            "u": "87",
            "rr3": "0.0",
        },
        {
            **station,
            "validity_time": "2000-07-06T00:00:00Z",
            "dd": "80",
            "ff": "6",
            "t": "296.75",
            "td": "252.05",
            "u": "4",
            "rr6": "0.0",
        },
        {
            **station,
            "validity_time": "2000-07-06T03:00:00Z",
            "pmer": "101630.0",
            "dd": "70",
            "ff": "5",
            "t": "296.75",
            "td": "251.65",
            "u": "4",
            "rr1": "800.0",
        },
        {
            **station,
            "validity_time": "2000-07-06T06:00:00Z",
            "pmer": "101740.0",
            "dd": "70",
            "ff": "7",
            "t": "298.85",
            "td": "294.75",
            "u": "78",
            "tn12": "296.45",
            "rr24": "0.0",
        },
    ]
    lines = [";".join(schema)] + [";".join(row.get(column, "") for column in schema) for row in rows]
    serve(monkeypatch, synop_api, {"/data/OBS/SYNOP/synop_2000.csv.gz": gzip.compress("\n".join(lines).encode("utf8"))})
    request = MeteoFranceSynopRequest(
        parameters=[
            ("subdaily", "data", "temperature_air_2m"),
            ("subdaily", "data", "temperature_dew_point_2m"),
            ("subdaily", "data", "humidity_relative"),
            ("subdaily", "data", "precipitation_amount_last_1h"),
        ],
        start=_day(2000, 1, 1),
        end=_day(2000, 12, 31),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    return stations_result(request, "subdaily", "data", "61976").values().all().df


def _meteofrance_synop_pressure_off_the_elevation(
    monkeypatch: pytest.MonkeyPatch,
    drop_nulls: bool = True,  # noqa: FBT001, FBT002
) -> pl.DataFrame:
    # rows of TROMELIN (61976, 7 m, where the standard atmosphere expects 1012.4 hPa) in synop_2000.csv.gz, read
    # 2026-10-31, as the file writes them: at 2000-07-17T21:00Z `pres` 109730 Pa (1097.3 hPa, inside the bounds of the
    # world) beside a `pmer` of 101880 and `t` 295.85 K, and at 18:00Z a `pmer` of 101890 with no `pres`. The file holds
    # 43 `pres` more than 7,500 Pa from the pressure of their station's elevation in 2000, 20 of them inside the bounds
    # of the world (GH-3627)
    schema = list(synop_api._SYNOP_CSV_SCHEMA)  # noqa: SLF001
    station = {"geo_id_wmo": "61976"}
    rows = [
        {**station, "validity_time": "2000-07-17T18:00:00Z", "pmer": "101890.0", "t": "295.75"},
        {**station, "validity_time": "2000-07-17T21:00:00Z", "pres": "109730", "pmer": "101880.0", "t": "295.85"},
    ]
    lines = [";".join(schema)] + [";".join(row.get(column, "") for column in schema) for row in rows]
    serve(monkeypatch, synop_api, {"/data/OBS/SYNOP/synop_2000.csv.gz": gzip.compress("\n".join(lines).encode("utf8"))})
    request = MeteoFranceSynopRequest(
        parameters=[
            ("subdaily", "data", "pressure_air_site"),
            ("subdaily", "data", "pressure_air_sea_level"),
        ],
        start=_day(2000, 7, 17),
        end=_day(2000, 7, 18),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    return stations_result(request, "subdaily", "data", "61976", elevation=7.0).values().all().df


def _meteofrance_synop_guyane(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # synop_2025.csv.gz, read 2026-10-30, the rows of MARIPASOULA (81415, 106 m, 3.6 degrees north in Guyane, which has
    # no frost, GH-3135) as the file writes them: at 2025-02-12T00:00Z `td` 255.65 K (-17.5 C) beside `t` 297.95 K and
    # an `u` of 5 %, and at 2025-12-14T00:00Z `tn24` 272.95 K (-0.2 C) beside `t` 297.65 K and `tx24` 302.25 K. The
    # file holds 8 rows of that `tn24` and 12 of `td` below 0 C for this station in 2025, and 7 of 81401 in 2022. The
    # `u` of 5 % beside that `td` is the failed hygrometer's too, and is null with it (GH-3629)
    schema = list(synop_api._SYNOP_CSV_SCHEMA)  # noqa: SLF001
    rows = [
        {
            "geo_id_wmo": "81415",
            "validity_time": "2025-02-12T00:00:00Z",
            "pmer": "101090.0",
            "dd": "360",
            "ff": "0",
            "t": "297.95",
            "td": "255.65",
            "u": "5",
            "pres": "99860",
            "tn24": "295.45",
            "tx24": "304.55",
        },
        {
            "geo_id_wmo": "81415",
            "validity_time": "2025-12-14T00:00:00Z",
            "dd": "70",
            "ff": "1.8",
            "t": "297.65",
            "pres": "99900",
            "tn24": "272.95",
            "tx24": "302.25",
        },
    ]
    lines = [";".join(schema)] + [";".join(row.get(column, "") for column in schema) for row in rows]
    serve(monkeypatch, synop_api, {"/data/OBS/SYNOP/synop_2025.csv.gz": gzip.compress("\n".join(lines).encode("utf8"))})
    request = MeteoFranceSynopRequest(
        parameters=[
            ("subdaily", "data", "temperature_air_2m"),
            ("subdaily", "data", "temperature_dew_point_2m"),
            ("subdaily", "data", "temperature_air_min_2m_last_24h"),
            ("subdaily", "data", "temperature_air_max_2m_last_24h"),
            ("subdaily", "data", "humidity_relative"),
        ],
        start=_day(2025, 1, 1),
        end=_day(2025, 12, 31),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    return stations_result(request, "subdaily", "data", "81415").values().all().df


def _dwd_derived_radiation(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # stundenwerte_duett_FG_18001_akt.zip (the 2025-04-09 to 2026-10-10 release, read 2026-10-12): the hours
    # without a reading write `-999` in both columns, e.g. 2025-04-17 18:00 `18001;2025041718;  500; -999;-999;eor`
    product = (
        "STATIONS_ID;MESS_DATUM;QN_952;FG_DUETT;FG_UN_DUETT;eor\n"
        "      18001;2025040900;  500;  103;   10;eor\n"
        "      18001;2025040901;  500; -999;-999;eor\n"
        # the derived datasets add -9999 to the -999 of the descriptions
        "      18001;2025040902;  500;-9999;-9999;eor\n"
    )
    monkeypatch.setattr(
        dwd_derived_api,
        "create_file_list_for_climate_derived",
        lambda *args, **kwargs: pl.Series(["https://example.invalid/produkt.zip"]),  # noqa: ARG005
    )
    monkeypatch.setattr(
        dwd_derived_api,
        "download_climate_derived_data",
        lambda *args, **kwargs: [  # noqa: ARG005
            File(url="https://example.invalid/produkt.txt", content=BytesIO(product.encode("latin-1")), status=200)
        ],
    )
    request = DwdDerivedRequest(
        parameters=[("hourly", "radiation_global")],
        periods={Period.RECENT},
        start=_day(2025, 4, 9),
        end=_day(2025, 4, 9, 23),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    return stations_result(request, "hourly", "radiation_global", "18001").values().all().df


_KML = "http://www.opengis.net/kml/2.2"
_DWD_KML = "https://opendata.dwd.de/weather/lib/pointforecast_dwd_extension_V1_0.xsd"


def _forecast_kml(station_id: str, elements: dict[str, str]) -> bytes:
    """Build the document `KMLReader.fetch` hands back: three hours of a run and one station's elements.

    Each element is the text of its `dwd:value`: the values separated by blanks, `-` for one the run does not have.
    """
    steps = "".join(f"<dwd:TimeStep>2026-10-10T{hour}:00:00.000Z</dwd:TimeStep>" for hour in (10, 11, 12))
    forecasts = "".join(
        f'<dwd:Forecast dwd:elementName="{name}"><dwd:value>{values}</dwd:value></dwd:Forecast>'
        for name, values in elements.items()
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<kml:kml xmlns:kml="{_KML}" xmlns:dwd="{_DWD_KML}"><kml:Document>'
        "<kml:ExtendedData><dwd:ProductDefinition><dwd:Issuer>DWD</dwd:Issuer><dwd:ProductID>MOSMIX</dwd:ProductID>"
        "<dwd:GeneratingProcess>L</dwd:GeneratingProcess><dwd:IssueTime>2026-10-10T09:00:00.000Z</dwd:IssueTime>"
        f"<dwd:ForecastTimeSteps>{steps}</dwd:ForecastTimeSteps></dwd:ProductDefinition></kml:ExtendedData>"
        f"<kml:Placemark><kml:name>{station_id}</kml:name><kml:ExtendedData>{forecasts}</kml:ExtendedData>"
        "</kml:Placemark></kml:Document></kml:kml>"
    ).encode()


def dwd_mosmix_values(
    monkeypatch: pytest.MonkeyPatch,
    elements: dict[str, str],
    parameters: list[tuple[str, str, str]],
    options: Options | None = None,
) -> pl.DataFrame:
    """Give the values of station 01001 from a MOSMIX run that holds the given elements, as a caller gets them."""
    kml = _forecast_kml("01001", elements)
    monkeypatch.setattr(
        dwd_mosmix_api.DwdMosmixValues,
        "get_url_for_date",
        lambda *args, **kwargs: "https://example.invalid/MOSMIX_S_2026101009_240.kmz",  # noqa: ARG005
    )
    monkeypatch.setattr(dwd_mosmix_api.KMLReader, "fetch", lambda _self, _url: BytesIO(kml))
    request = DwdMosmixRequest(
        parameters=parameters,
        settings=_settings(),
        options=options or _options(drop_nulls=True),
    )
    return stations_result(request, "hourly", parameters[0][1], "01001").values().all().df


def _dwd_mosmix(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # the file writes `-` for a value the run does not have, in the blank-separated list of an element; the
    # temperature is in Kelvin, and the second hour of it and the third of the dew point are missing
    return dwd_mosmix_values(
        monkeypatch,
        {"TTT": "275.15 - 276.15", "Td": "273.15 274.15 -"},
        [("hourly", "small", "ttt"), ("hourly", "small", "td")],
        options=_options(drop_nulls),
    )


def _dwd_mosmix_snow(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # MOSMIX-SNOW writes the depths in m and `-` where an element has no value at a step (the new snow and the snow
    # depth are given at the 3-hourly steps, the first hour has none): the file has no numeric sentinel. The
    # depth of 0.46 m is 46 cm, the new snow of 0.03 m 3 cm. The last of a melting snow is written a little below
    # 0 (`SnCv` -0.02 m in 20 of 11,760 values of the 49 runs of 2026-11-15 to -17, at Z901 and Z934): the core sets it
    # to 0.0 and keeps the number as `raw:` (GH-4182)
    return dwd_mosmix_values(
        monkeypatch,
        {"SnCv": "- 0.46 -0.02", "Sa3": "- 0.03 0.00", "Sad10": "- 15.00 -"},
        [("hourly", "snow", "sncv"), ("hourly", "snow", "sa3"), ("hourly", "snow", "sad10")],
        options=_options(drop_nulls),
    )


def dwd_dmo_values(
    monkeypatch: pytest.MonkeyPatch,
    elements: dict[str, str],
    parameters: list[tuple[str, str, str]],
    lead_time: str = "short",
    options: Options | None = None,
) -> pl.DataFrame:
    """Give the values of station 01001 from a DMO run that holds the given elements, as a caller gets them."""
    kml = _forecast_kml("01001", elements)
    monkeypatch.setattr(
        dwd_dmo_api.DwdDmoValues,
        "get_url_for_date",
        lambda *args, **kwargs: "https://example.invalid/ptp_gdmog_01001_078_1_100000.kmz",  # noqa: ARG005
    )
    monkeypatch.setattr(dwd_dmo_api.KMLReader, "fetch", lambda _self, _url: BytesIO(kml))
    request = DwdDmoRequest(
        parameters=parameters,
        lead_time=lead_time,
        settings=_settings(),
        options=options or _options(drop_nulls=True),
    )
    return stations_result(request, "hourly", "icon", "01001").values().all().df


def _dwd_dmo(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # the same KML as MOSMIX's, with the same `-`, and an hour's precipitation of -0.02 mm and a night's radiation of
    # -0.16 J/cm2, which are 0.0 (GH-3263)
    return dwd_dmo_values(
        monkeypatch,
        {
            "TTT": "275.15 - 276.15",
            "Td": "273.15 274.15 -",
            "RR1": "-0.02 0.40 -",
            "Rad1h": "-0.16 0.00 142.09",
        },
        [
            ("hourly", "icon", "ttt"),
            ("hourly", "icon", "td"),
            ("hourly", "icon", "rr1"),
            ("hourly", "icon", "rad1h"),
        ],
        options=_options(drop_nulls),
    )


def _dwd_poi(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # a station file as DWD serves it (10147-BEOB.csv): English names, units and German descriptions, then the
    # reports, newest first, `,` for a decimal and `---` for a report without the value
    wind = "mean_wind_direction_during_last_10 min_at_10_meters_above_ground"
    speed = "mean_wind_speed_during last_10_min_at_10_meters_above_ground"
    temperature = "dry_bulb_temperature_at_2_meter_above_ground"
    csv = (
        f"surface observations;Parameter description;cloud_cover_total;{temperature};{wind};{speed}\n"
        "10147;Unit;%;Grad C;Grad;km/h\n"
        "Datum;Uhrzeit (UTC);Wolkenbedeckung;Temperatur (2m);Windrichtung;Windgeschwindigkeit\n"
        "10.10.26;20:00;100;15,3;360;11\n"
        "10.10.26;19:00;---;15,4;250;7\n"
        # a percent that reads 113 (9 oktas x 12.5, sky obscured) or 126 (03953, 13367, 2026-10-12)
        "10.10.26;18:00;113;15,5;250;9\n"
        # the direction is 0 beside a speed of 0, a calm, and 360 is north (GH-2794)
        "10.10.26;17:00;126;15,6;0;0\n"
        # a 0 beside a wind that blows (346 of 747 zeros, 184 of them at 4 km/h) stays (GH-3222)
        "10.10.26;16:00;100;15,7;0;4\n"
    ).encode("latin-1")
    serve(monkeypatch, dwd_poi_api, {"10147-BEOB.csv": csv})
    request = DwdPoiRequest(parameters=[("hourly", "data")], settings=_settings(), options=_options(drop_nulls))
    return stations_result(request, "hourly", "data", "10147").values().all().df


def _dwd_pollen(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # s31fg.json as DWD serves it (read 2026-11-17): the level of each pollen type of a region for today, tomorrow and
    # the day after, one of the seven steps of the legend (`0`, `0-1`, `1`, `1-2`, `2`, `2-3`, `3`). The description
    # (`Beschreibung_pollen_s31fg.pdf`) says "Fehlende Werte werden mit einer -1 gekennzeichnet", and the file read has
    # none, so the day of the birch with the -1 is worded by the stub: the reader takes it for none and keeps what the
    # file wrote as `raw:`
    days = {"today": "-1", "tomorrow": "1-2", "dayafter_to": "3"}
    body = json.dumps(
        {
            "last_update": "2026-11-17 11:00 Uhr",
            "next_update": "2026-11-18 11:00 Uhr",
            "name": "Pollenflug-Gefahrenindex fuer Deutschland ausgegeben vom Deutschen Wetterdienst",
            "sender": "Deutscher Wetterdienst - Medizin-Meteorologie",
            "legend": {"id1": "0", "id1_desc": "keine Belastung", "id7": "3", "id7_desc": "hohe Belastung"},
            "content": [
                {
                    "region_id": 120,
                    "partregion_id": 124,
                    "region_name": "Bayern",
                    "partregion_name": "Mainfranken",
                    "Pollen": {name: days if name == "Birke" else dict.fromkeys(days, "0") for name in POLLEN_TYPES},
                }
            ],
        }
    ).encode()
    serve(monkeypatch, dwd_pollen_api, {"s31fg.json": body})
    request = DwdPollenRequest(parameters=[("daily", "data")], settings=_settings(), options=_options(drop_nulls))
    return request.filter_by_station_id(["124"]).values().all().df


def _dwd_swsmos(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # a run file as DWD serves it (swsmos_LATEST_opendata.csv.bz2, read 2026-10-12): the header, the run's own
    # timestamp, then the rows. The file read had no cell that is no number, in any of its 12 columns, so the text
    # of the second row is worded by the stub: the reader takes a text that is no number for none
    raw = (
        b"ID;Lat;Lon;YYYYMMDDHHmm;TL;TS\n"
        b"202610120500\n"
        b"A006;54.889156;8.908735;202610120600;6.2;4.4\n"
        b"A006;54.889156;8.908735;202610120700;---;5.1\n"
    )
    run = dwd_swsmos_api._read_run_csv(bz2.compress(raw), "https://opendata.dwd.de/swsmos/run.csv.bz2")  # noqa: SLF001
    monkeypatch.setattr(dwd_swsmos_api.DwdSwsmosValues, "_run_frame", lambda _self, _settings: run)
    request = DwdSwsmosRequest(parameters=[("hourly", "data")], settings=_settings(), options=_options(drop_nulls))
    return stations_result(request, "hourly", "data", "A006").values().all().df


def _dwd_uvi(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # uvi.json as DWD serves it (read 2026-11-17): the city and the highest UV index of today, tomorrow and the day
    # after, as whole numbers. `Beschreibung_uvi.pdf` describes no marker for a day without a forecast, and the file
    # read has none, so the text of the first day and the null of the second are worded by the stub: the reader takes a
    # text that is no number for none and keeps what the file wrote as `raw:`
    body = json.dumps(
        {
            "last_update": "2026-11-17T07:30:00",
            "next_update": "2026-11-18T07:30:00",
            "name": "UV-Gefahrenindex",
            "sender": "Deutscher Wetterdienst - Medizin-Meteorologie",
            "forecast_day": "2026-11-17",
            "content": [{"city": "Zugspitze", "forecast": {"today": "---", "tomorrow": None, "dayafter_to": 1}}],
        }
    ).encode()
    serve(monkeypatch, dwd_uvi_api, {"uvi.json": body})
    request = DwdUviRequest(parameters=[("daily", "data")], settings=_settings(), options=_options(drop_nulls))
    return stations_result(request, "daily", "data", "zugspitze").values().all().df


def _eccc_daily(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # climate-daily as api.weather.gc.ca answers for ALERT (STN_ID=1731, read 2026-10-12): a day below the 31 km/h the
    # stations report from has 0 for the speed and 0 for the direction, no flag (1975-07-01, 1975-07-02), where the
    # bulk CSV of the day writes "<31"; 1975-07-06 is a gust of 60 km/h from 200 degrees (the direction is in tens of
    # degrees). The direction of 0 beside a gust of 42 km/h is that of ST CATHARINES A on 1974-11-26, moved here: it
    # stays, as a 0 beside a wind that blows does (GH-3222)
    rows = [
        {"LOCAL_DATE": "1975-07-01 00:00:00", "MAX_TEMPERATURE": 5, "SPEED_MAX_GUST": 0, "DIRECTION_MAX_GUST": 0},
        {"LOCAL_DATE": "1975-07-02 00:00:00", "MAX_TEMPERATURE": 6.7, "SPEED_MAX_GUST": 0, "DIRECTION_MAX_GUST": 0},
        {"LOCAL_DATE": "1975-07-03 00:00:00", "MAX_TEMPERATURE": 8.2, "SPEED_MAX_GUST": 42, "DIRECTION_MAX_GUST": 0},
        {"LOCAL_DATE": "1975-07-06 00:00:00", "MAX_TEMPERATURE": 11.1, "SPEED_MAX_GUST": 60, "DIRECTION_MAX_GUST": 20},
    ]
    body = json.dumps({"features": [{"type": "Feature", "properties": row} for row in rows]}).encode()
    serve(monkeypatch, eccc_api, {"climate-daily": body})
    request = EcccObservationRequest(
        parameters=[("daily", "data")],
        start=_day(1975, 7, 1),
        end=_day(1975, 7, 6),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    return stations_result(request, "daily", "data", "1731").values().all().df


def _eccc_hourly(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # climate-hourly as api.weather.gc.ca answers for Toronto Intl A (STN_ID=51459, read 2026-10-12): the direction is
    # in tens of degrees, 31 at 2019-01-01 08:00Z, and 0 beside a speed of 0 at 2019-01-08 22:00Z, which the glossary
    # words "A value of zero (0) denotes a calm wind" (GH-2794)
    rows = [
        {"UTC_DATE": "2019-01-01T08:00:00", "WIND_DIRECTION": 31, "WIND_SPEED": 29},
        {"UTC_DATE": "2019-01-08T22:00:00", "WIND_DIRECTION": 0, "WIND_SPEED": 0},
    ]
    body = json.dumps({"features": [{"type": "Feature", "properties": row} for row in rows]}).encode()
    serve(monkeypatch, eccc_api, {"climate-hourly": body})
    request = EcccObservationRequest(
        parameters=[("hourly", "data", "wind_direction_mean_last_2min"), ("hourly", "data", "wind_speed")],
        start=_day(2019, 1, 1),
        end=_day(2019, 1, 9),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    return stations_result(request, "hourly", "data", "51459").values().all().df


def _aemet_daily(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # worded by the stub, as the API needs a key: the daily endpoint writes its numbers as text with a decimal
    # comma, the wind direction in tens of degrees with 99 for "calm/variable" (the reader's own comment), and `Ip`
    # (inapreciable) for a precipitation below what the gauge reads, a trace, which is 0.0 with its text beside it
    # Read live on 2026-10-19 with a key (GH-3135): the daily records of Madrid Retiro, A Coruña, Málaga airport and
    # Palma in 2024 (1,646 rows) hold `Ip` as the only text of `prec` (43), `dir` 1 to 36 with 99 in 152 rows and no 0,
    # no value outside the physical range, and the hours as `Varias` (several) in the `hora*` fields, which are not
    # read; the hourly observation feed of 9,759 reports writes a calm as a `dv` of 0 (see `_aemet_hourly`), and has a
    # 37.7 degC at 04 UTC at Palencia (hr 76 %), one station's fault, not a sentinel
    # The unit text of `dir` in the `metadatos` of the answer (read 2026-11-23, GH-4321) words both codes: "decenas de
    # grado (99 = dirección variable)(88 = sin dato)", so an 88 is "sin dato", no data, and no 880 degrees
    records = [
        {"fecha": "2024-01-01", "tmed": "5,3", "prec": "0,0", "dir": "23", "velmedia": "3,1"},
        {"fecha": "2024-01-02", "tmed": "6,0", "prec": "Ip", "dir": "99", "velmedia": "2,0"},
        {"fecha": "2024-01-03", "tmed": "4,1", "prec": "0,0", "dir": "88", "velmedia": "1,0"},
    ]
    payload = json.dumps(records).encode("latin-1")
    monkeypatch.setattr(aemet_api, "_fetch_datos", lambda *args, **kwargs: payload)  # noqa: ARG005
    request = AemetObservationRequest(
        parameters=[("daily", "data")],
        start=_day(2024, 1, 1),
        end=_day(2024, 1, 3),
        settings=_settings(auth={"aemet": "stub"}),
        options=_options(drop_nulls),
    )
    return stations_result(request, "daily", "data", "3195").values().all().df


def _aemet_hourly(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # the observation feed of 2026-10-19 (GH-3135), as numbers: the mean wind direction `dv` is 0 in 112 of its 114
    # zeros beside a mean speed `vv` of 0, a calm, where the north is 360 (50 of them); the other two zeros have a speed
    # of 2.8 and 5.7 m/s and stay
    records = [
        {"fint": "2026-10-10T12:00:00+0000", "ta": 14.2, "dv": 250.0, "vv": 3.1},
        {"fint": "2026-10-10T13:00:00+0000", "ta": 14.0, "dv": 0.0, "vv": 0.0},
        {"fint": "2026-10-10T14:00:00+0000", "ta": 13.8, "dv": 360.0, "vv": 2.0},
    ]
    payload = json.dumps(records).encode("latin-1")
    monkeypatch.setattr(aemet_api, "_fetch_datos", lambda *args, **kwargs: payload)  # noqa: ARG005
    request = AemetObservationRequest(
        parameters=[
            ("hourly", "data", "wind_direction_mean_last_10min"),
            ("hourly", "data", "wind_speed_mean_last_10min"),
        ],
        start=_day(2026, 10, 10, 12),
        end=_day(2026, 10, 10, 14),
        settings=_settings(auth={"aemet": "stub"}),
        options=_options(drop_nulls),
    )
    return stations_result(request, "hourly", "data", "3195").values().all().df


def _metoffice_daily_rain(
    monkeypatch: pytest.MonkeyPatch,
    drop_nulls: bool = True,  # noqa: FBT001, FBT002
    flag: str = "2576",
) -> pl.DataFrame:
    # the archive needs a CEDA login, so this is worded after what the reader takes for the files: BADC-CSV, a table
    # between a bare `data` and an `end data` line, and `NA` for a value (and its flag) a report does not have
    def badc(columns: str, rows: str) -> bytes:
        return f"Conventions,G,BADC-CSV,1\ndata\n{columns}\n{rows}end data\n".encode()

    stations = badc(
        "src_id,station_name,station_file_name,historic_county,authority,"
        "station_latitude,station_longitude,station_elevation,first_year,last_year",
        "00001,FOULA,foula,shetland,Met Office,60.154,-2.074,22,1989,2003\n",
    )
    values = badc(
        "ob_date,ob_day_cnt,prcp_amt,prcp_amt_q",
        f"2000-01-01 00:00:00,1,3.7,{flag}\n2000-01-02 00:00:00,1,NA,NA\n",
    )

    def download(_self: object, url: str, *_args: object, **_kwargs: object) -> bytes | None:
        if "station-metadata" in url:
            return stations
        return values if "qcv-1" in url else None

    monkeypatch.setattr(metoffice_api.MetOfficeObservationValues, "_token", lambda _self, _settings: "token")
    monkeypatch.setattr(metoffice_api.MetOfficeObservationValues, "_download", download)
    monkeypatch.setenv("WD_AUTH__CEDA", "ceda-user:ceda-pass")
    monkeypatch.setattr(metoffice_api, "latest_release_version", lambda *_args, **_kwargs: "202507")
    request = MetOfficeObservationRequest(
        parameters=[("daily", "rain")],
        start=_day(2000, 1, 1),
        end=_day(2000, 1, 2),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    return stations_result(request, "daily", "rain", "00001").values().all().df


def _metoffice_daily_rain_suspect(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # the `MESQL` 02100: the status (S, the third digit from the right) is 1, "Observed and suspect (i.e. has failed the
    # latest QC check), or there are strong grounds for suspecting the accuracy of the observation"
    # (dap.ceda.ac.uk/badc/ukmo-midas/metadata/doc/QC_J_flags.html, read 2026-11-02); the file writes it as `2100`. The
    # archive needs a CEDA login, which was not used: the row is worded after the documentation (GH-3745)
    return _metoffice_daily_rain(monkeypatch, drop_nulls, flag="2100")


def _metoffice_hourly_weather(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # worded after the files of the 25 station-years of 2022 read from the archive on 2026-10-19 (GH-3135): the WH page
    # says "zero values in both wind speec and wind direction fields indicate that there was no wind blowing" and north
    # is written 360, and the total cloud amount, in oktas, is 9 for the sky obscured (397 of 120,393 readings, at a
    # median visibility of 100 m); the page names no code for it
    def badc(columns: str, rows: str) -> bytes:
        return f"Conventions,G,BADC-CSV,1\ndata\n{columns}\n{rows}end data\n".encode()

    stations = badc(
        "src_id,station_name,station_file_name,historic_county,authority,"
        "station_latitude,station_longitude,station_elevation,first_year,last_year",
        "00001,FOULA,foula,shetland,Met Office,60.154,-2.074,22,1989,2003\n",
    )
    values = badc(
        "ob_time,wind_direction,wind_direction_q,wind_speed,wind_speed_q,cld_ttl_amt_id,cld_ttl_amt_id_q",
        "2000-01-01 00:00:00,250,0,12,0,6,0\n2000-01-01 01:00:00,0,0,0,0,9,0\n2000-01-01 02:00:00,360,0,3,0,8,0\n",
    )

    def download(_self: object, url: str, *_args: object, **_kwargs: object) -> bytes | None:
        if "station-metadata" in url:
            return stations
        return values if "qcv-1" in url else None

    monkeypatch.setattr(metoffice_api.MetOfficeObservationValues, "_token", lambda _self, _settings: "token")
    monkeypatch.setattr(metoffice_api.MetOfficeObservationValues, "_download", download)
    monkeypatch.setenv("WD_AUTH__CEDA", "ceda-user:ceda-pass")
    monkeypatch.setattr(metoffice_api, "latest_release_version", lambda *_args, **_kwargs: "202507")
    request = MetOfficeObservationRequest(
        parameters=[
            ("hourly", "weather", "wind_direction_mean_last_10min"),
            ("hourly", "weather", "cloud_cover_total"),
        ],
        start=_day(2000, 1, 1),
        end=_day(2000, 1, 1, 3),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    return stations_result(request, "hourly", "weather", "00001").values().all().df


def _metoffice_hourly_wind(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # worded after the mean wind files of 1970 to 1995 read from the archive on 2026-11-08 (GH-3909): 2,333 of 775,720
    # mean wind directions are 999 beside a mean wind speed of 1 to 6 knots (2 in 97 %), with the quality 9 as the row
    # writes it. No MIDAS table words the 999: the WM page says "The wind direction from which the wind blows, is
    # measured in Degrees (true). The entry for an east wind is 090, that for a south wind 180 and so on clockwise" and
    # "zero values in both wind speed and wind direction fields indicate that there was no wind blowing". The
    # 0 beside a speed of 0 is a calm, and north is 360
    def badc(columns: str, rows: str) -> bytes:
        return f"Conventions,G,BADC-CSV,1\ndata\n{columns}\n{rows}end data\n".encode()

    stations = badc(
        "src_id,station_name,station_file_name,historic_county,authority,"
        "station_latitude,station_longitude,station_elevation,first_year,last_year",
        "00001,FOULA,foula,shetland,Met Office,60.154,-2.074,22,1989,2003\n",
    )
    values = badc(
        "ob_end_time,ob_hour_count,mean_wind_dir,mean_wind_speed,mean_wind_dir_q,mean_wind_speed_q",
        "2000-01-01 01:00:00,1,250,12.0,0,0\n2000-01-01 02:00:00,1,999,2.0,9,2009\n"
        "2000-01-01 03:00:00,1,0,0.0,0,0\n2000-01-01 04:00:00,1,360,3.0,0,0\n",
    )

    def download(_self: object, url: str, *_args: object, **_kwargs: object) -> bytes | None:
        if "station-metadata" in url:
            return stations
        return values if "qcv-1" in url else None

    monkeypatch.setattr(metoffice_api.MetOfficeObservationValues, "_token", lambda _self, _settings: "token")
    monkeypatch.setattr(metoffice_api.MetOfficeObservationValues, "_download", download)
    monkeypatch.setenv("WD_AUTH__CEDA", "ceda-user:ceda-pass")
    monkeypatch.setattr(metoffice_api, "latest_release_version", lambda *_args, **_kwargs: "202507")
    request = MetOfficeObservationRequest(
        parameters=[("hourly", "wind", "wind_direction_mean")],
        start=_day(2000, 1, 1),
        end=_day(2000, 1, 1, 4),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    return stations_result(request, "hourly", "wind", "00001").values().all().df


def _metno_frost_hourly(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # the API needs a client id, so this is worded after what Frost publishes: the element descriptions, which state
    # the codes of the cloud cover (9 and -3, the sky could not be estimated) and of the snow depth (-1), and the data
    # clarifications (https://frost.met.no/dataclarifications.html), which state -3 for the wind direction ("No unique
    # wind direction is given when winds are weak") and for the snow depth ("Not possible to measure snowdepth"), and 0
    # for the snow depth ("Snowdepth less than 0.5 cm"), a reading of its own. The -3 of the direction was read at the
    # WMO stations Frost lists since 2026-11-03 (GH-3137), beside a wind speed of 0.5 to 2.6 m/s. The 0 of the direction
    # is a calm beside a speed of 0 ("360 degrees is north", and the 0 stands beside a speed of 0 in 1,014 of 1,030
    # such readings at 20 Norwegian stations, GH-3833): null with the 0 kept in the flags
    payload = {
        "data": [
            {
                "sourceId": "SN18700:0",
                "referenceTime": f"2020-01-01T0{hour}:00:00.000Z",
                "observations": [
                    {"elementId": "cloud_area_fraction", "value": cloud, "qualityCode": 0},
                    {"elementId": "surface_snow_thickness", "value": snow, "qualityCode": 0},
                    {"elementId": "wind_from_direction", "value": direction, "qualityCode": 0},
                    {"elementId": "wind_speed", "value": speed, "qualityCode": 0},
                ],
            }
            for hour, (cloud, snow, direction, speed) in enumerate(
                [(4, 12.0, 90.0, 3.1), (9, -1.0, -3.0, 1.0), (8, -3.0, 0.0, 0.0)]
            )
        ],
    }
    # 03:00 at a station that measures the wind at 10 m and 2 m (71 do, SN99460 among them), the 10 m first: a calm at
    # 10 m beside a speed of 0, and a bearing of 170 at 2 m, which must not fill it (GH-3833)
    heights = {"levelType": "height_above_ground", "unit": "m"}
    payload["data"].append(
        {
            "sourceId": "SN18700:0",
            "referenceTime": "2020-01-01T03:00:00.000Z",
            "observations": [
                {"elementId": "cloud_area_fraction", "value": 4, "qualityCode": 0},
                {"elementId": "wind_speed", "value": 0.0, "qualityCode": 0, "level": {**heights, "value": 10}},
                {"elementId": "wind_speed", "value": 0.0, "qualityCode": 0, "level": {**heights, "value": 2}},
                {"elementId": "wind_from_direction", "value": 0, "qualityCode": 0, "level": {**heights, "value": 10}},
                {"elementId": "wind_from_direction", "value": 170, "qualityCode": 0, "level": {**heights, "value": 2}},
            ],
        }
    )
    # 04:00 at a station that measures the air temperature at 10 m and 2 m (SN18700 does), the 10 m first as Frost
    # answers: the 2 m reading is the temperature, 0.1 degC above the 10 m one (GH-3844)
    payload["data"].append(
        {
            "sourceId": "SN18700:0",
            "referenceTime": "2020-01-01T04:00:00.000Z",
            "observations": [
                {"elementId": "air_temperature", "value": 2.4, "qualityCode": 2, "level": {**heights, "value": 10}},
                {"elementId": "air_temperature", "value": 2.5, "qualityCode": 0, "level": {**heights, "value": 2}},
            ],
        }
    )
    serve(monkeypatch, frost_api, {"observations/v0.jsonld": json.dumps(payload).encode()})
    request = MetnoFrostRequest(
        parameters=[
            ("hourly", "data", "cloud_cover_total"),
            ("hourly", "data", "snow_depth"),
            ("hourly", "data", "temperature_air_2m"),
            ("hourly", "data", "wind_direction_mean_last_10min"),
            ("hourly", "data", "wind_speed_mean_last_10min"),
        ],
        start=_day(2020, 1, 1),
        end=_day(2020, 1, 1, 4),
        settings=_settings(auth={"metno_frost": "stub"}),
        options=_options(drop_nulls),
    )
    return stations_result(request, "hourly", "data", "SN18700").values().all().df


def _metno_frost_precipitation(
    monkeypatch: pytest.MonkeyPatch,
    drop_nulls: bool,  # noqa: FBT001
    *,
    resolution: tuple[str, str, str],
    station: str,
    readings: list[tuple[str, float, int]],
    window: tuple[dt.datetime, dt.datetime],
) -> pl.DataFrame:
    """Serve the readings of one Frost precipitation sum as Frost wrote them, and read them as a caller does.

    ``resolution`` is (name, original name, time offset), ``readings`` are (reference time, value, quality code). Frost
    states the value -1 that these carry as no precipitation for the 6-hourly sum (its data clarifications; GH-3748) and
    does not list the hourly sum `sum(precipitation_amount PT1H)`, which is our reading. The year 1982 is ours.
    """
    name, original, offset = resolution
    payload = {
        "data": [
            {
                "sourceId": f"{station}:0",
                "referenceTime": time,
                "observations": [
                    {
                        "elementId": f"sum(precipitation_amount {original})",
                        "value": value,
                        "unit": "mm",
                        "timeOffset": offset,
                        "timeResolution": original,
                        "timeSeriesId": 0,
                        "performanceCategory": "C",
                        "exposureCategory": "2",
                        "qualityCode": quality,
                    },
                ],
            }
            for time, value, quality in readings
        ],
    }
    serve(monkeypatch, frost_api, {"observations/v0.jsonld": json.dumps(payload).encode()})
    request = MetnoFrostRequest(
        parameters=[(name, "data", "precipitation_amount")],
        start=window[0],
        end=window[1],
        settings=_settings(auth={"metno_frost": "stub"}),
        options=_options(drop_nulls),
    )
    return stations_result(request, name, "data", station).values().all().df


def _metno_frost_6_hours(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # `sum(precipitation_amount PT6H)`, SN18700 (Oslo - Blindern), 2005-09-01 to 2010-09-01, as Frost wrote it: the
    # eight readings that station has, three of them -1 (and a 0 that is no -1)
    return _metno_frost_precipitation(
        monkeypatch,
        drop_nulls,
        resolution=("6_hours", "PT6H", "PT0H"),
        station="SN18700",
        readings=[
            ("2005-09-07T00:00:00.000Z", -1, 2),
            ("2005-10-13T12:00:00.000Z", -1, 0),
            ("2006-03-07T12:00:00.000Z", -1, 0),
            ("2006-08-23T06:00:00.000Z", 0, 0),
            ("2008-06-13T18:00:00.000Z", 1.3, 2),
            ("2010-02-04T06:00:00.000Z", 0.4, 2),
            ("2010-04-26T18:00:00.000Z", 0.1, 2),
            ("2010-08-06T18:00:00.000Z", 3, 2),
        ],
        window=(_day(2005, 9, 1), _day(2010, 9, 1)),
    )


def _metno_frost_6_hours_before_1982(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # SN75410, 1981-05-01 to 1981-05-11 (all 11 readings), a year before the cut-off, as Frost wrote it: -1 there is
    # not read (null, and the code in the flags). 0.5 and 0 are readings of the same days. In the 1940s and 1950s the
    # same code is every reading of a station, wet days included (SN39040: 1,096 of 1,096 in 1950-52, 67.3 mm in the
    # 12-hourly sum that holds the 6-hourly -1 of 1951-08-05 12 UTC)
    return _metno_frost_precipitation(
        monkeypatch,
        drop_nulls,
        resolution=("6_hours", "PT6H", "PT0H"),
        station="SN75410",
        readings=[
            ("1981-05-01T12:00:00.000Z", -1, 2),
            ("1981-05-02T12:00:00.000Z", -1, 2),
            ("1981-05-03T12:00:00.000Z", -1, 2),
            ("1981-05-04T12:00:00.000Z", 0.5, 2),
            ("1981-05-05T12:00:00.000Z", -1, 2),
            ("1981-05-06T12:00:00.000Z", -1, 2),
            ("1981-05-07T12:00:00.000Z", -1, 2),
            ("1981-05-08T12:00:00.000Z", 0, 2),
            ("1981-05-09T12:00:00.000Z", -1, 2),
            ("1981-05-10T12:00:00.000Z", -1, 2),
            ("1981-05-11T12:00:00.000Z", -1, 2),
        ],
        window=(_day(1981, 5, 1), _day(1981, 5, 12)),
    )


def _metno_frost_hourly_precipitation(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # `sum(precipitation_amount PT1H)`, SN1193400 (a WMO station Frost lists since 2026-11-03), 2026-11-03 01:00 to
    # 11:00 as Frost wrote it: -1 in the dry hours, rain in the others
    return _metno_frost_precipitation(
        monkeypatch,
        drop_nulls,
        resolution=("hourly", "PT1H", "PT0H"),
        station="SN1193400",
        readings=[
            ("2026-11-03T01:00:00.000Z", -1, 2),
            ("2026-11-03T02:00:00.000Z", -1, 2),
            ("2026-11-03T03:00:00.000Z", 0.1, 2),
            ("2026-11-03T04:00:00.000Z", 0.5, 2),
            ("2026-11-03T05:00:00.000Z", 0.6, 2),
            ("2026-11-03T07:00:00.000Z", 0.2, 2),
            ("2026-11-03T08:00:00.000Z", -1, 2),
            ("2026-11-03T09:00:00.000Z", -1, 2),
            ("2026-11-03T10:00:00.000Z", -1, 2),
            ("2026-11-03T11:00:00.000Z", 0, 2),
        ],
        window=(_day(2026, 11, 3), _day(2026, 11, 3, 12)),
    )


def _metno_frost_daily_precipitation(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # `sum(precipitation_amount P1D)`, SN1193400, 2026-11-03 to 11-06 as Frost wrote it (stamped 06:00, the offset
    # PT6H): a day of rain, one of 0.2 mm, then two days of -1. Frost states 0.0 mm for it ("converted to 0.0 mm" in
    # its data clarifications, https://frost.met.no/dataclarifications.html), and the 12-hourly halves of a -1 of these
    # WMO stations are both -1 in 472 of 472 days (GH-3820)
    return _metno_frost_precipitation(
        monkeypatch,
        drop_nulls,
        resolution=("daily", "P1D", "PT6H"),
        station="SN1193400",
        readings=[
            ("2026-11-03T06:00:00.000Z", 1, 2),
            ("2026-11-04T06:00:00.000Z", 0.2, 2),
            ("2026-11-05T06:00:00.000Z", -1, 2),
            ("2026-11-06T06:00:00.000Z", -1, 2),
        ],
        window=(_day(2026, 11, 3), _day(2026, 11, 6)),
    )


def _metno_frost_daily_precipitation_weekly_reader(
    monkeypatch: pytest.MonkeyPatch,
    drop_nulls: bool = True,  # noqa: FBT001, FBT002
) -> pl.DataFrame:
    # `sum(precipitation_amount P1D)`, SN81930 (Storstilla), 1990-03-01 to 03-09 as Frost wrote it (checked on
    # 2026-11-07 for 03-01 to 03-11): a weekly reader (a median gap of 7 days between its readings) whose -1 up to and
    # including 1993 is a day nobody read the gauge on, so that the week's rain, 31.5 mm on 03-06, sits in the next
    # reading: null, with the code kept. The -1 of 1994 on is dry-like and 0.0 (GH-3820)
    return _metno_frost_precipitation(
        monkeypatch,
        drop_nulls,
        resolution=("daily", "P1D", "PT6H"),
        station="SN81930",
        readings=[
            ("1990-03-01T06:00:00.000Z", -1, 2),
            ("1990-03-02T06:00:00.000Z", -1, 2),
            ("1990-03-03T06:00:00.000Z", -1, 2),
            ("1990-03-04T06:00:00.000Z", -1, 2),
            ("1990-03-05T06:00:00.000Z", -1, 2),
            ("1990-03-06T06:00:00.000Z", 31.5, 2),
            ("1990-03-07T06:00:00.000Z", -1, 2),
            ("1990-03-08T06:00:00.000Z", -1, 2),
            ("1990-03-09T06:00:00.000Z", -1, 2),
        ],
        window=(_day(1990, 3, 1), _day(1990, 3, 9)),
    )


def _knmi_coverage(stamps: dict[str, dict[str, float]]) -> bytes:
    """Write the CoverageJSON the EDR API answers for one station (De Bilt): a range per name, null for a NaN.

    The times are the stamps of the API, the end of each interval: a day is stamped with the next midnight.
    """
    names = list(next(iter(stamps.values())))
    times = list(stamps)
    ranges = {
        name: {
            "type": "NdArray",
            "dataType": "float",
            "axisNames": ["t", "y", "x"],
            "shape": [len(times), 1, 1],
            "values": [None if stamps[time][name] != stamps[time][name] else stamps[time][name] for time in times],
        }
        for name in names
    }
    coverage = {
        "type": "Coverage",
        "domain": {"type": "Domain", "domainType": "PointSeries", "axes": {"t": {"values": times}}},
        "ranges": ranges,
        "eumetnet:locationId": "0-20000-0-06260",
    }
    return json.dumps({"type": "CoverageCollection", "domainType": "PointSeries", "coverages": [coverage]}).encode()


def _knmi_serve(monkeypatch: pytest.MonkeyPatch, stamps: dict[str, dict[str, float]]) -> None:
    """Answer every request of the EDR API with the coverage of the stamps, whatever the chunk."""
    from wetterdienst.provider.knmi.observation import edr as knmi_edr  # noqa: PLC0415
    from wetterdienst.util.network import File  # noqa: PLC0415

    body = _knmi_coverage(stamps)
    monkeypatch.setattr(
        knmi_edr, "fetch", lambda url, _settings, _ttl: File(url=url, content=BytesIO(body), status=200)
    )


def _knmi_values(request: KnmiObservationRequest, resolution: str) -> pl.DataFrame:
    """Read the values of De Bilt, which the stub has, with the identifier the API is asked by."""
    return stations_result(request, resolution, "data", "06260", wigos_id="0-20000-0-06260").values().all().df


def _knmi_daily(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # a value for each day of the whole network (here one station): a missing observation is the NaN, a null of the API,
    # and a trace of precipitation a -1 in RH
    # The sunshine duration SQ has the trace code of RH, "(-1 for <0.05 hour)", which the daily export of the
    # stations 260, 240, 344, 235, 270 and 310 writes 246 times since 1960, and the mean cloud cover NG "9=sky
    # invisible" (GH-3123); both are the headers of https://www.daggegevens.knmi.nl/klimatologie/daggegevens, read
    # 2026-10-18. The API stamps a day with the end of it
    _knmi_serve(
        monkeypatch,
        {
            "2024-01-02T00:00:00Z": {"TG": 3.2, "RH": 1.4, "SQ": 2.1, "NG": 7.0},
            "2024-01-03T00:00:00Z": {"TG": float("nan"), "RH": -1.0, "SQ": -1.0, "NG": 9.0},
        },
    )
    request = KnmiObservationRequest(
        parameters=[
            ("daily", "data", "temperature_air_mean_2m"),
            ("daily", "data", "precipitation_amount"),
            ("daily", "data", "sunshine_duration"),
            ("daily", "data", "cloud_cover_total_mean"),
        ],
        start=_day(2024, 1, 1),
        end=_day(2024, 1, 2),
        settings=_settings(auth={"knmi_edr": "stub"}),
        options=_options(drop_nulls),
    )
    return _knmi_values(request, "daily")


def _knmi_hourly(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # DD is "360=north, 90=east, 180=south, 270=west, 0=calm, 990=variable" (GH-2850): a bearing at 01 UTC, the code for
    # a variable wind at 02 UTC (hourly-observations-validated-20261012-08.nc had Horst at 990 with FF 1.0 m/s) and the
    # one for a calm at 03 UTC; a missing temperature is the NaN. The cloud cover N is in octants and "9=sky
    # invisible" (GH-3123): 941 of the 87,696 hours of the stations 260, 240 and 344 from 2015 to 2024 in the hourly
    # export of https://www.daggegevens.knmi.nl/klimatologie/uurgegevens, read 2026-10-18. The same header gives the
    # precipitation RH "(-1 for <0.05 mm)" and the sunshine duration SQ "(-1 for <0.05 hour)", a trace in both
    _knmi_serve(
        monkeypatch,
        {
            "2024-01-01T01:00:00Z": {"T": 3.2, "DD": 250.0, "N": 6.0, "RH": 0.4, "SQ": 0.3},
            "2024-01-01T02:00:00Z": {"T": float("nan"), "DD": 990.0, "N": 9.0, "RH": -1.0, "SQ": -1.0},
            "2024-01-01T03:00:00Z": {"T": 3.0, "DD": 0.0, "N": 8.0, "RH": 0.0, "SQ": 0.0},
        },
    )
    request = KnmiObservationRequest(
        parameters=[
            ("hourly", "data", "temperature_air_2m"),
            ("hourly", "data", "wind_direction_mean_last_10min"),
            ("hourly", "data", "cloud_cover_total"),
            ("hourly", "data", "precipitation_amount"),
            ("hourly", "data", "sunshine_duration"),
        ],
        # the values are stamped with the end of their hour (GH-2824)
        start=_day(2024, 1, 1, 1),
        end=_day(2024, 1, 1, 3),
        settings=_settings(auth={"knmi_edr": "stub"}),
        options=_options(drop_nulls),
    )
    return _knmi_values(request, "hourly")


def _knmi_10_minutes(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # the 10-minute total cloud cover `n` is in okta ("units": "okta") like the hourly N, and a 9 is in the data:
    # 128 of the 11,293 readings of the 336 files of 05:00 to 08:50 UTC from 2026-10-05 to 2026-10-18 (GH-3135), at a
    # mean horizontal visibility `vv` of 130 m (median) to 998 m, so the sky invisible of the hourly and daily
    # export; the wind direction `dd` of the same files holds no code (8 zeros in 23,388 readings, at 7 to 11 m/s)
    _knmi_serve(
        monkeypatch,
        {
            "2024-01-01T00:10:00Z": {"n": 6.0, "dd": 250.0},
            "2024-01-01T00:20:00Z": {"n": 9.0, "dd": float("nan")},
            "2024-01-01T00:30:00Z": {"n": 8.0, "dd": 0.0},
        },
    )
    request = KnmiObservationRequest(
        parameters=[
            ("10_minutes", "data", "cloud_cover_total"),
            ("10_minutes", "data", "wind_direction_mean"),
        ],
        # the values are stamped with the end of their interval
        start=dt.datetime(2024, 1, 1, 0, 10, tzinfo=_UTC),
        end=dt.datetime(2024, 1, 1, 0, 30, tzinfo=_UTC),
        settings=_settings(auth={"knmi_edr": "stub"}),
        options=_options(drop_nulls),
    )
    return _knmi_values(request, "10_minutes")


def _knmi_monthly(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # the monthly collection (GH-4006), a value for each month: the API stamps the end of a month. The description of
    # the variables of the monthly files said "0=calm/variable" for the vector mean wind direction DDVEC and "9=sky
    # invisible" for the mean cloud cover NG; a missing value is the NaN (read 2026-11-11). A -1 is no trace here (the
    # sums of the monthly values describe none), so it is not stubbed
    _knmi_serve(
        monkeypatch,
        {
            "2024-02-01T00:00:00Z": {"TG": 3.2, "DDVEC": 231.0, "NG": 7.0},
            "2024-03-01T00:00:00Z": {"TG": float("nan"), "DDVEC": 0.0, "NG": 9.0},
        },
    )
    request = KnmiObservationRequest(
        parameters=[
            ("monthly", "data", "temperature_air_mean_2m"),
            ("monthly", "data", "wind_direction_mean"),
            ("monthly", "data", "cloud_cover_total_mean"),
        ],
        # a month is stamped with its first day
        start=_day(2024, 1, 1),
        end=_day(2024, 2, 1),
        settings=_settings(auth={"knmi_edr": "stub"}),
        options=_options(drop_nulls),
    )
    return _knmi_values(request, "monthly")


def _knmi_annual(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # the annual collection, a value for each year, stamped with the end of it; the same variables and fill value as the
    # monthly ones (read from annual-observations-validated-2024.nc, 2026-11-11)
    _knmi_serve(
        monkeypatch,
        {
            "2024-01-01T00:00:00Z": {"TG": 10.9, "DDVEC": 214.0},
            "2025-01-01T00:00:00Z": {"TG": float("nan"), "DDVEC": 0.0},
        },
    )
    request = KnmiObservationRequest(
        parameters=[
            ("annual", "data", "temperature_air_mean_2m"),
            ("annual", "data", "wind_direction_mean"),
        ],
        start=_day(2023, 1, 1),
        end=_day(2024, 1, 1),
        settings=_settings(auth={"knmi_edr": "stub"}),
        options=_options(drop_nulls),
    )
    return _knmi_values(request, "annual")


def _fmi_hourly(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # the WFS answers a flat list of Time / ParameterName / ParameterValue triples: `NaN` for a reading it does not have
    # and, for the precipitation and the snow depth, `-1.0` for none (the fixture of tests/provider/fmi)
    def element(hour: int, name: str, value: str) -> str:
        return (
            "<wfs:member><BsWfs:BsWfsElement>"
            f"<BsWfs:Time>2024-01-01T{hour:02d}:00:00Z</BsWfs:Time><BsWfs:ParameterName>{name}</BsWfs:ParameterName>"
            f"<BsWfs:ParameterValue>{value}</BsWfs:ParameterValue></BsWfs:BsWfsElement></wfs:member>"
        )

    body = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" xmlns:BsWfs="http://xml.fmi.fi/schema/wfs/2.0">'
        + element(0, "t2m", "-3.5")
        + element(0, "r_1h", "0.4")
        + element(1, "t2m", "NaN")
        + element(1, "r_1h", "-1.0")
        # the direction is 0.0 beside a speed of 0.0 for a calm wind and 360.0 for north (checked on 15 stations,
        # 2026-10-12; GH-2794); the one 0 of them beside 0.2 m/s stays (GH-3222)
        + element(0, "wd_10min", "250.0")
        + element(0, "ws_10min", "3.1")
        + element(1, "wd_10min", "0.0")
        + element(1, "ws_10min", "0.0")
        + element(2, "wd_10min", "0.0")
        + element(2, "ws_10min", "0.2")
        + "</wfs:FeatureCollection>"
    ).encode()
    serve(monkeypatch, fmi_api, {"opendata.fmi.fi": body})
    request = FmiObservationRequest(
        parameters=[("hourly", "data")],
        start=_day(2024, 1, 1),
        end=_day(2024, 1, 1, 2),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    return stations_result(request, "hourly", "data", "100971").values().all().df


def _nws_hourly(
    monkeypatch: pytest.MonkeyPatch,
    drop_nulls: bool = True,  # noqa: FBT001, FBT002
    speed_flag: str = "V",
) -> pl.DataFrame:
    # api.weather.gov/stations/KBOS/observations (read 2026-10-12): 12:54Z is the METAR `36005KT`, a direction of 360,
    # and 14:54Z `00000KT`, a calm, which the endpoint gives as a direction of 0 beside a speed of 0 (GH-2794). The
    # METAR carries the `precipitationLastHour` key and a 5-minute ASOS row, which the endpoint serves beside it at the
    # minutes 0, 5, 10, ..., does not; the rows at 12:55 and 15:00 are the 5-minute rows `hourly` leaves out (GH-2857)
    def observation(timestamp: str, direction: int, speed: float, *, report: bool) -> dict[str, Any]:
        properties = {
            "station": "https://api.weather.gov/stations/KBOS",
            "timestamp": f"2026-10-12T{timestamp}:00+00:00",
            "windDirection": {"unitCode": "wmoUnit:degree_(angle)", "value": direction, "qualityControl": "V"},
            "windSpeed": {"unitCode": "wmoUnit:km_h-1", "value": speed, "qualityControl": speed_flag},
        }
        if report:
            properties["precipitationLastHour"] = {"unitCode": "wmoUnit:mm", "value": None, "qualityControl": "Z"}
        return {"properties": properties}

    features = [
        observation("12:54", 360, 9.36, report=True),
        observation("12:55", 350, 11.1, report=False),
        observation("14:54", 0, 0, report=True),
        observation("15:00", 0, 0, report=False),
    ]
    # the endpoint names a cursor on the oldest row in every page, the last one too (GH-2994); a page of four rows is
    # short, and the walk ends with it
    cursor = "eyJzIjoiMjAyNi0xMC0xMlQxMjo1NDowMCswMDowMCJ9"
    pagination = {"next": f"https://api.weather.gov/stations/KBOS/observations?cursor={cursor}"}
    serve(
        monkeypatch, nws_api, {"/observations": json.dumps({"features": features, "pagination": pagination}).encode()}
    )
    request = NwsObservationRequest(
        parameters=[("hourly", "data")],
        start=_day(2026, 10, 12),
        end=_day(2026, 10, 13),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    return stations_result(request, "hourly", "data", "KBOS").values().all().df


def _nws_hourly_rejected(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # the same observations with the wind speed of MADIS's QC data descriptor `X`, "Rejected/erroneous, failed level 1"
    # (madis.ncep.noaa.gov/madis_sfc_qc_notes.shtml, read 2026-11-02). api.weather.gov gave none of `X`, `Q` or `B` in
    # 124,272 quantities of 20 stations that day, so the flag is worded after MADIS (GH-3745)
    return _nws_hourly(monkeypatch, drop_nulls, speed_flag="X")


def _smhi_hourly(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # The hourly `Sikt` (parameter 12, "momentanvärde, 1 gång/tim", meter) tops at 99999 m at some stations (809 and
    # 1,169 hours at two of them, GH-3135); the parameter's page names no code for it (2026-10-19), so it is read as
    # the top of the sensor's range and left a value, as it is for NOAA's 16,093 m (ten miles). Read again on
    # 2026-10-28 (`latest-months` of the 168 active stations, 516,339 hours, every row quality `Y`, so the flag tells a
    # code from a reading nowhere): 87 stations have 99999 m, 53,498 hours (10.4 %), and the other hours continue
    # right up to it (163,943 between 50,000 and 99,998 m, 99,998 the highest), so 99999 is where the scale is cut
    # ("100 km or more"), not a gap in it. It follows the air and not a fault: at Eskilstuna (96190), Mora (104580) and
    # Gällivare (180760) the median humidity of the 99999 hours is 60, 71 and 71 % against 78, 92 and 91 % in the
    # others, and the hours come in runs of up to 54, 118 and 66 in a row (dry clear spells). SMHI's parameter 12
    # ("Sikt", "momentanvärde, 1 gång/tim", meter) and its knowledge bank name no code for it (2026-10-28). The 1 minute
    # parameters are read the same way (`latest-day`, 2026-10-21, two draws of 12 and 40 of the 586 stations with an
    # open end, of which ten had data: 88,651 values): the visibility (parameter 51, "medelvärde 1 min") has 99999 m
    # at several stations (854 of 6,068 minutes in the first draw, 11 to 464 of 1,527 at three stations of the second)
    # and 50000 m at 192840 in 706 of 1,527 minutes, the top of that sensor's range and no code; the direction
    # (parameter 48) is null in 730 minutes, each beside a speed of 0 and none beside a wind that blows, and the
    # precipitation, snow depth, humidity, pressure and temperature hold nothing out of range or repeated at an end
    # parameter 3 of station 188790 (Abisko Aut) as SMHI writes it (read 2026-10-12), "Vindriktning, medelvärde 10 min":
    # 0 at 2019-01-18 04:00, where the wind speed (parameter 4) is 0.0, and 360 for north at 2019-03-15 11:00
    # (GH-2794). A 0 beside a wind that blows (15 of the 4879 zeros of 188790, 1989) stays (GH-3222): the row of
    # 2019-01-18 05:00 is worded by the stub
    csv = (
        "Datum;Tid (UTC);Vindriktning;Kvalitet\n"
        "2019-01-18;03:00:00;208;G\n"
        "2019-01-18;04:00:00;0;G\n"
        "2019-01-18;05:00:00;0;G\n"
        "2019-03-15;11:00:00;360;G\n"
    )
    speed = (
        "Datum;Tid (UTC);Vindhastighet;Kvalitet\n"
        "2019-01-18;03:00:00;2.1;G\n"
        "2019-01-18;04:00:00;0.0;G\n"
        "2019-01-18;05:00:00;1.0;G\n"
        "2019-03-15;11:00:00;3.4;G\n"
    )
    # parameter 16, "Total molnmängd" in percent (read 2026-10-18): the oktas 0 to 8 as 0, 13, 25, ... 100, and 113 for
    # the 9 of an obscured sky ("Kod 9 sätts till då 112,5%", smhi.se/kunskapsbanken/meteorologi/moln/
    # hur-mats-molnighet), which station 182910 writes in 427 of 3,140 hours (GH-3122)
    cloud_cover = (
        "Datum;Tid (UTC);Total molnmängd;Kvalitet\n"
        "2019-01-18;03:00:00;88;G\n"
        "2019-01-18;04:00:00;113;G\n"
        "2019-03-15;11:00:00;100;G\n"
    )
    serve(
        monkeypatch,
        smhi_api,
        {
            "parameter/3/station/188790/period": csv.encode(),
            "parameter/4/station/188790/period": speed.encode(),
            "parameter/16/station/188790/period": cloud_cover.encode(),
        },
    )
    request = SmhiObservationRequest(
        parameters=[
            ("hourly", "data", "wind_direction_mean_last_10min"),
            ("hourly", "data", "wind_speed_mean_last_10min"),
            ("hourly", "data", "cloud_cover_total"),
        ],
        start=_day(2019, 1, 18),
        end=_day(2019, 3, 16),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    return stations_result(request, "hourly", "data", "188790").values().all().df


def _smhi_hourly_more(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # 26 and 27 "Lufttemperatur", "min" and "max, 2 gånger per dygn, kl 06 och 18", "Samplingstid = 12 timmar"; 29
    # "Molnmängd", "lägsta molnlager, momentanvärde, 1 gång/tim", "kod"; 28 "Molnbas", the same in "meter" (read
    # 2026-12-30). The code list (parameter/29/codes.json): 0 to 8 are the oktas, 9 "Molnmängden kan ej observeras på
    # grund av dimma eller högt och tätt snödrev, eller andra meteorologiska fenomen", 15 "... eller observationen är
    # inte utförd". No list has -1, and nothing says what a height of 0 is: station 188790 writes them as below (2019,
    # the -1 beside the 0)
    def series(*rows: str) -> bytes:
        return ("Datum;Tid (UTC);Värde;Kvalitet\n" + "".join(f"2019-06-04;{row}\n" for row in rows)).encode()

    files = {
        "26": series("06:00:00;9.4;G", "18:00:00;10.4;G"),
        "27": series("06:00:00;12.4;G", "18:00:00;13.9;G"),
        "29": series("10:00:00;-1;Y", "11:00:00;9;G", "12:00:00;15;G", "13:00:00;8;G"),
        "28": series("10:00:00;0;Y", "11:00:00;60;G", "13:00:00;630;G"),
        "31": series("13:00:00;5;G"),
        "30": series("13:00:00;0;G"),
    }
    serve(
        monkeypatch,
        smhi_api,
        {f"parameter/{number}/station/188790/period": content for number, content in files.items()},
    )
    frames = []
    # a stub's station has one dataset, so each has a request of its own
    for dataset, names in (
        ("temperature_extreme", ("temperature_air_min_2m_last_12h", "temperature_air_max_2m_last_12h")),
        (
            "cloudiness",
            ("cloud_cover_layer1", "cloud_height_layer1", "cloud_cover_layer2", "cloud_height_layer2"),
        ),
    ):
        request = SmhiObservationRequest(
            parameters=[("hourly", dataset, name) for name in names],
            start=_day(2019, 6, 4),
            end=_day(2019, 6, 5),
            settings=_settings(),
            options=_options(drop_nulls),
        )
        frames.append(stations_result(request, "hourly", dataset, "188790").values().all().df)
    return pl.concat([*frames, _smhi_solar(monkeypatch, drop_nulls)])


def _smhi_15_minutes(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # parameter 14, "Nederbördsmängd", "summa 15 min, 4 gånger/tim", "millimeter" (read 2026-12-30). The two periods
    # share months, in which the archive's row is taken. Station 188790 writes -0.1 in 77 quarter hours of the spring
    # of 2019, each with the quality `G`: less than no rain, which the range check rejects
    def series(*rows: str) -> bytes:
        return ("Datum;Tid (UTC);Nederbördsmängd;Kvalitet\n" + "".join(f"2019-03-01;{row}\n" for row in rows)).encode()

    serve(
        monkeypatch,
        smhi_api,
        {
            "parameter/14/station/188790/period/corrected-archive": series("00:15:00;0.4;G", "00:30:00;-0.1;G"),
            "parameter/14/station/188790/period/latest-months": series("00:15:00;0.3;Y", "00:45:00;0.2;Y"),
        },
    )
    request = SmhiObservationRequest(
        parameters=[("15_minutes", "data", "precipitation_amount")],
        start=_day(2019, 3, 1),
        end=_day(2019, 3, 2),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    return stations_result(request, "15_minutes", "data", "188790").values().all().df


def _smhi_solar(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool) -> pl.DataFrame:  # noqa: FBT001
    # 10 "Solskenstid", "summa 1 timme, 1 gång/tim", "sekund"; 11 "Global Irradians (svenska stationer)" and 24
    # "Långvågs-Irradians", "medelvärde 1 timma, varje timme", "watt per kvadratmeter" (read 2026-12-30)
    def series(*rows: str) -> bytes:
        return ("Datum;Tid (UTC);Värde;Kvalitet\n" + "".join(f"2019-06-04;{row}\n" for row in rows)).encode()

    files = {
        "10": series("10:00:00;1930;G", "11:00:00;3600;G"),
        "11": series("10:00:00;154.09;G", "11:00:00;399.68;G"),
        "24": series("10:00:00;300.07;G", "11:00:00;332.56;G"),
    }
    serve(
        monkeypatch,
        smhi_api,
        {f"parameter/{number}/station/180025/period": content for number, content in files.items()},
    )
    request = SmhiObservationRequest(
        parameters=[("hourly", "solar")],
        start=_day(2019, 6, 4),
        end=_day(2019, 6, 5),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    return stations_result(request, "hourly", "solar", "180025").values().all().df


def _meteoswiss_10_minutes(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # ogd-smn_ber_t_historical_2020-2029.csv (read 2026-10-21), the two columns as the file writes them: the mean
    # direction dkl010z0 is 0 beside a mean speed fkl010z0 of 0 at 2024-01-05 01:50, a calm; 0 beside 0.1 m/s at
    # 2024-01-04 17:00, which stays (GH-3222); 360 beside 2.1 m/s at 2024-01-06 11:50, north. A missing value is an
    # empty field, which no reader maps
    item = {
        "assets": {
            "ogd-smn_ber_t_historical_2020-2029.csv": {
                "href": "https://data.geo.admin.ch/ch.meteoschweiz.ogd-smn/ber/ogd-smn_ber_t.csv"
            }
        }
    }
    csv = (
        "station_abbr;reference_timestamp;fkl010z0;dkl010z0\n"
        "BER;04.01.2024 17:00;0.1;0\n"
        "BER;05.01.2024 01:50;0;0\n"
        "BER;06.01.2024 11:50;2.1;360\n"
    )
    serve(
        monkeypatch,
        meteoswiss_api,
        {"items/ber": json.dumps(item).encode(), "ogd-smn_ber_t.csv": csv.encode("windows-1252")},
    )
    request = MeteoswissObservationRequest(
        parameters=[("10_minutes", "data", "wind_direction_mean"), ("10_minutes", "data", "wind_speed_mean")],
        start=_day(2024, 1, 4),
        end=_day(2024, 1, 7),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    return stations_result(request, "10_minutes", "data", "BER").values().all().df


def _dwd_road(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # a flat read of a KM file, as pdbufr gives it: ecCodes decodes a missing value to null itself, so the one value
    # that is no reading is the -75.00 C (198.15 K) KM's stopped sensors hold for days (GH-1917): GH-1917 read it in the
    # road surface temperature of KM/H659 and KM/H438 (2026-09-16) beside an air that is one, and it is a code of this
    # source, mapped by the reader (it lies inside the table of ranges, GH-3681), the air carrying it in the fourth file
    # by the decision of GH-3681. The second minute reads -25.00 C, which a German winter reaches: it stays (GH-3222).
    # The hygrometer writes 0.4 % at the first minute and 87 at the second: the 0.4 is no reading (GH-3624). At
    # midnight (UTC, the sun 60.8 degrees under the horizon at 50 N 10 E) the surface reads 27 C beside
    # the air's -3 C, 30 K above it, which is no reading either; the same surface at noon would be a road in the sun
    if not bufr_is_available():
        pytest.skip("eccodes and pdbufr required")
    import pandas as pd  # noqa: PLC0415

    def subset(hour: int, minute: int, road: float, humidity: float, air: float = 270.15) -> dict[str, object]:
        return {
            "#1#year": 2026,
            "#1#month": 1,
            "#1#day": 13,
            "#1#hour": hour,
            "#1#minute": minute,
            "#1#shortStationName": "K001",
            "#1#airTemperature": air,
            "#1#roadSurfaceTemperature": road,
            "#1#relativeHumidity": humidity,
        }

    files = {
        "swis2-ISXD70_DWKM_130000-2601130000-KM---bin": pd.DataFrame([subset(0, 0, 300.15, 93.0)]),
        "swis2-ISXD70_DWKM_131200-2601131200-KM---bin": pd.DataFrame([subset(12, 0, 198.15, 0.4)]),
        "swis2-ISXD70_DWKM_131215-2601131215-KM---bin": pd.DataFrame([subset(12, 15, 248.15, 87.0)]),
        "swis2-ISXD70_DWKM_131230-2601131230-KM---bin": pd.DataFrame([subset(12, 30, 270.15, 87.0, air=198.15)]),
    }
    monkeypatch.setattr(dwd_road_api, "list_remote_files_fsspec", lambda *_args, **_kwargs: list(files))
    monkeypatch.setattr(
        dwd_road_api,
        "download_files",
        lambda **kwargs: [
            File(url=url, content=BytesIO(b"BUFR" + url.encode().ljust(500)), status=200) for url in kwargs["urls"]
        ],
    )

    def read_bufr(path: Path, *_args: object, **_kwargs: object) -> pd.DataFrame:
        # the downloaded bytes name the file they stand for
        return files[Path(path).read_bytes().decode().removeprefix("BUFR").strip()]

    monkeypatch.setattr("pdbufr.read_bufr", read_bufr)
    request = DwdRoadRequest(
        parameters=[("15_minutes", "data")],
        start=_day(2026, 1, 13, 0),
        end=_day(2026, 1, 13, 13),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    df = stations_result(request, "15_minutes", "data", "K001").df.with_columns(station_group=pl.lit("KM"))
    stations = StationsResult(request=request, df=df, _df_all=df, _stations_filter=StationsFilter.BY_STATION_ID)
    return stations.values().all().df


def _dmi_hourly(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # stationValue of 06070 (read 2026-10-12): the mean wind direction of 2020-02-14 03:00 is 0 beside a mean wind speed
    # of 0, which is a calm (GH-2794); the 06:00 hour is made up. The 0 beside a speed above 0, which stays, is pinned
    # by tests/provider/dmi
    # Read again through the reader on 2026-10-21 (GH-3135; the API needs no key): the hourly records of ten
    # stations (Denmark, Greenland, the Faroe Islands; 2025-06-01 to 2025-08-31 and 2025-11-01 to 2026-01-31,
    # 165,000 values) and the daily records of thirteen (2022 to 2025, 40,600 values) hold nothing outside the
    # physical range that is not already null and no sentinel. The mean direction is null in 350 hours and 0 beside
    # a speed above 0 in 7, never beside a speed of 0. A daily mean wind speed of 30 to 76 m/s (Lynge Overdrev,
    # 06013, 20 days of 2025) and a daily gust of 60 to 114 m/s (Sejerby 04341 and 06013, 98 days) are inside the
    # range, and DMI marks every one of them `validity:false`, so they stay as the source marks them; the gusts of
    # Sejerby above 115 m/s (up to 514.7) are the nulls with `raw:` already
    rows = [
        ("mean_wind_dir", "2020-02-14T03:00:00+00:00", 0.0),
        ("mean_wind_speed", "2020-02-14T03:00:00+00:00", 0.0),
        ("mean_wind_dir", "2020-02-14T06:00:00+00:00", 250.0),
        ("mean_wind_speed", "2020-02-14T06:00:00+00:00", 4.1),
        # metObs documents 112 for "sky obscured by fog and/or other meteorological phenomena" beside the 0 to 100 of
        # the oktas in percent (GH-3622); none of 68,107 hourly values of the climate data carries it, so it is made up
        ("mean_cloud_cover", "2020-02-14T03:00:00+00:00", 112.0),
        ("mean_cloud_cover", "2020-02-14T06:00:00+00:00", 90.0),
        # the mean wind direction at minute 0 (GH-3762), which DMI publishes for Greenland and the Faroe Islands only:
        # the real records of 04220 (Aasiaat; read key-less 2026-11-08, 1006 records of 2025-11-20 to 2026-01-01, 58 of
        # them 0, 2 of them 360, none without a value) with their real hours and mean wind speeds. The stub's one
        # station is 06070, which has no minute 0 and whose id the reader does not look at in the records it is
        # served, so these are 04220's records served under it. No speed comes with minute 0, so a 0 is calm or north
        # and stays 0.0 as DMI gives it, beside a mean wind speed of 0.3 (2025-11-21 01:00) as of 0.0 (02:00): the calm
        # rule of GH-2794 reads `mean_wind_dir` alone. The 360 of 2025-12-11 21:00 (5.8 m/s) stays 360
        ("mean_wind_dir_min0", "2025-11-21T01:00:00+00:00", 0.0),
        ("mean_wind_speed", "2025-11-21T01:00:00+00:00", 0.3),
        ("mean_wind_dir_min0", "2025-11-21T02:00:00+00:00", 0.0),
        ("mean_wind_speed", "2025-11-21T02:00:00+00:00", 0.0),
        ("mean_wind_dir_min0", "2025-11-21T03:00:00+00:00", 133.0),
        ("mean_wind_dir_min0", "2025-12-11T21:00:00+00:00", 360.0),
        ("mean_wind_speed", "2025-12-11T21:00:00+00:00", 5.8),
    ]
    features = [
        {
            "properties": {
                "parameterId": parameter,
                "from": start,
                "to": (dt.datetime.fromisoformat(start) + dt.timedelta(hours=1)).isoformat(),
                "value": value,
            }
        }
        for parameter, start, value in rows
    ]
    serve(monkeypatch, dmi_api, {"stationValue": json.dumps({"features": features}).encode()})
    request = DmiObservationRequest(
        parameters=[("hourly", "data")],
        start=_day(2020, 2, 14),
        end=_day(2025, 12, 12),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    return stations_result(request, "hourly", "data", "06070", country="DNK").values().all().df


def _dmi_monthly_rain(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # stationValue of 04339, `acc_precip` of `timeResolution=month` (read 2026-11-01): 17,802 mm for October 2011 is a
    # sum no gauge produced (the rain DMI marks `validity: true` runs to 641.8 mm in a month, and the most that fell in
    # a month on record is 9,300 mm, Cherrapunji 1861), above the 10,000 mm bound of a month; DMI marks it `validity:
    # false`. The 85.4 mm of September is made up. The annual sums 9,574.3 and 6,026.5 mm of 2014 and 2015, also
    # `validity: false`, lie inside the 30,000 mm of a year, which no range can tell from a wet year: they are for the
    # check `source` (GH-3677), as the 3,229.9 mm of 2012-10 of `_dmi_monthly_rain_inside_the_range`. The stamps are
    # written in the local form of Denmark; DMI serves 04339, a station of Greenland, as 06:00 UTC, which the reader
    # takes the month from alike
    rows = [
        ("2011-09-01T00:00:00.001000+02:00", "2011-10-01T00:00:00+02:00", 85.4, "none"),
        ("2011-10-01T00:00:00.001000+02:00", "2011-11-01T00:00:00+01:00", 17802.0, "manual"),
    ]
    features = [
        {
            "properties": {
                "parameterId": "acc_precip",
                "from": start,
                "to": end,
                "value": value,
                "qcStatus": qc_status,
                "validity": value < 3_000,
            }
        }
        for start, end, value, qc_status in rows
    ]
    serve(monkeypatch, dmi_api, {"stationValue": json.dumps({"features": features}).encode()})
    request = DmiObservationRequest(
        parameters=[("monthly", "data", "precipitation_amount")],
        start=_day(2011, 9, 1),
        end=_day(2011, 11, 1),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    return stations_result(request, "monthly", "data", "04339").values().all().df


def _dmi_monthly_rain_inside_the_range(
    monkeypatch: pytest.MonkeyPatch,
    drop_nulls: bool = True,  # noqa: FBT001, FBT002
) -> pl.DataFrame:
    # stationValue of 04339, `acc_precip` of `timeResolution=month`, 2012-10 (read 2026-10-16): 3,229.9 mm, `qcStatus:
    # manual`, `validity: false`. It lies inside the 10,000 mm bound of a month, so no range tells it from a wet
    # month and only DMI's own verdict does, which the check `source` reads (GH-3677); the 85.4 mm of September 2012
    # are made up
    rows = [
        ("2012-09-01T00:00:00.001000+02:00", "2012-10-01T00:00:00+02:00", 85.4, "none", True),
        ("2012-10-01T00:00:00.001000+02:00", "2012-11-01T00:00:00+01:00", 3229.9, "manual", False),
    ]
    features = [
        {
            "properties": {
                "parameterId": "acc_precip",
                "from": start,
                "to": end,
                "value": value,
                "qcStatus": qc_status,
                "validity": validity,
            }
        }
        for start, end, value, qc_status, validity in rows
    ]
    serve(monkeypatch, dmi_api, {"stationValue": json.dumps({"features": features}).encode()})
    request = DmiObservationRequest(
        parameters=[("monthly", "data", "precipitation_amount")],
        start=_day(2012, 9, 1),
        end=_day(2012, 11, 1),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    return stations_result(request, "monthly", "data", "04339").values().all().df


def _dmi_daily(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # `acc_precip` of `timeResolution=day` of 22375 (read 2026-10-30): DMI's documentation
    # (https://www.dmi.dk/friedata/dokumentation/climate-data, "Precipitation Codes") says that acc_precip,
    # max_precip_past24h and max_precip_30m return an amount in mm "with the exception of" -0.1: "traces of
    # precipitation, less than 0.1 kg/m2" (GH-3621). The station has nine such days in 2001 (June to October), the only
    # ones of all stations found, and the rows below are those of 2001-06-04 to 2001-06-06 (GH-3638). A trace is 0.0 and
    # keeps `raw:-0.1`, as the trace of KNMI, AEMET and Meteo-France's synop does
    rows = [
        ("2001-06-04T00:00:00.001000+02:00", "2001-06-05T00:00:00+02:00", 2.7),
        ("2001-06-05T00:00:00.001000+02:00", "2001-06-06T00:00:00+02:00", -0.1),
        ("2001-06-06T00:00:00.001000+02:00", "2001-06-07T00:00:00+02:00", 3.5),
    ]
    features = [
        {"properties": {"parameterId": "acc_precip", "from": start, "to": end, "value": value}}
        for start, end, value in rows
    ]
    serve(monkeypatch, dmi_api, {"stationValue": json.dumps({"features": features}).encode()})
    request = DmiObservationRequest(
        parameters=[("daily", "data")],
        start=_day(2001, 6, 4),
        end=_day(2001, 6, 6),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    return stations_result(request, "daily", "data", "22375").values().all().df


def _dmi_monthly(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # `max_snow_depth` of `timeResolution=month` (read 2026-10-31, GH-3622): 24043 has 999.0 cm for September 2020,
    # as has 31259, both marked `validity: true` with 7 values in the calculation. DMI's documentation names no code
    # for it and the 8,490 other monthly and 1,229 annual values run to 138 cm, so it is a sentinel that looks like a
    # depth in a Danish September. The 5 cm below are made up
    rows = [
        ("2020-08-01T00:00:00.001000+02:00", "2020-09-01T00:00:00+02:00", 5.0),
        ("2020-09-01T00:00:00.001000+02:00", "2020-10-01T00:00:00+02:00", 999.0),
    ]
    features = [
        {"properties": {"parameterId": "max_snow_depth", "from": start, "to": end, "value": value}}
        for start, end, value in rows
    ]
    serve(monkeypatch, dmi_api, {"stationValue": json.dumps({"features": features}).encode()})
    request = DmiObservationRequest(
        parameters=[("monthly", "data")],
        start=_day(2020, 8, 1),
        end=_day(2020, 9, 1),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    return stations_result(request, "monthly", "data", "24043").values().all().df


def _rmi_daily(monkeypatch: pytest.MonkeyPatch, drop_nulls: bool = True) -> pl.DataFrame:  # noqa: FBT001, FBT002
    # `aws:aws_1day` of station 6414 (read 2026-10-15): 2003-08-05 is a day of readings, on 2003-08-06 the mean is
    # 110.26 and the maximum 4021 degrees, which no thermometer read, and `validated` is false for both (GH-2797). The
    # other attributes are left out, the reader taking what it maps. Station 6477, 2016-12-24 (read 2026-10-17): the
    # sunshine reads 1,440 minutes, a full day in December, inside every range, from a sensor that was stuck from
    # 2016-04-30 to 2017-05-31 (GH-3031), `validated` false; the stub serves it for the station of the rest
    day = {
        "temp_avg": 24.03,
        "temp_max": 31.6,
        "temp_min": 16.14,
        "wind_gusts_speed": 7.65,
        "qc_flags": json.dumps({"validated": {"TEMP_AVG": False, "TEMP_MAX": False, "TEMP_MIN": False}}),
    }
    features = [
        {"properties": {"timestamp": "2003-08-05T00:00:00Z", **day}},
        {
            "properties": {
                "timestamp": "2003-08-06T00:00:00Z",
                **day,
                "temp_avg": 110.26,
                "temp_max": 4021,
                "temp_min": 16.84,
                "wind_gusts_speed": 5.24,
            }
        },
    ]
    features.append(
        {
            "properties": {
                "timestamp": "2016-12-24T00:00:00Z",
                "temp_avg": 7.0,
                "sun_duration": 1440,
                "qc_flags": json.dumps({"validated": {"TEMP_AVG": False, "SUN_DURATION": False}}),
            }
        }
    )
    body = json.dumps({"numberMatched": len(features), "features": features}).encode()
    serve(monkeypatch, rmi_api, {"aws:aws_1day": body})
    request = RmiObservationRequest(
        parameters=[("daily", "data")],
        start=_day(2003, 8, 5),
        end=_day(2016, 12, 25),
        settings=_settings(),
        options=_options(drop_nulls),
    )
    return stations_result(request, "daily", "data", "6477").values().all().df


STUBS = [
    ValueStub(
        "chmi/observation daily/data",
        _chmi_wind,
        reading=("wind_direction_gust_max", 100.0),
        tokens=(("wind_direction_gust_max", "0.0", None),),
        flagged=(("wind_direction_gust_max", None, "0,raw:0.0"),),
    ),
    ValueStub(
        "hungaromet/observation 10_minutes/data",
        _hungaromet_wind,
        reading=("wind_speed_mean", 0.8),
        sentinels=(("wind_speed_mean", -999.0),),
        tokens=(("wind_speed_mean", "-999", None),),
    ),
    ValueStub(
        "hungaromet/observation daily/rain",
        _hungaromet_rain,
        reading=("snow_depth", 1.0),
        # -1, -2 and -3 are codes of the depth (not measurable, under 0.5 cm, patches), -999 is the gap of the source
        sentinels=(("snow_depth", -999.0), ("snow_depth", -3.0)),
        tokens=(("snow_depth", "-999", None), ("snow_depth", "-3", None)),
    ),
    ValueStub(
        "nrcs/snotel daily/temperature_air",
        _nrcs_snotel,
        reading=("temperature_air", 10.0),
        flagged=(
            ("temperature_air", 10.0, "V,qa:P"),
            ("temperature_air", None, "M,qa:P"),
            ("temperature_air", 15.0, "V,qa:A"),
        ),
    ),
    ValueStub(
        "ipma/observation hourly/data",
        _ipma,
        reading=("temperature_air_mean_2m", 21.5),
        sentinels=(
            ("temperature_air_mean_2m", -99.0),
            ("humidity_relative_mean", -99.0),
            ("precipitation_amount", -99.0),
        ),
        tokens=(
            ("temperature_air_mean_2m", "-99.0", None),
            ("humidity_relative_mean", "-99.0", None),
            ("precipitation_amount", "-99.0", None),
            ("wind_direction", "-99.0", None),
            # the calm code, which is no direction
            ("wind_direction", "0", None),
        ),
        empty_at=_day(2026, 10, 10, 13),
    ),
    ValueStub(
        "dwd/observation daily/climate_summary",
        _dwd_daily_climate_summary,
        reading=("temperature_air_mean_2m", 2.9),
        sentinels=(("temperature_air_mean_2m", -999.0), ("precipitation_amount", -999.0)),
        tokens=(("temperature_air_mean_2m", "-999", None), ("precipitation_amount", "-999", None)),
        empty_at=_day(2025, 1, 2),
    ),
    ValueStub(
        "dwd/observation hourly/moisture",
        _dwd_hourly_moisture,
        reading=("temperature_air_2m", -0.1),
        sentinels=(
            ("humidity_absolute", -99.9),
            ("humidity_relative", -99.9),
            ("pressure_vapor", -99.9),
            ("temperature_dew_point_2m", -99.9),
            ("temperature_wet_2m", -99.9),
        ),
        tokens=(
            ("humidity_absolute", "-99.9", None),
            ("humidity_relative", "-99.9", None),
            ("pressure_vapor", "-99.9", None),
            ("temperature_dew_point_2m", "-99.9", None),
            ("temperature_wet_2m", "-99.9", None),
        ),
        # GH-2699, GH-3139, GH-3676: the pressure of a file that holds one value, or one that changed once, is kept
        # and flagged: the check `stuck` is soft by default, and so are the air temperature and the dew point that hold
        # one value for 498 hours (GH-3681)
        suspects=(
            ("pressure_air_site", 995.9, "stuck"),
            ("pressure_air_site", 996.4, "stuck"),
            ("temperature_air_2m", -0.2, "stuck"),
            ("temperature_dew_point_2m", -0.9, "stuck"),
        ),
    ),
    ValueStub(
        "dwd/observation hourly/moisture (stuck hard)",
        _dwd_hourly_moisture,
        reading=("temperature_air_2m", -0.1),
        tokens=(
            # the pressure of a file that holds one value, or one that changed once, is null with the text the file
            # wrote, where the check `stuck` is hard, and so are the air temperature and the dew point that hold one
            # value for 498 hours (GH-3681)
            ("pressure_air_site", "995.9", None),
            ("pressure_air_site", "996.4", None),
            ("temperature_air_2m", "-0.2", None),
            ("temperature_dew_point_2m", "-0.9", None),
        ),
        verdicts=(
            ("pressure_air_site", "995.9", "stuck"),
            ("pressure_air_site", "996.4", "stuck"),
            ("temperature_air_2m", "-0.2", "stuck"),
            ("temperature_dew_point_2m", "-0.9", "stuck"),
        ),
        plausibility=(("stuck", "hard"),),
    ),
    ValueStub(
        "dwd/observation hourly/temperature_air (a spike)",
        _dwd_hourly_temperature_air_spike,
        reading=("temperature_air_2m", 12.0),
        # the air of an hour that jumps to 0.0 and back is kept and flagged: the check `step` is soft by default
        suspects=(("temperature_air_2m", 0.0, "step"),),
    ),
    ValueStub(
        "dwd/observation hourly/temperature_air (step hard)",
        _dwd_hourly_temperature_air_spike,
        reading=("temperature_air_2m", 12.0),
        # the same hour is null with the text the file wrote, where the check `step` is hard
        tokens=(("temperature_air_2m", "0.0", None),),
        verdicts=(("temperature_air_2m", "0.0", "step"),),
        plausibility=(("step", "hard"),),
    ),
    ValueStub(
        "dwd/observation daily/climate_summary (a mean wind above the gust)",
        _dwd_daily_climate_summary_mean_above_gust,
        reading=("temperature_air_mean_2m", 7.1),
        # both readings of the pair are kept and flagged: the check `relations` is soft by default
        suspects=(("wind_gust_max", 4.8, "relations"), ("wind_speed_mean", 4.9, "relations")),
    ),
    ValueStub(
        "dwd/observation daily/climate_summary (relations hard)",
        _dwd_daily_climate_summary_mean_above_gust,
        reading=("temperature_air_mean_2m", 7.1),
        # the same pair is null with the text the file wrote, both of them, where the check `relations` is hard
        tokens=(("wind_gust_max", "4.8", None), ("wind_speed_mean", "4.9", None)),
        verdicts=(("wind_gust_max", "4.8", "relations"), ("wind_speed_mean", "4.9", "relations")),
        plausibility=(("relations", "hard"),),
    ),
    ValueStub(
        "dwd/observation daily/climate_summary (sunshine beyond the day)",
        _dwd_daily_climate_summary_sunshine_beyond_the_day,
        reading=("temperature_air_mean_2m", -8.0),
        # 11.0 hours on a day of 10.28 hours at the summit are kept and flagged: `relations` is soft by default
        suspects=(("sunshine_duration", 11.0, "relations"),),
    ),
    ValueStub(
        "dwd/observation daily/climate_summary (sunshine beyond the day, hard)",
        _dwd_daily_climate_summary_sunshine_beyond_the_day,
        reading=("temperature_air_mean_2m", -8.0),
        # the same day is null with the text the file wrote where the check `relations` is hard
        tokens=(("sunshine_duration", "11.0", None),),
        verdicts=(("sunshine_duration", "11.0", "relations"),),
        plausibility=(("relations", "hard"),),
    ),
    ValueStub(
        "dwd/observation hourly/wind",
        _dwd_hourly_wind,
        reading=("wind_direction_mean", 250.0),
        # a 0 beside a wind that blows stays, so no 0 is a sentinel of all rows (GH-3222)
        sentinels=(("wind_direction_mean", 990.0),),
        tokens=(("wind_direction_mean", "990", None), ("wind_direction_mean", "0", None)),
    ),
    ValueStub(
        "dwd/observation hourly/wind_synop",
        _dwd_hourly_wind_synop,
        reading=("wind_direction", 360.0),
        sentinels=(("wind_direction", 0.0),),
        tokens=(("wind_direction", "0", None),),
    ),
    ValueStub(
        "dwd/observation subdaily/wind",
        _dwd_subdaily_wind,
        # 24 of the 32-point rose is a west wind, 270 degrees (GH-2808)
        reading=("wind_direction", 270.0),
        tokens=(("wind_direction", "0", None),),
    ),
    ValueStub(
        "dwd/observation 10_minutes/wind",
        _dwd_10_minutes_wind,
        # no sentinel: a 0 beside a wind that blows is a bearing here
        reading=("wind_direction_mean", 360.0),
        tokens=(("wind_direction_mean", "0", None),),
    ),
    ValueStub(
        "dwd/observation 10_minutes/urban_wind",
        _dwd_10_minutes_urban_wind,
        reading=("wind_direction_mean", 360.0),
        sentinels=(("wind_direction_mean", 0.0),),
        tokens=(("wind_direction_mean", "0", None),),
    ),
    ValueStub(
        "dwd/observation hourly/urban_wind",
        _dwd_hourly_urban_wind,
        reading=("wind_direction_mean", 360.0),
        sentinels=(("wind_direction_mean", 0.0),),
        tokens=(("wind_direction_mean", "0", None),),
    ),
    ValueStub(
        "dwd/observation 10_minutes/urban_temperature_air (a humidity of 0.0)",
        _dwd_10_minutes_urban_humidity_dropout,
        reading=("humidity_relative", 32.0),
        sentinels=(("humidity_relative", 0.0),),
        tokens=(("humidity_relative", "0.00", None),),
        verdicts=(("humidity_relative", "0.00", "range"),),
    ),
    ValueStub(
        "dwd/observation hourly/urban_wind (a speed below 0)",
        _dwd_hourly_urban_wind_below_zero,
        reading=("wind_speed_mean", 8.3),
        sentinels=(("wind_speed_mean", -0.8),),
        tokens=(("wind_speed_mean", "-0.80", None),),
        verdicts=(("wind_speed_mean", "-0.80", "range"),),
    ),
    ValueStub(
        "dwd/observation hourly/pressure",
        _dwd_hourly_pressure_typo,
        reading=("pressure_air_sea_level", 1009.4),
        sentinels=(("pressure_air_site", 1093.3),),
        tokens=(("pressure_air_site", "1093.3", None),),
        verdicts=(("pressure_air_site", "1093.3", "elevation"),),
    ),
    ValueStub(
        "dwd/observation hourly/pressure (the Zugspitze, 2,956 m)",
        _dwd_hourly_pressure_zugspitze,
        reading=("pressure_air_site", 713.0),
        sentinels=(("pressure_air_site", 908.6), ("pressure_air_site", 968.6)),
        tokens=(("pressure_air_site", "908.6", None), ("pressure_air_site", "968.6", None)),
        verdicts=(("pressure_air_site", "908.6", "elevation"), ("pressure_air_site", "968.6", "elevation")),
    ),
    ValueStub(
        "dwd/observation 10_minutes/urban_solar",
        _dwd_10_minutes_urban_solar,
        # hours in the file and in the output: 0.17 h; the J/cm² of the radiation are MJ/m² in the output
        reading=("sunshine_duration", 0.17),
        sentinels=(("radiation_global", -9.99), ("sunshine_duration", -999.0)),
        tokens=(("radiation_global", "-999", None), ("sunshine_duration", "-999", None)),
    ),
    ValueStub(
        "dwd/observation 10_minutes/wind_extreme",
        _dwd_10_minutes_extreme_wind,
        reading=("wind_gust_max", 4.1),
        tokens=(("wind_direction_gust_max", "0", None),),
    ),
    ValueStub(
        "dwd/observation hourly/weather_phenomena",
        _dwd_hourly_weather_phenomena,
        reading=("weather", 61.0),
        sentinels=(("weather", -1.0),),
        tokens=(("weather", "-1", None),),
    ),
    ValueStub(
        "dwd/observation hourly/precipitation",
        _dwd_hourly_precipitation,
        reading=("precipitation_amount", 0.4),
        sentinels=(("precipitation_form", 9.0),),
        tokens=(("precipitation_form", "9", None),),
    ),
    ValueStub(
        "dwd/observation hourly/cloudiness",
        _dwd_hourly_cloudiness,
        reading=("cloud_cover_total", 50.0),
        # in eighths the -1 converts to -12.5 % of the sky
        sentinels=(("cloud_cover_total", -12.5),),
        tokens=(("cloud_cover_total", "-1", None),),
    ),
    ValueStub(
        "dwd/observation hourly/cloud_type",
        _dwd_hourly_cloud_type,
        reading=("cloud_type_layer1", 7.0),
        # the -1 is no type; it read as a value of the type, and beside it as -12.5 % of the sky
        sentinels=(("cloud_type_layer1", -1.0), ("cloud_cover_layer1", -12.5)),
        tokens=(("cloud_type_layer1", "-1", None), ("cloud_cover_layer1", "-1", None)),
    ),
    ValueStub(
        "geosphere/observation daily/data",
        _geosphere_daily,
        reading=("precipitation_amount", 0.3),
        sentinels=(("precipitation_amount", -1.0), ("snow_depth_manual", -1.0)),
        # a day without precipitation or snow reads 0.0, and the code stays beside it as the source writes it
        tokens=(("precipitation_amount", "-1.0", 0.0), ("snow_depth_manual", "-1", 0.0)),
        # the flag is the first token, the code of the sentinel the last
        flagged=(
            ("precipitation_amount", 0.3, "20"),
            ("precipitation_amount", 0.0, "20,raw:-1.0"),
            ("precipitation_amount", 0.0, "20"),
            ("snow_depth_manual", 4.0, "20"),
            ("snow_depth_manual", 0.0, "20,raw:-1"),
            ("snow_depth_manual", 2.0, None),
        ),
    ),
    ValueStub(
        "geosphere/observation daily/data of 1991",
        _geosphere_daily_1991,
        reading=("precipitation_amount", 0.4),
        sentinels=(("precipitation_amount", -1.0),),
        # the 1991 array has no gap: the code is the whole number -1, and the token says so (the 2024 stub has -1.0)
        tokens=(("precipitation_amount", "-1", 0.0),),
        # no flag (null), so the token is all `quality_flags` holds
        flagged=(
            ("precipitation_amount", 0.4, None),
            ("precipitation_amount", 0.0, "raw:-1"),
            ("precipitation_amount", 0.6, None),
        ),
    ),
    ValueStub(
        "geosphere/observation 10_minutes/data",
        _geosphere_10min,
        reading=("precipitation_amount", 0.0),
        # the source writes no sentinel in this window: the stub holds the flags of real readings, one code each
        flagged=(
            ("precipitation_amount", 0.0, "12"),
            ("precipitation_amount", 0.0, "21"),
            ("precipitation_amount", 0.0, "22"),
        ),
    ),
    ValueStub(
        "geosphere/observation hourly/data",
        _geosphere_hourly,
        reading=("wind_direction_mean", 38.0),
        sentinels=(("wind_direction_mean", 0.0),),
        tokens=(("wind_direction_mean", "0", None),),
        # the calm keeps its flag too; `pred` is null all day, flag and value
        flagged=(
            ("wind_direction_mean", 9.0, "10"),
            ("wind_direction_mean", None, "10,raw:0"),
            ("wind_speed_mean", 0.0, "10"),
            ("pressure_air_sea_level", None, None),
        ),
    ),
    ValueStub(
        "noaa/ghcn hourly/data",
        _ghcn_hourly,
        reading=("wind_direction", 90.0),
        sentinels=(
            ("wind_direction", 999.0),
            ("precipitation_amount_since_last_routine_report", -9999.0),
        ),
        tokens=(
            ("wind_direction", "999", None),
            ("wind_direction", "0", None),
            ("precipitation_amount_since_last_routine_report", "-9999", None),
            ("temperature_air_2m", "-None", None),
        ),
    ),
    ValueStub(
        "noaa/ghcn daily/data",
        _ghcn_daily,
        reading=("wind_direction_mean", 189.0),
        sentinels=(("wind_direction_mean", 0.0), ("wind_speed_mean", -999.9)),
        tokens=(("wind_direction_mean", "0", None), ("wind_speed_mean", "-9999", None)),
    ),
    ValueStub(
        "noaa/ghcn daily/gusts",
        _ghcn_daily_gusts,
        reading=("wind_direction_gust_max", 360.0),
        # the 0 beside a speed of 0 is no direction and null; the one beside a wind that blows is a reading and stays
        tokens=(("wind_direction_gust_max", "0", None),),
    ),
    ValueStub(
        "metoffice/observation daily/rain",
        _metoffice_daily_rain,
        reading=("precipitation_amount", 3.7),
        tokens=(("precipitation_amount", "NA", None),),
        empty_at=_day(2000, 1, 2),
    ),
    ValueStub(
        "metoffice/observation daily/rain (status suspect)",
        _metoffice_daily_rain_suspect,
        reading=("precipitation_amount", 3.7),
        tokens=(("precipitation_amount", "NA", None),),
        # MIDAS's own verdict, the status digit of `MESQL`, which the check `source` flags and leaves the value
        suspects=(("precipitation_amount", 3.7, "source"),),
        empty_at=_day(2000, 1, 2),
    ),
    ValueStub(
        "metoffice/observation hourly/weather",
        _metoffice_hourly_weather,
        reading=("wind_direction_mean_last_10min", 250.0),
        # the oktas are converted to percent on their way
        sentinels=(("wind_direction_mean_last_10min", 0.0), ("cloud_cover_total", 112.5)),
        tokens=(("wind_direction_mean_last_10min", "0", None), ("cloud_cover_total", "9", None)),
    ),
    ValueStub(
        "metoffice/observation hourly/wind",
        _metoffice_hourly_wind,
        reading=("wind_direction_mean", 250.0),
        # the 999 is a code, no bearing (GH-3909); the 0 beside a speed of 0 is a calm
        sentinels=(("wind_direction_mean", 999.0), ("wind_direction_mean", 0.0)),
        tokens=(("wind_direction_mean", "999", None), ("wind_direction_mean", "0", None)),
    ),
    ValueStub(
        "metno/frost hourly/data",
        _metno_frost_hourly,
        reading=("cloud_cover_total", 50.0),
        # the cloud cover is converted from eighths to percent on its way
        sentinels=(
            ("cloud_cover_total", 112.5),
            ("snow_depth", -1.0),
            ("snow_depth", -3.0),
            ("wind_direction_mean_last_10min", -3.0),
            # a calm: the 0 beside a speed of 0 (GH-3833)
            ("wind_direction_mean_last_10min", 0.0),
        ),
        tokens=(
            ("cloud_cover_total", "9", None),
            ("snow_depth", "-1", 0.0),
            # not a depth: it was returned as -3 cm, a number inside the range of the parameter
            ("snow_depth", "-3", None),
            # null before as well, as `rejected:range,raw:-3` by the range check; now the code and nothing else
            ("wind_direction_mean_last_10min", "-3", None),
            ("wind_direction_mean_last_10min", "0", None),
        ),
    ),
    ValueStub(
        "metno/frost 6_hours/data",
        _metno_frost_6_hours,
        reading=("precipitation_amount", 1.3),
        # the -1 is a dry period, a sum of zero, which the range check no longer takes for a reading below 0 mm
        sentinels=(("precipitation_amount", -1.0),),
        tokens=(("precipitation_amount", "-1", 0.0),),
    ),
    ValueStub(
        "metno/frost 6_hours/data (before 1982)",
        _metno_frost_6_hours_before_1982,
        reading=("precipitation_amount", 0.5),
        # before the cut-off year the -1 is a code of no information: null, with the code in the flags
        sentinels=(("precipitation_amount", -1.0),),
        tokens=(("precipitation_amount", "-1", None),),
    ),
    ValueStub(
        "metno/frost hourly/data (precipitation)",
        _metno_frost_hourly_precipitation,
        reading=("precipitation_amount", 0.5),
        sentinels=(("precipitation_amount", -1.0),),
        tokens=(("precipitation_amount", "-1", 0.0),),
    ),
    ValueStub(
        "metno/frost daily/data (precipitation)",
        _metno_frost_daily_precipitation,
        reading=("precipitation_amount", 1.0),
        # the daily -1 is a sum of zero, as Frost states (GH-3820)
        sentinels=(("precipitation_amount", -1.0),),
        tokens=(("precipitation_amount", "-1", 0.0),),
    ),
    ValueStub(
        "metno/frost daily/data (precipitation, weekly reader)",
        _metno_frost_daily_precipitation_weekly_reader,
        reading=("precipitation_amount", 31.5),
        # the -1 of a day nobody read is no value: null, with the code in the flags (GH-3820)
        sentinels=(("precipitation_amount", -1.0),),
        tokens=(("precipitation_amount", "-1", None),),
    ),
    ValueStub(
        "knmi/observation daily/data",
        _knmi_daily,
        reading=("temperature_air_mean_2m", 3.2),
        # the cloud cover is converted from octants to percent; the sunshine duration is in hours, as the file has it
        sentinels=(("precipitation_amount", -1.0), ("sunshine_duration", -1.0), ("cloud_cover_total_mean", 112.5)),
        tokens=(
            ("temperature_air_mean_2m", "NaN", None),
            ("precipitation_amount", "-1", 0.0),
            ("sunshine_duration", "-1", 0.0),
            ("cloud_cover_total_mean", "9", None),
        ),
    ),
    ValueStub(
        "knmi/observation 10_minutes/data",
        _knmi_10_minutes,
        reading=("wind_direction_mean", 250.0),
        # the octants are converted to percent on their way
        sentinels=(("cloud_cover_total", 112.5),),
        tokens=(("cloud_cover_total", "9", None), ("wind_direction_mean", "NaN", None)),
    ),
    ValueStub(
        "knmi/observation hourly/data",
        _knmi_hourly,
        reading=("wind_direction_mean_last_10min", 250.0),
        # 0 is a calm and 990 a variable wind, neither a bearing (GH-2850)
        # the octants are converted to percent on their way
        sentinels=(
            ("wind_direction_mean_last_10min", 0.0),
            ("wind_direction_mean_last_10min", 990.0),
            ("cloud_cover_total", 112.5),
            ("precipitation_amount", -1.0),
            ("sunshine_duration", -1.0),
        ),
        # a trace of precipitation or of sunshine is 0.0 with the code beside it
        tokens=(
            ("temperature_air_2m", "NaN", None),
            ("wind_direction_mean_last_10min", "0", None),
            ("wind_direction_mean_last_10min", "990", None),
            ("cloud_cover_total", "9", None),
            ("precipitation_amount", "-1", 0.0),
            ("sunshine_duration", "-1", 0.0),
        ),
    ),
    ValueStub(
        "knmi/observation monthly/data",
        _knmi_monthly,
        reading=("wind_direction_mean", 231.0),
        # the octants are converted to percent on their way
        sentinels=(("wind_direction_mean", 0.0), ("cloud_cover_total_mean", 112.5)),
        tokens=(
            ("temperature_air_mean_2m", "NaN", None),
            ("wind_direction_mean", "0", None),
            ("cloud_cover_total_mean", "9", None),
        ),
    ),
    ValueStub(
        "knmi/observation annual/data",
        _knmi_annual,
        reading=("temperature_air_mean_2m", 10.9),
        sentinels=(("wind_direction_mean", 0.0),),
        tokens=(("temperature_air_mean_2m", "NaN", None), ("wind_direction_mean", "0", None)),
    ),
    ValueStub(
        "fmi/observation hourly/data",
        _fmi_hourly,
        reading=("temperature_air_2m", -3.5),
        sentinels=(("precipitation_amount", -1.0),),
        tokens=(
            ("temperature_air_2m", "NaN", None),
            ("precipitation_amount", "-1.0", 0.0),
            ("wind_direction_mean_last_10min", "0.0", None),
        ),
    ),
    ValueStub(
        "nws/observation hourly/data",
        _nws_hourly,
        reading=("wind_direction_mean_last_2min", 360.0),
        sentinels=(("wind_direction_mean_last_2min", 0.0),),
        # a calm is no direction; the speed of 0 is a reading
        tokens=(("wind_direction_mean_last_2min", "0", None),),
    ),
    ValueStub(
        "nws/observation hourly/data (wind speed rejected by MADIS)",
        _nws_hourly_rejected,
        reading=("wind_direction_mean_last_2min", 360.0),
        sentinels=(("wind_direction_mean_last_2min", 0.0),),
        tokens=(("wind_direction_mean_last_2min", "0", None),),
        # MADIS's own verdict on the speed, which the check `source` flags and leaves the value
        suspects=(("wind_speed_mean_last_2min", 2.6, "source"), ("wind_speed_mean_last_2min", 0.0, "source")),
    ),
    ValueStub(
        "smhi/observation hourly/data",
        _smhi_hourly,
        reading=("wind_direction_mean_last_10min", 360.0),
        # the percent stays percent on its way: 113 % is the 9 oktas of an obscured sky
        sentinels=(("cloud_cover_total", 113.0),),
        tokens=(("wind_direction_mean_last_10min", "0", None), ("cloud_cover_total", "113", None)),
    ),
    ValueStub(
        "smhi/observation hourly/cloudiness, temperature_extreme and solar",
        _smhi_hourly_more,
        reading=("temperature_air_min_2m_last_12h", 9.4),
        # the oktas are converted to percent on their way
        sentinels=(("cloud_cover_layer1", -12.5), ("cloud_cover_layer1", 112.5), ("cloud_height_layer1", 0.0)),
        tokens=(
            ("cloud_cover_layer1", "-1", None),
            ("cloud_cover_layer1", "9", None),
            ("cloud_cover_layer1", "15", None),
            ("cloud_height_layer1", "0", None),
            ("cloud_height_layer2", "0", None),
        ),
    ),
    ValueStub(
        "smhi/observation 15_minutes/data",
        _smhi_15_minutes,
        reading=("precipitation_amount", 0.4),
        sentinels=(("precipitation_amount", -0.1),),
        tokens=(("precipitation_amount", "-0.1", None),),
        verdicts=(("precipitation_amount", "-0.1", "range"),),
    ),
    ValueStub(
        "meteoswiss/observation 10_minutes/data",
        _meteoswiss_10_minutes,
        reading=("wind_direction_mean", 360.0),
        # a calm has no direction; a 0 beside a wind that blows stays
        tokens=(("wind_direction_mean", "0", None),),
    ),
    ValueStub(
        "dwd/road 15_minutes/data",
        _dwd_road,
        reading=("temperature_surface", -25.0),
        # no sensor reads -75 C: null, with the kelvin DWD wrote, in the surface and in the air (a code of the source,
        # no verdict of a check); nor 0.4 % of humidity, nor a road 30 K warmer than the air at midnight (GH-3624)
        sentinels=(
            ("temperature_surface", -75.0),
            ("temperature_air", -75.0),
            ("temperature_surface", 27.0),
            ("humidity_relative", 0.4),
        ),
        tokens=(
            ("temperature_surface", "198.15", None),
            ("temperature_air", "198.15", None),
            ("temperature_surface", "300.15", None),
            ("humidity_relative", "0.4", None),
        ),
        verdicts=(("temperature_surface", "300.15", "consistency"), ("humidity_relative", "0.4", "range")),
    ),
    ValueStub(
        "dmi/observation hourly/data",
        _dmi_hourly,
        reading=("wind_direction_mean", 250.0),
        sentinels=(("wind_direction_mean", 0.0), ("cloud_cover_total", 112.0)),
        tokens=(("wind_direction_mean", "0", None), ("cloud_cover_total", "112", None)),
        verdicts=(("cloud_cover_total", "112", "range"),),
    ),
    ValueStub(
        "dmi/observation daily/data",
        _dmi_daily,
        reading=("precipitation_amount", 3.5),
        # the trace is no missing value: it is 0.0, with the text DMI wrote
        tokens=(("precipitation_amount", "-0.1", 0.0),),
    ),
    ValueStub(
        "dmi/observation monthly/data",
        _dmi_monthly,
        reading=("snow_depth_max", 5.0),
        # DMI's 999.0 for a month of September is no snow depth: null, with the text DMI wrote
        sentinels=(("snow_depth_max", 999.0),),
        tokens=(("snow_depth_max", "999", None),),
    ),
    ValueStub(
        "dmi/observation monthly/data (rain)",
        _dmi_monthly_rain,
        reading=("precipitation_amount", 85.4),
        # a sum no gauge produced is no sentinel: it is outside the range of its parameter
        sentinels=(("precipitation_amount", 17802.0),),
        tokens=(("precipitation_amount", "17802", None),),
        verdicts=(("precipitation_amount", "17802", "range"),),
    ),
    ValueStub(
        "dmi/observation monthly/data (rain, range soft)",
        _dmi_monthly_rain,
        reading=("precipitation_amount", 85.4),
        # a sum no gauge produced is kept where the check `range` is soft, and flagged, with DMI's verdict beside it
        suspects=(("precipitation_amount", 17802.0, "range+source"),),
        plausibility=(("range", "soft"),),
    ),
    ValueStub(
        "dmi/observation monthly/data (rain, source hard)",
        _dmi_monthly_rain,
        reading=("precipitation_amount", 85.4),
        # the verdicts of `range` and `source` on one number are one token, as both are hard
        sentinels=(("precipitation_amount", 17802.0),),
        tokens=(("precipitation_amount", "17802", None),),
        verdicts=(("precipitation_amount", "17802", "range+source"),),
        plausibility=(("source", "hard"),),
    ),
    ValueStub(
        "dmi/observation monthly/data (rain inside the range)",
        _dmi_monthly_rain_inside_the_range,
        reading=("precipitation_amount", 85.4),
        # a month inside the range that DMI marks `validity: false` is DMI's own verdict, which the check `source` flags
        suspects=(("precipitation_amount", 3229.9, "source"),),
    ),
    ValueStub(
        "dmi/observation monthly/data (rain inside the range, source hard)",
        _dmi_monthly_rain_inside_the_range,
        reading=("precipitation_amount", 85.4),
        # ... and, where the check is hard, nulls, keeping the number DMI wrote
        tokens=(("precipitation_amount", "3229.9", None),),
        verdicts=(("precipitation_amount", "3229.9", "source"),),
        plausibility=(("source", "hard"),),
    ),
    ValueStub(
        "rmi/observation daily/data",
        _rmi_daily,
        reading=("temperature_air_min_2m", 16.84),
        sentinels=(("temperature_air_mean_2m", 110.26), ("temperature_air_max_2m", 4021.0)),
        tokens=(
            ("temperature_air_mean_2m", "110.26", None),
            ("temperature_air_max_2m", "4021", None),
        ),
        verdicts=(("temperature_air_mean_2m", "110.26", "range"), ("temperature_air_max_2m", "4021", "range")),
        # the sunshine of a day of 1,440 minutes of a station whose sensor was dead is kept, flagged `suspect:stuck`
        suspects=(("sunshine_duration", 24.0, "stuck"),),
    ),
    ValueStub(
        "rmi/observation daily/data (stuck hard)",
        _rmi_daily,
        reading=("temperature_air_min_2m", 16.84),
        tokens=(("sunshine_duration", "1440", None),),
        verdicts=(
            ("sunshine_duration", "1440", "stuck"),
            ("temperature_air_mean_2m", "110.26", "range"),
            ("temperature_air_max_2m", "4021", "range"),
        ),
        plausibility=(("stuck", "hard"),),
    ),
    ValueStub(
        "noaa/ghcn daily/gust not reported",
        _ghcn_daily_gust_not_reported,
        reading=("wind_gust_max", 8.6),
        # the gust of 0 of flag C is none, and so is the direction beside it
        sentinels=(("wind_gust_max", 0.0),),
        tokens=(("wind_gust_max", "0", None), ("wind_direction_gust_max", "0", None)),
    ),
    ValueStub(
        "eccc/observation daily/data",
        _eccc_daily,
        reading=("wind_gust_max", 16.6667),
        # the gust is converted from km/h to m/s on its way
        sentinels=(("wind_gust_max", 0.0),),
        tokens=(("wind_gust_max", "0", None), ("wind_direction_gust_max", "0", None)),
    ),
    ValueStub(
        "eccc/observation hourly/data",
        _eccc_hourly,
        reading=("wind_direction_mean_last_2min", 310.0),
        # a calm has no direction; the speed of 0 is a reading
        sentinels=(("wind_direction_mean_last_2min", 0.0),),
        tokens=(("wind_direction_mean_last_2min", "0", None),),
    ),
    ValueStub(
        "aemet/observation hourly/data",
        _aemet_hourly,
        reading=("wind_direction_mean_last_10min", 250.0),
        # a calm, the 0 beside a mean speed of 0
        sentinels=(("wind_direction_mean_last_10min", 0.0),),
        tokens=(("wind_direction_mean_last_10min", "0", None),),
    ),
    ValueStub(
        "aemet/observation daily/data",
        _aemet_daily,
        reading=("temperature_air_mean_2m", 5.3),
        sentinels=(("wind_direction_gust_max", 990.0), ("wind_direction_gust_max", 880.0)),
        # a trace is 0.0 with the code beside it; a variable direction (99) or none given (88, "sin dato") has no
        # direction
        tokens=(
            ("wind_direction_gust_max", "99", None),
            ("wind_direction_gust_max", "88", None),
            ("precipitation_amount", "Ip", 0.0),
        ),
    ),
    ValueStub(
        "dwd/derived hourly/radiation_global",
        _dwd_derived_radiation,
        # the J/cm² of the file are MJ/m² in the output: 103 J/cm² is 1.03, the sentinels -9.99 and -99.99
        reading=("radiation_global", 1.03),
        sentinels=(("radiation_global", -9.99), ("radiation_global", -99.99)),
        tokens=(
            ("radiation_global", "-999", None),
            ("radiation_global_uncertainty", "-999", None),
            ("radiation_global", "-9999", None),
        ),
        empty_at=_day(2025, 4, 9, 1),
    ),
    ValueStub(
        "dwd/mosmix hourly/small",
        _dwd_mosmix,
        reading=("temperature_air_2m", 2.0),
        tokens=(("temperature_air_2m", "-", None), ("temperature_dew_point_2m", "-", None)),
    ),
    ValueStub(
        "dwd/mosmix hourly/snow",
        _dwd_mosmix_snow,
        reading=("snow_depth", 46.0),
        tokens=(
            ("snow_depth", "-", None),
            ("snow_depth", "-0.02", 0.0),
            ("snow_depth_new_last_3h", "-", None),
        ),
        verdicts=(("snow_depth", "-0.02", "floor"),),
    ),
    ValueStub(
        "dwd/dmo hourly/icon",
        _dwd_dmo,
        reading=("temperature_air_2m", 2.0),
        tokens=(
            ("temperature_air_2m", "-", None),
            ("temperature_dew_point_2m", "-", None),
            ("precipitation_amount_last_1h", "-0.02", 0.0),
            ("radiation_global", "-0.16", 0.0),
        ),
        verdicts=(
            ("precipitation_amount_last_1h", "-0.02", "floor"),
            ("radiation_global", "-0.16", "floor"),
        ),
    ),
    ValueStub(
        "dwd/pollen daily/data",
        _dwd_pollen,
        reading=("pollen_load_birch", 1.5),
        # DWD's marker of a day without a value, which is outside the 0 to 3 of the scale
        sentinels=(("pollen_load_birch", -1.0),),
        tokens=(("pollen_load_birch", "-1", None),),
    ),
    ValueStub(
        "dwd/poi hourly/data",
        _dwd_poi,
        reading=("temperature_air_2m", 15.3),
        # the percent stays percent on its way
        sentinels=(("cloud_cover_total", 113.0), ("cloud_cover_total", 126.0)),
        tokens=(
            ("cloud_cover_total", "---", None),
            ("cloud_cover_total", "113", None),
            ("cloud_cover_total", "126", None),
            ("wind_direction_mean_last_10min", "0", None),
        ),
    ),
    ValueStub(
        "dwd/swsmos hourly/data",
        _dwd_swsmos,
        reading=("temperature_air", 6.2),
        tokens=(("temperature_air", "---", None),),
    ),
    ValueStub(
        "dwd/uvi daily/data",
        _dwd_uvi,
        reading=("uv_index_max", 1.0),
        tokens=(("uv_index_max", "---", None),),
    ),
    # Météo-France's climatological files, as audited in GH-2719 and GH-2720. RR (6 minutes, daily, monthly) and RR1
    # (hourly) hold no code: the descriptions (the descriptif_champs files and the climatologie-*-descriptif PDFs)
    # define none, and 1.9 billion rows of 2158 raw files (the daily RR-T-Vent and the monthly files of every
    # department; the hourly ones of every department up to 1999 and from 2020, and of the overseas and a few mainland
    # ones for 2000 to 2019; the 6 minute ones likewise from 2020 and for 2000 to 2019) have a minimum of 0.0, no
    # negative value and nothing that is not a number. A trace is a 0.0: RR1 = 0.0 comes with a precipitation duration
    # DRR1 > 0 in 414,235 hourly rows of 2020 to 2024. DD and DXY (hourly) and DXI (daily) hold a code 0, and DD a code
    # 999, neither in the descriptions: 0, which has no place on a compass 'en rose de 360' where 360 is the north,
    # mostly next to FF, FXY or FXI = 0 (99.97 %, 99.9 % and 98.8 %), and 999, as the swell direction DIRHOULE writes
    # for 'variable', in six rows of Kerguelen and Nouvelle-Amsterdam, 1965 to 1967. One row lies outside 0 to 360
    # without a description, with a quality code of 1: daily DXI = 400 (31299001, 2007-09-05, GH-2728), which the
    # daily reader takes for a third code.
    ValueStub(
        "meteofrance/observation hourly/core",
        _meteofrance_observation_hourly_core,
        reading=("temperature_air_2m", 2.1),
        sentinels=(("wind_direction_mean_last_10min", 999.0),),
        tokens=(("wind_direction_mean_last_10min", "0", None), ("wind_direction_mean_last_10min", "999", None)),
    ),
    ValueStub(
        "meteofrance/observation hourly/core (Martinique, no frost)",
        _meteofrance_observation_hourly_martinique,
        reading=("precipitation_amount", 0.4),
        sentinels=(
            ("temperature_air_2m", -20.0),
            ("temperature_air_min_2m", -20.0),
            ("temperature_air_max_2m", -20.0),
        ),
        tokens=(
            ("temperature_air_2m", "-20.0", None),
            ("temperature_air_min_2m", "-20.0", None),
            ("temperature_air_max_2m", "-20.0", None),
        ),
        verdicts=(
            ("temperature_air_2m", "-20.0", "range"),
            ("temperature_air_min_2m", "-20.0", "range"),
            ("temperature_air_max_2m", "-20.0", "range"),
        ),
    ),
    ValueStub(
        "meteofrance/observation daily/core (Guadeloupe, no frost)",
        _meteofrance_observation_daily_guadeloupe,
        reading=("temperature_air_mean_2m", 25.4),
        sentinels=(("temperature_air_mean_2m", -10.9),),
        tokens=(("temperature_air_mean_2m", "-10.9", None),),
        verdicts=(("temperature_air_mean_2m", "-10.9", "range"),),
    ),
    ValueStub(
        "meteofrance/observation daily/core",
        _meteofrance_observation_daily,
        reading=("temperature_air_min_2m", -1.0),
        sentinels=(("wind_direction_gust_max", 999.0), ("wind_direction_gust_max", 400.0)),
        tokens=(
            ("wind_direction_gust_max", "0", None),
            ("wind_direction_gust_max", "999", None),
            ("wind_direction_gust_max", "400", None),
        ),
    ),
    ValueStub(
        "meteofrance/observation hourly/others (Mayotte, no frost)",
        _meteofrance_observation_hourly_mayotte,
        reading=("temperature_dew_point_2m", 20.0),
        sentinels=(("temperature_dew_point_2m", -4.5), ("humidity_relative", 15.0)),
        tokens=(("temperature_dew_point_2m", "-4.5", None), ("humidity_relative", "15", None)),
        verdicts=(("temperature_dew_point_2m", "-4.5", "range"), ("humidity_relative", "15", "consistency")),
    ),
    ValueStub(
        "meteofrance/observation hourly/others",
        _meteofrance_observation_hourly_others,
        reading=("cloud_cover_total", 50.0),
        # the octas are converted to percent on their way
        sentinels=(("cloud_cover_total", 112.5),),
        tokens=(("cloud_cover_total", "9", None),),
    ),
    ValueStub(
        "meteofrance/observation hourly/others (Hurricane Irma at 3 m)",
        _meteofrance_observation_hourly_irma,
        # the deepest reading of the hurricane arrives; 936.0 is the one before it, both are kept (GH-3670)
        reading=("pressure_air_site", 917.4),
        sentinels=(("pressure_air_site", 1093.3),),
        tokens=(("pressure_air_site", "1093.3", None),),
        verdicts=(("pressure_air_site", "1093.3", "elevation"),),
    ),
    ValueStub(
        "meteofrance/synop subdaily/data (Guyane, no frost)",
        _meteofrance_synop_guyane,
        reading=("temperature_air_2m", 24.8),
        sentinels=(
            ("temperature_dew_point_2m", -17.5),
            ("temperature_air_min_2m_last_24h", -0.2),
            ("humidity_relative", 5.0),
        ),
        tokens=(
            ("temperature_dew_point_2m", "255.65", None),
            ("temperature_air_min_2m_last_24h", "272.95", None),
            ("humidity_relative", "5", None),
        ),
        verdicts=(
            ("temperature_dew_point_2m", "255.65", "range"),
            ("temperature_air_min_2m_last_24h", "272.95", "range"),
            ("humidity_relative", "5", "consistency"),
        ),
    ),
    ValueStub(
        "meteofrance/synop subdaily/data (pressure off the elevation)",
        _meteofrance_synop_pressure_off_the_elevation,
        reading=("pressure_air_sea_level", 1018.8),
        # the station pressure of 1097.3 hPa at 7 m is no reading, though it is inside the bounds of the world
        sentinels=(("pressure_air_site", 1097.3),),
        tokens=(("pressure_air_site", "109730", None),),
        verdicts=(("pressure_air_site", "109730", "elevation"),),
    ),
    ValueStub(
        "meteofrance/synop subdaily/data (readings no sensor produced)",
        _meteofrance_synop_impossible,
        reading=("temperature_air_2m", 25.39),
        sentinels=(
            ("temperature_air_2m", 70.4),
            ("temperature_air_2m", -24.8),
            ("temperature_dew_point_2m", -21.1),
            ("temperature_dew_point_2m", -21.5),
            ("humidity_relative", 4.0),
            ("precipitation_amount_last_1h", 800.0),
        ),
        tokens=(
            ("temperature_air_2m", "343.55", None),
            ("temperature_air_2m", "248.35", None),
            ("temperature_dew_point_2m", "252.05", None),
            ("temperature_dew_point_2m", "251.65", None),
            # the failed hygrometer's humidity beside the two dew points, null with them (GH-3629)
            ("humidity_relative", "4", None),
            ("precipitation_amount_last_1h", "800.0", None),
        ),
        verdicts=(
            ("temperature_air_2m", "343.55", "range"),
            ("temperature_air_2m", "248.35", "range"),
            ("temperature_dew_point_2m", "252.05", "range"),
            ("temperature_dew_point_2m", "251.65", "range"),
            ("humidity_relative", "4", "consistency"),
            ("precipitation_amount_last_1h", "800.0", "range"),
        ),
    ),
    ValueStub(
        "meteofrance/synop subdaily/data",
        _meteofrance_synop,
        reading=("precipitation_amount_last_1h", 0.4),
        sentinels=(
            ("precipitation_amount_last_6h", -0.1),
            ("cloud_cover_total", 101.0),
            ("wind_direction_mean_last_10min", 400.0),
        ),
        # a trace is 0.0 with the code beside it; an obscured sky has no amount; a calm and a 400 are no direction,
        # and north is 360; a copied tn12 is a plausible temperature, so it is in `tokens` and not in `sentinels`
        tokens=(
            ("precipitation_amount_last_6h", "-0.1", 0.0),
            ("cloud_cover_total", "101", None),
            ("wind_direction_mean_last_10min", "0", None),
            ("wind_direction_mean_last_10min", "400", None),
            # a tn12 that is the text of the tx12 beside it is a copy, no minimum
            ("temperature_air_min_2m_last_12h", "303.75", None),
        ),
        verdicts=(("temperature_air_min_2m_last_12h", "303.75", "consistency"),),
    ),
]

# the networks no stub holds, with the reason: a network that is no timeseries, or whose reader maps no sentinel to
# null. A reader that does is given a stub and its `tokens` (GH-2759); `test_every_network_has_a_stub_or_a_reason`
# keeps the list honest, and `test_a_reader_that_maps_a_sentinel_has_a_stub` finds a reader of this list that has
# taken up the helper
NO_STUB = {
    "dwd/alerts": "no timeseries",
    "dwd/storm_cells": "no timeseries",
    "dwd/phenology": (
        "the value is DWD's JULTAG, which is the day of the year only for a date in the reference year (negative "
        "for a date before it, past 365 for one after it) and the reader maps no sentinel: no -999 or other "
        "sentinel in the 424 files of annual and immediate reporters (crops, farming, fruit, vine, wild; recent and "
        "historical, 2026-10-14), whose lowest JULTAG is -130 and highest 443"
    ),
    "dwd/radar": ("no timeseries: the files are handed over as DWD wrote them, no value is read from them"),
    "imgw/meteorology": (
        "the null is decided by the status column beside the value (`8` no measurement, `9` no phenomenon), which "
        "`quality_flags` carries verbatim: the cell of the value holds `.0` or nothing, no sentinel. The daily "
        "climate, synop and precipitation files (249180010, 252190030, 249190090, 349190600, 249180020; "
        "2010 to 2011) and the monthly climate and synop files (1990 to 2020) have no value that is no reading "
        "(2026-10-12). Read again through the reader on 2026-10-19 for the same five stations: the daily synop "
        "2010 to 2011 (10,234 rows), the monthly synop 2000 to 2011 (2,465) and the monthly climate (4,238) hold "
        "no value outside the physical range, and no value repeated at the end of its parameter's range; the daily "
        "climate files timed out at danepubliczne.imgw.pl that day (FSTimeoutError), so they stay read as on "
        "2026-10-12 only. The monthly all-station files of the daily synop in the year under way (2026_09_s.zip, "
        "2026_10_s.zip, GH-3941) are the layout of the per-station ones, and have no new sentinel: read through the "
        "reader on 2026-11-10 for 352200375 (304 days of 2026-01-01 to 2026-10-31, mean temperature)"
    ),
    "lhmt/observation": (
        "no sentinel: the source writes null, and the hourly values of vilniaus-ams, kauno-ams and klaipedos-ams "
        "(2017-01, 2023-06) hold no value that is no reading (2026-10-12). Read again on 2026-10-21 for 24 other "
        "stations in four windows of 4 to 6 days (2025-11-20 to 25, 2026-07-07 to 13, 2026-09-06 to 11 and "
        "2026-10-15 to 19; 35,703 values of which 20,524 are not null, six seconds between stations, no HTTP 429): "
        "nothing outside the physical range and no value repeated at an end of its range; the cloud cover is only "
        "the oktas 0 to 8 (an obscured sky is a null), the snow depth 0 or 1 cm, and the wind speed is never 0.0 "
        "in 1,572 readings (the lowest is 0.1), so that no calm is written as a direction; the four directions of "
        "0 or 360 are beside 0.4 to 2.8 m/s"
    ),
}
