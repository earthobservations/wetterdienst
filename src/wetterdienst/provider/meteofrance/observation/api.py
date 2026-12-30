# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Météo-France observation data provider ("Données climatologiques de base")."""

from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, cast
from zoneinfo import ZoneInfo

import polars as pl

from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.model.judge import Beside, Bound, Rule
from wetterdienst.model.quality_flags import (
    SPEED_BESIDE,
    Sentinel,
    calm,
    join_quality_flags,
    no_direction_code,
    null_sentinels,
    with_speed_beside,
)
from wetterdienst.model.request import TimeseriesRequest
from wetterdienst.model.values import UPDATED, TimeseriesValues
from wetterdienst.provider.meteofrance.observation.metadata import MeteoFranceObservationMetadata
from wetterdienst.util.archive import gunzip_lines
from wetterdienst.util.datetime import is_plausible_update, parse_source_date
from wetterdienst.util.network import (
    RedirectRefusedError,
    cached_file_time,
    download_file,
    download_files,
    fetchable_link,
)
from wetterdienst.util.response_warnings import note_skipped_download
from wetterdienst.util.row_claim import start_reading

if TYPE_CHECKING:
    import datetime as dt
    from collections.abc import Mapping, Sequence

    from wetterdienst.model.metadata import DatasetModel, ParameterModel
    from wetterdienst.model.request import DatasetRead
    from wetterdienst.settings import Settings
    from wetterdienst.util.network import File

log = logging.getLogger(__name__)

#: the member of a resource that carries the time its listing was read, as `time.time()` has it
_LISTED_AT = "listed_at"
#: the column that carries the date of the file a row is of, from the listing, until the rows the answer keeps are known

# "Données climatologiques de base" (daily / monthly), sharded per French department.
# data.gouv.fr dataset ids. Used to discover the exact current resource URLs at request time
# instead of hardcoding the period-bucket labels (e.g. "2025-2026"), which Météo-France shifts
# forward over time as new data becomes available.
_CLIMATE_DATASET_IDS = {
    "daily": "6569b51ae64326786e4e8e1a",
    "monthly": "6569b3d7d193b4daf2b43edc",
    "hourly": "6569b4473bedf2e7abad3b72",
    "6_minutes": "6569ad61106d1679c93cdf77",
}
_CLIMATE_BASE_URL = "https://www.data.gouv.fr/api/1/datasets/"
_CLIMATE_RESOURCE_PREFIXES = {
    "daily": "QUOT_departement_{department}_periode_",
    "monthly": "MENS_departement_{department}_periode_",
    "hourly": "HOR_departement_{department}_periode_",
    "6_minutes": "MIN_departement_{department}_periode_",
}
# dataset name -> resource title suffix used to pick the right file group for a department;
# only "daily" splits into multiple file groups at the source, hence the empty suffixes
# elsewhere (hourly's "core"/"others" split only exists at the wetterdienst level, both read
# from the same unsplit source file)
_CLIMATE_RESOURCE_SUFFIXES = {
    "daily": {"core": "_RR-T-Vent", "others": "_autres-parametres"},
    "monthly": {"data": ""},
    "hourly": {"core": "", "others": ""},
    "6_minutes": {"data": ""},
}
_CLIMATE_DATE_COLUMNS = {"daily": "AAAAMMJJ", "monthly": "AAAAMM", "hourly": "AAAAMMJJHH", "6_minutes": "AAAAMMJJHHMN"}
# The most a climate file may unpack to. The largest measured is the 6-minute file of the overseas department 974
# (2010-2019): 148 MB compressed, about 3.5 GB unpacked; 8 GiB is more than twice that.
_MAX_UNPACKED_BYTES = 8 * 1024**3
# how much of an unpacked file is parsed at a time, whole lines of it
_BLOCK_BYTES = 2 * 1024**2
_CLIMATE_DATE_FORMATS = {"daily": "%Y%m%d", "monthly": "%Y%m", "hourly": "%Y%m%d%H", "6_minutes": "%Y%m%d%H%M"}

_QUOT_RR_T_VENT_SCHEMA = {
    "NUM_POSTE": pl.String,
    "NOM_USUEL": pl.String,
    "LAT": pl.String,
    "LON": pl.String,
    "ALTI": pl.String,
    "AAAAMMJJ": pl.String,
    "RR": pl.String,
    "QRR": pl.String,
    "TN": pl.String,
    "QTN": pl.String,
    "HTN": pl.String,
    "QHTN": pl.String,
    "TX": pl.String,
    "QTX": pl.String,
    "HTX": pl.String,
    "QHTX": pl.String,
    "TM": pl.String,
    "QTM": pl.String,
    "TNTXM": pl.String,
    "QTNTXM": pl.String,
    "TAMPLI": pl.String,
    "QTAMPLI": pl.String,
    "TNSOL": pl.String,
    "QTNSOL": pl.String,
    "TN50": pl.String,
    "QTN50": pl.String,
    "DG": pl.String,
    "QDG": pl.String,
    "FFM": pl.String,
    "QFFM": pl.String,
    "FF2M": pl.String,
    "QFF2M": pl.String,
    "FXY": pl.String,
    "QFXY": pl.String,
    "DXY": pl.String,
    "QDXY": pl.String,
    "HXY": pl.String,
    "QHXY": pl.String,
    "FXI": pl.String,
    "QFXI": pl.String,
    "DXI": pl.String,
    "QDXI": pl.String,
    "HXI": pl.String,
    "QHXI": pl.String,
    "FXI2": pl.String,
    "QFXI2": pl.String,
    "DXI2": pl.String,
    "QDXI2": pl.String,
    "HXI2": pl.String,
    "QHXI2": pl.String,
    "FXI3S": pl.String,
    "QFXI3S": pl.String,
    "DXI3S": pl.String,
    "QDXI3S": pl.String,
    "HXI3S": pl.String,
    "QHXI3S": pl.String,
    "DRR": pl.String,
    "QDRR": pl.String,
    "STATUS_FXI3S": pl.String,
    "STATUS_DXI3S": pl.String,
}

