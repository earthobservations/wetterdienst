# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""IMGW meteorology data provider."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from io import BytesIO
from typing import TYPE_CHECKING, ClassVar

import polars as pl
import portion

from wetterdienst.exceptions import DownloadError, MetaFileFormatError, NoInternetError, ProviderRateLimitError
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.metadata.resolution import Resolution
from wetterdienst.model.fetch_ahead import FilesAhead
from wetterdienst.model.metadata import DatasetModel, build_metadata_model
from wetterdienst.model.quality_flags import join_quality_flags
from wetterdienst.model.request import TimeseriesRequest
from wetterdienst.model.values import UPDATED, TimeseriesValues
from wetterdienst.provider.imgw.fileindex import (
    archive_expiries,
    download_archives,
    forget_listings_of_archives,
    keep_files_overlapping,
    list_files_for_interval,
)
from wetterdienst.provider.imgw.metadata import _METADATA
from wetterdienst.util.archive import open_zip
from wetterdienst.util.geo import convert_dms_string_to_dd
from wetterdienst.util.network import File, download_file, drop_unreadable_download, naming_unreadable_download
from wetterdienst.util.polars_util import read_csv_without_header
from wetterdienst.util.response_warnings import SkipCause, note_skipped_download, warn_response
from wetterdienst.util.row_claim import start_reading

if TYPE_CHECKING:
    import datetime as dt
    from collections.abc import Sequence

    from wetterdienst.model.request import DatasetRead
    from wetterdienst.settings import Settings

log = logging.getLogger(__name__)

#: The code of the warning an answer carries when `wykaz_stacji.csv` could not be read: no station has a `short_code`
STATION_CODES_UNAVAILABLE = "station-codes-unavailable"

# The names _file_schema maps that are not measurements, and so have no status column beside them.
_STRUCTURAL_COLUMNS = frozenset({"station_id", "year", "month", "day"})
# IMGW writes a status column immediately after every measurement column -- documented per file in
# the `*_format.txt` beside the data, and generally in `Opis.txt`: a space means the value is a
# measurement, "8" that there is none, "9" that the phenomenon did not occur, and o_d's "Z" that the
# value is an `opad zbiorczy`, a sum over the preceding days that were not measured.
#
# Neither code can be taken from the value column, because the files do not write it the same way
# twice. Where "8" appears the value is not left empty but holds a literal ".0" -- which is why the
# status has to be read at all, to tell a station that measured nothing from one that measured zero.
# Where "9" appears, `o_d_01_2024` writes ".0" and `o_d_07_2024` leaves the cell empty, for the same
# parameter three files apart, so "9" is written as the zero it means rather than passed through.
#
# One reading of "9" is not a zero: `s_m_d_format.txt` says that for a `Liczba dni z` aggregation it
# means the station does not observe the phenomenon at all. None of those columns is declared -- they
# are the counts in `_STATUSLESS_COLUMNS` -- and declaring one would need its own branch here.
_STATUS_NO_MEASUREMENT = "8"
_STATUS_NO_PHENOMENON = "9"
# The status, carried verbatim into `quality_flags`: "8", "9" and "Z" are IMGW's own codes, documented
# on the provider's page. A blank status is a plain measurement and stays null, which is what every
# other value carries, and so does a status IMGW documents nowhere.
_STATUS_CODES = ["8", "9", "Z"]
# What a status is called between the rename and the unpivot, to keep it apart from the value of the
# same name. No IMGW column name can collide with it: they are Polish prose.
_STATUS_SUFFIX = "__status"
# The raw positions IMGW publishes with no status column beside them, by the file pattern that reads
# them, taken from each `*_format.txt`. They hold the fields that are not measurements: `ROOP`, the
# kind of precipitation, `SGR`, the state of the ground, the `DN1`/`DN2` days a monthly maximum fell
# on, and the day counts `k_m_d` ends with. None is declared today, so this changes nothing about
# what is read now. Declaring one without it would read the neighbour as a status, because the
# neighbour is another field: `k_m_d`'s `PSDN` would take `DESD`, a count of days with rain, as the
# status of a count of days with snow cover, and null the snow days of every month that had exactly
# eight days of rain. The files whose fields are all value/status pairs are absent -- `k_d_t`,
# `s_d_t`, `k_m_t` and `s_m_t` -- as is `PSDN` in `s_m_d`, which unlike `k_m_d` does carry a status.
_STATUSLESS_COLUMNS: dict[str, frozenset[int]] = {
    "k_d_[^t].*.csv": frozenset({16}),
    "o_d.*.csv": frozenset({8}),
    "s_d_[^t].*.csv": frozenset({16, 59}),
    "k_m_d.*.csv": frozenset({21, 22, 25, 26, 27}),
    "o_m.*.csv": frozenset({11, 12}),
    "s_m_d.*.csv": frozenset({21, 22}),
}
# The columns for which a day absent from the file is a brak zjawiska, by the file pattern that reads
# them. Only `o_d_format.txt` says what such a day means -- "Brak zjawiska to również brak dnia w
# istniejącym miesiącu", a day missing from a month that is itself present is a brak zjawiska too --
# and the older files rely on it: `o_d_02_2010` carries 14,229 rows for the 26,796 days in its stations' months,
# while a day without a measurement is not left out but written with status "8", 28 times in the same
# file. Only `SMDB` is filled. `PKSN` and `HSS` sit in the same rows, a day without rain is not a day
# without snow cover, and WARSZOWICE has both as "8" in every row of that file. A station's month
# counts as present when the station has at least one row in it: a station absent from a whole month
# says nothing about that month's weather.
_ABSENT_DAY_NO_PHENOMENON: dict[str, frozenset[str]] = {
    "o_d.*.csv": frozenset({"suma dobowa opadów"}),
}
# The `quality_flags` of a day filled in from `_ABSENT_DAY_NO_PHENOMENON`. Not 9: the brak zjawiska comes
# from the format description rather than from a status in the file, and a distinct code lets a caller
# tell the two apart. This one is the library's own, documented on the provider's page.
_QUALITY_ABSENT_DAY = "11"

