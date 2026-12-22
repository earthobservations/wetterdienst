# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tests for station history of DWD Obs."""

import datetime as dt
import io
import zipfile
from types import SimpleNamespace
from typing import TYPE_CHECKING, cast
from zoneinfo import ZoneInfo

import polars as pl
import pytest
from dirty_equals import IsApprox, IsDatetime
from fsspec.implementations.zip import ZipFileSystem

from wetterdienst import Settings
from wetterdienst.metadata.resolution import Resolution
from wetterdienst.provider.dwd.observation import api
from wetterdienst.provider.dwd.observation.api import DwdObservationHistory, DwdObservationRequest
from wetterdienst.provider.dwd.observation.metadata import DwdObservationMetadata
from wetterdienst.util.network import File

if TYPE_CHECKING:
    from wetterdienst.model.metadata import DatasetModel
    from wetterdienst.model.result import StationsResult


# one statement for each expected value of the history of a station, which is the test
@pytest.mark.remote
def test_dwd_obs_daily_climate_summary_history() -> None:  # noqa: PLR0915
    """Test history query for daily climate summary dataset."""
    stations = DwdObservationRequest(parameters=[("daily", "climate_summary")]).filter_by_station_id("02564")
    history_result = next(stations.history().query())
    history = history_result.history
    assert len(history.name.station) == 1
    station_name = history.name.station[0]
    assert station_name.station_id == "02564"
    assert station_name.station_name == "Kiel-Holtenau"
    assert station_name.valid_from == dt.datetime(1927, 2, 1, tzinfo=ZoneInfo("UTC"))
    assert len(history.name.operator) == 4
    first_operator_name = history.name.operator[0]
    assert first_operator_name.station_id == "02564"
    assert first_operator_name.operator_name == "Wetterdienst"
    assert first_operator_name.valid_from == dt.datetime(1927, 2, 1, tzinfo=ZoneInfo("UTC"))
    assert first_operator_name.valid_to == dt.datetime(1951, 1, 16, tzinfo=ZoneInfo("UTC"))
    second_operator_name = history.name.operator[1]
    assert second_operator_name.station_id == "02564"
    assert second_operator_name.operator_name == "GeophysBdBw"
    assert second_operator_name.valid_from == dt.datetime(1951, 1, 17, tzinfo=ZoneInfo("UTC"))
    assert second_operator_name.valid_to == dt.datetime(2002, 12, 31, tzinfo=ZoneInfo("UTC"))
    third_operator_name = history.name.operator[2]
    assert third_operator_name.station_id == "02564"
    assert third_operator_name.operator_name == "GeoInfoDBw"
    assert third_operator_name.valid_from == dt.datetime(2003, 1, 1, tzinfo=ZoneInfo("UTC"))
    assert third_operator_name.valid_to == dt.datetime(2012, 12, 31, tzinfo=ZoneInfo("UTC"))
    fourth_operator_name = history.name.operator[3]
    assert fourth_operator_name.station_id == "02564"
    assert fourth_operator_name.operator_name == "DWD"
    assert fourth_operator_name.valid_from == dt.datetime(2013, 1, 1, tzinfo=ZoneInfo("UTC"))
    assert not fourth_operator_name.valid_to
    assert len(history.parameter) == 30
    # FM parameters
    parameter_history = history.parameter[0]
    assert parameter_history.station_id == "02564"
    assert parameter_history.valid_from == dt.datetime(1974, 1, 1, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.valid_to == dt.datetime(1974, 12, 31, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.station_name == "Kiel-Holtenau"
    assert parameter_history.parameter == "FM"
    assert parameter_history.description == "Tagesmittel der Windgeschwindigkeit m/s  Messnetz 3"
    assert parameter_history.unit == "m/sec"
    assert (
        parameter_history.data_source
        == "Winddaten (Stundenmittel, maximale Windspitze 00:00-23:59 MEZ) generiert aus analogen Registrierungen. "
        "Richtungsangaben in der 32-teiligen Windrose."
    )
    assert parameter_history.extra_info == "arithm.Mittel aus mind. 21 Stundenwerten"
    assert parameter_history.special == ""
    assert parameter_history.literature == ""
    parameter_history = history.parameter[1]
    assert parameter_history.station_id == "02564"
    assert parameter_history.valid_from == dt.datetime(1975, 1, 1, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.valid_to == dt.datetime(2007, 12, 31, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.station_name == "Kiel-Holtenau"
    assert parameter_history.parameter == "FM"
    assert parameter_history.description == "Tagesmittel der Windgeschwindigkeit m/s  Messnetz 3"
    assert parameter_history.unit == "m/sec"
    assert (
        parameter_history.data_source
        == "Winddaten (Stundenmittel, maximale Windspitze 00:00-23:59 MEZ) generiert aus analogen Registrierungen. "
        "Richtungsangaben in der 36-teiligen Windrose."
    )
    assert parameter_history.extra_info == "arithm.Mittel aus mind. 21 Stundenwerten"
    assert parameter_history.special == ""
    assert parameter_history.literature == ""
    parameter_history = history.parameter[2]
    assert parameter_history.station_id == "02564"
    assert parameter_history.valid_from == dt.datetime(2013, 5, 1, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.valid_to == IsDatetime(gt=dt.datetime(2024, 1, 1, tzinfo=ZoneInfo("UTC")))
    assert parameter_history.station_name == "Kiel-Holtenau"
    assert parameter_history.parameter == "FM"
    assert parameter_history.description == "Tagesmittel der Windgeschwindigkeit m/s  Messnetz 3"
    assert parameter_history.unit == "m/sec"
    assert (
        parameter_history.data_source
        == "Winddaten (Stundenmittel, maximale Windspitze 23:51-23:50 UTC) generiert aus 10-Minutenmittel von "
        "automatischen Stationen der 2. Generation (AMDA), Richtungsangaben in 36-teiliger Windrose"
    )
    assert parameter_history.extra_info == "arithm.Mittel aus mind. 21 Stundenwerten"
    assert parameter_history.special == ""
    assert parameter_history.literature == ""
    # FX parameters
    parameter_history = history.parameter[3]
    assert parameter_history.station_id == "02564"
    assert parameter_history.valid_from == dt.datetime(1974, 1, 1, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.valid_to == dt.datetime(1974, 12, 31, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.station_name == "Kiel-Holtenau"
    assert parameter_history.parameter == "FX"
    assert parameter_history.description == "Maximum der Windspitze Messnetz 3"
    assert parameter_history.unit == "m/sec"
    assert (
        parameter_history.data_source
        == "Winddaten (Stundenmittel, maximale Windspitze 00:00-23:59 MEZ) generiert aus analogen Registrierungen. "
        "Richtungsangaben in der 32-teiligen Windrose."
    )
    assert parameter_history.extra_info == "00:00 - 24:00 MEZ"
    assert parameter_history.special == ""
    assert parameter_history.literature == ""
    parameter_history = history.parameter[4]
    assert parameter_history.station_id == "02564"
    assert parameter_history.valid_from == dt.datetime(1975, 1, 1, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.valid_to == dt.datetime(2007, 12, 31, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.station_name == "Kiel-Holtenau"
    assert parameter_history.parameter == "FX"
    assert parameter_history.description == "Maximum der Windspitze Messnetz 3"
    assert parameter_history.unit == "m/sec"
    assert (
        parameter_history.data_source
        == "Winddaten (Stundenmittel, maximale Windspitze 00:00-23:59 MEZ) generiert aus analogen Registrierungen. "
        "Richtungsangaben in der 36-teiligen Windrose."
    )
    assert parameter_history.extra_info == "00:00 - 24:00 MEZ"
    assert parameter_history.special == ""
    assert parameter_history.literature == ""
    parameter_history = history.parameter[5]
    assert parameter_history.station_id == "02564"
    assert parameter_history.valid_from == dt.datetime(2013, 5, 1, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.valid_to == IsDatetime(gt=dt.datetime(2024, 1, 1, tzinfo=ZoneInfo("UTC")))
    assert parameter_history.station_name == "Kiel-Holtenau"
    assert parameter_history.parameter == "FX"
    assert parameter_history.description == "Maximum der Windspitze Messnetz 3"
    assert parameter_history.unit == "m/sec"
    assert (
        parameter_history.data_source
        == "Winddaten (Stundenmittel, maximale Windspitze 23:51-23:50 UTC) generiert aus 10-Minutenmittel von "
        "automatischen Stationen der 2. Generation (AMDA), Richtungsangaben in 36-teiliger Windrose"
    )
    assert parameter_history.extra_info == "23:51 - 23:50 UTC"
    assert parameter_history.special == ""
    assert parameter_history.literature == ""
    # NM parameters
    parameter_history = history.parameter[6]
    assert parameter_history.station_id == "02564"
    assert parameter_history.valid_from == dt.datetime(1986, 6, 1, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.valid_to == dt.datetime(2001, 3, 31, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.station_name == "Kiel-Holtenau"
    assert parameter_history.parameter == "NM"
    assert parameter_history.description == "Tagesmittel des Bedeckungsgrades"
    assert parameter_history.unit == "Achtel"
    assert (
        parameter_history.data_source
        == "Klimadaten aus Klimaroutine des DWD (3 Termine: um  07, 14, 21 MOZ, ab 01.01.1987 07:30,14:30,21:30 MEZ) "
        "und Tageswerte jeweils nach Beobachteranleitung für Klimastationen (BAK)"
    )
    assert parameter_history.extra_info == "arithm.Mittel aus 3 Terminwerten"
    assert parameter_history.special == ""
    assert parameter_history.literature == ""
    parameter_history = history.parameter[7]
    assert parameter_history.station_id == "02564"
    assert parameter_history.valid_from == dt.datetime(2001, 4, 1, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.valid_to == IsDatetime(gt=dt.datetime(2024, 1, 1, tzinfo=ZoneInfo("UTC")))
    assert parameter_history.station_name == "Kiel-Holtenau"
    assert parameter_history.parameter == "NM"
    assert parameter_history.description == "Tagesmittel des Bedeckungsgrades"
    assert parameter_history.unit == "Achtel"
    assert (
        parameter_history.data_source
        == "Klimadaten aus der Klimaroutine nach 1.4.2001, generiert aus SYNOP-Meldungen (3 Termine 06, 12, 18 UTC "
        "und Tageswerte aus stündlichen Werten oder Beobachtungen an Hauptterminen)"
    )
    assert parameter_history.extra_info == "arithm.Mittel aus mind. 21 Stundenwerten"
    assert parameter_history.special == ""
    assert parameter_history.literature == ""
    # PM parameters
    parameter_history = history.parameter[8]
    assert parameter_history.station_id == "02564"
    assert parameter_history.valid_from == dt.datetime(1986, 6, 1, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.valid_to == dt.datetime(2001, 3, 31, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.station_name == "Kiel-Holtenau"
    assert parameter_history.parameter == "PM"
    assert parameter_history.description == "Tagesmittel des Luftdrucks"
    assert parameter_history.unit == "hpa"
    assert (
        parameter_history.data_source
        == "Klimadaten aus Klimaroutine des DWD (3 Termine: um  07, 14, 21 MOZ, ab 01.01.1987 07:30,14:30,21:30 MEZ) "
        "und Tageswerte jeweils nach Beobachteranleitung für Klimastationen (BAK)"
    )
    assert parameter_history.extra_info == "arithm.Mittel aus 3 Terminwerten"
    assert parameter_history.special == ""
    assert parameter_history.literature == ""
    parameter_history = history.parameter[9]
    assert parameter_history.station_id == "02564"
    assert parameter_history.valid_from == dt.datetime(2001, 4, 1, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.valid_to == IsDatetime(gt=dt.datetime(2024, 1, 1, tzinfo=ZoneInfo("UTC")))
    assert parameter_history.station_name == "Kiel-Holtenau"
    assert parameter_history.parameter == "PM"
    assert parameter_history.description == "Tagesmittel des Luftdrucks"
    assert parameter_history.unit == "hpa"
    assert (
        parameter_history.data_source
        == "Klimadaten aus der Klimaroutine nach 1.4.2001, generiert aus SYNOP-Meldungen (3 Termine 06, 12, 18 UTC "
        "und Tageswerte aus stündlichen Werten oder Beobachtungen an Hauptterminen)"
    )
    assert parameter_history.extra_info == "arithm.Mittel aus mind. 21 Stundenwerten"
    assert parameter_history.special == ""
    assert parameter_history.literature == ""
    # RSK parameters
    parameter_history = history.parameter[10]
    assert parameter_history.station_id == "02564"
    assert parameter_history.valid_from == dt.datetime(1986, 6, 1, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.valid_to == dt.datetime(2001, 3, 31, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.station_name == "Kiel-Holtenau"
    assert parameter_history.parameter == "RSK"
    assert parameter_history.description == "tgl. Niederschlagshoehe"
    assert parameter_history.unit == "mm"
    assert (
        parameter_history.data_source
        == "Klimadaten aus Klimaroutine des DWD (3 Termine: um  07, 14, 21 MOZ, ab 01.01.1987 07:30,14:30,21:30 MEZ) "
        "und Tageswerte jeweils nach Beobachteranleitung für Klimastationen (BAK)"
    )
    assert parameter_history.extra_info == "07:30 - 07:30 FT. MEZ (bis 1986 MOZ)"
    assert parameter_history.special == ""
    assert parameter_history.literature == ""
    parameter_history = history.parameter[11]
    assert parameter_history.station_id == "02564"
    assert parameter_history.valid_from == dt.datetime(2001, 4, 1, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.valid_to == IsDatetime(gt=dt.datetime(2024, 1, 1, tzinfo=ZoneInfo("UTC")))
    assert parameter_history.station_name == "Kiel-Holtenau"
    assert parameter_history.parameter == "RSK"
    assert parameter_history.description == "tgl. Niederschlagshoehe"
    assert parameter_history.unit == "mm"
    assert (
        parameter_history.data_source
        == "Klimadaten aus der Klimaroutine nach 1.4.2001, generiert aus SYNOP-Meldungen (3 Termine 06, 12, 18 UTC "
        "und Tageswerte aus stündlichen Werten oder Beobachtungen an Hauptterminen)"
    )
    assert parameter_history.extra_info == "06:00 - 06:00 FT. UTC (05:51-05:50 FT.UTC)"
    assert parameter_history.special == ""
    assert parameter_history.literature == ""
    # RSKF parameters
    parameter_history = history.parameter[12]
    assert parameter_history.station_id == "02564"
    assert parameter_history.valid_from == dt.datetime(1986, 6, 1, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.valid_to == dt.datetime(2001, 3, 31, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.station_name == "Kiel-Holtenau"
    assert parameter_history.parameter == "RSKF"
    assert parameter_history.description == "tgl. Niederschlagsform (=Niederschlagshoehe_ind)"
    assert parameter_history.unit == "numerischer Code"
    assert (
        parameter_history.data_source
        == "Klimadaten aus Klimaroutine des DWD (3 Termine: um  07, 14, 21 MOZ, ab 01.01.1987 07:30,14:30,21:30 MEZ) "
        "und Tageswerte jeweils nach Beobachteranleitung für Klimastationen (BAK)"
    )
    assert parameter_history.extra_info == "07:30 - 07:30 FT. MEZ (bis 1986 MOZ)"
    assert parameter_history.special == ""
    assert parameter_history.literature == ""
    parameter_history = history.parameter[13]
    assert parameter_history.station_id == "02564"
    assert parameter_history.valid_from == dt.datetime(2001, 4, 1, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.valid_to == IsDatetime(gt=dt.datetime(2024, 1, 1, tzinfo=ZoneInfo("UTC")))
    assert parameter_history.station_name == "Kiel-Holtenau"
    assert parameter_history.parameter == "RSKF"
    assert parameter_history.description == "tgl. Niederschlagsform (=Niederschlagshoehe_ind)"
    assert parameter_history.unit == "numerischer Code"
    assert (
        parameter_history.data_source
        == "Klimadaten aus der Klimaroutine nach 1.4.2001, generiert aus SYNOP-Meldungen (3 Termine 06, 12, 18 UTC "
        "und Tageswerte aus stündlichen Werten oder Beobachtungen an Hauptterminen)"
    )
    assert parameter_history.extra_info == "06:00 - 06:00 FT. UTC (05:51-05:50 FT.UTC)"
    assert parameter_history.special == ""
    assert parameter_history.literature == ""
    # SDK parameters
    parameter_history = history.parameter[14]
    assert parameter_history.station_id == "02564"
    assert parameter_history.valid_from == dt.datetime(1986, 6, 1, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.valid_to == dt.datetime(2001, 3, 31, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.station_name == "Kiel-Holtenau"
    assert parameter_history.parameter == "SDK"
    assert parameter_history.description == "Sonnenscheindauer Tagessumme"
    assert parameter_history.unit == "Stunde"
    assert (
        parameter_history.data_source
        == "Klimadaten aus Klimaroutine des DWD (3 Termine: um  07, 14, 21 MOZ, ab 01.01.1987 07:30,14:30,21:30 MEZ) "
        "und Tageswerte jeweils nach Beobachteranleitung für Klimastationen (BAK)"
    )
    assert parameter_history.extra_info == "00:00-24:00 MEZ (bis 1986 MOZ)"
    assert parameter_history.special == ""
    assert parameter_history.literature == ""
    parameter_history = history.parameter[15]
    assert parameter_history.station_id == "02564"
    assert parameter_history.valid_from == dt.datetime(2001, 5, 1, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.valid_to == dt.datetime(2019, 5, 4, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.station_name == "Kiel-Holtenau"
    assert parameter_history.parameter == "SDK"
    assert parameter_history.description == "Sonnenscheindauer Tagessumme"
    assert parameter_history.unit == "Stunde"
    assert (
        parameter_history.data_source
        == "Klimadaten aus der Klimaroutine nach 1.4.2001, generiert aus SYNOP-Meldungen (3 Termine 06, 12, 18 UTC "
        "und Tageswerte aus stündlichen Werten oder Beobachtungen an Hauptterminen)"
    )
    assert parameter_history.extra_info == "00:00 - 24:00 UTC"
    assert parameter_history.special == ""
    assert parameter_history.literature == ""
    # SHK_TAG parameters
    parameter_history = history.parameter[16]
    assert parameter_history.station_id == "02564"
    assert parameter_history.valid_from == dt.datetime(1986, 6, 1, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.valid_to == dt.datetime(2001, 3, 31, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.station_name == "Kiel-Holtenau"
    assert parameter_history.parameter == "SHK_TAG"
    assert parameter_history.description == "Schneehoehe Tageswert"
    assert parameter_history.unit == "cm"
    assert (
        parameter_history.data_source
        == "Klimadaten aus Klimaroutine des DWD (3 Termine: um  07, 14, 21 MOZ, ab 01.01.1987 07:30,14:30,21:30 MEZ) "
        "und Tageswerte jeweils nach Beobachteranleitung für Klimastationen (BAK)"
    )
    assert parameter_history.extra_info == "07:30 MEZ (bis 1986 MOZ)"
    assert parameter_history.special == ""
    assert parameter_history.literature == ""
    parameter_history = history.parameter[17]
    assert parameter_history.station_id == "02564"
    assert parameter_history.valid_from == dt.datetime(2001, 4, 1, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.valid_to == IsDatetime(gt=dt.datetime(2024, 1, 1, tzinfo=ZoneInfo("UTC")))
    assert parameter_history.station_name == "Kiel-Holtenau"
    assert parameter_history.parameter == "SHK_TAG"
    assert parameter_history.description == "Schneehoehe Tageswert"
    assert parameter_history.unit == "cm"
    assert (
        parameter_history.data_source
        == "Klimadaten aus der Klimaroutine nach 1.4.2001, generiert aus SYNOP-Meldungen (3 Termine 06, 12, 18 UTC "
        "und Tageswerte aus stündlichen Werten oder Beobachtungen an Hauptterminen)"
    )
    assert parameter_history.extra_info == "06 UTC"
    assert (
        parameter_history.special
        == "Winter 2016/2017: Schneehöhen von Stationen mit Schneehöhensensor wurden erst ab 2 cm Schneehöhe "
        "verbreitet, d.h. Schneehöhe=NULL."
    )
    assert parameter_history.literature == ""
    # TGK parameters
    parameter_history = history.parameter[18]
    assert parameter_history.station_id == "02564"
    assert parameter_history.valid_from == dt.datetime(1986, 6, 1, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.valid_to == dt.datetime(2001, 3, 31, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.station_name == "Kiel-Holtenau"
    assert parameter_history.parameter == "TGK"
    assert parameter_history.description == "Minimum der Lufttemperatur am Erdboden in 5cm Hoehe"
    assert parameter_history.unit == "°C"
    assert (
        parameter_history.data_source
        == "Klimadaten aus Klimaroutine des DWD (3 Termine: um  07, 14, 21 MOZ, ab 01.01.1987 07:30,14:30,21:30 MEZ) "
        "und Tageswerte jeweils nach Beobachteranleitung für Klimastationen (BAK)"
    )
    assert parameter_history.extra_info == "21:30 VT. - 07:30 MEZ (bis 1986 MOZ)"
    assert parameter_history.special == ""
    assert parameter_history.literature == ""
    parameter_history = history.parameter[19]
    assert parameter_history.station_id == "02564"
    assert parameter_history.valid_from == dt.datetime(2013, 5, 1, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.valid_to == IsDatetime(gt=dt.datetime(2024, 1, 1, tzinfo=ZoneInfo("UTC")))
    assert parameter_history.station_name == "Kiel-Holtenau"
    assert parameter_history.parameter == "TGK"
    assert parameter_history.description == "Minimum der Lufttemperatur am Erdboden in 5cm Hoehe"
    assert parameter_history.unit == "°C"
    assert (
        parameter_history.data_source
        == "Klimadaten aus der Klimaroutine nach 1.4.2001, generiert aus SYNOP-Meldungen (3 Termine 06, 12, 18 UTC "
        "und Tageswerte aus stündlichen Werten oder Beobachtungen an Hauptterminen)"
    )
    assert parameter_history.extra_info == "00:00 - 24:00 UTC gemessen"
    assert parameter_history.special == ""
    assert parameter_history.literature == ""
    # TMK parameters
    parameter_history = history.parameter[20]
    assert parameter_history.station_id == "02564"
    assert parameter_history.valid_from == dt.datetime(1986, 6, 1, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.valid_to == dt.datetime(2001, 3, 31, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.station_name == "Kiel-Holtenau"
    assert parameter_history.parameter == "TMK"
    assert parameter_history.description == "Tagesmittel der Temperatur"
    assert parameter_history.unit == "°C"
    assert (
        parameter_history.data_source
        == "Klimadaten aus Klimaroutine des DWD (3 Termine: um  07, 14, 21 MOZ, ab 01.01.1987 07:30,14:30,21:30 MEZ) "
        "und Tageswerte jeweils nach Beobachteranleitung für Klimastationen (BAK)"
    )
    assert parameter_history.extra_info == "TMK=(TT1+TT2+(TT3*2))/4"
    assert parameter_history.special == ""
    assert parameter_history.literature == ""
    parameter_history = history.parameter[21]
    assert parameter_history.station_id == "02564"
    assert parameter_history.valid_from == dt.datetime(2001, 4, 1, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.valid_to == IsDatetime(gt=dt.datetime(2024, 1, 1, tzinfo=ZoneInfo("UTC")))
    assert parameter_history.station_name == "Kiel-Holtenau"
    assert parameter_history.parameter == "TMK"
    assert parameter_history.description == "Tagesmittel der Temperatur"
    assert parameter_history.unit == "°C"
    assert (
        parameter_history.data_source
        == "Klimadaten aus der Klimaroutine nach 1.4.2001, generiert aus SYNOP-Meldungen (3 Termine 06, 12, 18 UTC "
        "und Tageswerte aus stündlichen Werten oder Beobachtungen an Hauptterminen)"
    )
    assert parameter_history.extra_info == "arithm.Mittel aus mind. 21 Stundenwerten"
    assert parameter_history.special == ""
    assert parameter_history.literature == ""
    # TNK parameters
    parameter_history = history.parameter[22]
    assert parameter_history.station_id == "02564"
    assert parameter_history.valid_from == dt.datetime(1986, 6, 1, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.valid_to == dt.datetime(2001, 3, 31, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.station_name == "Kiel-Holtenau"
    assert parameter_history.parameter == "TNK"
    assert parameter_history.description == "Tagesminimum der Lufttemperatur in 2m Hoehe"
    assert parameter_history.unit == "°C"
    assert (
        parameter_history.data_source
        == "Klimadaten aus Klimaroutine des DWD (3 Termine: um  07, 14, 21 MOZ, ab 01.01.1987 07:30,14:30,21:30 MEZ) "
        "und Tageswerte jeweils nach Beobachteranleitung für Klimastationen (BAK)"
    )
    assert parameter_history.extra_info == "21:30 VT. - 21:30 MEZ (bis 1986 MOZ)"
    assert parameter_history.special == ""
    assert parameter_history.literature == ""
    parameter_history = history.parameter[23]
    assert parameter_history.station_id == "02564"
    assert parameter_history.valid_from == dt.datetime(2006, 4, 1, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.valid_to == IsDatetime(gt=dt.datetime(2024, 1, 1, tzinfo=ZoneInfo("UTC")))
    assert parameter_history.station_name == "Kiel-Holtenau"
    assert parameter_history.parameter == "TNK"
    assert parameter_history.description == "Tagesminimum der Lufttemperatur in 2m Hoehe"
    assert parameter_history.unit == "°C"
    assert (
        parameter_history.data_source
        == "Klimadaten aus der Klimaroutine nach 1.4.2001, generiert aus SYNOP-Meldungen (3 Termine 06, 12, 18 UTC "
        "und Tageswerte aus stündlichen Werten oder Beobachtungen an Hauptterminen)"
    )
    assert parameter_history.extra_info == "00:00 - 24:00 UTC gemessen"
    assert parameter_history.special == ""
    assert parameter_history.literature == ""
    # TXK parameters
    parameter_history = history.parameter[24]
    assert parameter_history.station_id == "02564"
    assert parameter_history.valid_from == dt.datetime(1986, 6, 1, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.valid_to == dt.datetime(2001, 3, 31, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.station_name == "Kiel-Holtenau"
    assert parameter_history.parameter == "TXK"
    assert parameter_history.description == "Tagesmaximum der Lufttemperatur in 2m Höhe"
    assert parameter_history.unit == "°C"
    assert (
        parameter_history.data_source
        == "Klimadaten aus Klimaroutine des DWD (3 Termine: um  07, 14, 21 MOZ, ab 01.01.1987 07:30,14:30,21:30 MEZ) "
        "und Tageswerte jeweils nach Beobachteranleitung für Klimastationen (BAK)"
    )
    assert parameter_history.extra_info == "21:30 VT. - 21:30 MEZ (bis 1986 MOZ)"
    assert parameter_history.special == ""
    assert parameter_history.literature == ""
    parameter_history = history.parameter[25]
    assert parameter_history.station_id == "02564"
    assert parameter_history.valid_from == dt.datetime(2006, 4, 1, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.valid_to == IsDatetime(gt=dt.datetime(2024, 1, 1, tzinfo=ZoneInfo("UTC")))
    assert parameter_history.station_name == "Kiel-Holtenau"
    assert parameter_history.parameter == "TXK"
    assert parameter_history.description == "Tagesmaximum der Lufttemperatur in 2m Höhe"
    assert parameter_history.unit == "°C"
    assert (
        parameter_history.data_source
        == "Klimadaten aus der Klimaroutine nach 1.4.2001, generiert aus SYNOP-Meldungen (3 Termine 06, 12, 18 UTC "
        "und Tageswerte aus stündlichen Werten oder Beobachtungen an Hauptterminen)"
    )
    assert parameter_history.extra_info == "00:00 - 24:00 UTC gemessen"
    assert parameter_history.special == ""
    assert parameter_history.literature == ""
    # UPM parameters
    parameter_history = history.parameter[26]
    assert parameter_history.station_id == "02564"
    assert parameter_history.valid_from == dt.datetime(1986, 6, 1, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.valid_to == dt.datetime(2001, 3, 31, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.station_name == "Kiel-Holtenau"
    assert parameter_history.parameter == "UPM"
    assert parameter_history.description == "Tagesmittel der Relativen Feuchte"
    assert parameter_history.unit == "%"
    assert (
        parameter_history.data_source
        == "Klimadaten aus Klimaroutine des DWD (3 Termine: um  07, 14, 21 MOZ, ab 01.01.1987 07:30,14:30,21:30 MEZ) "
        "und Tageswerte jeweils nach Beobachteranleitung für Klimastationen (BAK)"
    )
    assert parameter_history.extra_info == "arithm.Mittel aus 3 Terminwerten"
    assert parameter_history.special == ""
    assert parameter_history.literature == ""
    parameter_history = history.parameter[27]
    assert parameter_history.station_id == "02564"
    assert parameter_history.valid_from == dt.datetime(2001, 4, 1, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.valid_to == IsDatetime(gt=dt.datetime(2024, 1, 1, tzinfo=ZoneInfo("UTC")))
    assert parameter_history.station_name == "Kiel-Holtenau"
    assert parameter_history.parameter == "UPM"
    assert parameter_history.description == "Tagesmittel der Relativen Feuchte"
    assert parameter_history.unit == "%"
    assert (
        parameter_history.data_source
        == "Klimadaten aus der Klimaroutine nach 1.4.2001, generiert aus SYNOP-Meldungen (3 Termine 06, 12, 18 UTC "
        "und Tageswerte aus stündlichen Werten oder Beobachtungen an Hauptterminen)"
    )
    assert parameter_history.extra_info == "arithm.Mittel aus mind. 21 Stundenwerten"
    assert parameter_history.special == ""
    assert parameter_history.literature == ""
    # VPM parameters
    parameter_history = history.parameter[28]
    assert parameter_history.station_id == "02564"
    assert parameter_history.valid_from == dt.datetime(1986, 6, 1, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.valid_to == dt.datetime(2001, 3, 31, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.station_name == "Kiel-Holtenau"
    assert parameter_history.parameter == "VPM"
    assert parameter_history.description == "Tagesmittel des Dampfdruckes"
    assert parameter_history.unit == "hpa"
    assert (
        parameter_history.data_source
        == "Klimadaten aus Klimaroutine des DWD (3 Termine: um  07, 14, 21 MOZ, ab 01.01.1987 07:30,14:30,21:30 MEZ) "
        "und Tageswerte jeweils nach Beobachteranleitung für Klimastationen (BAK)"
    )
    assert parameter_history.extra_info == "arithm.Mittel aus 3 Terminwerten"
    assert parameter_history.special == ""
    assert parameter_history.literature == ""
    parameter_history = history.parameter[29]
    assert parameter_history.station_id == "02564"
    assert parameter_history.valid_from == dt.datetime(2001, 4, 1, tzinfo=ZoneInfo("UTC"))
    assert parameter_history.valid_to == IsDatetime(gt=dt.datetime(2024, 1, 1, tzinfo=ZoneInfo("UTC")))
    assert parameter_history.station_name == "Kiel-Holtenau"
    assert parameter_history.parameter == "VPM"
    assert parameter_history.description == "Tagesmittel des Dampfdruckes"
    assert parameter_history.unit == "hpa"
    assert (
        parameter_history.data_source
        == "Klimadaten aus der Klimaroutine nach 1.4.2001, generiert aus SYNOP-Meldungen (3 Termine 06, 12, 18 UTC und "
        "Tageswerte aus stündlichen Werten oder Beobachtungen an Hauptterminen)"
    )
    assert parameter_history.extra_info == "arithm.Mittel aus mind. 21 Stundenwerten"
    assert parameter_history.special == ""
    assert parameter_history.literature == ""
    assert len(history.device) == 49
    device_history = history.device[0]
    assert device_history.device_type == "Stationsbarometer"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 27.0
    assert device_history.device_height == 31.0
    assert device_history.valid_from == dt.datetime(1986, 6, 1, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == dt.datetime(2009, 11, 17, tzinfo=ZoneInfo("UTC"))
    assert device_history.method == "Luftdruckmessung, konv."
    device_history = history.device[1]
    assert device_history.device_type == "Luftdrucksensor Vaisala PTB 220"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 27.0
    assert device_history.device_height == 31.0
    assert device_history.valid_from == dt.datetime(2009, 11, 18, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == dt.datetime(2013, 2, 25, tzinfo=ZoneInfo("UTC"))
    assert device_history.method == "Luftdruckmessung, elektr."
    device_history = history.device[2]
    assert device_history.device_type == "Luftdrucksensor Vaisala PTB 220"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 27.0
    assert device_history.device_height == 28.0
    assert device_history.valid_from == dt.datetime(2013, 5, 1, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == dt.datetime(2015, 10, 14, tzinfo=ZoneInfo("UTC"))
    assert device_history.method == "Luftdruckmessung, elektr."
    device_history = history.device[3]
    assert device_history.device_type == "Digitalbarometer PTB 330 (ohne Anzeige, einfach)"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 27.0
    assert device_history.device_height == 28.0
    assert device_history.valid_from == dt.datetime(2015, 10, 15, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == dt.datetime(2019, 9, 17, tzinfo=ZoneInfo("UTC"))
    assert device_history.method == "Luftdruckmessung, elektr."
    device_history = history.device[4]
    assert device_history.device_type == "Digitalbarometer PTB 330 (ohne Anzeige, einfach)"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 28.41
    assert device_history.device_height == 29.56
    assert device_history.valid_from == dt.datetime(2019, 9, 18, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == IsDatetime(gt=dt.datetime(2024, 1, 1, tzinfo=ZoneInfo("UTC")))
    assert device_history.method == "Luftdruckmessung, elektr."
    device_history = history.device[5]
    assert device_history.device_type == "Minimumthermometer"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 27.0
    assert device_history.device_height == 0.05
    assert device_history.valid_from == dt.datetime(1986, 6, 1, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == dt.datetime(2009, 11, 17, tzinfo=ZoneInfo("UTC"))
    assert device_history.method == "Temperaturmessung, konv."
    device_history = history.device[6]
    assert device_history.device_type == "PT 100 (Luft)"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 27.0
    assert device_history.device_height == 0.05
    assert device_history.valid_from == dt.datetime(2009, 11, 18, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == dt.datetime(2013, 2, 25, tzinfo=ZoneInfo("UTC"))
    assert device_history.method == "Temperaturmessung, elektr."
    device_history = history.device[7]
    assert device_history.device_type == "PT 100 (Luft)"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 27.0
    assert device_history.device_height == 0.05
    assert device_history.valid_from == dt.datetime(2013, 5, 1, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == dt.datetime(2019, 9, 17, tzinfo=ZoneInfo("UTC"))
    assert device_history.method == "Temperaturmessung, elektr."
    device_history = history.device[8]
    assert device_history.device_type == "PT 100 (Luft)"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 28.41
    assert device_history.device_height == 0.05
    assert device_history.valid_from == dt.datetime(2019, 9, 18, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == IsDatetime(gt=dt.datetime(2024, 1, 1, tzinfo=ZoneInfo("UTC")))
    assert device_history.method == "Temperaturmessung, elektr."
    device_history = history.device[9]
    assert device_history.device_type == "Psychrometerthermometer (trocken)"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 27.0
    assert device_history.device_height == 2.0
    assert device_history.valid_from == dt.datetime(1986, 6, 1, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == dt.datetime(2009, 11, 17, tzinfo=ZoneInfo("UTC"))
    assert device_history.method == "Temperatur/Feuchtemessung, konv."
    device_history = history.device[10]
    assert device_history.device_type == "PT 100 (Luft)"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 27.0
    assert device_history.device_height == 2.0
    assert device_history.valid_from == dt.datetime(2013, 5, 1, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == dt.datetime(2019, 9, 17, tzinfo=ZoneInfo("UTC"))
    assert device_history.method == "Temperaturmessung, elektr."
    device_history = history.device[11]
    assert device_history.device_type == "PT 100 (Luft)"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 28.41
    assert device_history.device_height == 2.0
    assert device_history.valid_from == dt.datetime(2019, 9, 18, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == IsDatetime(gt=dt.datetime(2024, 1, 1, tzinfo=ZoneInfo("UTC")))
    assert device_history.method == "Temperaturmessung, elektr."
    device_history = history.device[12]
    assert device_history.device_type == "Maximumthermometer"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 27.0
    assert device_history.device_height == 2.2
    assert device_history.valid_from == dt.datetime(1986, 6, 1, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == dt.datetime(2009, 11, 17, tzinfo=ZoneInfo("UTC"))
    assert device_history.method == "Temperaturmessung, konv."
    device_history = history.device[13]
    assert device_history.device_type == "PT 100 (Luft)"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 27.0
    assert device_history.device_height == 2.0
    assert device_history.valid_from == dt.datetime(2013, 5, 1, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == dt.datetime(2019, 9, 17, tzinfo=ZoneInfo("UTC"))
    assert device_history.method == "Temperaturmessung, elektr."
    device_history = history.device[14]
    assert device_history.device_type == "PT 100 (Luft)"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 28.41
    assert device_history.device_height == 2.0
    assert device_history.valid_from == dt.datetime(2019, 9, 18, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == IsDatetime(gt=dt.datetime(2024, 1, 1, tzinfo=ZoneInfo("UTC")))
    assert device_history.method == "Temperaturmessung, elektr."
    device_history = history.device[15]
    assert device_history.device_type == "Minimumthermometer"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 27.0
    assert device_history.device_height == 2.2
    assert device_history.valid_from == dt.datetime(1986, 6, 1, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == dt.datetime(2009, 12, 31, tzinfo=ZoneInfo("UTC"))
    assert device_history.method == "Temperaturmessung, konv."
    device_history = history.device[16]
    assert device_history.device_type == "PT 100 (Luft)"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 27.0
    assert device_history.device_height == 2.0
    assert device_history.valid_from == dt.datetime(2013, 5, 1, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == dt.datetime(2019, 9, 17, tzinfo=ZoneInfo("UTC"))
    assert device_history.method == "Temperaturmessung, elektr."
    device_history = history.device[17]
    assert device_history.device_type == "PT 100 (Luft)"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 28.41
    assert device_history.device_height == 2.0
    assert device_history.valid_from == dt.datetime(2019, 9, 18, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == IsDatetime(gt=dt.datetime(2024, 1, 1, tzinfo=ZoneInfo("UTC")))
    assert device_history.method == "Temperaturmessung, elektr."
    device_history = history.device[18]
    assert device_history.device_type == "Hellmann"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 27.0
    assert device_history.device_height == 1.0
    assert device_history.valid_from == dt.datetime(1986, 6, 1, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == dt.datetime(2009, 11, 17, tzinfo=ZoneInfo("UTC"))
    assert device_history.method == "Niederschlagsmenge, konv."
    device_history = history.device[19]
    assert device_history.device_type == "PLUVIO"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 27.0
    assert device_history.device_height == 1.0
    assert device_history.valid_from == dt.datetime(2009, 11, 18, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == dt.datetime(2013, 2, 28, tzinfo=ZoneInfo("UTC"))
    assert device_history.method == "Niederschlagsmenge, elektr."
    device_history = history.device[20]
    assert device_history.device_type == "PLUVIO"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 27.0
    assert device_history.device_height == 1.0
    assert device_history.valid_from == dt.datetime(2013, 5, 1, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == dt.datetime(2019, 9, 17, tzinfo=ZoneInfo("UTC"))
    assert device_history.method == "Niederschlagsmenge, elektr."
    device_history = history.device[21]
    assert device_history.device_type == "rain[e]H3, Wägetechnologie"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 28.41
    assert device_history.device_height == 1.0
    assert device_history.valid_from == dt.datetime(2019, 9, 18, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == IsDatetime(gt=dt.datetime(2024, 1, 1, tzinfo=ZoneInfo("UTC")))
    assert device_history.method == "Niederschlagsmenge, elektr."
    device_history = history.device[22]
    assert device_history.device_type == "Niederschlagswächter"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 27.0
    assert device_history.device_height == 1.0
    assert device_history.valid_from == dt.datetime(2013, 5, 1, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == dt.datetime(2019, 9, 17, tzinfo=ZoneInfo("UTC"))
    assert device_history.method == "Niederschlagsdauer, elektr."
    device_history = history.device[23]
    assert device_history.device_type == "Niederschlagswächter"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 28.41
    assert device_history.device_height == 1.0
    assert device_history.valid_from == dt.datetime(2019, 9, 18, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == IsDatetime(gt=dt.datetime(2024, 1, 1, tzinfo=ZoneInfo("UTC")))
    assert device_history.method == "Niederschlagsdauer, elektr."
    device_history = history.device[24]
    assert device_history.device_type == "Hygrograph nach Frankenberg"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 27.0
    assert device_history.device_height == 2.0
    assert device_history.valid_from == dt.datetime(1986, 6, 1, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == dt.datetime(2009, 12, 31, tzinfo=ZoneInfo("UTC"))
    assert device_history.method == "Feuchteregistrierung, konv."
    device_history = history.device[25]
    assert device_history.device_type == "Feuchtesonde HMP45D"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 27.0
    assert device_history.device_height == 2.0
    assert device_history.valid_from == dt.datetime(2009, 11, 18, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == dt.datetime(2013, 2, 25, tzinfo=ZoneInfo("UTC"))
    assert device_history.method == "Feuchtemessung, elektr."
    device_history = history.device[26]
    assert device_history.device_type == "Feuchtesonde HMP45D"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 27.0
    assert device_history.device_height == 2.0
    assert device_history.valid_from == dt.datetime(2013, 5, 1, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == dt.datetime(2014, 7, 9, tzinfo=ZoneInfo("UTC"))
    assert device_history.method == "Feuchtemessung, elektr."
    device_history = history.device[27]
    assert device_history.device_type == "EE33"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 27.0
    assert device_history.device_height == 2.0
    assert device_history.valid_from == dt.datetime(2014, 7, 10, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == dt.datetime(2019, 9, 17, tzinfo=ZoneInfo("UTC"))
    assert device_history.method == "Feuchtemessung, elektr."
    device_history = history.device[28]
    assert device_history.device_type == "EE33"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 28.41
    assert device_history.device_height == 2.0
    assert device_history.valid_from == dt.datetime(2019, 9, 18, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == IsDatetime(gt=dt.datetime(2024, 1, 1, tzinfo=ZoneInfo("UTC")))
    assert device_history.method == "Feuchtemessung, elektr."
    device_history = history.device[29]
    assert device_history.device_type == "Schneepegel"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 27.0
    assert device_history.device_height is None
    assert device_history.valid_from == dt.datetime(1986, 6, 1, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == dt.datetime(2012, 12, 31, tzinfo=ZoneInfo("UTC"))
    assert device_history.method == "Schneehöhenmessung, manuell"
    device_history = history.device[30]
    assert device_history.device_type == "Schneehöhensensor SHM 30"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 27.0
    assert device_history.device_height == 2.0
    assert device_history.valid_from == dt.datetime(2013, 10, 1, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == dt.datetime(2019, 9, 17, tzinfo=ZoneInfo("UTC"))
    assert device_history.method == "Schneehöhenmessung, elektr."
    device_history = history.device[31]
    assert device_history.device_type == "Schneehöhensensor SHM 30"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 28.41
    assert device_history.device_height == 2.3
    assert device_history.valid_from == dt.datetime(2019, 9, 18, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == dt.datetime(2024, 8, 12, tzinfo=ZoneInfo("UTC"))
    assert device_history.method == "Schneehöhenmessung, elektr."
    device_history = history.device[32]
    assert device_history.device_type == "Schneehöhensensor SHM 31"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 28.41
    assert device_history.device_height == 2.3
    assert device_history.valid_from == dt.datetime(2024, 8, 13, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == IsDatetime(gt=dt.datetime(2024, 1, 1, tzinfo=ZoneInfo("UTC")))
    assert device_history.method == "Schneehöhenmessung, elektr."
    device_history = history.device[33]
    assert device_history.device_type == "Sonnenscheinschreiber nach Campbell-Stokes"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 27.0
    assert device_history.device_height == 1.6
    assert device_history.valid_from == dt.datetime(1986, 6, 1, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == dt.datetime(2012, 9, 30, tzinfo=ZoneInfo("UTC"))
    assert device_history.method == "Sonnenscheinregistrierung, konv."
    device_history = history.device[34]
    assert device_history.device_type == "SONIe Sonnenenergie-Sensor"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 27.0
    assert device_history.device_height == 2.7
    assert device_history.valid_from == dt.datetime(2013, 5, 1, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == dt.datetime(2014, 11, 18, tzinfo=ZoneInfo("UTC"))
    assert device_history.method == "Sonnenscheindauer, elektr."
    device_history = history.device[35]
    assert device_history.device_type == "SONIe Sonnenenergie-Sensor e3"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 27.0
    assert device_history.device_height == 2.7
    assert device_history.valid_from == dt.datetime(2014, 11, 19, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == dt.datetime(2019, 3, 4, tzinfo=ZoneInfo("UTC"))
    assert device_history.method == "Sonnenscheindauer, elektr."
    device_history = history.device[36]
    assert device_history.device_type == "SONIe Sonnenenergie-Sensor e2"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 27.0
    assert device_history.device_height == 2.7
    assert device_history.valid_from == dt.datetime(2019, 3, 5, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == dt.datetime(2019, 5, 5, tzinfo=ZoneInfo("UTC"))
    assert device_history.method == "Sonnenscheindauer, elektr."
    device_history = history.device[37]
    assert device_history.device_type == "Universal-Windschreiber 90"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.15
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 27.0
    assert device_history.device_height == 10.0
    assert device_history.valid_from == dt.datetime(1974, 1, 1, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == dt.datetime(1985, 8, 31, tzinfo=ZoneInfo("UTC"))
    assert device_history.method == "Windmessung, elektromechanisch"
    device_history = history.device[38]
    assert device_history.device_type == "Universal-Windschreiber 90"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 27.0
    assert device_history.device_height == 10.0
    assert device_history.valid_from == dt.datetime(1985, 9, 1, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == dt.datetime(1986, 6, 1, tzinfo=ZoneInfo("UTC"))
    assert device_history.method == "Windmessung, elektromechanisch"
    device_history = history.device[39]
    assert device_history.device_type == "Windmessanlage FA 106"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 27.0
    assert device_history.device_height == 10.0
    assert device_history.valid_from == dt.datetime(1986, 6, 2, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == dt.datetime(2013, 2, 25, tzinfo=ZoneInfo("UTC"))
    assert device_history.method == "Windmessung, elektromechanisch"
    device_history = history.device[40]
    assert device_history.device_type == "Windsensor Classic 4.3303"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 27.0
    assert device_history.device_height == 10.0
    assert device_history.valid_from == dt.datetime(2013, 5, 1, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == dt.datetime(2019, 9, 17, tzinfo=ZoneInfo("UTC"))
    assert device_history.method == "Windmessung, elektr."
    device_history = history.device[41]
    assert device_history.device_type == "Windsensor Classic 4.3303"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 28.41
    assert device_history.device_height == 10.0
    assert device_history.valid_from == dt.datetime(2019, 9, 18, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == dt.datetime(2020, 10, 13, tzinfo=ZoneInfo("UTC"))
    assert device_history.method == "Windmessung, elektr."
    device_history = history.device[42]
    assert device_history.device_type == "Ultrasonic Anemometer 2D compact"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 28.41
    assert device_history.device_height == 10.0
    assert device_history.valid_from == dt.datetime(2020, 10, 14, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == IsDatetime(gt=dt.datetime(2024, 1, 1, tzinfo=ZoneInfo("UTC")))
    assert device_history.method == "Windmessung, elektr."
    device_history = history.device[43]
    assert device_history.device_type == "Universal-Windschreiber 90"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.15
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 27.0
    assert device_history.device_height == 10.0
    assert device_history.valid_from == dt.datetime(1974, 1, 1, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == dt.datetime(1985, 8, 31, tzinfo=ZoneInfo("UTC"))
    assert device_history.method == "Windmessung, elektromechanisch"
    device_history = history.device[44]
    assert device_history.device_type == "Universal-Windschreiber 90"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 27.0
    assert device_history.device_height == 10.0
    assert device_history.valid_from == dt.datetime(1985, 9, 1, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == dt.datetime(1986, 6, 1, tzinfo=ZoneInfo("UTC"))
    assert device_history.method == "Windmessung, elektromechanisch"
    device_history = history.device[45]
    assert device_history.device_type == "Windmessanlage FA 106"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 27.0
    assert device_history.device_height == 10.0
    assert device_history.valid_from == dt.datetime(1986, 6, 2, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == dt.datetime(2013, 2, 25, tzinfo=ZoneInfo("UTC"))
    assert device_history.method == "Windmessung, elektromechanisch"
    device_history = history.device[46]
    assert device_history.device_type == "Windsensor Classic 4.3303"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 27.0
    assert device_history.device_height == 10.0
    assert device_history.valid_from == dt.datetime(2013, 5, 1, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == dt.datetime(2019, 9, 17, tzinfo=ZoneInfo("UTC"))
    assert device_history.method == "Windmessung, elektr."
    device_history = history.device[47]
    assert device_history.device_type == "Windsensor Classic 4.3303"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 28.41
    assert device_history.device_height == 10.0
    assert device_history.valid_from == dt.datetime(2019, 9, 18, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == dt.datetime(2020, 10, 13, tzinfo=ZoneInfo("UTC"))
    assert device_history.method == "Windmessung, elektr."
    device_history = history.device[48]
    assert device_history.device_type == "Ultrasonic Anemometer 2D compact"
    assert device_history.station_id == "02564"
    assert device_history.station_name == "Kiel-Holtenau"
    assert device_history.longitude == 10.14
    assert device_history.latitude == 54.38
    assert device_history.station_elevation == 28.41
    assert device_history.device_height == 10.0
    assert device_history.valid_from == dt.datetime(2020, 10, 14, tzinfo=ZoneInfo("UTC"))
    assert device_history.valid_to == IsDatetime(gt=dt.datetime(2024, 1, 1, tzinfo=ZoneInfo("UTC")))
    assert device_history.method == "Windmessung, elektr."
    assert len(history.geography) == 8
    geography = history.geography[0]
    assert geography.station_id == "02564"
    assert geography.station_elevation == 4.0
    assert geography.latitude == 54.3767
    assert geography.longitude == 10.1601
    assert geography.valid_from == dt.datetime(1927, 2, 1, 0, 0, tzinfo=ZoneInfo("UTC"))
    assert geography.valid_to == dt.datetime(1935, 3, 31, 0, 0, tzinfo=ZoneInfo("UTC"))
    assert geography.station_name == "Kiel-Holtenau"
    geography = history.geography[1]
    assert geography.station_id == "02564"
    assert geography.station_elevation == 26.0
    assert geography.latitude == 54.3766
    assert geography.longitude == 10.1485
    assert geography.valid_from == dt.datetime(1935, 4, 1, 0, 0, tzinfo=ZoneInfo("UTC"))
    assert geography.valid_to == dt.datetime(1946, 8, 7, 0, 0, tzinfo=ZoneInfo("UTC"))
    assert geography.station_name == "Kiel-Holtenau"
    geography = history.geography[2]
    assert geography.station_id == "02564"
    assert geography.station_elevation == 6.0
    assert geography.latitude == 54.3696
    assert geography.longitude == 10.1522
    assert geography.valid_from == dt.datetime(1946, 8, 8, 0, 0, tzinfo=ZoneInfo("UTC"))
    assert geography.valid_to == dt.datetime(1967, 12, 31, 0, 0, tzinfo=ZoneInfo("UTC"))
    assert geography.station_name == "Kiel-Holtenau"
    geography = history.geography[3]
    assert geography.station_id == "02564"
    assert geography.station_elevation == 27.0
    assert geography.latitude == 54.3773
    assert geography.longitude == 10.1469
    assert geography.valid_from == dt.datetime(1968, 1, 1, 0, 0, tzinfo=ZoneInfo("UTC"))
    assert geography.valid_to == dt.datetime(1985, 8, 31, 0, 0, tzinfo=ZoneInfo("UTC"))
    assert geography.station_name == "Kiel-Holtenau"
    geography = history.geography[4]
    assert geography.station_id == "02564"
    assert geography.station_elevation == 27.0
    assert geography.latitude == 54.3761
    assert geography.longitude == 10.1434
    assert geography.valid_from == dt.datetime(1985, 9, 1, 0, 0, tzinfo=ZoneInfo("UTC"))
    assert geography.valid_to == dt.datetime(1986, 5, 31, 0, 0, tzinfo=ZoneInfo("UTC"))
    assert geography.station_name == "Kiel-Holtenau"
    geography = history.geography[5]
    assert geography.station_id == "02564"
    assert geography.station_elevation == 27.0
    assert geography.latitude == 54.3761
    assert geography.longitude == 10.1434
    assert geography.valid_from == dt.datetime(1986, 6, 1, 0, 0, tzinfo=ZoneInfo("UTC"))
    assert geography.valid_to == dt.datetime(2013, 2, 28, 0, 0, tzinfo=ZoneInfo("UTC"))
    assert geography.station_name == "Kiel-Holtenau"
    geography = history.geography[6]
    assert geography.station_id == "02564"
    assert geography.station_elevation == 27.0
    assert geography.latitude == 54.3761
    assert geography.longitude == 10.1434
    assert geography.valid_from == dt.datetime(2013, 3, 1, 0, 0, tzinfo=ZoneInfo("UTC"))
    assert geography.valid_to == dt.datetime(2019, 9, 17, 0, 0, tzinfo=ZoneInfo("UTC"))
    assert geography.station_name == "Kiel-Holtenau"
    geography = history.geography[7]
    assert geography.station_id == "02564"
    assert geography.station_elevation == 28.41
    assert geography.latitude == 54.3776
    assert geography.longitude == 10.1424
    assert geography.valid_from == dt.datetime(2019, 9, 18, 0, 0, tzinfo=ZoneInfo("UTC"))
    assert geography.valid_to is None
    assert geography.station_name == "Kiel-Holtenau"
    assert len(history.missing_data.summary) == 14
    summary_missing_data = history.missing_data.summary[0]
    assert summary_missing_data.station_id == "02564"
    assert summary_missing_data.station_name == "Kiel-Holtenau"
    assert summary_missing_data.parameter == "TMK"
    assert summary_missing_data.valid_from == dt.datetime(1974, 1, 1, 0, 0, tzinfo=ZoneInfo("UTC"))
    assert summary_missing_data.valid_to == IsDatetime(gt=dt.datetime(2024, 1, 1, tzinfo=ZoneInfo("UTC")))
    assert summary_missing_data.missing_count == IsApprox(147, delta=200)
    assert summary_missing_data.description == "Gesamt_Messzeitraum"
    summary_missing_data = history.missing_data.summary[1]
    assert summary_missing_data.station_id == "02564"
    assert summary_missing_data.station_name == "Kiel-Holtenau"
    assert summary_missing_data.parameter == "TXK"
    assert summary_missing_data.valid_from == dt.datetime(1974, 1, 1, 0, 0, tzinfo=ZoneInfo("UTC"))
    assert summary_missing_data.valid_to == IsDatetime(gt=dt.datetime(2024, 1, 1, tzinfo=ZoneInfo("UTC")))
    assert summary_missing_data.missing_count == IsApprox(2176, delta=200)
    assert summary_missing_data.description == "Gesamt_Messzeitraum"
    summary_missing_data = history.missing_data.summary[2]
    assert summary_missing_data.station_id == "02564"
    assert summary_missing_data.station_name == "Kiel-Holtenau"
    assert summary_missing_data.parameter == "TNK"
    assert summary_missing_data.valid_from == dt.datetime(1974, 1, 1, 0, 0, tzinfo=ZoneInfo("UTC"))
    assert summary_missing_data.valid_to == IsDatetime(gt=dt.datetime(2024, 1, 1, tzinfo=ZoneInfo("UTC")))
    assert summary_missing_data.missing_count == IsApprox(2176, delta=200)
    assert summary_missing_data.description == "Gesamt_Messzeitraum"
    summary_missing_data = history.missing_data.summary[3]
    assert summary_missing_data.station_id == "02564"
    assert summary_missing_data.station_name == "Kiel-Holtenau"
    assert summary_missing_data.parameter == "TGK"
    assert summary_missing_data.valid_from == dt.datetime(1974, 1, 1, 0, 0, tzinfo=ZoneInfo("UTC"))
    assert summary_missing_data.valid_to == IsDatetime(gt=dt.datetime(2024, 1, 1, tzinfo=ZoneInfo("UTC")))
    assert summary_missing_data.missing_count == IsApprox(4424, delta=200)
    assert summary_missing_data.description == "Gesamt_Messzeitraum"
    summary_missing_data = history.missing_data.summary[4]
    assert summary_missing_data.station_id == "02564"
    assert summary_missing_data.station_name == "Kiel-Holtenau"
    assert summary_missing_data.parameter == "PM"
    assert summary_missing_data.valid_from == dt.datetime(1974, 1, 1, 0, 0, tzinfo=ZoneInfo("UTC"))
    assert summary_missing_data.valid_to == IsDatetime(gt=dt.datetime(2024, 1, 1, tzinfo=ZoneInfo("UTC")))
    assert summary_missing_data.missing_count == IsApprox(235, delta=200)
    assert summary_missing_data.description == "Gesamt_Messzeitraum"
    summary_missing_data = history.missing_data.summary[5]
    assert summary_missing_data.station_id == "02564"
    assert summary_missing_data.station_name == "Kiel-Holtenau"
    assert summary_missing_data.parameter == "FM"
    assert summary_missing_data.valid_from == dt.datetime(1974, 1, 1, 0, 0, tzinfo=ZoneInfo("UTC"))
    assert summary_missing_data.valid_to == IsDatetime(gt=dt.datetime(2024, 1, 1, tzinfo=ZoneInfo("UTC")))
    assert summary_missing_data.missing_count == IsApprox(1983, delta=200)
    assert summary_missing_data.description == "Gesamt_Messzeitraum"
    summary_missing_data = history.missing_data.summary[6]
    assert summary_missing_data.station_id == "02564"
    assert summary_missing_data.station_name == "Kiel-Holtenau"
    assert summary_missing_data.parameter == "FX"
    assert summary_missing_data.valid_from == dt.datetime(1974, 1, 1, 0, 0, tzinfo=ZoneInfo("UTC"))
    assert summary_missing_data.valid_to == IsDatetime(gt=dt.datetime(2024, 1, 1, tzinfo=ZoneInfo("UTC")))
    assert summary_missing_data.missing_count == IsApprox(2015, delta=200)
    assert summary_missing_data.description == "Gesamt_Messzeitraum"
    summary_missing_data = history.missing_data.summary[7]
    assert summary_missing_data.station_id == "02564"
    assert summary_missing_data.station_name == "Kiel-Holtenau"
    assert summary_missing_data.parameter == "UPM"
    assert summary_missing_data.valid_from == dt.datetime(1974, 1, 1, 0, 0, tzinfo=ZoneInfo("UTC"))
    assert summary_missing_data.valid_to == IsDatetime(gt=dt.datetime(2024, 1, 1, tzinfo=ZoneInfo("UTC")))
    assert summary_missing_data.missing_count == IsApprox(249, delta=200)
    assert summary_missing_data.description == "Gesamt_Messzeitraum"
    summary_missing_data = history.missing_data.summary[8]
    assert summary_missing_data.station_id == "02564"
    assert summary_missing_data.station_name == "Kiel-Holtenau"
    assert summary_missing_data.parameter == "VPM"
    assert summary_missing_data.valid_from == dt.datetime(1974, 1, 1, 0, 0, tzinfo=ZoneInfo("UTC"))
    assert summary_missing_data.valid_to == IsDatetime(gt=dt.datetime(2024, 1, 1, tzinfo=ZoneInfo("UTC")))
    assert summary_missing_data.missing_count == IsApprox(242, delta=200)
    assert summary_missing_data.description == "Gesamt_Messzeitraum"
    summary_missing_data = history.missing_data.summary[9]
    assert summary_missing_data.station_id == "02564"
    assert summary_missing_data.station_name == "Kiel-Holtenau"
    assert summary_missing_data.parameter == "NM"
    assert summary_missing_data.valid_from == dt.datetime(1974, 1, 1, 0, 0, tzinfo=ZoneInfo("UTC"))
    assert summary_missing_data.valid_to == IsDatetime(gt=dt.datetime(2024, 1, 1, tzinfo=ZoneInfo("UTC")))
    assert summary_missing_data.missing_count == IsApprox(272, delta=200)
    assert summary_missing_data.description == "Gesamt_Messzeitraum"
    summary_missing_data = history.missing_data.summary[10]
    assert summary_missing_data.station_id == "02564"
    assert summary_missing_data.station_name == "Kiel-Holtenau"
    assert summary_missing_data.parameter == "SDK"
    assert summary_missing_data.valid_from == dt.datetime(1974, 1, 1, 0, 0, tzinfo=ZoneInfo("UTC"))
    assert summary_missing_data.valid_to == dt.datetime(2019, 5, 4, 0, 0, tzinfo=ZoneInfo("UTC"))
    assert summary_missing_data.missing_count == IsApprox(251, delta=200)
    assert summary_missing_data.description == "Gesamt_Messzeitraum"
    summary_missing_data = history.missing_data.summary[11]
    assert summary_missing_data.station_id == "02564"
    assert summary_missing_data.station_name == "Kiel-Holtenau"
    assert summary_missing_data.parameter == "RSK"
    assert summary_missing_data.valid_from == dt.datetime(1974, 1, 1, 0, 0, tzinfo=ZoneInfo("UTC"))
    assert summary_missing_data.valid_to == IsDatetime(gt=dt.datetime(2024, 1, 1, tzinfo=ZoneInfo("UTC")))
    assert summary_missing_data.missing_count == IsApprox(148, delta=200)
    assert summary_missing_data.description == "Gesamt_Messzeitraum"
    summary_missing_data = history.missing_data.summary[12]
    assert summary_missing_data.station_id == "02564"
    assert summary_missing_data.station_name == "Kiel-Holtenau"
    assert summary_missing_data.parameter == "RSKF"
    assert summary_missing_data.valid_from == dt.datetime(1974, 1, 1, 0, 0, tzinfo=ZoneInfo("UTC"))
    assert summary_missing_data.valid_to == IsDatetime(gt=dt.datetime(2024, 1, 1, tzinfo=ZoneInfo("UTC")))
    assert summary_missing_data.missing_count == IsApprox(147, delta=200)
    assert summary_missing_data.description == "Gesamt_Messzeitraum"
    summary_missing_data = history.missing_data.summary[13]
    assert summary_missing_data.station_id == "02564"
    assert summary_missing_data.station_name == "Kiel-Holtenau"
    assert summary_missing_data.parameter == "SHK_TAG"
    assert summary_missing_data.valid_from == dt.datetime(1974, 1, 1, 0, 0, tzinfo=ZoneInfo("UTC"))
    assert summary_missing_data.valid_to == IsDatetime(gt=dt.datetime(2024, 1, 1, tzinfo=ZoneInfo("UTC")))
    assert summary_missing_data.missing_count == IsApprox(1712, delta=200)
    assert summary_missing_data.description == "Gesamt_Messzeitraum"


@pytest.mark.remote
def test_dwd_obs_monthly_climate_summary_history() -> None:
    """Test history query for monthly climate_summary dataset.

    We only assert numbers of entries here to make sure both wind_extreme files for each station are taken into account.
    """
    stations = DwdObservationRequest(parameters=[("monthly", "climate_summary")]).filter_by_station_id("2564")
    history_result = next(stations.history().query())
    history = history_result.history
    assert len(history.name.station) == 1
    assert len(history.name.operator) == 4
    assert len(history.parameter) == 23
    assert len(history.device) == 26
    assert len(history.geography) == 8
    assert len(history.missing_data.summary) == 11
    assert len(history.missing_data.periods) == 158


@pytest.mark.remote
def test_dwd_obs_subdaily_wind_extreme_history() -> None:
    """Test history query for subdaily wind_extreme dataset.

    We only assert numbers of entries here to make sure both wind_extreme files for each station are taken into account.
    """
    stations = DwdObservationRequest(parameters=[("subdaily", "wind_extreme")]).filter_by_station_id("2564")
    history_result = next(stations.history().query())
    history = history_result.history
    assert len(history.name.station) == 2
    assert len(history.name.operator) == 8
    assert len(history.parameter) == 4
    assert len(history.device) == 8
    assert len(history.geography) == 16
    assert len(history.missing_data.summary) == 2
    assert len(history.missing_data.periods) == IsApprox(3909, delta=200)
    # one special assertion here for parameter names
    assert {parameter.parameter for parameter in history.parameter} == {"FX_911_3", "FX_911_6"}


@pytest.mark.remote
def test_dwd_obs_10_minutes_urban_wind_history() -> None:
    """Test history query for a 10 minute climate_urban dataset.

    climate_urban has no `meta_data` directory beside the periods, so the urban datasets took the
    10-minute route to a URL that does not exist and yielded nothing at all.
    """
    stations = DwdObservationRequest(parameters=[("10_minutes", "urban_wind")]).filter_by_station_id("00399")
    history_result = next(stations.history().query())
    history = history_result.history
    assert len(history.name.station) == 1
    assert history.name.station[0].station_name == "Berlin-Alexanderplatz"
    assert {parameter.parameter for parameter in history.parameter} == {"DD_ST_10", "FF_ST_10"}
    assert len(history.device) > 0
    assert len(history.geography) > 0


def _metadata_zip(files: dict[str, str]) -> io.BytesIO:
    """Zip the given metadata files in memory, latin-1 encoded like DWD's own archives."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        for name, text in files.items():
            zf.writestr(name, text.encode("latin1"))
    buffer.seek(0)
    return buffer


# lines as DWD publishes them in tageswerte_KL_01048_19340101_20251231_hist.zip: every file spells
# the id without its leading zero, some with leading blanks
_STATION_01048_METADATA = {
    "Metadaten_Stationsname_Betreibername_01048.txt": (
        "Stations_ID;Stationsname;Von_Datum;Bis_Datum\n"
        "  1048;Dresden-Klotzsche;19350711;\n"
        "\n"
        "Stations_ID;Betreibername;Von_Datum;Bis_Datum\n"
        "  1048;DWD;19910101;\n"
        "generiert: 17.06.2026 --  Deutscher Wetterdienst  --\n"
    ),
    "Metadaten_Parameter_klima_tag_01048.txt": (
        "Stations_ID;Von_Datum;Bis_Datum;Stationsname;Parameter;Parameterbeschreibung;Einheit;"
        "Datenquelle (Strukturversion=SV);Zusatz-Info;Besonderheiten;Literaturhinweis;eor;\n"
        "1048;20010401;20260418;Dresden-Klotzsche;VPM;Tagesmittel des Dampfdruckes;hpa;"
        "Klimadaten aus der Klimaroutine;arithm.Mittel aus mind. 21 Stundenwerten;;;eor;\n"
        "Legende: FT  = Folgetag; GZ = Gesetzliche Zeit\n"
        "generiert: 17.06.2026 --  Deutscher Wetterdienst  --\n"
    ),
    "Metadaten_Geraete_Lufttemperatur_01048.txt": (
        "Stations_ID;Stationsname;Geo. Laenge [Grad];Geo. Breite [Grad];Stationshoehe [m];"
        "Geberhoehe ueber Grund [m];Von_Datum;Bis_Datum;Geraetetyp Name;Messverfahren;eor;\n"
        "1048;Dresden-Klotzsche;13.75;51.13;227.57;2;20190814;20260419;PT 100 (Luft);"
        "Temperaturmessung, elektr.;eor;\n"
        "generiert: 17.06.2026 --  Deutscher Wetterdienst  --\n"
    ),
    "Metadaten_Geographie_01048.txt": (
        "Stations_id;Stationshoehe;Geogr.Breite;Geogr.Laenge;von_datum;bis_datum;Stationsname\n"
        "  1048;  227.57; 51.1278; 13.7543;20190814;        ;Dresden-Klotzsche\n"
    ),
    "Metadaten_Fehldaten_01048_19340101_20251231.txt": (
        "Stations_ID;Stations_Name;Parameter;Von_Datum;Bis_Datum;Gesamt_Fehlwerte;Beschreibung;eor;\n"
        "1048;Dresden-Klotzsche;TMK;01.01.1934;18.04.2026;5689;Gesamt_Messzeitraum;eor;\n"
        "Stations_ID;Stations_Name;Parameter;Von_Datum;Bis_Datum;Anzahl_Fehlwerte;Beschreibung;eor;\n"
        "1048;Dresden-Klotzsche;SHK_TAG;09.01.2024;10.01.2024;2;;eor;\n"
        "generiert: 17.06.2026 --  Deutscher Wetterdienst  --\n"
    ),
}


def test_dwd_obs_history_sections_pad_station_id() -> None:
    """Test every history section spells the station id zero-padded, as stations and values do."""
    zfs = ZipFileSystem(_metadata_zip(_STATION_01048_METADATA))
    name = DwdObservationHistory.read_name_history(zfs)
    missing_data = DwdObservationHistory.read_missing_data_history(zfs, Resolution.DAILY)
    sections = {
        "name.station": name.station,
        "name.operator": name.operator,
        "parameter": DwdObservationHistory.read_parameter_history(zfs),
        "device": DwdObservationHistory.read_device_history(zfs),
        "geography": DwdObservationHistory.read_geography_history(zfs),
        "missing_data.summary": missing_data.summary,
        "missing_data.periods": missing_data.periods,
    }
    assert {section: [record.station_id for record in records] for section, records in sections.items()} == {
        section: ["01048"] for section in sections
    }


@pytest.mark.parametrize(
    ("dataset", "urls"),
    [
        (DwdObservationMetadata.daily.climate_summary, ["https://opendata.dwd.de/tageswerte_KL_01048_hist.zip"]),
        # subdaily wind_extreme reads one archive each for FX3 and FX6 and joins them into one history
        (
            DwdObservationMetadata.subdaily.wind_extreme,
            [
                "https://opendata.dwd.de/terminwerte_FX3_01048_hist.zip",
                "https://opendata.dwd.de/terminwerte_FX6_01048_hist.zip",
            ],
        ),
    ],
)
def test_dwd_obs_history_names_its_station(
    monkeypatch: pytest.MonkeyPatch, dataset: "DatasetModel", urls: list[str]
) -> None:
    """Test a history carries its station's padded id beside the sections, also with no records in them."""
    # only the name file: the other sections come back empty
    files = {name: text for name, text in _STATION_01048_METADATA.items() if "Stationsname" in name}
    monkeypatch.setattr(
        api,
        "create_file_index_for_climate_observations",
        lambda **_: pl.LazyFrame({"station_id": ["01048"] * len(urls), "url": urls}),
    )
    monkeypatch.setattr(api, "download_file", lambda url, **_: File(url=url, content=_metadata_zip(files), status=200))
    stations = SimpleNamespace(request=SimpleNamespace(settings=Settings()))
    collector = DwdObservationHistory(cast("StationsResult", stations))
    histories = list(collector._collect_station_history("01048", [dataset]))  # noqa: SLF001
    assert [
        history.model_dump(include={"station_id", "parameter", "device", "geography"}) for history in histories
    ] == [{"station_id": "01048", "parameter": [], "device": [], "geography": []}]


def test_dwd_obs_history_names_its_dataset(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test each of one station's dataset histories names its resolution and dataset, as the values frame does."""
    files = {name: text for name, text in _STATION_01048_METADATA.items() if "Stationsname" in name}
    datasets = [
        DwdObservationMetadata.daily.climate_summary,
        DwdObservationMetadata.hourly.temperature_air,
        # subdaily wind_extreme joins its FX3 and FX6 archives into one history in a branch of its own
        DwdObservationMetadata.subdaily.wind_extreme,
    ]
    urls = {
        "climate_summary": ["https://opendata.dwd.de/tageswerte_KL_01048_hist.zip"],
        "temperature_air": ["https://opendata.dwd.de/stundenwerte_TU_01048_hist.zip"],
        "wind_extreme": [
            "https://opendata.dwd.de/terminwerte_FX3_01048_hist.zip",
            "https://opendata.dwd.de/terminwerte_FX6_01048_hist.zip",
        ],
    }
    monkeypatch.setattr(
        api,
        "create_file_index_for_climate_observations",
        lambda dataset, **_: pl.LazyFrame(
            {"station_id": ["01048"] * len(urls[dataset.name]), "url": urls[dataset.name]}
        ),
    )
    monkeypatch.setattr(api, "download_file", lambda url, **_: File(url=url, content=_metadata_zip(files), status=200))
    stations = SimpleNamespace(request=SimpleNamespace(settings=Settings()))
    collector = DwdObservationHistory(cast("StationsResult", stations))
    histories = list(collector._collect_station_history("01048", datasets))  # noqa: SLF001
    assert [history.model_dump(include={"station_id", "resolution", "dataset"}) for history in histories] == [
        {"station_id": "01048", "resolution": "daily", "dataset": "climate_summary"},
        {"station_id": "01048", "resolution": "hourly", "dataset": "temperature_air"},
        {"station_id": "01048", "resolution": "subdaily", "dataset": "wind_extreme"},
    ]


def test_dwd_obs_missing_data_history_reads_latin1() -> None:
    """Test the missing-data file is decoded as latin-1, the encoding DWD writes a name like Görlitz in.

    The ids are spelt with leading blanks, as some of the other metadata files spell theirs.
    """
    files = {
        "Metadaten_Fehldaten_01684_18600101_20251231.txt": (
            "Stations_ID;Stations_Name;Parameter;Von_Datum;Bis_Datum;Gesamt_Fehlwerte;Beschreibung;eor;\n"
            "  1684;Görlitz;TMK;01.01.1860;31.12.2025;3;Gesamt_Messzeitraum;eor;\n"
            "Stations_ID;Stations_Name;Parameter;Von_Datum;Bis_Datum;Anzahl_Fehlwerte;Beschreibung;eor;\n"
            "  1684;Görlitz;TMK;01.03.1945;03.03.1945;3;;eor;\n"
            "generiert: 17.06.2026 --  Deutscher Wetterdienst  --\n"
        ),
    }
    zfs = ZipFileSystem(_metadata_zip(files))
    missing_data = DwdObservationHistory.read_missing_data_history(zfs, Resolution.DAILY)
    assert [
        (record.station_id, record.station_name, record.missing_count)
        for record in [*missing_data.summary, *missing_data.periods]
    ] == [("01684", "Görlitz", 3), ("01684", "Görlitz", 3)]


#: slices of the metadata files of Hamburg-Fuhlsbüttel (01975) in tageswerte_KL_01975_19360101_20251231_hist.zip, as
#: DWD wrote them on 2026-06-17: the bytes, not text, since `\xfc` is the latin-1 `ü` and no UTF-8 sequence (GH-4021)
_STATION_01975_METADATA = {
    "Metadaten_Stationsname_Betreibername_01975.txt": (
        b"Stations_ID;Stationsname;Von_Datum;Bis_Datum\n"
        b"  1975;Hamburg-Fuhlsb\xfcttel;19340801;\n"
        b"\n"
        b"Stations_ID;Betreibername;Von_Datum;Bis_Datum\n"
        b"  1975;Wetterdienst;19340801;19521110\n"
        b"  1975;DWD;19521111;\n"
        b"generiert: 17.06.2026 --  Deutscher Wetterdienst  --\n"
    ),
    "Metadaten_Geographie_01975.txt": (
        b"Stations_id;Stationshoehe;Geogr.Breite;Geogr.Laenge;von_datum;bis_datum;Stationsname\n"
        b"  1975;   11.70; 53.6380;  9.9994;19340801;19351231;Hamburg-Fuhlsb\xfcttel\n"
        b"  1975;   10.65; 53.6332;  9.9881;20080601;        ;Hamburg-Fuhlsb\xfcttel\n"
    ),
    # this file ends its lines with CRLF
    "Metadaten_Parameter_klima_tag_01975.txt": (
        b"Stations_ID;Von_Datum;Bis_Datum;Stationsname;Parameter;Parameterbeschreibung;Einheit;"
        b"Datenquelle (Strukturversion=SV);Zusatz-Info;Besonderheiten;Literaturhinweis;eor;\r\n"
        b"1975;19500101;19741231;Hamburg-Fuhlsb\xfcttel;FM;Tagesmittel der Windgeschwindigkeit m/s  Messnetz 3;"
        b"m/sec;Winddaten (Stundenmittel, maximale Windspitze 00:00-23:59 MEZ) generiert aus analogen "
        b"Registrierungen. Richtungsangaben in der 32-teiligen Windrose.;"
        b"arithm.Mittel aus mind. 21 Stundenwerten;;;eor;\r\n"
    ),
    "Metadaten_Geraete_Lufttemperatur_01975.txt": (
        b"Stations_ID;Stationsname;Geo. Laenge [Grad];Geo. Breite [Grad];Stationshoehe [m];"
        b"Geberhoehe ueber Grund [m];Von_Datum;Bis_Datum;Geraetetyp Name;Messverfahren;eor;\n"
        b"1975;Hamburg-Fuhlsb\xfcttel;10;53.63;12;2;19360101;19461031;Psychrometerthermometer (trocken);"
        b"Temperatur/Feuchtemessung, konv.;eor;\n"
    ),
    "Metadaten_Fehldaten_01975_19360101_20251231.txt": (
        b"Stations_ID;Stations_Name;Parameter;Von_Datum;Bis_Datum;Gesamt_Fehlwerte;Beschreibung;eor;\n"
        b"1975;Hamburg-Fuhlsb\xfcttel;TMK;01.01.1936;18.04.2026;1;Gesamt_Messzeitraum;eor;\n"
        b"Stations_ID;Stations_Name;Parameter;Von_Datum;Bis_Datum;Anzahl_Fehlwerte;Beschreibung;eor;\n"
        b"1975;Hamburg-Fuhlsb\xfcttel;TMK;09.01.2026;09.01.2026;1;;eor;\n"
        b"generiert: 17.06.2026 --  Deutscher Wetterdienst  --\n"
    ),
}


def _station_01975_zip() -> io.BytesIO:
    """Zip the bytes of `_STATION_01975_METADATA` as they are."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        for name, content in _STATION_01975_METADATA.items():
            zf.writestr(name, content)
    buffer.seek(0)
    return buffer


def test_dwd_obs_history_reads_every_file_of_a_station_with_an_umlaut() -> None:
    """Test each history reader decodes its file as latin-1, as DWD writes it: Hamburg-Fuhlsbüttel (GH-4021).

    `read_name_history` opened its file in text mode, so the first `ü` raised a `UnicodeDecodeError` and the whole
    history of the station failed, while the stations without an umlaut (Kiel-Holtenau) worked; the readers of the
    other files (GH-2214 fixed the missing-data one) read bytes and decode them.
    """
    zfs = ZipFileSystem(_station_01975_zip())
    name = DwdObservationHistory.read_name_history(zfs)
    missing_data = DwdObservationHistory.read_missing_data_history(zfs, Resolution.DAILY)
    assert [(record.station_id, record.station_name) for record in name.station] == [("01975", "Hamburg-Fuhlsbüttel")]
    assert [(record.station_id, record.operator_name) for record in name.operator] == [
        ("01975", "Wetterdienst"),
        ("01975", "DWD"),
    ]
    sections = {
        "parameter": DwdObservationHistory.read_parameter_history(zfs),
        "device": DwdObservationHistory.read_device_history(zfs),
        "geography": DwdObservationHistory.read_geography_history(zfs),
        "missing_data.summary": missing_data.summary,
        "missing_data.periods": missing_data.periods,
    }
    assert {section: [record.station_name for record in records] for section, records in sections.items()} == {
        section: ["Hamburg-Fuhlsbüttel"] * (2 if section == "geography" else 1) for section in sections
    }


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_dwd_obs_history_reads_the_name_file_with_either_line_ending(newline: str) -> None:
    """Test the name file reads with LF and with CRLF, which DWD mixes within a file type (GH-4021).

    54 of 68 sampled `Metadaten_Parameter_*` files end their lines with CRLF; the name file is LF today.
    """
    content = _STATION_01975_METADATA["Metadaten_Stationsname_Betreibername_01975.txt"].replace(b"\n", newline.encode())
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr("Metadaten_Stationsname_Betreibername_01975.txt", content)
    buffer.seek(0)

    name = DwdObservationHistory.read_name_history(ZipFileSystem(buffer))

    assert [record.station_name for record in name.station] == ["Hamburg-Fuhlsbüttel"]
    assert [record.operator_name for record in name.operator] == ["Wetterdienst", "DWD"]


_FOOTER = "generiert: 17.06.2026 --  Deutscher Wetterdienst  --\n"

#: how the end of a metadata file may look: DWD's footer, no footer, and an empty line after either (GH-4034)
_ENDINGS = {
    "footer": _FOOTER,
    "no footer": "",
    "footer, empty line": _FOOTER + "\n",
    "no footer, empty line": "\n",
}


@pytest.mark.parametrize("ending", _ENDINGS.values(), ids=_ENDINGS.keys())
@pytest.mark.parametrize("first", ["station", "operator"])
def test_dwd_obs_history_name_file_keeps_its_last_row_with_or_without_footer(ending: str, first: str) -> None:
    """Test the last row is read whether or not the name file ends with the `generiert:` line (GH-4034).

    The reader cut the last line of the file unconditionally, which is the footer in every file DWD wrote so far, and
    the last row of one that has none.
    """
    station = "Stations_ID;Stationsname;Von_Datum;Bis_Datum\n  1975;Hamburg-Fuhlsb\xfcttel;19340801;\n"
    operator = (
        "Stations_ID;Betreibername;Von_Datum;Bis_Datum\n  1975;Wetterdienst;19340801;19521110\n  1975;DWD;19521111;\n"
    )
    # the second section is the one the old slice cut a row of
    text = station + "\n" + operator if first == "station" else operator + "\n" + station
    zfs = ZipFileSystem(_metadata_zip({"Metadaten_Stationsname_Betreibername_01975.txt": text + ending}))

    name = DwdObservationHistory.read_name_history(zfs)

    assert [record.station_name for record in name.station] == ["Hamburg-Fuhlsbüttel"]
    assert [record.operator_name for record in name.operator] == ["Wetterdienst", "DWD"]


@pytest.mark.parametrize("first", ["station", "operator"])
def test_dwd_obs_history_name_file_stops_at_the_footer(first: str) -> None:
    """Test the rows after the `generiert:` line are not read: the footer ends the file (GH-4034)."""
    station = "Stations_ID;Stationsname;Von_Datum;Bis_Datum\n  1975;Hamburg-Fuhlsb\xfcttel;19340801;\n"
    operator = (
        "Stations_ID;Betreibername;Von_Datum;Bis_Datum\n  1975;Wetterdienst;19340801;19521110\n  1975;DWD;19521111;\n"
    )
    text = station + "\n" + operator if first == "station" else operator + "\n" + station
    after_footer = "  1975;Nachzuegler;19600101;\n"
    zfs = ZipFileSystem(
        _metadata_zip({"Metadaten_Stationsname_Betreibername_01975.txt": text + _FOOTER + after_footer})
    )

    name = DwdObservationHistory.read_name_history(zfs)

    assert [record.station_name for record in name.station] == ["Hamburg-Fuhlsbüttel"]
    assert [record.operator_name for record in name.operator] == ["Wetterdienst", "DWD"]


# `read_missing_data_history` strips the text before it splits it into lines, so an empty line at the end never
# reaches the helper: only the footer and its absence are cases there
@pytest.mark.parametrize("ending", [_FOOTER, ""], ids=["footer", "no footer"])
def test_dwd_obs_history_missing_data_file_keeps_its_last_row_with_or_without_footer(ending: str) -> None:
    """Test the last period row is read whether or not the missing-data file ends with `generiert:` (GH-4034)."""
    text = (
        "Stations_ID;Stations_Name;Parameter;Von_Datum;Bis_Datum;Gesamt_Fehlwerte;Beschreibung;eor;\n"
        "1048;Dresden-Klotzsche;TMK;01.01.1934;18.04.2026;5689;Gesamt_Messzeitraum;eor;\n"
        "Stations_ID;Stations_Name;Parameter;Von_Datum;Bis_Datum;Anzahl_Fehlwerte;Beschreibung;eor;\n"
        "1048;Dresden-Klotzsche;SHK_TAG;09.01.2024;10.01.2024;2;;eor;\n"
        "1048;Dresden-Klotzsche;TMK;01.03.1945;03.03.1945;3;;eor;\n"
    )
    zfs = ZipFileSystem(_metadata_zip({"Metadaten_Fehldaten_01048_19340101_20251231.txt": text + ending}))

    missing_data = DwdObservationHistory.read_missing_data_history(zfs, Resolution.DAILY)

    assert [record.missing_count for record in missing_data.summary] == [5689]
    assert [record.missing_count for record in missing_data.periods] == [2, 3]


def test_dwd_obs_history_other_readers_keep_their_last_row_without_footer() -> None:
    """Test the parameter, device and geography readers keep the last row of a file with no `generiert:` line.

    The parameter and device readers skip the footer by its text; the geography reader takes every line with enough
    fields, and its live files have no footer. None of them cuts the last line (GH-4034).
    """
    files = {
        name: "".join(
            line for line in text.splitlines(keepends=True) if not line.startswith(("generiert:", "Legende:"))
        )
        for name, text in _STATION_01048_METADATA.items()
        if name.startswith(("Metadaten_Parameter", "Metadaten_Geraete", "Metadaten_Geographie"))
    }
    # the data row is the last line of each file now, so a reader that cut a line would lose it
    assert all(text.rstrip("\n").splitlines()[-1].startswith(("1048;", "  1048;")) for text in files.values())
    zfs = ZipFileSystem(_metadata_zip(files))

    assert [record.parameter for record in DwdObservationHistory.read_parameter_history(zfs)] == ["VPM"]
    assert len(DwdObservationHistory.read_device_history(zfs)) == 1
    assert len(DwdObservationHistory.read_geography_history(zfs)) == 1


def test_dwd_obs_history_records_give_their_validity() -> None:
    """Test every history record gives the span it held for as `valid_from` and `valid_to` (GH-2440).

    These are the names `/api/history`, the MCP `history` tool and the CLI `history` command dump each
    record with. A name or operator still in use has no `valid_to`, and neither has the station's
    current position, whose end the geography file leaves blank too (GH-2474).
    """
    zfs = ZipFileSystem(_metadata_zip(_STATION_01048_METADATA))
    name = DwdObservationHistory.read_name_history(zfs)
    missing_data = DwdObservationHistory.read_missing_data_history(zfs, Resolution.DAILY)
    sections = {
        "name.station": name.station,
        "name.operator": name.operator,
        "parameter": DwdObservationHistory.read_parameter_history(zfs),
        "device": DwdObservationHistory.read_device_history(zfs),
        "geography": DwdObservationHistory.read_geography_history(zfs),
        "missing_data.summary": missing_data.summary,
        "missing_data.periods": missing_data.periods,
    }

    def utc(year: int, month: int, day: int) -> dt.datetime:
        return dt.datetime(year, month, day, tzinfo=ZoneInfo("UTC"))

    assert {
        section: [record.model_dump(include={"valid_from", "valid_to"}) for record in records]
        for section, records in sections.items()
    } == {
        "name.station": [{"valid_from": utc(1935, 7, 11), "valid_to": None}],
        "name.operator": [{"valid_from": utc(1991, 1, 1), "valid_to": None}],
        "parameter": [{"valid_from": utc(2001, 4, 1), "valid_to": utc(2026, 4, 18)}],
        "device": [{"valid_from": utc(2019, 8, 14), "valid_to": utc(2026, 4, 19)}],
        "geography": [{"valid_from": utc(2019, 8, 14), "valid_to": None}],
        "missing_data.summary": [{"valid_from": utc(1934, 1, 1), "valid_to": utc(2026, 4, 18)}],
        "missing_data.periods": [{"valid_from": utc(2024, 1, 9), "valid_to": utc(2024, 1, 10)}],
    }


def _history_of(
    monkeypatch: pytest.MonkeyPatch, index: "pl.LazyFrame | type[Exception]", station_ids: list[str]
) -> tuple[list[object], list[dict]]:
    """Walk the history of the stations of one dataset whose file listing is `index`, or whose listing raises it."""
    from wetterdienst.util.response_warnings import begin_response, recorded_warnings  # noqa: PLC0415

    def listing(**_: object) -> pl.LazyFrame:
        if isinstance(index, type):
            msg = "url https://opendata.dwd.de/ does not have a list of files"
            raise index(msg)
        return index

    monkeypatch.setattr(api, "create_file_index_for_climate_observations", listing)
    monkeypatch.setattr(
        api,
        "download_file",
        lambda url, **_: File(
            url=url,
            content=_metadata_zip({k: v for k, v in _STATION_01048_METADATA.items() if "Stationsname" in k}),
            status=200,
        ),
    )
    count = len(station_ids)
    df = pl.DataFrame(
        {"station_id": station_ids, "resolution": ["daily"] * count, "dataset": ["climate_summary"] * count}
    )
    stations = SimpleNamespace(
        df=df, warnings=[], request=SimpleNamespace(settings=Settings(), metadata=DwdObservationMetadata)
    )
    begin_response()
    histories = list(DwdObservationHistory(cast("StationsResult", stations)).query())
    return histories, list(recorded_warnings())


def test_dwd_obs_history_tells_a_listing_that_came_back_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    """A directory listed as empty or missing is a partial answer, which `file-skipped` says (GH-3814).

    It was a log line at INFO and a complete-looking answer, which the REST API kept for an hour. One warning for the
    dataset, naming the stations whose history it left out.
    """
    histories, warnings = _history_of(monkeypatch, FileNotFoundError, ["01048", "01050"])

    assert histories == []
    assert [warning["code"] for warning in warnings] == ["file-skipped"]
    assert warnings[0]["stations"] == ["01048", "01050"]
    assert "the directory `climate/daily/kl/historical/` came back empty" in warnings[0]["message"]
    assert "partial" in warnings[0]["message"]


def test_dwd_obs_history_lists_the_first_ten_stations_of_an_empty_listing(monkeypatch: pytest.MonkeyPatch) -> None:
    """As the warning of the values does: the first ten, and how many there were."""
    stations = [f"{i:05d}" for i in range(1, 14)]

    _, warnings = _history_of(monkeypatch, FileNotFoundError, stations)

    assert warnings[0]["stations"] == stations[:10]
    assert "13 stations, the first 10 of them 00001, 00002" in warnings[0]["message"]


def test_dwd_obs_history_of_a_station_that_has_no_file_in_a_listing_that_is_there_is_no_warning(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The source's answer: the directory is listed, and this station is not in it (only a `recent` file)."""
    other = pl.LazyFrame({"station_id": ["09999"], "url": ["https://opendata.dwd.de/tageswerte_KL_09999_hist.zip"]})

    histories, warnings = _history_of(monkeypatch, other, ["01048"])

    assert histories == []
    assert warnings == []


def test_dwd_obs_history_of_a_listing_that_is_there_is_no_warning(monkeypatch: pytest.MonkeyPatch) -> None:
    """A whole answer carries none, and the history is read as it was."""
    index = pl.LazyFrame({"station_id": ["01048"], "url": ["https://opendata.dwd.de/tageswerte_KL_01048_hist.zip"]})

    histories, warnings = _history_of(monkeypatch, index, ["01048"])

    assert len(histories) == 1
    assert warnings == []


def test_dwd_obs_history_warns_for_each_dataset_whose_listing_failed(monkeypatch: pytest.MonkeyPatch) -> None:
    """A warning for each dataset whose listing failed, with the stations that asked for it."""
    from wetterdienst.util.response_warnings import begin_response, recorded_warnings  # noqa: PLC0415

    def listing(**_: object) -> pl.LazyFrame:
        msg = "empty"
        raise FileNotFoundError(msg)

    monkeypatch.setattr(api, "create_file_index_for_climate_observations", listing)
    df = pl.DataFrame(
        {
            "station_id": ["01048", "01048", "01050"],
            "resolution": ["daily", "hourly", "daily"],
            "dataset": ["climate_summary", "temperature_air", "climate_summary"],
        }
    )
    stations = SimpleNamespace(
        df=df, warnings=[], request=SimpleNamespace(settings=Settings(), metadata=DwdObservationMetadata)
    )
    begin_response()

    assert list(DwdObservationHistory(cast("StationsResult", stations)).query()) == []

    told = {warning["message"].split(" came back")[0]: warning["stations"] for warning in recorded_warnings()}
    assert told == {
        "The listing of the directory `climate/daily/kl/historical/`": ["01048", "01050"],
        "The listing of the directory `climate/hourly/air_temperature/historical/`": ["01048"],
    }


@pytest.mark.parametrize(
    ("resolution", "dataset", "directory"),
    [
        pytest.param("daily", "climate_summary", "climate/daily/kl/historical/", id="historical"),
        # no period directories: the listing is of the dataset itself
        pytest.param("hourly", "solar", "climate/hourly/solar/", id="solar"),
        pytest.param("daily", "solar", "climate/daily/solar/", id="solar-daily"),
        # an urban dataset without a historical directory lists `recent`, with one it lists `historical`
        pytest.param(
            "hourly", "urban_temperature_air", "climate_urban/hourly/air_temperature/recent/", id="urban-hourly"
        ),
        pytest.param(
            "10_minutes", "urban_temperature_air", "climate_urban/10_minutes/air_temperature/historical/", id="urban-10"
        ),
        # 1, 5 and 10 minutes that are not urban: the `meta_data` directory
        pytest.param("10_minutes", "temperature_air", "climate/10_minutes/air_temperature/meta_data/", id="meta-10"),
        pytest.param("1_minute", "precipitation", "climate/1_minute/precipitation/meta_data/", id="meta-1"),
    ],
)
def test_dwd_obs_history_names_the_directory_that_was_listed(
    monkeypatch: pytest.MonkeyPatch, resolution: str, dataset: str, directory: str
) -> None:
    """The warning names the directory the dataset lists, which is not always `historical` or `meta_data` (#3816)."""
    from wetterdienst.util.response_warnings import begin_response, recorded_warnings  # noqa: PLC0415

    def listing(*_: object, **__: object) -> pl.LazyFrame:
        msg = "empty"
        raise FileNotFoundError(msg)

    monkeypatch.setattr(api, "create_file_index_for_climate_observations", listing)
    monkeypatch.setattr(api, "_create_file_index_for_1minute_or_5minute_historical_precipitation_metadata", listing)
    df = pl.DataFrame({"station_id": ["01048"], "resolution": [resolution], "dataset": [dataset]})
    stations = SimpleNamespace(
        df=df, warnings=[], request=SimpleNamespace(settings=Settings(), metadata=DwdObservationMetadata)
    )
    begin_response()

    assert list(DwdObservationHistory(cast("StationsResult", stations)).query()) == []

    (warning,) = recorded_warnings()
    assert warning["stations"] == ["01048"]
    assert f"The listing of the directory `{directory}` came back empty or missing" in warning["message"]