_QUOT_AUTRES_SCHEMA = {
    "NUM_POSTE": pl.String,
    "NOM_USUEL": pl.String,
    "LAT": pl.String,
    "LON": pl.String,
    "ALTI": pl.String,
    "AAAAMMJJ": pl.String,
    "DHUMEC": pl.String,
    "QDHUMEC": pl.String,
    "PMERM": pl.String,
    "QPMERM": pl.String,
    "PMERMIN": pl.String,
    "QPMERMIN": pl.String,
    "INST": pl.String,
    "QINST": pl.String,
    "GLOT": pl.String,
    "QGLOT": pl.String,
    "DIFT": pl.String,
    "QDIFT": pl.String,
    "DIRT": pl.String,
    "QDIRT": pl.String,
    "INFRART": pl.String,
    "QINFRART": pl.String,
    "UV": pl.String,
    "QUV": pl.String,
    "UV_INDICEX": pl.String,
    "QUV_INDICEX": pl.String,
    "SIGMA": pl.String,
    "QSIGMA": pl.String,
    "UN": pl.String,
    "QUN": pl.String,
    "HUN": pl.String,
    "QHUN": pl.String,
    "UX": pl.String,
    "QUX": pl.String,
    "HUX": pl.String,
    "QHUX": pl.String,
    "UM": pl.String,
    "QUM": pl.String,
    "DHUMI40": pl.String,
    "QDHUMI40": pl.String,
    "DHUMI80": pl.String,
    "QDHUMI80": pl.String,
    "TSVM": pl.String,
    "QTSVM": pl.String,
    "ETPMON": pl.String,
    "QETPMON": pl.String,
    "ETPGRILLE": pl.String,
    "QETPGRILLE": pl.String,
    "ECOULEMENTM": pl.String,
    "QECOULEMENTM": pl.String,
    "HNEIGEF": pl.String,
    "QHNEIGEF": pl.String,
    "NEIGETOTX": pl.String,
    "QNEIGETOTX": pl.String,
    "NEIGETOT06": pl.String,
    "QNEIGETOT06": pl.String,
    "NEIG": pl.String,
    "QNEIG": pl.String,
    "BROU": pl.String,
    "QBROU": pl.String,
    "ORAG": pl.String,
    "QORAG": pl.String,
    "GRESIL": pl.String,
    "QGRESIL": pl.String,
    "GRELE": pl.String,
    "QGRELE": pl.String,
    "ROSEE": pl.String,
    "QROSEE": pl.String,
    "VERGLAS": pl.String,
    "QVERGLAS": pl.String,
    "SOLNEIGE": pl.String,
    "QSOLNEIGE": pl.String,
    "GELEE": pl.String,
    "QGELEE": pl.String,
    "FUMEE": pl.String,
    "QFUMEE": pl.String,
    "BRUME": pl.String,
    "QBRUME": pl.String,
    "ECLAIR": pl.String,
    "QECLAIR": pl.String,
    "NB300": pl.String,
    "QNB300": pl.String,
    "BA300": pl.String,
    "QBA300": pl.String,
    "TMERMIN": pl.String,
    "QTMERMIN": pl.String,
    "TMERMAX": pl.String,
    "QTMERMAX": pl.String,
}

_MENSQ_SCHEMA = {
    "NUM_POSTE": pl.String,
    "NOM_USUEL": pl.String,
    "LAT": pl.String,
    "LON": pl.String,
    "ALTI": pl.String,
    "AAAAMM": pl.String,
    "RR": pl.String,
    "QRR": pl.String,
    "NBRR": pl.String,
    "RR_ME": pl.String,
    "RRAB": pl.String,
    "QRRAB": pl.String,
    "RRABDAT": pl.String,
    "NBJRR1": pl.String,
    "NBJRR5": pl.String,
    "NBJRR10": pl.String,
    "NBJRR30": pl.String,
    "NBJRR50": pl.String,
    "NBJRR100": pl.String,
    "PMERM": pl.String,
    "QPMERM": pl.String,
    "NBPMERM": pl.String,
    "PMERMINAB": pl.String,
    "QPMERMINAB": pl.String,
    "PMERMINABDAT": pl.String,
    "TX": pl.String,
    "QTX": pl.String,
    "NBTX": pl.String,
    "TX_ME": pl.String,
    "TXAB": pl.String,
    "QTXAB": pl.String,
    "TXDAT": pl.String,
    "TXMIN": pl.String,
    "QTXMIN": pl.String,
    "TXMINDAT": pl.String,
    "NBJTX0": pl.String,
    "NBJTX25": pl.String,
    "NBJTX30": pl.String,
    "NBJTX35": pl.String,
    "NBJTXI20": pl.String,
    "NBJTXI27": pl.String,
    "NBJTXS32": pl.String,
    "TN": pl.String,
    "QTN": pl.String,
    "NBTN": pl.String,
    "TN_ME": pl.String,
    "TNAB": pl.String,
    "QTNAB": pl.String,
    "TNDAT": pl.String,
    "TNMAX": pl.String,
    "QTNMAX": pl.String,
    "TNMAXDAT": pl.String,
    "NBJTN5": pl.String,
    "NBJTN10": pl.String,
    "NBJTNI10": pl.String,
    "NBJTNI15": pl.String,
    "NBJTNI20": pl.String,
    "NBJTNS20": pl.String,
    "NBJTNS25": pl.String,
    "NBJGELEE": pl.String,
    "TAMPLIM": pl.String,
    "QTAMPLIM": pl.String,
    "TAMPLIAB": pl.String,
    "QTAMPLIAB": pl.String,
    "TAMPLIABDAT": pl.String,
    "NBTAMPLI": pl.String,
    "TM": pl.String,
    "QTM": pl.String,
    "NBTM": pl.String,
    "TMM": pl.String,
    "QTMM": pl.String,
    "NBTMM": pl.String,
    "NBJTMS24": pl.String,
    "TMMIN": pl.String,
    "QTMMIN": pl.String,
    "TMMINDAT": pl.String,
    "TMMAX": pl.String,
    "QTMMAX": pl.String,
    "TMMAXDAT": pl.String,
    "UNAB": pl.String,
    "QUNAB": pl.String,
    "UNABDAT": pl.String,
    "NBUN": pl.String,
    "UXAB": pl.String,
    "QUXAB": pl.String,
    "UXABDAT": pl.String,
    "NBUX": pl.String,
    "UMM": pl.String,
    "QUMM": pl.String,
    "NBUM": pl.String,
    "TSVM": pl.String,
    "QTSVM": pl.String,
    "NBTSVM": pl.String,
    "ETP": pl.String,
    "QETP": pl.String,
    "FXIAB": pl.String,
    "QFXIAB": pl.String,
    "DXIAB": pl.String,
    "QDXIAB": pl.String,
    "FXIDAT": pl.String,
    "NBJFF10": pl.String,
    "NBJFF16": pl.String,
    "NBJFF28": pl.String,
    "NBFXI": pl.String,
    "FXI3SAB": pl.String,
    "QFXI3SAB": pl.String,
    "DXI3SAB": pl.String,
    "QDXI3SAB": pl.String,
    "FXI3SDAT": pl.String,
    "NBJFXI3S10": pl.String,
    "NBJFXI3S16": pl.String,
    "NBJFXI3S28": pl.String,
    "NBFXI3S": pl.String,
    "FXYAB": pl.String,
    "QFXYAB": pl.String,
    "DXYAB": pl.String,
    "QDXYAB": pl.String,
    "FXYABDAT": pl.String,
    "NBJFXY8": pl.String,
    "NBJFXY10": pl.String,
    "NBJFXY15": pl.String,
    "NBFXY": pl.String,
    "FFM": pl.String,
    "QFFM": pl.String,
    "NBFFM": pl.String,
    "INST": pl.String,
    "QINST": pl.String,
    "NBINST": pl.String,
    "NBSIGMA0": pl.String,
    "NBSIGMA20": pl.String,
    "NBSIGMA80": pl.String,
    "GLOT": pl.String,
    "QGLOT": pl.String,
    "NBGLOT": pl.String,
    "DIFT": pl.String,
    "QDIFT": pl.String,
    "NBDIFT": pl.String,
    "DIRT": pl.String,
    "QDIRT": pl.String,
    "NBDIRT": pl.String,
    "HNEIGEFTOT": pl.String,
    "QHNEIGEFTOT": pl.String,
    "HNEIGEFAB": pl.String,
    "QHNEIGEFAB": pl.String,
    "HNEIGEFDAT": pl.String,
    "NBHNEIGEF": pl.String,
    "NBJNEIG": pl.String,
    "NBJHNEIGEF1": pl.String,
    "NBJHNEIGEF5": pl.String,
    "NBJHNEIGEF10": pl.String,
    "NBJSOLNG": pl.String,
    "NEIGETOTM": pl.String,
    "QNEIGETOTM": pl.String,
    "NEIGETOTAB": pl.String,
    "QNEIGETOTAB": pl.String,
    "NEIGETOTABDAT": pl.String,
    "NBJNEIGETOT1": pl.String,
    "NBJNEIGETOT10": pl.String,
    "NBJNEIGETOT30": pl.String,
    "NBJGREL": pl.String,
    "NBJORAG": pl.String,
    "NBJBROU": pl.String,
}