_ImgwMeteorologyMetadataSpec = {
    **_METADATA,
    "kind": "observation",
    "extent": {
        "scope": "national",
        "continents": ["europe"],
        "country_codes": ["PL"],
        "bbox": [14.1, 49.0, 24.2, 54.9],
    },
    "timezone": "Europe/Warsaw",
    "resolutions": [
        {
            "name": "daily",
            "name_original": "dobowe",
            "periods": ["historical"],
            "date_required": True,
            "datasets": [
                {
                    "name": "climate",
                    "name_original": "klimat",
                    "grouped": True,
                    "parameters": [
                        {
                            "name": "cloud_cover_total_mean",
                            "name_original": "średnie dobowe zachmurzenie ogólne",
                            "unit": "one_eighth",
                        },
                        {
                            "name": "humidity_relative_mean",
                            "name_original": "średnia dobowa wilgotność względna",
                            "unit": "percent",
                        },
                        {
                            "name": "precipitation_amount",
                            "name_original": "suma dobowa opadów",
                            "timestamp_position": "start",
                            "unit": "millimeter",
                        },
                        {
                            "name": "snow_depth",
                            "name_original": "wysokość pokrywy śnieżnej",
                            "unit": "centimeter",
                        },
                        {
                            "name": "temperature_air_max_2m",
                            "name_original": "maksymalna temperatura dobowa",
                            "unit": "degree_celsius",
                        },
                        {
                            "name": "temperature_air_mean_2m",
                            "name_original": "średnia dobowa temperatura",
                            "unit": "degree_celsius",
                        },
                        {
                            "name": "temperature_air_min_0_05m",
                            "name_original": "temperatura minimalna przy gruncie",
                            "unit": "degree_celsius",
                        },
                        {
                            "name": "temperature_air_min_2m",
                            "name_original": "minimalna temperatura dobowa",
                            "unit": "degree_celsius",
                        },
                        {
                            "name": "wind_speed_mean",
                            "name_original": "średnia dobowa prędkość wiatru",
                            "unit": "meter_per_second",
                        },
                    ],
                },
                {
                    "name": "precipitation",
                    "name_original": "opad",
                    "grouped": True,
                    "parameters": [
                        {
                            "name": "precipitation_amount",
                            "name_original": "suma dobowa opadów",
                            "timestamp_position": "start",
                            "unit": "millimeter",
                        },
                        {
                            "name": "snow_depth",
                            "name_original": "wysokość pokrywy śnieżnej",
                            "unit": "centimeter",
                        },
                        {
                            "name": "snow_depth_new",
                            "name_original": "wysokość świeżospałego śniegu",
                            "unit": "centimeter",
                        },
                    ],
                },
                {
                    "name": "synop",
                    "name_original": "synop",
                    "grouped": True,
                    "parameters": [
                        {
                            "name": "cloud_cover_total_mean",
                            "name_original": "średnie dobowe zachmurzenie ogólne",
                            "timestamp_position": "start",
                            "unit": "one_eighth",
                        },
                        {
                            "name": "humidity_relative_mean",
                            "name_original": "średnia dobowa wilgotność względna",
                            "timestamp_position": "start",
                            "unit": "percent",
                        },
                        {
                            "name": "precipitation_amount",
                            "name_original": "suma dobowa opadów",
                            "timestamp_position": "start",
                            "unit": "millimeter",
                        },
                        {
                            "name": "precipitation_amount_day",
                            "name_original": "suma opadu dzień",
                            "timestamp_position": "start",
                            "unit": "millimeter",
                        },
                        {
                            "name": "precipitation_amount_night",
                            "name_original": "suma opadu noc",
                            "timestamp_position": "start",
                            "unit": "millimeter",
                        },
                        {
                            "name": "pressure_air_site_mean",
                            "name_original": "średnia dobowe ciśnienie na poziomie stacji",
                            "timestamp_position": "start",
                            "unit": "hectopascal",
                        },
                        {
                            "name": "pressure_air_sea_level_mean",
                            "name_original": "średnie dobowe ciśnienie na pozimie morza",
                            "timestamp_position": "start",
                            "unit": "hectopascal",
                        },
                        {
                            "name": "pressure_vapor_mean",
                            "name_original": "średnia dobowe ciśnienie pary wodnej",
                            "timestamp_position": "start",
                            "unit": "hectopascal",
                        },
                        {
                            "name": "snow_depth",
                            "name_original": "wysokość pokrywy śnieżnej",
                            "timestamp_position": "instant",
                            "unit": "centimeter",
                        },
                        {
                            "name": "temperature_air_max_2m",
                            "name_original": "maksymalna temperatura dobowa",
                            "timestamp_position": "end",
                            "unit": "degree_celsius",
                        },
                        {
                            "name": "temperature_air_mean_2m",
                            "name_original": "średnia dobowa temperatura",
                            "timestamp_position": "start",
                            "unit": "degree_celsius",
                        },
                        {
                            "name": "temperature_air_min_0_05m",
                            "name_original": "temperatura minimalna przy gruncie",
                            "timestamp_position": "end",
                            "unit": "degree_celsius",
                        },
                        {
                            "name": "temperature_air_min_2m",
                            "name_original": "minimalna temperatura dobowa",
                            "timestamp_position": "end",
                            "unit": "degree_celsius",
                        },
                        {
                            "name": "wind_speed_mean",
                            "name_original": "średnia dobowa prędkość wiatru",
                            "timestamp_position": "start",
                            "unit": "meter_per_second",
                        },
                    ],
                },
            ],
        },
        {
            "name": "monthly",
            "name_original": "miesieczne",
            "periods": ["historical"],
            "date_required": True,
            "datasets": [
                {
                    "name": "climate",
                    "name_original": "klimat",
                    "grouped": True,
                    "timestamp_position": "start",
                    "parameters": [
                        {
                            "name": "cloud_cover_total_mean",
                            "name_original": "średnie miesięczne zachmurzenie ogólne",
                            "unit": "one_eighth",
                        },
                        {
                            "name": "humidity_relative_mean",
                            "name_original": "średnia miesięczna wilgotność względna",
                            "unit": "percent",
                        },
                        {
                            "name": "precipitation_amount",
                            "name_original": "miesieczna suma opadów",
                            "unit": "millimeter",
                        },
                        {
                            "name": "precipitation_amount_max",
                            "name_original": "maksymalna dobowa suma opadów",
                            "unit": "millimeter",
                        },
                        {
                            "name": "snow_depth_max",
                            "name_original": "maksymalna wysokość pokrywy śnieżnej",
                            "unit": "centimeter",
                        },
                        {
                            "name": "temperature_air_max_2m",
                            "name_original": "absolutna temperatura maksymalna",
                            "unit": "degree_celsius",
                        },
                        {
                            "name": "temperature_air_max_2m_mean",
                            "name_original": "średnia temperatura maksymalna",
                            "unit": "degree_celsius",
                        },
                        {
                            "name": "temperature_air_mean_2m",
                            "name_original": "średnia miesięczna temperatura",
                            "unit": "degree_celsius",
                        },
                        {
                            "name": "temperature_air_min_0_05m",
                            "name_original": "minimalna temperatura przy gruncie",
                            "unit": "degree_celsius",
                        },
                        {
                            "name": "temperature_air_min_2m",
                            "name_original": "absolutna temperatura minimalna",
                            "unit": "degree_celsius",
                        },
                        {
                            "name": "temperature_air_min_2m_mean",
                            "name_original": "średnia temperatura minimalna",
                            "unit": "degree_celsius",
                        },
                        {
                            "name": "wind_speed_mean",
                            "name_original": "średnia miesięczna prędkość wiatru",
                            "unit": "meter_per_second",
                        },
                    ],
                },
                {
                    "name": "precipitation",
                    "name_original": "opad",
                    "grouped": True,
                    "timestamp_position": "start",
                    "parameters": [
                        {
                            "name": "precipitation_amount",
                            "name_original": "miesięczna suma opadów",
                            "unit": "millimeter",
                        },
                        {
                            "name": "precipitation_amount_max",
                            "name_original": "opad maksymalny",
                            "unit": "millimeter",
                        },
                    ],
                },
                {
                    "name": "synop",
                    "name_original": "synop",
                    "grouped": True,
                    "timestamp_position": "start",
                    "parameters": [
                        {
                            "name": "cloud_cover_total_mean",
                            "name_original": "średnie miesięczne zachmurzenie ogólne",
                            "unit": "one_eighth",
                        },
                        {
                            "name": "humidity_relative_mean",
                            "name_original": "średnia miesięczna wilgotność względna",
                            "unit": "percent",
                        },
                        {
                            "name": "precipitation_amount",
                            "name_original": "miesięczna suma opadów",
                            "unit": "millimeter",
                        },
                        {
                            "name": "precipitation_amount_day",
                            "name_original": "suma opadu dzień",
                            "unit": "millimeter",
                        },
                        {
                            "name": "precipitation_amount_max",
                            "name_original": "maksymalna dobowa suma opadów",
                            "unit": "millimeter",
                        },
                        {
                            "name": "precipitation_amount_night",
                            "name_original": "suma opadu noc",
                            "unit": "millimeter",
                        },
                        {
                            "name": "pressure_air_site_mean",
                            "name_original": "średnie miesięczne ciśnienie na poziomie stacji",
                            "unit": "hectopascal",
                        },
                        {
                            "name": "pressure_air_sea_level_mean",
                            "name_original": "średnie miesięczne ciśnienie na pozimie morza",
                            "unit": "hectopascal",
                        },
                        {
                            "name": "pressure_vapor_mean",
                            "name_original": "średnie miesięczne ciśnienie pary wodnej",
                            "unit": "hectopascal",
                        },
                        {
                            "name": "snow_depth_max",
                            "name_original": "maksymalna wysokość pokrywy śnieżnej",
                            "unit": "centimeter",
                        },
                        {
                            "name": "temperature_air_max_2m",
                            "name_original": "absolutna temperatura maksymalna",
                            "unit": "degree_celsius",
                        },
                        {
                            "name": "temperature_air_max_2m_mean",
                            "name_original": "średnia temperatura maksymalna",
                            "unit": "degree_celsius",
                        },
                        {
                            "name": "temperature_air_min_2m",
                            "name_original": "absolutna temperatura minimalna",
                            "unit": "degree_celsius",
                        },
                        {
                            "name": "temperature_air_min_2m_mean",
                            "name_original": "średnia temperatura minimalna",
                            "unit": "degree_celsius",
                        },
                        {
                            "name": "temperature_air_min_0_05m",
                            "name_original": "minimalna temperatura przy gruncie",
                            "unit": "degree_celsius",
                        },
                        {
                            "name": "temperature_air_mean_2m",
                            "name_original": "średnia miesięczna temperatura",
                            "unit": "degree_celsius",
                        },
                        {
                            "name": "wind_speed_mean",
                            "name_original": "średnia miesięczna prędkość wiatru",
                            "unit": "meter_per_second",
                        },
                    ],
                },
            ],
        },
    ],
}
ImgwMeteorologyMetadata = build_metadata_model(_ImgwMeteorologyMetadataSpec, "ImgwMeteorologyMetadata")


