# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""CHMI (Czech Hydrometeorological Institute) observation provider.

CHMI publishes historical climate observations as key-less CSV files through its open-data
portal. Station metadata comes from ``metadata/meta1.csv``. Observations are addressed per
``(station, element)``: ``daily``/``monthly``/``annual`` as one flat CSV each, ``10_minutes`` and
``hourly`` as one CSV per ``(station, element, month)`` under a year sub-directory.

See https://opendata.chmi.cz/meteorology/climate/historical_csv/ and the accompanying
``Klimatologicka_data_popis.pdf``.
"""

from __future__ import annotations

import datetime as dt
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar, cast

import polars as pl

from wetterdienst.exceptions import DownloadError
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.metadata.resolution import Resolution
from wetterdienst.model.fetch_ahead import FilesAhead
from wetterdienst.model.metadata import DatasetModel, ParameterModel, group_parameters_by_dataset
from wetterdienst.model.quality_flags import SPEED_BESIDE, calm, join_quality_flags, null_sentinels
from wetterdienst.model.request import TimeseriesRequest
from wetterdienst.model.values import UPDATED, TimeseriesValues
from wetterdienst.provider.chmi.observation.metadata import LAST_YEAR, ChmiObservationMetadata
from wetterdienst.provider.chmi.observation.parser import (
    parse_chmi_stations,
    parse_chmi_values_aggregate,
    parse_chmi_values_daily,
    parse_chmi_values_subdaily,
)
from wetterdienst.util.network import (
    RemoteFileNotFoundError,
    _without_url_secrets,
    download_file,
    list_remote_files_fsspec,
    naming_unreadable_download,
)
from wetterdienst.util.response_warnings import warn_response
from wetterdienst.util.row_claim import start_reading

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

    from wetterdienst.model.request import DatasetRead
    from wetterdienst.settings import Settings

log = logging.getLogger(__name__)

_BASE_URL = "https://opendata.chmi.cz/meteorology/climate/historical_csv"

# the first year of the 10 minute and hourly files: the portal has no directory of an earlier one
SUBDAILY_FIRST_YEAR = 2018
# the stamps of the catalogue are naive here: the core reads them as UTC afterwards
_SUBDAILY_START = dt.datetime(SUBDAILY_FIRST_YEAR, 1, 1)  # noqa: DTZ001

# monthly/annual elements as (category, TIMEFUNCTION, MDFUNCTION): the daily value that is
# aggregated, and how it is aggregated over the period -- the climatological mean of daily means /
# daily maxima / daily minima, and the total for precipitation.
_AGGREGATE_ELEMENTS = {
    "T": ("temperature", "AVG", "AVG"),
    "TMA": ("temperature", "20:00", "AVG"),
    "TMI": ("temperature", "20:00", "AVG"),
    "SRA": ("precipitation", "06:00", "SUM"),
}

# Per resolution: the URL path segment, the per-file prefix, the file layout and, for each
# element, its category sub-directory plus the value-selection term(s). The element tuple is
# ``(category,)``-like: ``(category, None)`` for sub-daily (a single reading per timestamp),
# ``(category, TIMEFUNC)`` for daily, ``(category, TIMEFUNCTION, MDFUNCTION)`` for monthly/annual.
#   layout "daily"     -> one flat CSV, select by TIMEFUNC, day-truncated timestamp
#   layout "aggregate" -> one flat CSV, select by TIMEFUNCTION+MDFUNCTION, date from YEAR(+MONTH)
#   layout "subdaily"  -> one CSV per (element, month) under <path>/<category>/<year>/
_RESOLUTION_CONFIG: dict[Resolution, dict] = {
    Resolution.MINUTE_10: {
        "path": "10min",
        "prefix": "10m",
        "layout": "subdaily",
        "elements": {
            "T": ("temperature", None),
            "H": ("humidity", None),
            "P": ("air_pressure", None),
            "F": ("wind", None),
            "Fprum": ("wind", None),
            "Fmax": ("wind", None),
            "D": ("wind", None),
            "Dprum": ("wind", None),
            "Dmax": ("wind", None),
        },
    },
    Resolution.HOURLY: {
        "path": "1hour",
        "prefix": "1h",
        "layout": "subdaily",
        "elements": {
            "Td": ("synop", None),
            "SRA1H": ("precipitation", None),
            "P": ("synop", None),
            "P_hm": ("synop", None),
        },
    },
    Resolution.DAILY: {
        "path": "daily",
        "prefix": "dly",
        "layout": "daily",
        "elements": {
            "T": ("temperature", "AVG"),
            "TMA": ("temperature", "20:00"),
            "TMI": ("temperature", "20:00"),
            "H": ("humidity", "AVG"),
            "SRA": ("precipitation", "06:00"),
            "P": ("air_pressure", "AVG"),
            "F": ("wind", "AVG"),
            "Fmax": ("wind", "00:00"),
            "Dmax": ("wind", "00:00"),
            "SCE": ("snow", "06:00"),
            "SSV": ("sunshine", "00:00"),
        },
    },
    Resolution.MONTHLY: {
        "path": "monthly",
        "prefix": "mly",
        "layout": "aggregate",
        "has_month": True,
        "elements": _AGGREGATE_ELEMENTS,
    },
    Resolution.ANNUAL: {
        "path": "yearly",
        "prefix": "yrs",
        "layout": "aggregate",
        "has_month": False,
        "elements": _AGGREGATE_ELEMENTS,
    },
}


# the daily files write a gust direction of 0 beside a gust of 0, so the gust's speed is read with its direction
_SPEED_OF_DAILY_DIRECTION = {"Dmax": "Fmax"}


def _without_calm_directions(directions: pl.DataFrame, speeds: list[pl.DataFrame]) -> pl.DataFrame:
    """Null the direction 0 of a day whose gust is 0, a calm, which keeps ``raw:0.0``, the file's own text (GH-3222)."""
    if not speeds:
        return directions
    beside = pl.concat(speeds).select("timestamp", pl.col("value").alias(SPEED_BESIDE))
    value, raw = null_sentinels(pl.col("value"), calm(pl.col(SPEED_BESIDE)))
    return (
        directions.join(beside, on="timestamp", how="left", maintain_order="left")
        .with_columns(value.alias("value"), join_quality_flags(pl.col("quality_flags"), raw=raw))
        .drop(SPEED_BESIDE)
    )