_HOR_SCHEMA = {
    "NUM_POSTE": pl.String,
    "NOM_USUEL": pl.String,
    "LAT": pl.String,
    "LON": pl.String,
    "ALTI": pl.String,
    "AAAAMMJJHH": pl.String,
    "RR1": pl.String,
    "QRR1": pl.String,
    "DRR1": pl.String,
    "QDRR1": pl.String,
    "FF": pl.String,
    "QFF": pl.String,
    "DD": pl.String,
    "QDD": pl.String,
    "FXY": pl.String,
    "QFXY": pl.String,
    "DXY": pl.String,
    "QDXY": pl.String,
    "HXY": pl.String,
    "QHXY": pl.String,
    "FXI": pl.String,
    "QFXI": pl.String,
    "DXI": pl.String,
    "QDXI": pl.String,
    "HXI": pl.String,
    "QHXI": pl.String,
    "FF2": pl.String,
    "QFF2": pl.String,
    "DD2": pl.String,
    "QDD2": pl.String,
    "FXI2": pl.String,
    "QFXI2": pl.String,
    "DXI2": pl.String,
    "QDXI2": pl.String,
    "HXI2": pl.String,
    "QHXI2": pl.String,
    "FXI3S": pl.String,
    "QFXI3S": pl.String,
    "DXI3S": pl.String,
    "QDXI3S": pl.String,
    "HFXI3S": pl.String,
    "QHFXI3S": pl.String,
    "T": pl.String,
    "QT": pl.String,
    "TD": pl.String,
    "QTD": pl.String,
    "TN": pl.String,
    "QTN": pl.String,
    "HTN": pl.String,
    "QHTN": pl.String,
    "TX": pl.String,
    "QTX": pl.String,
    "HTX": pl.String,
    "QHTX": pl.String,
    "DG": pl.String,
    "QDG": pl.String,
    "T10": pl.String,
    "QT10": pl.String,
    "T20": pl.String,
    "QT20": pl.String,
    "T50": pl.String,
    "QT50": pl.String,
    "T100": pl.String,
    "QT100": pl.String,
    "TNSOL": pl.String,
    "QTNSOL": pl.String,
    "TN50": pl.String,
    "QTN50": pl.String,
    "TCHAUSSEE": pl.String,
    "QTCHAUSSEE": pl.String,
    "DHUMEC": pl.String,
    "QDHUMEC": pl.String,
    "U": pl.String,
    "QU": pl.String,
    "UN": pl.String,
    "QUN": pl.String,
    "HUN": pl.String,
    "QHUN": pl.String,
    "UX": pl.String,
    "QUX": pl.String,
    "HUX": pl.String,
    "QHUX": pl.String,
    "DHUMI40": pl.String,
    "QDHUMI40": pl.String,
    "DHUMI80": pl.String,
    "QDHUMI80": pl.String,
    "TSV": pl.String,
    "QTSV": pl.String,
    "PMER": pl.String,
    "QPMER": pl.String,
    "PSTAT": pl.String,
    "QPSTAT": pl.String,
    "PMERMIN": pl.String,
    "QPMERMIN": pl.String,
    "GEOP": pl.String,
    "QGEOP": pl.String,
    "N": pl.String,
    "QN": pl.String,
    "NBAS": pl.String,
    "QNBAS": pl.String,
    "CL": pl.String,
    "QCL": pl.String,
    "CM": pl.String,
    "QCM": pl.String,
    "CH": pl.String,
    "QCH": pl.String,
    "N1": pl.String,
    "QN1": pl.String,
    "C1": pl.String,
    "QC1": pl.String,
    "B1": pl.String,
    "QB1": pl.String,
    "N2": pl.String,
    "QN2": pl.String,
    "C2": pl.String,
    "QC2": pl.String,
    "B2": pl.String,
    "QB2": pl.String,
    "N3": pl.String,
    "QN3": pl.String,
    "C3": pl.String,
    "QC3": pl.String,
    "B3": pl.String,
    "QB3": pl.String,
    "N4": pl.String,
    "QN4": pl.String,
    "C4": pl.String,
    "QC4": pl.String,
    "B4": pl.String,
    "QB4": pl.String,
    "VV": pl.String,
    "QVV": pl.String,
    "DVV200": pl.String,
    "QDVV200": pl.String,
    "WW": pl.String,
    "QWW": pl.String,
    "W1": pl.String,
    "QW1": pl.String,
    "W2": pl.String,
    "QW2": pl.String,
    "SOL": pl.String,
    "QSOL": pl.String,
    "SOLNG": pl.String,
    "QSOLNG": pl.String,
    "TMER": pl.String,
    "QTMER": pl.String,
    "VVMER": pl.String,
    "QVVMER": pl.String,
    "ETATMER": pl.String,
    "QETATMER": pl.String,
    "DIRHOULE": pl.String,
    "QDIRHOULE": pl.String,
    "HVAGUE": pl.String,
    "QHVAGUE": pl.String,
    "PVAGUE": pl.String,
    "QPVAGUE": pl.String,
    "HNEIGEF": pl.String,
    "QHNEIGEF": pl.String,
    "NEIGETOT": pl.String,
    "QNEIGETOT": pl.String,
    "TSNEIGE": pl.String,
    "QTSNEIGE": pl.String,
    "TUBENEIGE": pl.String,
    "QTUBENEIGE": pl.String,
    "HNEIGEFI3": pl.String,
    "QHNEIGEFI3": pl.String,
    "HNEIGEFI1": pl.String,
    "QHNEIGEFI1": pl.String,
    "ESNEIGE": pl.String,
    "QESNEIGE": pl.String,
    "CHARGENEIGE": pl.String,
    "QCHARGENEIGE": pl.String,
    "GLO": pl.String,
    "QGLO": pl.String,
    "GLO2": pl.String,
    "QGLO2": pl.String,
    "DIR": pl.String,
    "QDIR": pl.String,
    "DIR2": pl.String,
    "QDIR2": pl.String,
    "DIF": pl.String,
    "QDIF": pl.String,
    "DIF2": pl.String,
    "QDIF2": pl.String,
    "UV": pl.String,
    "QUV": pl.String,
    "UV2": pl.String,
    "QUV2": pl.String,
    "UV_INDICE": pl.String,
    "QUV_INDICE": pl.String,
    "INFRAR": pl.String,
    "QINFRAR": pl.String,
    "INFRAR2": pl.String,
    "QINFRAR2": pl.String,
    "INS": pl.String,
    "QINS": pl.String,
    "INS2": pl.String,
    "QINS2": pl.String,
    "TLAGON": pl.String,
    "QTLAGON": pl.String,
    "TVEGETAUX": pl.String,
    "QTVEGETAUX": pl.String,
    "ECOULEMENT": pl.String,
    "QECOULEMENT": pl.String,
    "STATUS_FXI3S": pl.String,
    "STATUS_DXI3S": pl.String,
}