class ImgwMeteorologyValues(TimeseriesValues[DatasetModel]):
    """Values for the meteorological data from the Institute of Meteorology and Water Management."""

    _endpoint = (
        "https://danepubliczne.imgw.pl/data/dane_pomiarowo_obserwacyjne/dane_meteorologiczne/{resolution}/{dataset}/"
    )
    _file_schema: ClassVar = {
        Resolution.DAILY: {
            "climate": {
                "k_d_t.*.csv": {
                    "column_1": "station_id",
                    "column_3": "year",
                    "column_4": "month",
                    "column_5": "day",
                    "column_6": "średnia dobowa temperatura",
                    "column_8": "średnia dobowa wilgotność względna",
                    "column_10": "średnia dobowa prędkość wiatru",
                    "column_12": "średnie dobowe zachmurzenie ogólne",
                },
                "k_d_[^t].*.csv": {
                    "column_1": "station_id",
                    "column_3": "year",
                    "column_4": "month",
                    "column_5": "day",
                    "column_6": "maksymalna temperatura dobowa",
                    "column_8": "minimalna temperatura dobowa",
                    "column_10": "średnia dobowa temperatura",
                    "column_12": "temperatura minimalna przy gruncie",
                    "column_14": "suma dobowa opadów",
                    "column_17": "wysokość pokrywy śnieżnej",
                },
            },
            "precipitation": {
                "o_d.*.csv": {
                    "column_1": "station_id",
                    "column_3": "year",
                    "column_4": "month",
                    "column_5": "day",
                    "column_6": "suma dobowa opadów",
                    "column_9": "wysokość pokrywy śnieżnej",
                    "column_11": "wysokość świeżospałego śniegu",
                },
            },
            "synop": {
                "s_d_t.*.csv": {
                    "column_1": "station_id",
                    "column_3": "year",
                    "column_4": "month",
                    "column_5": "day",
                    "column_6": "średnie dobowe zachmurzenie ogólne",
                    "column_8": "średnia dobowa prędkość wiatru",
                    "column_10": "średnia dobowa temperatura",
                    "column_12": "średnia dobowe ciśnienie pary wodnej",
                    "column_14": "średnia dobowa wilgotność względna",
                    "column_16": "średnia dobowe ciśnienie na poziomie stacji",
                    "column_18": "średnie dobowe ciśnienie na pozimie morza",
                    "column_20": "suma opadu dzień",
                    "column_22": "suma opadu noc",
                },
                "s_d_[^t].*.csv": {
                    "column_1": "station_id",
                    "column_3": "year",
                    "column_4": "month",
                    "column_5": "day",
                    "column_6": "maksymalna temperatura dobowa",
                    "column_8": "minimalna temperatura dobowa",
                    "column_10": "średnia dobowa temperatura",
                    "column_12": "temperatura minimalna przy gruncie",
                    "column_14": "suma dobowa opadów",
                    "column_17": "wysokość pokrywy śnieżnej",
                },
            },
        },
        Resolution.MONTHLY: {
            "climate": {
                "k_m_d.*.csv": {
                    "column_1": "station_id",
                    "column_3": "year",
                    "column_4": "month",
                    "column_5": "absolutna temperatura maksymalna",
                    "column_7": "średnia temperatura maksymalna",
                    "column_9": "absolutna temperatura minimalna",
                    "column_11": "średnia temperatura minimalna",
                    "column_13": "średnia miesięczna temperatura",
                    "column_15": "minimalna temperatura przy gruncie",
                    "column_17": "miesieczna suma opadów",
                    "column_19": "maksymalna dobowa suma opadów",
                    "column_23": "maksymalna wysokość pokrywy śnieżnej",
                },
                "k_m_t.*.csv": {
                    "column_1": "station_id",
                    "column_3": "year",
                    "column_4": "month",
                    "column_5": "średnia miesięczna temperatura",
                    "column_7": "średnia miesięczna wilgotność względna",
                    "column_9": "średnia miesięczna prędkość wiatru",
                    "column_11": "średnie miesięczne zachmurzenie ogólne",
                },
            },
            "precipitation": {
                "o_m.*.csv": {
                    "column_1": "station_id",
                    "column_3": "year",
                    "column_4": "month",
                    "column_5": "miesięczna suma opadów",
                    "column_9": "opad maksymalny",
                },
            },
            "synop": {
                "s_m_d.*.csv": {
                    "column_1": "station_id",
                    "column_3": "year",
                    "column_4": "month",
                    "column_5": "absolutna temperatura maksymalna",
                    "column_7": "średnia temperatura maksymalna",
                    "column_9": "absolutna temperatura minimalna",
                    "column_11": "średnia temperatura minimalna",
                    "column_13": "średnia miesięczna temperatura",
                    "column_15": "minimalna temperatura przy gruncie",
                    "column_17": "miesięczna suma opadów",
                    "column_19": "maksymalna dobowa suma opadów",
                    "column_25": "maksymalna wysokość pokrywy śnieżnej",
                },
                "s_m_t.*.csv": {
                    "column_1": "station_id",
                    "column_3": "year",
                    "column_4": "month",
                    "column_5": "średnie miesięczne zachmurzenie ogólne",
                    "column_7": "średnia miesięczna prędkość wiatru",
                    "column_9": "średnia miesięczna temperatura",
                    "column_11": "średnie miesięczne ciśnienie pary wodnej",
                    "column_13": "średnia miesięczna wilgotność względna",
                    "column_15": "średnie miesięczne ciśnienie na poziomie stacji",
                    "column_17": "średnie miesięczne ciśnienie na pozimie morza",
                    "column_19": "suma opadu dzień",
                    "column_21": "suma opadu noc",
                },
            },
        },
    }

    def _files_ahead(self, station_id: str, datasets: Sequence[DatasetModel]) -> FilesAhead:
        """Name the archives of the station that only it reads, which are those of the daily synop (GH-3454).

        These are its per-station files of the periods that have ended, and the monthly files of the year under way
        (GH-3941), which hold every station and which the fetch-ahead fetches once for the walk. The files of the other
        datasets are one for each month or year for every station, which the first station to need one downloads, and
        which the station after it finds in the cache.
        """
        archives: dict[str, CacheExpiry] = {}
        for dataset in datasets:
            if dataset.resolution.value == Resolution.DAILY and dataset.name == "synop":
                archives |= self._get_archives(dataset, station_id)
        # each archive has the expiry the collection downloads it with (GH-3931)
        return FilesAhead(urls=list(archives), ttl=CacheExpiry.FIVE_MINUTES, ttls=archives)

    def _collect_station_parameter_or_dataset(
        self,
        station_id: str,
        parameter_or_dataset: DatasetModel,
    ) -> pl.DataFrame:
        """Collect data for the given station and dataset."""
        from typing import cast  # noqa: PLC0415

        settings = cast("Settings", self._sr.request.settings)
        # an archive of a period that has ended is kept 12 hours, that of the period under way 5 minutes (GH-3931)
        folders_gone: list[str] = []
        files = download_archives(self._get_archives(parameter_or_dataset, station_id, folders_gone), settings)
        if folders_gone:
            note_skipped_download(SkipCause.EMPTY_DIRECTORY)
        # a 404 is a file that is not there, and is dropped and told; any other failure -- a timeout, a 5xx
        # after the retries -- is an outage, which dropped would read as a station without data
        withdrawn = []
        for file in files:
            if file.status != 404:
                file.raise_if_exception()
            else:
                note_skipped_download(SkipCause.WITHDRAWN)
                withdrawn.append(file.url)
        if withdrawn:
            # it may have been consolidated into another folder, which the cached listings do not name yet
            forget_listings_of_archives(withdrawn, settings)
        files = [file for file in files if isinstance(file.content, BytesIO)]
        data = []
        file_schema = self._file_schema[parameter_or_dataset.resolution.value][parameter_or_dataset.name]
        for file in files:
            start_reading()
            with naming_unreadable_download():
                df = self._parse_file(
                    file=file,
                    station_id=station_id,
                    resolution=parameter_or_dataset.resolution.value,
                    file_schema=file_schema,
                )
            if not df.is_empty():
                # the date IMGW wrote the archive travels with its rows (`_note_files_with_rows`, GH-2567)
                data.append(df.with_columns(pl.lit(file.last_modified, dtype=pl.Datetime("us", "UTC")).alias(UPDATED)))
        try:
            df = pl.concat(data)
        except ValueError:
            return pl.DataFrame()
        if df.is_empty():
            return pl.DataFrame()
        # the dates are IMGW's own, read as UTC by the core
        return self._note_files_with_rows(df, parameter_or_dataset)

    def _parse_file(
        self,
        file: File,
        station_id: str,
        resolution: Resolution,
        file_schema: dict,
    ) -> pl.DataFrame:
        """Parse the meteorological zip file."""
        zfs = open_zip(file)
        data = []
        files = zfs.glob("*")
        for file_pattern, schema in file_schema.items():
            matched_path: str | None = None
            for f in files:
                if re.match(file_pattern, f):
                    matched_path = f
                    break
            if matched_path is None:
                # IMGW stopped writing `k_d_t` into the monthly climate zips with May 2024 and `s_d_t` into
                # the synop ones with July 2024: such a zip holds `k_d` or `s_d` alone, and the parameters
                # only the missing file carries have no value for that period
                log.debug("%s holds no file for %s, skipped", file.url, file_pattern)
                continue
            df = self._parse_csv(
                file=zfs.read_bytes(matched_path),
                station_id=station_id,
                resolution=resolution,
                schema=schema,
                statusless=_STATUSLESS_COLUMNS.get(file_pattern, frozenset()),
            )
            if df.is_empty():
                continue
            if file_pattern in _ABSENT_DAY_NO_PHENOMENON:
                df = self._fill_absent_days(df, _ABSENT_DAY_NO_PHENOMENON[file_pattern])
            data.append(df)
        try:
            df = pl.concat(data)
        except ValueError:
            return pl.DataFrame()
        if df.is_empty():
            return pl.DataFrame()
        return df.unique(subset=["parameter", "timestamp"], keep="first", maintain_order=True)

    @staticmethod
    def _parse_csv(
        file: bytes,
        station_id: str,
        resolution: Resolution,
        schema: dict,
        statusless: frozenset[int] = frozenset(),
    ) -> pl.DataFrame:
        """Parse a single file from the meteorological zip file."""
        df = read_csv_without_header(file, encoding="latin-1", separator=",", infer_schema_length=0)
        status_columns = {}
        for column, name in schema.items():
            position = int(column.removeprefix("column_"))
            if name in _STRUCTURAL_COLUMNS or position in statusless:
                continue
            status = f"column_{position + 1}"
            if status in df.columns and status not in schema:
                status_columns[column] = status
        df = df.select(*schema, *status_columns.values())
        df = df.with_columns(
            pl.when(pl.col(status).str.strip_chars().eq(_STATUS_NO_MEASUREMENT))
            .then(None)
            .when(pl.col(status).str.strip_chars().eq(_STATUS_NO_PHENOMENON))
            .then(pl.lit("0"))
            .otherwise(pl.col(column))
            .alias(column)
            for column, status in status_columns.items()
        )
        # A status is named after the value it belongs to, suffixed, so that stripping the suffix
        # unpivots it to the same parameter and the join below carries it to its own value.
        statuses = {status: schema[column] + _STATUS_SUFFIX for column, status in status_columns.items()}
        df = df.rename({**schema, **statuses})
        df = df.with_columns(pl.col("station_id").str.strip_chars())
        df = df.filter(pl.col("station_id").eq(station_id))
        if df.is_empty():
            return pl.DataFrame()
        values = ImgwMeteorologyValues._unpivot(df.select(list(schema.values())), resolution, "value")
        if not statuses:
            return values.with_columns(pl.lit(None, dtype=pl.String).alias("quality_flags"))
        structural = [name for name in schema.values() if name in _STRUCTURAL_COLUMNS]
        quality = ImgwMeteorologyValues._unpivot(df.select(*structural, *statuses.values()), resolution, "status")
        quality = quality.with_columns(pl.col("parameter").str.strip_suffix(_STATUS_SUFFIX))
        quality = quality.select(
            "station_id",
            "timestamp",
            "parameter",
            join_quality_flags(pl.when(pl.col("status").str.strip_chars().is_in(_STATUS_CODES)).then(pl.col("status"))),
        )
        return values.join(quality, on=["station_id", "timestamp", "parameter"], how="left")

    @staticmethod
    def _fill_absent_days(values: pl.DataFrame, names: frozenset[str]) -> pl.DataFrame:
        """Return ``names`` as a zero on every day of the station's months that has no row for them."""
        months = values.select(
            pl.col("station_id"),
            pl.col("timestamp").dt.truncate("1mo").alias("month"),
        ).unique()
        days = months.select(
            pl.col("station_id"),
            pl.datetime_ranges(pl.col("month"), pl.col("month").dt.month_end(), interval="1d").alias("timestamp"),
        ).explode("timestamp", empty_as_null=False)
        days = days.join(pl.DataFrame({"parameter": sorted(names)}), how="cross")
        absent = days.join(values, on=["station_id", "timestamp", "parameter"], how="anti")
        absent = absent.select(
            pl.col("station_id"),
            pl.col("timestamp"),
            pl.col("parameter"),
            pl.lit("0", dtype=pl.String).alias("value"),
            pl.lit(_QUALITY_ABSENT_DAY, dtype=pl.String).alias("quality_flags"),
        )
        return pl.concat([values, absent])

    @staticmethod
    def _unpivot(df: pl.DataFrame, resolution: Resolution, value_name: str) -> pl.DataFrame:
        """Turn the year/month[/day] columns into a date and the remaining columns into rows."""
        if resolution == Resolution.DAILY:
            exp1 = pl.all().exclude(["year", "month", "day"])
            exp2 = pl.datetime("year", "month", "day").alias("timestamp")
        else:
            exp1 = pl.all().exclude(["year", "month"])
            exp2 = pl.datetime("year", "month", 1).alias("timestamp")
        df = df.select(exp1, exp2)
        return df.unpivot(index=["station_id", "timestamp"], variable_name="parameter", value_name=value_name)

    def _get_archives(
        self, dataset: DatasetModel, station_id: str, skipped: list[str] | None = None
    ) -> dict[str, CacheExpiry]:
        """Get the URL of each archive of the dataset the request reads, with the expiry it is downloaded with.

        The expiry follows the period of the archive (`archive_expiries`), which is read from its name once, by
        `_file_period`, the expressions that select the archives of the request's window.
        """
        url = self._endpoint.format(resolution=dataset.resolution.name_original, dataset=dataset.name_original)
        interval = portion.closed(self._sr.start, self._sr.end) if self._sr.start else None
        files = list_files_for_interval(url, self._sr.settings, interval, skipped=skipped)
        df_files = pl.DataFrame({"url": files}, schema={"url": pl.String})
        df_files = df_files.with_columns(pl.col("url").str.split("/").list.last().alias("file"))
        df_files = df_files.filter(pl.col("file").str.ends_with(".zip"))
        start, end = _file_period(dataset)
        if dataset.resolution.value == Resolution.DAILY and dataset.name == "synop":
            df_files = _select_synop_archives(df_files, station_id, start, end, interval)
        elif interval is not None:
            df_files = keep_files_overlapping(df_files, start, end, interval)
        return archive_expiries(df_files, end)