def _months(start: dt.datetime, end: dt.datetime) -> Iterator[tuple[int, int]]:
    """Yield ``(year, month)`` for every month in ``[start, end]`` inclusive."""
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        yield year, month
        month += 1
        if month > 12:
            year, month = year + 1, 1


def _stations_with_file(config: dict, requested: set[str], settings: Settings) -> set[str]:
    """Read the ids of the stations that have a file of one of the requested elements, from their directories.

    A directory of a category lists the files ``<prefix>-<WSI>-<element>.csv`` of all stations, so it is read once for
    all the requested elements it holds, and only the categories of the requested elements are read. A station that
    has a file of any of them counts: the values step then collects the elements it has. A file of an element that
    was not requested, or that the provider does not read (``TPM``, ``API30``), counts for nothing.

    Raises:
        NoInternetError: a directory could not be listed because no connection could be made.
        DownloadError: a directory could not be listed, or the directories list no file of any requested element. A
            directory that is not there lists no file, which narrows the stations of its element away; all of them
            gone is the portal having changed, not a network without stations (GH-2519).

    """
    ids: set[str] = set()
    elements = {element: config["elements"][element] for element in requested if element in config["elements"]}
    for category in dict.fromkeys(element_config[0] for element_config in elements.values()):
        url = f"{_BASE_URL}/data/{config['path']}/{category}/"
        in_category = {element for element, element_config in elements.items() if element_config[0] == category}
        for file in list_remote_files_fsspec(url, settings, CacheExpiry.METAINDEX):
            name = file.rsplit("/", 1)[-1]
            if not (name.startswith(f"{config['prefix']}-") and name.endswith(".csv")):
                continue
            station, _, element = name.removeprefix(f"{config['prefix']}-").removesuffix(".csv").rpartition("-")
            if element in in_category:
                ids.add(station)
    if not ids:
        url = f"{_BASE_URL}/data/{config['path']}/"
        wanted = ", ".join(sorted(elements)) or "none that is read"
        raise DownloadError(
            url, f"no file of the form {config['prefix']}-<station>-<element>.csv is listed for {wanted}"
        )
    return ids