_MIN_SCHEMA = {
    "NUM_POSTE": pl.String,
    "NOM_USUEL": pl.String,
    "LAT": pl.String,
    "LON": pl.String,
    "ALTI": pl.String,
    "AAAAMMJJHHMN": pl.String,
    "RR": pl.String,
    "QRR": pl.String,
}

_CLIMATE_SCHEMAS = {
    ("daily", "core"): _QUOT_RR_T_VENT_SCHEMA,
    ("daily", "others"): _QUOT_AUTRES_SCHEMA,
    ("monthly", "data"): _MENSQ_SCHEMA,
    ("hourly", "core"): _HOR_SCHEMA,
    ("hourly", "others"): _HOR_SCHEMA,
    ("6_minutes", "data"): _MIN_SCHEMA,
}


# hourly `N` (octas) is 9 when the sky could not be seen, "9=ciel invisible par brouillard et/ou autre phénomène
# météorologique" in the field descriptions of the dataset: no amount, where the unit conversion would make 1.125 of it
_HOURLY_SKY_INVISIBLE = "9"

# The wind directions are "en rose de 360", north being 360, and the files audited (GH-2720) write 0 where there is no
# direction: next to FF = 0 in 99.97 % of the 11.2 million zeros of DD, next to FXY = 0 in 99.9 % of those of the
# hourly DXY (which is not read, GH-2836) and next to FXI = 0 in 98.8 % of those of the daily DXI. They write 999, as
# the swell direction DIRHOULE does for "variable", in six hourly DD of 1965 to 1967 (Kerguelen, Nouvelle-Amsterdam).
# The 999 is no direction. The 0 beside a speed of 0 is a calm, and null; the 0 beside a wind that blows stays, as in
# every provider (`calm`, GH-3222), where it was null too. The one DXI above 360 in the 314 daily files audited
# (GH-2728) is a 400 (31299001, 2007-09-05, FXI = 8.0, QDXI = 1); no description defines it and it is no bearing, so
# the reader takes it for a code like the 999. The audit found none in the hourly files, so it is not applied to them.
_WIND_SPEED_OF_DIRECTION = {"hourly": {"DD": "FF"}, "daily": {"DXI": "FXI"}}
_NO_WIND_DIRECTION = ("999",)
_DAILY_NO_WIND_DIRECTION = (*_NO_WIND_DIRECTION, "400")


# No frost at the stations of these departments (GH-3135), the first digits of the id of the station: Guadeloupe 971
# (with Saint-Martin and Saint-Barthelemy; 15.9 to 18.1 N, 1 to 1,417 m at La Soufriere), Martinique 972 (14.4 to 14.9
# N, 2 to 690 m), Guyane 973 (2.3 to 5.7 N, 2 to 290 m), the Iles Eparses 98403 (Glorieuses, Juan de Nova, Europa,
# Tromelin; 11.6 to 22.3 S, 3 to 9 m; the daily minima run from 10.2 C at Europa), Mayotte 985 (12.7 to 13.0 S, 6 to 594
# m), Wallis-et-Futuna 986 (13.2 to 14.3 S, 4 to 75 m; T stays at or above 17.8 C in every period, and the lowest hourly
# dew point is 9.7 C, of 2010 to 2019) and French Polynesia 987 (8.0 to 27.6 S). Of the 226 stations of 987 in the
# registry the 93 with a temperature stand at 0 to 816 m (TOOVII-PLATEAU); the one above, FAAA 5 (1,420 m), closed in
# 1993 and has no temperature, and no station lies above 1,500 m. The southernmost, RAPA (98741001, 27.6 S, 2 m), reads
# 9.1 C of T (8.9 C of TN) at the lowest hour of 2020 to 2024 and 8.5 C of TN at the lowest day since 1950 (1972), its
# dew point 4.3 C; TUBUAI and MANGAREVA stay above 12 C. A temperature below 0 C of the air at 2 m, its extremes or its
# dew point is no reading there. The hourly files of 971 (2000 to 2024) and of the six others (2020 to 2024) hold 20 T,
# 18 TN, 1 TX and 734 TD hours below 0 C, at stations of 3 to 441 m and, for the dew point, at ST-CLAUDE CITERNE
# (97124009, 1,141 m): runs of failed sensors, such as TD -39.5 C with U 1 % in 227 hours of 2010 to 2019 there, -20.0 C
# of T, TN and TX at GROS-MORNE BOISLEZ (97212007, 441 m, 2021-05-10 12 h and 13 h), -26.6 C of the dew point at
# FRANCOIS-CHOPOT (97210001, 39 hours) or -4.5 C at VAHIBE_SAPC (98511003, 222 m). The daily and monthly files add -10.9
# C at ST-MARTIN GRAND-CASE (97127004, 5 m) and -11.5 C; TNSOL and TN50, which the library does not offer, hold -40.0
# and -34.1 C at PETIT-BOURG (110 m) and MARIPASOULA (106 m). The value is null, and the number stays as the `raw`
# token. Out of the list: La Reunion 974 (to 2,580 m, where frost occurs: -2.3 C at the PLAINE DES CHICOTS, 1,834 m,
# quality 1), Saint-Pierre-et-Miquelon 975 (47 N), the southern territories 98404 (Kerguelen, Crozet,
# Nouvelle-Amsterdam, Dumont d'Urville, Port-Martin: sub-Antarctic and Antarctic, where frost is the rule) and New
# Caledonia 988. The registry's `department_id` is the prefix for every station of 97x and 98x.
_FROSTLESS_PREFIXES = ("971", "972", "973", "98403", "985", "986", "987")
_FROSTLESS_RULES: tuple[Rule, ...] = (
    # a temperature below 0 C of the air at 2 m, its extremes or its dew point
    Bound(low=0.0, unit_type="temperature"),
    # the humidity beside such a dew point (the hourly files hold both columns)
    Beside(target="humidity_relative", partner="temperature_dew_point_2m", when=lambda _, dew_point: dew_point.lt(0.0)),
)