#: the closed periods of the daily synop, one file per station: "2024_100_s.zip" (a year), "1951_1955_100_s.zip"
_SYNOP_STATION_ARCHIVE = r"^\d{4}(?:_\d{4})?_(?P<code>\d{3})_s\.zip$"
#: the year under way of the daily synop, one file per month for every station: "2026_10_s.zip" (GH-3941)
_SYNOP_MONTH_ARCHIVE = r"^\d{4}_\d{2}_s\.zip$"


def _select_synop_archives(
    df_files: pl.DataFrame, station_id: str, start: pl.Expr, end: pl.Expr, interval: portion.Interval | None
) -> pl.DataFrame:
    """Keep the archives of the daily synop that hold the station: its own files, and the months of a year without one.

    IMGW archives the daily synop per station for a period that has ended (a year or a decade, ``YYYY_NNN_s.zip``,
    ``NNN`` the last three digits of the station id), but publishes the year under way per month for every station
    (``YYYY_MM_s.zip``, one file with all the stations, in the same layout as the per-station ones). The monthly files
    of a year are replaced by the per-station file when IMGW consolidates the year, and for a while the folder may hold
    both. The listing decides: a monthly file is read only for a year that no per-station file of the station covers,
    so that no day is read twice, and the all-station file is not downloaded for nothing. Of those the months the
    window ``interval`` overlaps are kept (``start`` and ``end`` give the period of a name); the per-station files are
    all kept, as the folders of the listing are already cut to the window.
    """
    code = station_id[-3:]
    # a name that carries the code is the station's, whether or not its period can be read (it is then kept 5 minutes)
    station = df_files.filter(pl.col("file").str.contains(f"_{code}_"))
    monthly = df_files.filter(pl.col("file").str.contains(_SYNOP_MONTH_ARCHIVE))
    covered: set[int] = set()
    for name in station.filter(pl.col("file").str.extract(_SYNOP_STATION_ARCHIVE, 1) == code).get_column("file"):
        years = [int(year) for year in name.split("_")[:2] if len(year) == 4]
        covered.update(range(years[0], years[-1] + 1))
    monthly = monthly.filter(~pl.col("file").str.slice(0, 4).cast(pl.Int64).is_in(covered))
    if interval is not None:
        monthly = keep_files_overlapping(monthly, start, end, interval).select(monthly.columns)
    return pl.concat([station, monthly])