def _subdaily_candidates(catalogue: pl.DataFrame, settings: Settings) -> pl.DataFrame:
    """Give the stations of the catalogue that can have a 10 minute or hourly file (GH-3623).

    The files begin with 2018 (``SUBDAILY_FIRST_YEAR``), so a station whose period ended before that has none, and
    every station with such a file has a daily file too, which the daily directories (cached, and read for a daily
    request as well) list for any element read. Neither fact is the portal's word: a live test holds that no
    category has a year directory before 2018, and that the stations with a file of a read element in the first and
    the latest year of each category have a daily file and are listed.
    """
    daily = _RESOLUTION_CONFIG[Resolution.DAILY]
    with_file = _stations_with_file(daily, set(daily["elements"]), settings)
    # `end_timestamp` is null for a station that is still active
    still_open = pl.col("end_timestamp").is_null() | (pl.col("end_timestamp") >= _SUBDAILY_START)
    return catalogue.filter(still_open & pl.col("station_id").is_in(with_file))


class ChmiObservationValues(TimeseriesValues):
    """Values class for CHMI observation data."""

    def __post_init__(self) -> None:
        """Start the elements of the request that a warning was given for."""
        super().__post_init__()
        self._ended_reported: set[tuple[str, int]] = set()
        # when CHMI wrote each file that `_download` returned (its `Last-Modified`), by url, for the files that go on to
        # give readings to be noted (GH-2567)
        self._written: dict[str, dt.datetime | None] = {}

    def _download(self, url: str, settings: Settings, station_id: str, *, listed: bool = True) -> bytes | None:
        if url in self._missing_files:
            return None
        file = download_file(
            url=url,
            cache_dir=settings.cache_dir,
            ttl=CacheExpiry.TWELVE_HOURS,
            client_kwargs=settings.fsspec_client_kwargs,
            cache_disable=settings.cache_disable,
            use_certifi=settings.use_certifi,
            # a month file's address is built without a listing; `_all` read the listing of the others
            retry_missing=listed,
        )
        # a station that does not measure an element (or has no data for a month) has no file, which
        # is a 404 and routine; any other failure -- a timeout, a 5xx after the retries -- is an
        # outage, which swallowed would read as a station that does not measure the element (GH-2461)
        if file.status != 404:
            file.raise_if_exception()
        if isinstance(file.content, Exception):
            log.debug(f"No CHMI file {_without_url_secrets(url)} for station {station_id}: {file.content}")
            if isinstance(file.content, RemoteFileNotFoundError):
                self._missing_files.add(url)
            return None
        self._written[url] = file.last_modified
        return file.content.read()

    def _dated(self, url: str, df: pl.DataFrame) -> pl.DataFrame:
        """Give the rows of a file with the date CHMI wrote it, which `_note_files_with_rows` notes (GH-2567)."""
        return df.with_columns(pl.lit(self._written.get(url), dtype=pl.Datetime("us", "UTC")).alias(UPDATED))

    def _collect_element(
        self,
        station_id: str,
        element: str,
        element_config: tuple,
        config: dict,
        *,
        settings: Settings,
        last_year: int | None = None,
    ) -> list[pl.DataFrame]:
        layout = config["layout"]
        urls = self._element_urls(station_id, element, element_config, config, last_year)
        if layout == "subdaily":
            frames = []
            for url in urls:
                content = self._download(url, settings, station_id, listed=False)
                if content is not None:
                    start_reading()
                    with naming_unreadable_download():
                        df = parse_chmi_values_subdaily(content, element=element)
                    if not df.is_empty():
                        frames.append(self._dated(url, df))
            return frames
        (url,) = urls
        content = self._download(url, settings, station_id)
        if content is None:
            return []
        start_reading()
        with naming_unreadable_download():
            if layout == "daily":
                df = parse_chmi_values_daily(content, element=element, timefunc=element_config[1])
            else:
                df = parse_chmi_values_aggregate(
                    content,
                    element=element,
                    timefunc=element_config[1],
                    mdfunc=element_config[2],
                    has_month=config["has_month"],
                )
        if df.is_empty():
            return []
        return [self._dated(url, df)]

    def _element_urls(
        self, station_id: str, element: str, element_config: tuple, config: dict, last_year: int | None = None
    ) -> list[str]:
        """Give the URLs of the files of an element of a station: one, or one for each month in the sub-daily layout."""
        category = element_config[0]
        if config["layout"] != "subdaily":
            return [f"{_BASE_URL}/data/{config['path']}/{category}/{config['prefix']}-{station_id}-{element}.csv"]
        urls = []
        # the month files are named by UTC calendar month, which is the zone of the request's bounds
        # the station list dates the whole archive, which began long before the month files did
        start = max(cast("dt.datetime", self._sr.start), _SUBDAILY_START.replace(tzinfo=dt.UTC))
        window = self._read_window(station_id, start, self._sr.end, first_year=SUBDAILY_FIRST_YEAR)
        for year, month in _months(*window) if window else ():
            # the source publishes none of the years after the last one of an element that it stopped publishing
            if last_year is not None and year > last_year:
                break
            urls.append(
                f"{_BASE_URL}/data/{config['path']}/{category}/{year}/"
                f"{config['prefix']}-{station_id}-{element}-{year}{month:02d}.csv"
            )
        return urls

    def _warn_if_ended(self, parameter: ParameterModel, last_year: int, hint: str) -> None:
        """Tell, once for the request, that the window reaches years in which the source publishes no such element.

        The files of those years are not there, so the answer is empty for them, which without a word reads as a
        station without readings. The hourly ``P`` ended with 2024 (GH-3413); the ``hint`` of its entry in
        ``LAST_YEAR`` says what the source publishes instead.
        """
        end = cast("dt.datetime", self._sr.end)
        if end.year <= last_year or (parameter.name_original, last_year) in self._ended_reported:
            return
        self._ended_reported.add((parameter.name_original, last_year))
        resolution = parameter.dataset.resolution.name
        warn_response(
            log,
            "parameter-ended",
            f"CHMI publishes no {resolution} {parameter.name} (element {parameter.name_original}) after {last_year}, "
            f"so the window up to {end:%Y-%m-%d} has no values of it from {last_year + 1} on. {hint}",
            parameter=f"{resolution}/{parameter.dataset.name}/{parameter.name}",
        )

    def _elements_read(
        self, dataset: DatasetModel, parameters: Sequence[ParameterModel], config: dict
    ) -> Iterator[tuple[ParameterModel, tuple]]:
        """Give the parameters of a dataset whose elements are downloaded, each with the layout of its element.

        A dataset is collected as a whole: the elements asked for are the ones downloaded and the ones a warning is
        for, and the core keeps the requested parameters of the frame in any case.
        """
        requested = {
            parameter.name_original
            for parameter in cast("list[ParameterModel]", self._sr.request.parameters)
            if parameter.dataset == dataset
        }
        for parameter in parameters:
            element_config = config["elements"].get(parameter.name_original)
            if element_config is None or (requested and parameter.name_original not in requested):
                continue
            yield parameter, element_config

    def _files_ahead(self, station_id: str, datasets: Sequence[DatasetModel]) -> FilesAhead:
        """Name the files of the station's elements, which `_download` downloads (GH-3454)."""
        urls: list[str] = []
        once: set[str] = set()
        for dataset in datasets:
            config = _RESOLUTION_CONFIG[dataset.resolution.value]
            # the sub-daily files are partitioned by month, so a date range is required to address them
            if config["layout"] == "subdaily" and (not self._sr.start or not self._sr.end):
                continue
            for parameter, element_config in self._elements_read(dataset, list(dataset.parameters), config):
                last_year = None
                if ended := LAST_YEAR.get(dataset.resolution.name, {}).get(parameter.name_original):
                    last_year = ended[0]
                of_element = self._element_urls(station_id, parameter.name_original, element_config, config, last_year)
                urls += of_element
                if config["layout"] == "subdaily":
                    once.update(of_element)
                if config["layout"] == "daily" and (speed := _SPEED_OF_DAILY_DIRECTION.get(parameter.name_original)):
                    urls += self._element_urls(station_id, speed, config["elements"][speed], config)
        # the gust is named for itself and for its direction
        return FilesAhead(urls=list(dict.fromkeys(urls)), ttl=CacheExpiry.TWELVE_HOURS, once=once)

    _files_by_parameter = True

    def _files_of(
        self,
        station_id: str,
        dataset: DatasetModel,
        parameters: Sequence[ParameterModel],  # noqa: ARG002
        start: dt.datetime | None,
        end: dt.datetime | None,
    ) -> int:
        config = _RESOLUTION_CONFIG[dataset.resolution.value]
        elements = [parameter for parameter, _ in self._elements_read(dataset, list(dataset.parameters), config)]
        if config["layout"] != "subdaily":
            names = {parameter.name_original for parameter in elements}
            # a daily gust direction is read with the gust's speed (`_files_ahead`)
            if config["layout"] == "daily":
                names |= {speed for name in names if (speed := _SPEED_OF_DAILY_DIRECTION.get(name))}
            return len(names)
        if start is None or end is None:
            return 0
        start = max(start, _SUBDAILY_START.replace(tzinfo=dt.UTC))
        window = self._read_window(station_id, start, end, first_year=SUBDAILY_FIRST_YEAR)
        if window is None:
            return 0
        years = [year for year, _ in _months(*window)]
        # no file is asked for past the last year of an element the source stopped publishing (`_element_urls`)
        ended = LAST_YEAR.get(dataset.resolution.name, {})
        return sum(
            sum(
                1 for year in years if parameter.name_original not in ended or year <= ended[parameter.name_original][0]
            )
            for parameter in elements
        )

    def _collect_station_parameter_or_dataset(
        self,
        station_id: str,
        parameter_or_dataset: ParameterModel | DatasetModel,
    ) -> pl.DataFrame:
        if isinstance(parameter_or_dataset, DatasetModel):
            dataset = parameter_or_dataset
            parameters = list(parameter_or_dataset.parameters)
        elif isinstance(parameter_or_dataset, ParameterModel):
            dataset = parameter_or_dataset.dataset
            parameters = [parameter_or_dataset]
        else:
            return pl.DataFrame()

        settings = cast("Settings", self._sr.request.settings)
        config = _RESOLUTION_CONFIG[dataset.resolution.value]
        # the sub-daily files are partitioned by month, so a date range is required to address them
        if config["layout"] == "subdaily" and (not self._sr.start or not self._sr.end):
            return pl.DataFrame()

        frames: list[pl.DataFrame] = []
        # the frames of the elements read so far, so that the gust is not read again for the calm of its direction
        by_element: dict[str, list[pl.DataFrame]] = {}
        for parameter, element_config in self._elements_read(dataset, parameters, config):
            last_year = None
            if ended := LAST_YEAR.get(dataset.resolution.name, {}).get(parameter.name_original):
                last_year, hint = ended
                self._warn_if_ended(parameter, last_year, hint)
            read = self._collect_element(
                station_id, parameter.name_original, element_config, config, settings=settings, last_year=last_year
            )
            speed = _SPEED_OF_DAILY_DIRECTION.get(parameter.name_original)
            if read and speed and config["layout"] == "daily":
                speeds = by_element.get(speed)
                if speeds is None:
                    speeds = self._collect_element(
                        station_id, speed, config["elements"][speed], config, settings=settings
                    )
                read = [_without_calm_directions(df, speeds) for df in read]
            by_element[parameter.name_original] = read
            frames.extend(read)
        if not frames:
            return pl.DataFrame()

        # the station, resolution and dataset are the core's to write (`shape_provider_frame`)
        # held again where the download of a file that is not there gave it back (`util.row_claim`)
        start_reading()
        return self._note_files_with_rows(pl.concat(frames), dataset)