# The relative humidity `U` of an hour whose dew point `TD` that rule nulls is null too (GH-3629): the same hygrometer
# failed, and its `U` is as wrong as the `TD` computed from it (1 to 3 % at ST-CLAUDE CITERNE 97124009, 15 % at VAHIBE
# 98511003, 13 to 20 % at DZOUMOGNE and COCONI, 3 % at TROMELIN beside a TD of -21.6 C). The dew point is read for it
# whether it is asked for or not. No floor on the
# humidity itself: a `U` of 20 % is a reading in a dry spell, and only the dew point tells. Only the hourly files hold
# both columns.


def _is_frostless(station_id: str) -> bool:
    """Tell whether a station lies where there is no frost (``_FROSTLESS_PREFIXES``)."""
    return station_id.startswith(_FROSTLESS_PREFIXES)


def _department_from_station_id(station_id: str) -> str:
    """Get the French department code from an 8-digit NUM_POSTE station id."""
    return station_id[:3] if station_id[:2] in ("97", "98") else station_id[:2]


# Météo-France: "Les heures sont exprimées en UTC pour la métropole et en FU pour l'outre-mer"
# (the description of the 6-minute, hourly, daily and monthly datasets on data.gouv.fr). FU is
# not defined in any file, so the offsets below were measured (GH-2677): the hourly temperature of
# each overseas station that has a SYNOP station on the same site is the SYNOP one (UTC) at one
# lag only, which is FU - UTC. It is a fixed offset without daylight saving, and not always the
# territory's legal time (Saint-Pierre-et-Miquelon is -4 h, Crozet +4 h, Dumont d'Urville +9 h).
# The evidence per department is in docs/data/time_reference/meteofrance.md.
# department -> hours east of UTC; 984 (TAAF and the Îles Éparses) spans several zones and is
# set per station in _FU_HOURS_BY_STATION
_FU_HOURS_BY_DEPARTMENT = {
    "971": -4,  # Guadeloupe
    "972": -4,  # Martinique
    "973": -3,  # Guyane
    "974": 4,  # La Réunion
    "975": -4,  # Saint-Pierre-et-Miquelon
    "985": 3,  # Mayotte
    "986": 12,  # Wallis-et-Futuna
    "987": -10,  # Polynésie française, including the Marquesas (UTC-9:30) and the Gambier (UTC-9)
    "988": 11,  # Nouvelle-Calédonie
}
# (label time up to which it holds or None, hours east of UTC) pairs, the last one without an end
_FuHours = tuple[tuple[datetime | None, int], ...]
_FU_HOURS_BY_STATION: dict[str, _FuHours] = {
    "98403001": ((None, 3),),  # Glorieuses
    "98403002": ((None, 3),),  # Juan de Nova
    "98403003": ((None, 3),),  # Europa
    "98403004": ((None, 4),),  # Tromelin
    "98404001": ((None, 5),),  # Kerguelen
    "98404002": ((None, 5),),  # Nouvelle-Amsterdam
    "98404003": ((None, 9),),  # Dumont d'Urville
    # +5 h up to 2003-09-15 and +4 h from 2003-11-07 on, the last and first days at which the SYNOP
    # archive has a reading of Crozet to compare with; the day of the switch in between is not known
    # and set to the 1st of October, so the stamps of those weeks may be an hour off
    "98404004": ((datetime(2003, 10, 1), 5), (None, 4)),  # noqa: DTZ001 (compared with the stamp as published); Crozet
}
# The date of a daily or monthly file is a calendar date, which stays the date of the day or month
# it names like every daily stamp; only the 6-minute and hourly stamps are instants of the day
_FU_CONVERTED_RESOLUTIONS = frozenset(["6_minutes", "hourly"])


def _fu_hours(station_id: str) -> _FuHours | None:
    """Get the offsets of FU from UTC of a station in hours as (label time up to which, hours) pairs.

    None for a station of metropolitan France (UTC) and for an overseas station without a
    measured offset, which is then returned as published, as before.
    """
    department = _department_from_station_id(station_id)
    if department in _FU_HOURS_BY_DEPARTMENT:
        return ((None, _FU_HOURS_BY_DEPARTMENT[department]),)
    return _FU_HOURS_BY_STATION.get(station_id)


def _parse_climate_date(
    date_column: pl.Expr,
    resolution_name: str,
    fu_hours: _FuHours | None = None,
) -> pl.Expr:
    """Parse a resolution's raw date column into a UTC datetime.

    A daily or monthly date of an overseas station stays the FU date, labelled 00:00 UTC.

    polars' strptime requires a minute whenever an hour is present in the format string, but
    "hourly"'s AAAAMMJJHH has no minute component, so it's padded in before parsing.

    The stamps of an overseas station come in FU rather than UTC; given its offsets (_fu_hours),
    the 6-minute and hourly ones (_FU_CONVERTED_RESOLUTIONS) are converted.
    """
    date_format = _CLIMATE_DATE_FORMATS[resolution_name]
    if resolution_name == "hourly":
        date_column = date_column + "00"
        date_format += "%M"
    label = date_column.str.to_datetime(date_format, strict=False)
    if fu_hours and resolution_name in _FU_CONVERTED_RESOLUTIONS:
        offset = pl.duration(hours=fu_hours[-1][1])
        for until, hours in reversed(fu_hours[:-1]):
            offset = pl.when(label < until).then(pl.duration(hours=hours)).otherwise(offset)
        label = label - offset
    return label.dt.replace_time_zone("UTC")


def _get_climate_resources(resolution_name: str, settings: Settings) -> list[dict]:
    """Fetch (and cache) the resource listing published for a climatological dataset.

    Resource URLs are discovered at request time via the data.gouv.fr dataset API instead of
    being hardcoded, since Météo-France periodically shifts the period-bucket labels (e.g.
    "2025-2026" becomes "2025-2027") as new data becomes available.
    """
    dataset_id = _CLIMATE_DATASET_IDS[resolution_name]
    url = f"{_CLIMATE_BASE_URL}{dataset_id}/"
    file = download_file(
        url=url,
        cache_dir=settings.cache_dir,
        ttl=CacheExpiry.METAINDEX,
        client_kwargs=settings.fsspec_client_kwargs,
        cache_disable=settings.cache_disable,
        use_certifi=settings.use_certifi,
    )
    file.raise_if_exception()
    if isinstance(file.content, Exception):
        return []
    # when the copy of the listing was made, which is what its dates are as of: the time of the request where the cache
    # holds none, as with the cache off
    listed_at = file.cached_at or time.time()
    return [{**resource, _LISTED_AT: listed_at} for resource in json.loads(file.content.read()).get("resources", [])]