def _file_period(dataset: DatasetModel) -> tuple[pl.Expr, pl.Expr]:
    """Give the first and last instant an archive covers, as expressions on the ``file`` column of its name.

    The last instant is 00:00 UTC of the last day the archive covers. A name the expressions cannot read has a null
    period, which `keep_files_overlapping` refuses and `archive_expiries` keeps five minutes.
    """
    parts = pl.col("file").str.split("_")
    # "2024_01_k.zip" covers one month, "1951_k.zip" one year
    year = parts.list.first().str.to_datetime("%Y", time_zone="UTC", strict=False)
    month = parts.list.slice(0, 2).list.join("_").str.to_datetime("%Y_%m", time_zone="UTC", strict=False)
    if dataset.resolution.value == Resolution.MONTHLY or (
        dataset.resolution.value == Resolution.DAILY and dataset.name == "synop"
    ):
        # "1951_m_k.zip" covers one year, "1951_1955_m_k.zip" the years from the first to the second, and the same
        # for the per-station daily synop, "2024_100_s.zip" and "1951_1955_100_s.zip"
        first_year = parts.list.first()
        last_year = pl.when(parts.list.len() == 3).then(first_year).otherwise(parts.list.get(1, null_on_oob=True))
        start = pl.datetime(first_year.cast(pl.Int64, strict=False), 1, 1, time_zone="UTC")
        end = pl.datetime(last_year.cast(pl.Int64, strict=False), 12, 31, time_zone="UTC")
        if dataset.resolution.value == Resolution.MONTHLY:
            return start, end
        # but the year under way of the daily synop is one file per month, "2026_10_s.zip" (GH-3941): the one name of
        # three parts whose second part is two digits, where the station code of a per-station file has three
        is_month = (parts.list.len() == 3) & (parts.list.get(1, null_on_oob=True).str.len_chars() == 2)
        return (
            pl.when(is_month).then(month).otherwise(start),
            pl.when(is_month).then(month.dt.offset_by("1mo").dt.offset_by("-1d")).otherwise(end),
        )
    one_year = parts.list.len() == 2
    start = pl.when(one_year).then(year).otherwise(month)
    end = pl.when(one_year).then(year.dt.offset_by("1y")).otherwise(month.dt.offset_by("1mo")).dt.offset_by("-1d")
    return start, end