@dataclass(kw_only=True)
class ChmiObservationRequest(TimeseriesRequest):
    """Request class for CHMI (Czech Hydrometeorological Institute) observation data."""

    metadata = ChmiObservationMetadata
    _values = ChmiObservationValues

    _endpoint: ClassVar[str] = f"{_BASE_URL}/metadata/meta1.csv"

    # `gh_id` is CHMI's own code of the station (`L3CHEB01`, a letter for the region first), `GH_ID` of `meta1.csv`; the
    # `station_id` is its WSI (GH-4070)
    _base_columns: ClassVar = (
        *TimeseriesRequest._base_columns,  # noqa: SLF001
        "gh_id",
    )

    def _peak_rows_of(
        self,
        reads: Sequence[DatasetRead],
        window: tuple[dt.datetime | None, dt.datetime | None],  # noqa: ARG002
        now: dt.datetime,
    ) -> int:
        """Estimate what the daily files hold: one per parameter, each the whole record, kept together (GH-4997).

        Measured, peak over idle, a station since 1921: about 60 MB for one parameter and 280 MB for the dataset. The
        files of the other resolutions hold a month or little.
        """
        rows = 0.0
        for read in reads:
            if read.parameters[0].dataset.resolution.value == Resolution.DAILY:
                rows += read.years(now, at_most=100) * 365 * 0.7 * len(read.parameters)
        return round(rows)

    def _all(self) -> pl.LazyFrame:
        settings = cast("Settings", self.settings)
        file = download_file(
            url=self._endpoint,
            cache_dir=settings.cache_dir,
            ttl=CacheExpiry.METAINDEX,
            client_kwargs=settings.fsspec_client_kwargs,
            cache_disable=settings.cache_disable,
            use_certifi=settings.use_certifi,
        )
        # the catalogue is one required file, so any failure of it -- a 404 included -- is an outage,
        # which swallowed would read as a network without stations (GH-2519). A failed connection
        # (NoInternetError) is raised as well (GH-2640)
        file.raise_if_exception()
        if isinstance(file.content, Exception):
            return pl.LazyFrame()
        catalogue = parse_chmi_stations(file.content.read())
        if catalogue.is_empty():
            return pl.LazyFrame()
        # `meta1.csv` is one list for every resolution and element, and lists stations that have no file of the
        # requested ones (GH-3259, GH-3295): the daily, monthly and annual stations are narrowed to those whose files
        # of the requested parameters the directories list. The sub-daily files are one for each month, under a
        # directory for each year (a listing of every year, up to 2.4 MB each, for every request), so they are not
        # listed; the 10 minute and hourly stations are those whose period ends in 2018 or later, when these files
        # begin, and that have a daily file of any element read, which the cached daily listings give (GH-3623). All
        # the stations with a file of a read element in 2018 to 2025 pass (257 and 435); the live test holds it for
        # the first and the latest year of each category (252 and 435), the five 10 minute stations left have files
        # in the years between only.
        frames = []
        subdaily_candidates: pl.DataFrame | None = None
        for dataset, parameters in group_parameters_by_dataset(
            parameter for parameter in self.parameters if isinstance(parameter, ParameterModel)
        ):
            config = _RESOLUTION_CONFIG[dataset.resolution.value]
            stations = catalogue
            if config["layout"] != "subdaily":
                with_file = _stations_with_file(config, {parameter.name_original for parameter in parameters}, settings)
                stations = stations.filter(pl.col("station_id").is_in(with_file))
            else:
                if subdaily_candidates is None:
                    subdaily_candidates = _subdaily_candidates(catalogue, settings)
                stations = subdaily_candidates
            frames.append(
                stations.with_columns(
                    pl.lit(dataset.resolution.name, dtype=pl.String).alias("resolution"),
                    pl.lit(dataset.name, dtype=pl.String).alias("dataset"),
                )
            )
        return pl.concat(frames).lazy() if frames else pl.LazyFrame()