def _match_department_resources(resources: list[dict], prefix: str, suffix: str) -> list[dict]:
    """Filter resources by department (prefix) and file group (suffix).

    The address of a resource is the answer's to name, so it is read here: fetched at the hosts of Météo-France's
    datasets, data.gouv.fr and the object store the files are served from (`PROVIDER_HOSTS`, GH-3339). Only those of
    the department are, as the other resources of a dataset, its documentation, can be hosted anywhere.
    """
    pattern = re.compile(rf"^{re.escape(prefix)}.*{re.escape(suffix)}$")
    return [
        {**resource, "url": fetchable_link(resource["url"], _CLIMATE_BASE_URL)}
        for resource in resources
        if pattern.match(resource["title"])
    ]


def _resource_year_range(resource: dict) -> tuple[int, int]:
    """Get the year range embedded in a resource title, e.g. (1950, 2024) for "...1950-2024".

    A "avant-YYYY" ("before YYYY") title only embeds its end year, with an effectively unbounded
    start.
    """
    years = [int(year) for year in re.findall(r"\d{4}", resource["title"])]
    if not years:
        return 1, 9999
    if "avant" in resource["title"]:
        return 1, years[0]
    return min(years), max(years)


def _resource_max_year(resource: dict) -> int:
    """Get the most recent year embedded in a resource title, e.g. 2026 for "...2025-2026"."""
    return _resource_year_range(resource)[1]


def _resource_cache_ttl(resource: dict) -> CacheExpiry:
    """Cache period buckets that may still receive updates for a shorter time."""
    current_year = datetime.now(tz=ZoneInfo("UTC")).year
    return CacheExpiry.FIVE_MINUTES if _resource_max_year(resource) >= current_year - 1 else CacheExpiry.INFINITE


def _resource_overlaps_request(
    resource: dict,
    start_date: datetime | None,
    end_date: datetime | None,
    fu_hours: _FuHours | None = None,
) -> bool:
    """Check whether a period-bucket resource can contain any data within the requested range.

    Météo-France's climatological archives shard each department into a handful of multi-decade
    period buckets (e.g. one alone can decompress to 100+ MB); skipping buckets that clearly fall
    outside the requested date range avoids downloading/parsing them at all.

    The buckets are cut by the year of the stamp as published, which for an overseas station is
    FU. The requested UTC range is therefore moved to FU first, or the hours around New Year that
    FU puts in the other year would be looked for in the wrong bucket.
    """
    if start_date is None or end_date is None:
        return True
    if fu_hours:
        start_date = start_date + timedelta(hours=min(hours for _, hours in fu_hours))
        end_date = end_date + timedelta(hours=max(hours for _, hours in fu_hours))
    min_year, max_year = _resource_year_range(resource)
    return max_year >= start_date.year and min_year <= end_date.year


def _resource_updated(resource: dict) -> datetime | None:
    """Read the date the listing gives a resource, None where it gives none or none that can be one (GH-2567)."""
    updated = parse_source_date(resource.get("last_modified"))
    return updated if updated is not None and is_plausible_update(updated) else None


def _refetch_before(resource: dict) -> float | None:
    """Give the time before which a copy of a resource is not the file the listing describes, None where it names none.

    A copy made before the file last changed is not the file, and neither is one made before the listing was read
    that says it has: so before the earlier of the two. Where the listing dates a file in the future, that is the time
    it was read, which a copy made after it is not older than, and the file is fetched again once for a listing
    and not for every request.
    """
    updated = _resource_updated(resource)
    if updated is None:
        return None
    return min(updated.timestamp(), resource.get(_LISTED_AT, time.time()))


def _download_climate_resources(resources: list[dict], settings: Settings) -> dict[str, File]:
    """Download resources concurrently (grouped by cache ttl), keyed by url.

        A handful of downloads commonly fail transiently when many requests go out at once even after
        download_file's own retries, so failed ones get one more, less concurrent attempt rather than
        silently dropping their data from the result. Not a 429: the provider limits how fast it is asked,
        which the caller raises (`File.is_rate_limited`, GH-4053), and a second attempt would ask it again. Once a file
    of a batch is one, the other failed files of it are not asked again and no later batch is downloaded.
    """
    files_by_url: dict[str, File] = {}
    resources_by_ttl: dict[CacheExpiry, list[dict]] = {}
    for resource in resources:
        resources_by_ttl.setdefault(_resource_cache_ttl(resource), []).append(resource)
    for ttl, ttl_resources in resources_by_ttl.items():
        urls = [resource["url"] for resource in ttl_resources]
        # a copy made before the file last changed, as the listing says, is not the file: it is asked for again, so
        # that the date the answer takes from the listing and the data it takes from the copy are of one file (GH-2567).
        # One that was made after stays, so an unchanged file is downloaded once for as long as its ttl holds it
        refetch_before = {
            resource["url"]: before for resource in ttl_resources if (before := _refetch_before(resource)) is not None
        }
        files = download_files(
            urls=urls,
            cache_dir=settings.cache_dir,
            ttl=ttl,
            client_kwargs=settings.fsspec_client_kwargs,
            cache_disable=settings.cache_disable,
            use_certifi=settings.use_certifi,
            refetch_before=refetch_before,
        )
        files_by_url.update(zip(urls, files, strict=True))
        # retrying is only worthwhile for likely-transient failures; a missing connection or a
        # genuinely nonexistent resource (404) will just fail again immediately, and so will a redirect that was
        # refused (data.gouv.fr in maintenance, a hop out of the provider's hosts). A 429 is not asked again either:
        # it is raised by the caller (GH-4053)
        # nor is anything of the batch asked again once one of its files was refused so: the provider says to wait
        failed_urls = [
            url
            for url, file in files_by_url.items()
            if url in urls
            and isinstance(file.content, Exception)
            and not file.is_no_internet_error
            and not isinstance(file.content, RedirectRefusedError)
            and file.status != 404
            and not file.is_rate_limited
        ]
        if failed_urls and not any(files_by_url[url].is_rate_limited for url in urls):
            log.info(f"Retrying {len(failed_urls)} file(s) that failed to download.")
            for url in failed_urls:
                files_by_url[url] = download_file(
                    url=url,
                    cache_dir=settings.cache_dir,
                    ttl=ttl,
                    client_kwargs=settings.fsspec_client_kwargs,
                    cache_disable=settings.cache_disable,
                    use_certifi=settings.use_certifi,
                    refetch_before=refetch_before.get(url),
                )
        # the copy that was to be replaced is still held where the new one did not arrive, and is served: the host of
        # the files is another than the listing's, and an outage of it is no reason to answer nothing where the answer
        # was there. Its date is its own (`_resource_date`), not the listing's
        for url in refetch_before:
            if isinstance(files_by_url[url].content, Exception) and (
                cached_file_time(
                    url,
                    settings.cache_dir,
                    ttl,
                    settings.fsspec_client_kwargs,
                    cache_disable=settings.cache_disable,
                    use_certifi=settings.use_certifi,
                )
                is not None
            ):
                log.warning(f"Could not download {url} again, which changed: its copy from before is read.")
                files_by_url[url] = download_file(
                    url=url,
                    cache_dir=settings.cache_dir,
                    ttl=ttl,
                    client_kwargs=settings.fsspec_client_kwargs,
                    cache_disable=settings.cache_disable,
                    use_certifi=settings.use_certifi,
                )
        # a limit ends the download: the groups after it are not asked, and the caller raises it (GH-4053)
        if any(files_by_url[url].is_rate_limited for url in urls):
            break
    return files_by_url