@dataclass(kw_only=True)
class ImgwMeteorologyRequest(TimeseriesRequest):
    """Request for meteorological data from the Institute of Meteorology and Water Management."""

    metadata = ImgwMeteorologyMetadata
    _values = ImgwMeteorologyValues
    _endpoint = "https://dane.imgw.pl/datastore/getfiledown/Arch/Telemetria/Meteo/kody_stacji.csv"

    # extend base columns of core class with the river catchment a station is listed under, as published, and with
    # `short_code`, IMGW's five-character code of the station from `wykaz_stacji.csv` (GH-4070): `375` for a synop
    # station (Warszawa), four or five digits for the others (`5409`, `95414`), which the maps of the archives
    # (`mapa_zawartosci_*.pdf`) key their stations by. 571 of the 800 stations of the catalogue have one; it is no WMO
    # number, so it fills no `wmo_id`
    _base_columns: ClassVar = (
        *TimeseriesRequest._base_columns,  # noqa: SLF001
        "river",
        "short_code",
    )

    def _peak_rows_of(
        self,
        reads: Sequence[DatasetRead],
        window: tuple[dt.datetime | None, dt.datetime | None],
        now: dt.datetime,
    ) -> int:
        """Estimate what reading the daily files holds: one archive of every station at a time (GH-4997).

        Measured, peak over idle, synthetic archives of 250 stations: about 100 MB for a year, and no more for ten years
        of the monthly archives, which hold the record from 2001. Before that an archive holds a year, and what is
        kept of each adds about 30 MB.
        """
        start, end = window
        rows = 0
        for read in reads:
            dataset = read.parameters[0].dataset
            if dataset.resolution.value != Resolution.DAILY or dataset.name == "synop":
                continue
            first = start.year if start else (read.start.year if read.start else 1951)
            last = min(end.year if end else now.year, now.year)
            # a window still to come, or before the archives, which begin in 1951, reads none
            if first > last or last < 1951:
                continue
            yearly_archives = max(min(last, 2000) - max(first, 1951) + 1, 0)
            rows += 100_000 + 30_000 * max(yearly_archives - 1, 0)
        return rows

    def _all(self) -> pl.LazyFrame:
        """Get all available stations: every dataset the whole catalogue, the synop one the synop stations only."""
        from typing import cast  # noqa: PLC0415

        settings = cast("Settings", self.settings)
        catalogue = self._catalogue(settings)
        if catalogue.is_empty():
            return pl.LazyFrame()
        # `kody_stacji.csv` is one list of the climate, precipitation and synop stations. The synop archives hold the
        # synop stations alone, so a synop request lists those (GH-3944), and the stations of the other datasets stay
        # as the list gives them. The core copies a frame without ``resolution`` and ``dataset`` once per dataset, so
        # the frames are tagged here, as the stations differ.
        codes = self._codes(settings)
        # a station the list names with two codes (three of them: a climate and a precipitation one) has none: which
        # of the two is its code is not told
        catalogue = catalogue.join(
            codes.group_by("station_id", maintain_order=True).agg(
                pl.when(pl.col("short_code").n_unique() == 1).then(pl.col("short_code").first()).alias("short_code")
            ),
            on="station_id",
            how="left",
            maintain_order="left",
        )
        synop_ids: pl.Series | None = None
        frames = []
        for resolution, dataset in self._requested_datasets:
            stations = catalogue
            if dataset == "synop":
                if synop_ids is None:
                    synop_ids = _synop_station_ids(codes)
                stations = catalogue.filter(pl.col("station_id").is_in(synop_ids.implode()))
            frames.append(
                stations.with_columns(
                    pl.lit(resolution, dtype=pl.String).alias("resolution"),
                    pl.lit(dataset, dtype=pl.String).alias("dataset"),
                )
            )
        return pl.concat(frames).lazy() if frames else catalogue.lazy()

    def _codes(self, settings: Settings) -> pl.DataFrame:
        """Read `wykaz_stacji.csv`; for a request without the synop dataset a list that cannot be read is no failure.

        The synop stations are picked by it, so for `synop` a list that is unreadable is raised, whatever the reason.
        For the other datasets it is an addition to the stations, as the Stationslexikon is to those of
        `dwd/observation` (GH-4073): a server that answers badly (`DownloadError`) or a list that is no longer the one
        (`MetaFileFormatError`) leaves `short_code` null, with the warning `station-codes-unavailable` in the log and in
        the answer. A connection that cannot be made (`NoInternetError`) and a rate limit (`ProviderRateLimitError`) are
        raised, as everywhere: `kody_stacji.csv` would not have been read either, or the next request meets it too.
        """
        try:
            return _station_codes(settings)
        except (NoInternetError, ProviderRateLimitError):
            raise
        except (DownloadError, MetaFileFormatError) as error:
            if any(dataset == "synop" for _, dataset in self._requested_datasets):
                raise
            warn_response(
                log,
                STATION_CODES_UNAVAILABLE,
                f"IMGW's list of station codes could not be read, so the stations have no short_code: {error}",
            )
            return pl.DataFrame(schema={"station_id": pl.String, "short_code": pl.String})

    def _catalogue(self, settings: Settings) -> pl.DataFrame:
        """Read `kody_stacji.csv`, the list of the stations with their positions."""
        file = download_file(
            url=self._endpoint,
            cache_dir=settings.cache_dir,
            ttl=CacheExpiry.METAINDEX,
            client_kwargs=settings.fsspec_client_kwargs,
            cache_disable=settings.cache_disable,
            use_certifi=settings.use_certifi,
        )
        file.raise_if_exception()
        if isinstance(file.content, Exception):
            return pl.DataFrame()
        # the list has a single header line: skip it and read every row after it as a station, so
        # that the first station is not taken for the header
        df = pl.read_csv(
            file.content,
            encoding="utf8",
            has_header=False,
            separator=";",
            skip_rows=1,
            infer_schema_length=0,
        )
        df = df[:, 1:]
        # drop the "Rok założenia" (station founding year) column, which isn't part of our schema. The list gives
        # "Rzeka", the river catchment with its hydrographic code such as `Odra (1)`, and no region: `region` stays null
        df = df.drop(df.columns[3])
        df.columns = [
            "station_id",
            "name",
            "river",
            "latitude",
            "longitude",
            "elevation",
        ]
        df = df.with_columns(
            # the list pads some names with a trailing blank (`RADZIECHOWY `),
            # which an exact comparison of the name then misses
            pl.col("name").str.strip_chars(),
            # the river is trimmed the same way, and a station the list gives none is null, not an empty string
            pl.col("river").str.strip_chars().replace("", None),
            convert_dms_string_to_dd(pl.col("latitude")),
            convert_dms_string_to_dd(pl.col("longitude")),
            pl.col("elevation").str.replace(" ", ""),
        )
        return _swap_misplaced_positions(df)


#: Where Poland is, `(south, north, west, east)` in degrees, a little wider than its borders (49.0 to 54.84 north, 14.12
#: to 24.15 east): the box `_swap_misplaced_positions` tells a swapped position by, and the box the catalogue rules hold
#: the list to (`COUNTRY_BBOX` of the tests)
_POLAND = (49.0, 54.9, 14.1, 24.2)


def _swap_misplaced_positions(df: pl.DataFrame) -> pl.DataFrame:
    """Swap latitude and longitude of the stations the list gives with the two the wrong way round (GH-4834).

    `kody_stacji.csv` lists Miedzybrodzie Zywieckie (249191050, on the Sola) at latitude 19 13 13 and longitude
    49 46 16 (read 2026-12-17: the one row of 804 that is outside Poland), which is a point in Saudi Arabia, so a
    search by place never found the station and one near there did. The id confirms it: IMGW's ids of this list carry
    the degrees of the latitude and of the longitude (`2 49 19 1050`: 49 north, 19 east; 803 of the 804 ids agree with
    their position to the degree, Szczyrk 249180210 at 19.02 east is the one that does not). A swapped pair is a
    valid position, so it is told by where it lies: a position is swapped only when it is outside ``_POLAND`` and
    swapped it is inside. A position inside is never touched, and one that is outside either way is left as the list
    gives it, as no swap puts it right.

    Args:
        df: stations with ``station_id``, ``latitude`` and ``longitude`` columns

    Returns:
        the stations with the pair swapped where the rule says so, in the same order

    """
    latitude, longitude = pl.col("latitude"), pl.col("longitude")
    south, north, west, east = _POLAND

    def inside(lat: pl.Expr, lon: pl.Expr) -> pl.Expr:
        return lat.is_between(south, north) & lon.is_between(west, east)

    # a station without a position is null in both and never swapped
    swap = (~inside(latitude, longitude) & inside(longitude, latitude)).fill_null(value=False)
    swapped = df.filter(swap)
    if swapped.is_empty():
        return df
    log.debug(
        f"IMGW: swapped latitude and longitude of {swapped.height} stations whose position is outside Poland: "
        f"{', '.join(swapped.get_column('station_id').to_list())}"
    )
    return df.with_columns(
        pl.when(swap).then(longitude).otherwise(latitude).alias("latitude"),
        pl.when(swap).then(latitude).otherwise(longitude).alias("longitude"),
    )