def _raise_if_climate_download_failed(files_by_url: dict[str, File]) -> None:
    """Raise the failure of a downloaded resource that is no 404: a rate limit first, then the first other one.

    A rate limit is the answer of the provider whatever failed before it in the order of the files, and it carries the
    wait (GH-4053); a file that was not asked for because of it is no entry of `files_by_url`.
    """
    for file in files_by_url.values():
        if file.is_rate_limited:
            file.raise_if_exception()
    for file in files_by_url.values():
        if file.status != 404:
            file.raise_if_exception()


def _read_station(
    file: File, station_id: str, schema: Mapping[str, type[pl.DataType]], columns: list[str]
) -> pl.DataFrame:
    """Read the rows of one station of a department file, a block of its lines at a time (GH-5297).

    A file holds every station of its department for years and unpacks to gigabytes (the 6-minute ones): only the
    columns asked for are parsed, and only the rows of the station are kept, so that no more than a block of it is held.
    """
    frames = [
        pl.read_csv(block, separator=";", schema=schema, columns=columns).filter(pl.col("NUM_POSTE").eq(station_id))
        for block in gunzip_lines(file, limit=_MAX_UNPACKED_BYTES, block=_BLOCK_BYTES)
    ]
    return pl.concat(frames, rechunk=True)


def _resource_date(resource: dict, file: File) -> datetime | None:
    """Give the date of the copy of a resource that is read: the listing's, and no later than the copy is.

    The listing says when the file last changed, and the copy of it that is read, which may be an older one (the file
    host was down when it was fetched again), holds what the file was when the copy was made: so the date is the
    earlier of the two, and not a change the copy does not hold. None where the listing gives no date (GH-2567).
    """
    updated = _resource_updated(resource)
    if updated is None:
        return None
    made = file.cached_at
    return updated if made is None else min(updated, datetime.fromtimestamp(made, tz=ZoneInfo("UTC")))


# Météo-France's canonical station metadata registry (~14.7k stations, ~2MB single CSV), built
# from their internal API. Used for station identity/coordinates/start_timestamp/end_timestamp instead of
# scanning every department's climatological archive (up to ~300 files, tens of GB decompressed
# in total) just to derive the same information -- this registry already publishes exact per
# station start_date/end_date directly. It covers a broader set of stations than actually have
# downloadable daily/monthly records in the archives scanned by _collect_station_parameter_or_dataset
# below (e.g. very recently opened stations, or station types outside that archive's curation);
# querying one of those returns an empty result, same as any other station without data for a
# requested parameter.
# data.gouv.fr's stable "latest resource" redirect for this dataset's single CSV resource,
# rather than the dated static.data.gouv.fr path it currently points to (which changes whenever
# Météo-France republishes the file, like the period-bucket labels in the climate archives above)
_STATIONS_REGISTRY_URL = "https://www.data.gouv.fr/api/1/datasets/r/5ec141e4-3650-4365-82b1-db459efe690c"
_STATIONS_REGISTRY_SCHEMA = {
    "id": pl.String,
    "name": pl.String,
    "long_name": pl.String,
    "named_place": pl.String,
    "station_type": pl.String,
    "basin": pl.String,
    "lon": pl.String,
    "lat": pl.String,
    "alt": pl.String,
    "start_date": pl.String,
    "end_date": pl.String,
    "is_open": pl.String,
    "is_public": pl.String,
    "department_id": pl.String,
    "is_daily": pl.String,
    "is_hourly": pl.String,
    "is_minutely": pl.String,
}