#: IMGW's own list of the stations of its meteorological archives (`Opis.txt`: the station code, the name and the
#: five-character code), which gives a station once, the synop stations among them (2184 rows for 2181 ids on
#: 2026-11-17: three stations have a second code, a climate and a precipitation one). `Opis.txt` also names the
#: maps of what each station type holds, keyed by that code (`mapa_zawartosci_synop.pdf`, `_klimat.pdf`, `_opad.pdf`)
_STATION_LIST_URL = (
    "https://danepubliczne.imgw.pl/data/dane_pomiarowo_obserwacyjne/dane_meteorologiczne/wykaz_stacji.csv"
)
#: a row of that list whose five-character code is of at most three digits: the code of a synop station, as the map
#: `mapa_zawartosci_synop.pdf` documents it (read 2026-11-10, dated 2026-10-06: its 68 codes have three digits and are
#: all among the 73 of the list; the klimat and opad maps carry four and five), which is the
#: ``NNN`` of its per-station files in `dobowe/synop` (``"352200375","WARSZAWA","  375"``). The climate and the
#: precipitation stations carry four and five digits (``"250180460","ADAMOWICE","95414"``), and none had fewer when
#: the list was read (2026-11-10: 73 synop codes, all different, 59 of them with data in 2026; for the 63 of them
#: in `kody_stacji.csv` the code is the last three digits of the id, which is how the values find the files) (GH-3944)
#: Five synop stations have daily synop archives (`dobowe/synop`) and are in no list that gives a position: Zgorzelec
#: 351150405, Gdańsk-Port Północny 354180140, Bydgoszcz 353170240, Gdańsk-Rębiechowo 354180150 and Żarnowiec 354180131
#: (GH-3948). `wykaz_stacji.csv` names them with no position, and `mapa_zawartosci_synop.pdf` gives positions that
#: IMGW calls approximate (to the minute for four) and no elevation, so they stay out of the catalogue. Bydgoszcz,
#: Gdańsk-Rębiechowo and Gdańsk-Port Północny are listed in `kody_stacji.csv` under newer ids (253180220, 254180090,
#: 254180260): other station records, not merged by name.
_CODE_ROW = re.compile(r'^"(\d{9})","[^"]*","\s*(\d{1,5})\s*"\s*$', re.MULTILINE)
#: the longest code of a synop station
_SYNOP_CODE_LENGTH = 3


def _station_codes(settings: Settings) -> pl.DataFrame:
    """Give the rows of IMGW's list of its stations, the nine-digit `station_id` and the code, `short_code` (GH-3944).

    The synop archives hold per-station files for the stations that report synop, which are a small part of the
    stations of `kody_stacji.csv` (59 of about 800). IMGW documents them by the five-character code of its map
    `mapa_zawartosci_synop.pdf` (three digits for each of its 68 stations, where the klimat and opad maps carry four
    and five). The listings of the archives give that three-digit code only, which many stations of the other kinds
    share (250240010 and 253150010 end in 010): the nine-digit id is what tells them apart, and `wykaz_stacji.csv`
    gives it with the code. One small file, kept as long as the catalogue, and no directory is listed for it.

    The code is also the column `short_code` of every dataset's stations (GH-4070). A row of the list that does not
    have the shape of the others is left out: that of GOŁYMIN-OŚRODEK is malformed (its name and the code `93668` are
    in one pair of quotes, with a comma between them and a quote missing).
    """
    file = download_file(
        url=_STATION_LIST_URL,
        cache_dir=settings.cache_dir,
        ttl=CacheExpiry.METAINDEX,
        client_kwargs=settings.fsspec_client_kwargs,
        cache_disable=settings.cache_disable,
        use_certifi=settings.use_certifi,
    )
    file.raise_if_exception()
    if isinstance(file.content, Exception):
        return pl.DataFrame(schema={"station_id": pl.String, "short_code": pl.String})
    rows = _CODE_ROW.findall(file.content.read().decode("cp1250", errors="replace"))
    if not rows:
        # a list that names no station is a list that has changed its layout, and read as no codes it would leave the
        # column empty and every synop answer empty without a word
        msg = f"The IMGW station list {_STATION_LIST_URL} names no station: its layout has changed"
        error = MetaFileFormatError(msg)
        # a cut body as much as a changed layout, and a request without the synop dataset goes on without it (GH-4995)
        drop_unreadable_download(error, file=file)
        raise error
    return pl.DataFrame(rows, schema={"station_id": pl.String, "short_code": pl.String}, orient="row")


def _synop_station_ids(codes: pl.DataFrame) -> pl.Series:
    """Give the ids of the stations of the list with a code of at most three digits: those that report synop."""
    synop = codes.filter(pl.col("short_code").str.len_chars() <= _SYNOP_CODE_LENGTH)
    if codes.height and synop.is_empty():
        # a list that names no synop station is a list that has changed its layout, and read as no stations it would
        # empty every synop answer without a word
        msg = f"The IMGW station list {_STATION_LIST_URL} names no synop station: its layout has changed"
        raise MetaFileFormatError(msg)
    return synop.get_column("station_id")