class MeteoFranceObservationValues(TimeseriesValues):
    """Values class for Météo-France observation data."""

    def _plausibility_rules(self, station_id: str, dataset: DatasetModel) -> tuple[Rule, ...]:  # noqa: ARG002
        """Give the rules of a station without frost (`_FROSTLESS_PREFIXES`), none for any other."""
        return _FROSTLESS_RULES if _is_frostless(station_id) else ()

    def _collect_station_parameter_or_dataset(
        self,
        station_id: str,
        parameter_or_dataset: ParameterModel | DatasetModel,
    ) -> pl.DataFrame:
        dataset = cast("DatasetModel", parameter_or_dataset)
        resolution_name = dataset.resolution.name
        settings = cast("Settings", self._sr.request.settings)
        department = _department_from_station_id(station_id)
        resources = _get_climate_resources(resolution_name, settings)
        prefix = _CLIMATE_RESOURCE_PREFIXES[resolution_name].format(department=department)
        suffix = _CLIMATE_RESOURCE_SUFFIXES[resolution_name][dataset.name]
        matches = _match_department_resources(resources, prefix, suffix)
        # a department's period buckets can each decompress to 100+ MB; skip any that clearly
        # fall outside the requested date range instead of downloading/parsing them regardless
        fu_hours = _fu_hours(station_id) if resolution_name in _FU_CONVERTED_RESOLUTIONS else None
        matches = [
            resource
            for resource in matches
            if _resource_overlaps_request(resource, self._sr.start, self._sr.end, fu_hours)
        ]
        if not matches:
            return pl.DataFrame()
        schema = _CLIMATE_SCHEMAS[resolution_name, dataset.name]
        date_column = _CLIMATE_DATE_COLUMNS[resolution_name]
        parameter_columns = [parameter.name_original for parameter in dataset]
        # a parameter's validation code is published in the column of its name with a Q in front (QRR for RR)
        flag_columns = {name: f"Q{name}" for name in parameter_columns}
        read_columns = ["NUM_POSTE", date_column, *dict.fromkeys(parameter_columns), *flag_columns.values()]
        files_by_url = _download_climate_resources(matches, settings)
        # _download_climate_resources already retried each once; a failure other than a 404 surviving
        # that is an outage, and is raised rather than leaving the bucket out of a result that reads
        # as complete (GH-2461). Raised before any bucket is parsed, as each can run to 100+ MB
        _raise_if_climate_download_failed(files_by_url)
        dfs = []
        start_reading()
        for resource in matches:
            file = files_by_url[resource["url"]]
            if isinstance(file.content, Exception):
                note_skipped_download(file.skip_cause)
                log.warning(f"Failed to download {file.url}: {file.content}")
                continue
            df = _read_station(file, station_id, schema, read_columns)
            if not df.is_empty():
                # the date of the copy read travels with its rows (`_note_files_with_rows`)
                updated = _resource_date(resource, file)
                dfs.append(df.with_columns(pl.lit(updated, dtype=pl.Datetime("us", "UTC")).alias(UPDATED)))
        if not dfs:
            return pl.DataFrame()
        if resolution_name in _FU_CONVERTED_RESOLUTIONS and fu_hours is None and department.startswith(("97", "98")):
            log.warning(f"No offset of FU from UTC is known for station {station_id}; its stamps are not converted.")
        df = pl.concat(dfs, how="diagonal")
        # the value and the code of a parameter travel together through the unpivot, as the fields of one struct
        df = df.select(
            date_column,
            UPDATED,
            *(
                pl.struct(pl.col(name).alias("value"), pl.col(flag_columns[name]).alias("quality_flags")).alias(name)
                for name in parameter_columns
            ),
        ).unpivot(
            on=parameter_columns,
            index=[date_column, UPDATED],
            variable_name="parameter",
            value_name="value",
        )
        df = df.with_columns(
            pl.col("value").struct.field("quality_flags"),
            pl.col("value").struct.field("value"),
        )
        df = with_speed_beside(df, _WIND_SPEED_OF_DIRECTION.get(resolution_name, {}), on=[date_column])
        # the codes the source writes in place of a number become null before the unit conversion (GH-2687, GH-2720),
        # and keep their text as `raw:` after the validation code; a text that is no number was nulled by the cast
        # alone (the files hold none: GH-2719) and now keeps its text too
        value, raw = null_sentinels(pl.col("value"), *_codes(resolution_name), non_numeric=True)
        # the station, resolution and dataset are the core's to write (`shape_provider_frame`)
        df = df.select(
            # kept as published (e.g. "RR", "TN"), matching the case of name_original in the
            # metadata below; the base class matches requested parameters against this column
            # using an exact, case-sensitive comparison against parameter.name_original
            pl.col("parameter"),
            _parse_climate_date(pl.col(date_column), resolution_name, fu_hours).alias("timestamp"),
            value.alias("value"),
            # the text the file wrote, which the core writes in the `raw:` token of a value it rejects
            pl.col("value").alias("source_text"),
            # the validation code (9 filtered, 0 protected, 1 validated, 2 doubtful), verbatim and null where the
            # source leaves it blank (GH-2018)
            join_quality_flags(pl.col("quality_flags"), raw=raw),
            UPDATED,
        )
        return self._note_files_with_rows(df, dataset)


def _codes(resolution_name: str) -> list[Sentinel]:
    """List the codes the source writes in place of a number, for the files of a resolution."""
    directions = list(_WIND_SPEED_OF_DIRECTION.get(resolution_name, {}))
    # the speed of a direction's own reading, which `with_speed_beside` has laid beside it
    calm_wind = calm(pl.col(SPEED_BESIDE))
    if resolution_name == "hourly":
        return [
            Sentinel(_HOURLY_SKY_INVISIBLE, where=pl.col("parameter").eq("N")),
            no_direction_code(*_NO_WIND_DIRECTION, where=pl.col("parameter").is_in(directions)),
            calm_wind,
        ]
    if resolution_name == "daily":
        return [no_direction_code(*_DAILY_NO_WIND_DIRECTION, where=pl.col("parameter").is_in(directions)), calm_wind]
    return []


@dataclass(kw_only=True)
class MeteoFranceObservationRequest(TimeseriesRequest):
    """Request class for Météo-France observation data."""

    metadata = MeteoFranceObservationMetadata
    _values = MeteoFranceObservationValues

    def _peak_rows_of(
        self,
        reads: Sequence[DatasetRead],
        window: tuple[dt.datetime | None, dt.datetime | None],
        now: dt.datetime,
    ) -> int:
        """Estimate what reading the department files holds, one block at a time (GH-4997, GH-5297).

        Measured on real files, peak of the process: hourly and 6 minutes about 450 MB at most, daily 350 MB for the
        files up to 2024, monthly under 200 MB. It grows with the rows of the station, not with the department's. The
        daily files of the years since 2025 are small.
        """
        start, _ = window
        rows = 0
        # the files are chosen by their years: none is read for a later year
        if start is not None and start.year > now.year:
            return rows
        for read in reads:
            resolution = read.parameters[0].dataset.resolution.name
            if resolution in ("6_minutes", "hourly"):
                rows = max(rows, 400_000)
            elif resolution == "daily" and (start is None or start.year < now.year - 1):
                rows = max(rows, 300_000)
            elif resolution == "monthly":
                rows = max(rows, 100_000)
        return rows

    def _all(self) -> pl.LazyFrame:
        # one catalogue for every dataset: the core copies it over the request's datasets
        return self._climate_stations(cast("Settings", self.settings)).lazy()

    @staticmethod
    def _climate_stations(settings: Settings) -> pl.DataFrame:
        """Build the station list from Météo-France's canonical station metadata registry."""
        file = download_file(
            url=_STATIONS_REGISTRY_URL,
            cache_dir=settings.cache_dir,
            ttl=CacheExpiry.METAINDEX,
            client_kwargs=settings.fsspec_client_kwargs,
            cache_disable=settings.cache_disable,
            use_certifi=settings.use_certifi,
        )
        file.raise_if_exception()
        if isinstance(file.content, Exception):
            return pl.DataFrame()
        df = pl.read_csv(file.content, schema=_STATIONS_REGISTRY_SCHEMA)
        return df.select(
            pl.col("id").alias("station_id"),
            pl.col("name"),
            pl.col("lat").alias("latitude"),
            pl.col("lon").alias("longitude"),
            pl.col("alt").alias("elevation"),
            # the département's code, which is what the registry gives: no name, and Corsica's two départements (2A
            # and 2B) both as `20`. The registry writes it without the leading zero (`9`), the station id and the
            # official code with it (`09`)
            pl.col("department_id").str.zfill(2).alias("region"),
            pl.col("start_date").str.to_datetime("%Y-%m-%d", strict=False).alias("start_timestamp"),
            # nullable: still-open stations (the vast majority) have no end_date, matching how
            # the app already treats a missing end_timestamp as "still reporting"
            pl.col("end_date").str.to_datetime("%Y-%m-%d", strict=False).alias("end_timestamp"),
        )
