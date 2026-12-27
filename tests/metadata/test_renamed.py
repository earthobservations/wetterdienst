# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tests for the names renamed on the way to 1.0."""

import re

import pytest
from pydantic import ValidationError

from tests.test_api import ALL_METADATA
from wetterdienst import Options
from wetterdienst.exceptions import InvalidParameterError
from wetterdienst.metadata.parameter_table import PARAMETER_TABLE, PARAMETERS
from wetterdienst.metadata.renamed import RENAMED_PARAMETERS, RENAMED_PARAMETERS_IN_DATASET, RENAMED_RESOLUTIONS
from wetterdienst.metadata.resolution import Resolution
from wetterdienst.model.metadata import DatasetModel, MetadataModel, _find, _not_found, _spot_name, parse_parameters
from wetterdienst.provider.aemet.observation import AemetObservationMetadata
from wetterdienst.provider.chmi.observation import ChmiObservationMetadata
from wetterdienst.provider.dwd.derived.metadata import DwdDerivedMetadata
from wetterdienst.provider.dwd.dmo.metadata import DwdDmoMetadata
from wetterdienst.provider.dwd.mosmix.metadata import DwdMosmixMetadata
from wetterdienst.provider.dwd.observation.metadata import DwdObservationMetadata
from wetterdienst.provider.dwd.poi.metadata import DwdPoiMetadata
from wetterdienst.provider.dwd.road import DwdRoadMetadata
from wetterdienst.provider.dwd.swsmos.metadata import DwdSwsmosMetadata
from wetterdienst.provider.eccc.observation import EcccObservationMetadata
from wetterdienst.provider.fmi.observation import FmiObservationMetadata
from wetterdienst.provider.geosphere.observation import GeosphereObservationMetadata
from wetterdienst.provider.imgw.meteorology import ImgwMeteorologyMetadata
from wetterdienst.provider.ipma.observation import IpmaObservationMetadata
from wetterdienst.provider.knmi.observation import KnmiObservationMetadata
from wetterdienst.provider.lhmt.observation import LhmtObservationMetadata
from wetterdienst.provider.meteofrance.observation import MeteoFranceObservationMetadata
from wetterdienst.provider.meteofrance.synop import MeteoFranceSynopMetadata
from wetterdienst.provider.meteoswiss.observation import MeteoswissObservationMetadata
from wetterdienst.provider.metno.frost.api import MetnoFrostMetadata
from wetterdienst.provider.metoffice.observation import MetOfficeObservationMetadata
from wetterdienst.provider.noaa.ghcn import NoaaGhcnMetadata
from wetterdienst.provider.nws.observation import NwsObservationMetadata
from wetterdienst.provider.rmi.observation import RmiObservationMetadata


def test_renamed_parameters_point_from_a_retired_name_to_a_canonical_one() -> None:
    """Every rename leads from a name the table no longer has to one it does.

    An old name back in the table would be answered by the table rather than by the rename, and a
    new name missing from it would send the caller to a parameter that does not exist.
    """
    names = {parameter.name for parameter in PARAMETER_TABLE}
    assert sorted(old for old in RENAMED_PARAMETERS if old in names) == []
    assert sorted(new for new in RENAMED_PARAMETERS.values() if new not in names) == []


@pytest.mark.parametrize("metadata", [DwdDmoMetadata, DwdMosmixMetadata], ids=["dmo", "mosmix"])
def test_dwd_low_cloud_cover_is_named_for_2km(metadata: MetadataModel, caplog: pytest.LogCaptureFixture) -> None:
    """DWD's `nl` is low cloud below 2 km, and is named and described so (GH-1977).

    It was `cloud_cover_below_1000ft`, a height off by a factor of 6.5, and that name now answers
    with the one to use instead.
    """
    low_cloud = [
        parameter
        for resolution in metadata
        for dataset in resolution
        for parameter in dataset
        if parameter.name_original == "nl"
    ]
    assert low_cloud
    assert {parameter.name for parameter in low_cloud} == {"cloud_cover_below_2km"}
    assert PARAMETERS["cloud_cover_below_2km"].description == "Fraction of the sky covered by cloud below 2 km."

    dataset = low_cloud[0].dataset
    old = f"{dataset.resolution.name}/{dataset.name}/cloud_cover_below_1000ft"
    assert parse_parameters(old, metadata, on_unknown="warn") == []
    assert "It was renamed to 'cloud_cover_below_2km'." in caplog.text


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("radiation_global_last_3h", "radiation_short_wave_net_last_3h"),
        ("radiation_sky_long_wave_last_3h", "radiation_long_wave_net_last_3h"),
    ],
)
def test_a_name_no_dataset_declares_any_more_is_refused_with_its_successor(
    old: str, new: str, caplog: pytest.LogCaptureFixture
) -> None:
    """DMO's 3-hour balances were read as global and sky radiation; the old names answer with the new (GH-2614).

    No dataset declares either old name, so neither is in the table: the answer comes from `RENAMED_PARAMETERS`, which
    needs no table entry to name the successor.
    """
    assert old not in PARAMETERS
    assert RENAMED_PARAMETERS[old] == new
    assert parse_parameters(f"hourly/icon/{old}", DwdDmoMetadata, on_unknown="warn") == []
    assert f"It was renamed to '{new}'." in caplog.text


@pytest.mark.parametrize(
    ("metadata", "request_"),
    [
        (DwdMosmixMetadata, "hourly/large/cloud_base_convective"),
        (DwdObservationMetadata, "10_minutes/urban_temperature_air/temperature_radiant_mean_2m"),
        (DwdObservationMetadata, "daily/kl/quality_temperature_air_mean_2m"),
    ],
    ids=lambda value: value.rsplit("/", 1)[-1] if isinstance(value, str) else "",
)
def test_a_name_removed_from_the_table_without_a_successor_is_an_unknown_parameter(
    metadata: MetadataModel, request_: str
) -> None:
    """A name that left the table with nothing to take its place is refused as a name that never existed (GH-2614)."""
    removed = request_.rsplit("/", 1)[-1]
    assert removed not in PARAMETERS
    assert removed not in RENAMED_PARAMETERS
    with pytest.raises(InvalidParameterError, match="not found") as error:
        parse_parameters(request_, metadata, on_unknown="raise")
    assert "was renamed" not in str(error.value)


GRAUPEL_COLUMNS = {
    ("daily", "weather_phenomena"): "graupel",
    ("daily", "weather_phenomena_more"): "rr_graupel",
    ("monthly", "weather_phenomena"): "mo_graupel",
    ("annual", "weather_phenomena"): "ja_graupel",
}


@pytest.mark.parametrize(
    ("resolution", "dataset", "original"),
    [(*key, original) for key, original in GRAUPEL_COLUMNS.items()],
    ids=[f"{resolution}/{dataset}" for resolution, dataset in GRAUPEL_COLUMNS],
)
def test_dwd_graupel_is_not_named_sleet(
    resolution: str, dataset: str, original: str, caplog: pytest.LogCaptureFixture
) -> None:
    """DWD's graupel columns are graupel, not sleet, and the sleet name answers with the one to use (GH-2696).

    `count_weather_type_sleet` stood for them, so that a caller asking for sleet days got days with
    graupel, while DWD publishes no sleet phenomenon in these datasets.
    """
    dataset_model = DwdObservationMetadata[resolution][dataset]
    graupel = [parameter for parameter in dataset_model if parameter.name_original == original]
    assert [parameter.name for parameter in graupel] == ["count_weather_type_graupel"]
    assert "count_weather_type_sleet" not in {parameter.name for parameter in dataset_model}

    assert (
        parse_parameters(f"{resolution}/{dataset}/count_weather_type_sleet", DwdObservationMetadata, on_unknown="warn")
        == []
    )
    assert "It was renamed to 'count_weather_type_graupel'." in caplog.text


def test_sleet_as_a_station_distance_key_names_graupel() -> None:
    """The retired sleet name in `geo_station_distance` is refused with the name to use (GH-2696)."""
    with pytest.raises(ValidationError, match=r"'count_weather_type_sleet' is now 'count_weather_type_graupel'"):
        Options(geo_station_distance={"count_weather_type_sleet": 10.0})


def test_a_name_renamed_in_one_dataset_is_still_a_station_distance_key() -> None:
    """`wind_speed` is a canonical parameter of the datasets that keep it, so as a key it is no error (GH-3008).

    Only a name that is no canonical parameter at all is refused with its successor;
    `docs/usage/interpolation/method.md` says that the new name is the key for the renamed parameter.
    """
    assert Options(geo_station_distance={"wind_speed": 30.0}).geo_station_distance["wind_speed"] == 30.0
    assert (
        Options(geo_station_distance={"wind_speed_mean_last_10min": 30.0}).geo_station_distance[
            "wind_speed_mean_last_10min"
        ]
        == 30.0
    )


def _find_dataset(metadata_name: str, resolution: str, dataset: str) -> DatasetModel:
    """Find the dataset a rename is declared for, by the metadata declaration's name."""
    metadata = next(metadata for metadata in ALL_METADATA if metadata.name == metadata_name)
    return metadata[resolution][dataset]


#: names that no dataset of any provider declares any more and so are no entry of the table (GH-2614); the rename in
#: their datasets stays in `RENAMED_PARAMETERS_IN_DATASET`, because the baseline of a release records it and
#: `tests/baselines/parameters.py` reports a released rename entry that is gone
LEFT_THE_TABLE = {
    # GH-3134: only DWD POI kept the plain names, and it states the mean of the hour
    "radiation_global_intensity",
    "radiation_sky_short_wave_diffuse_intensity",
    "evapotranspiration_potential_grass_fao_last_24h",
    "evapotranspiration_potential_grass_haude_last_24h",
    "groundwater_level_max",
    "groundwater_level_min",
    "soil_moisture_winter_wheat_loamy_silt_00cm_60cm",
    "soil_moisture_winter_wheat_sand_00cm_60cm",
}

_RENAMES_IN_DATASET = [
    (metadata_name, resolution, dataset, old, new)
    for metadata_name, datasets in RENAMED_PARAMETERS_IN_DATASET.items()
    for (resolution, dataset), renames in datasets.items()
    for old, new in renames.items()
]


@pytest.mark.parametrize(
    ("metadata_name", "resolution", "dataset", "old", "new"),
    _RENAMES_IN_DATASET,
    ids=[f"{metadata}/{resolution}/{dataset}/{old}" for metadata, resolution, dataset, old, _ in _RENAMES_IN_DATASET],
)
def test_a_rename_in_a_dataset_leads_from_a_name_it_lacks_to_one_it_has(
    metadata_name: str, resolution: str, dataset: str, old: str, new: str
) -> None:
    """A rename in one dataset names a canonical parameter the dataset does not answer to, and one it holds.

    An old name that the dataset still answers to (as a canonical or as the source's own name)
    would never reach the hint, a new one it does not have would send the caller to a parameter
    that is not there, and an old name that is no canonical name at all is a misspelling that no
    caller wrote.
    """
    dataset_model = _find_dataset(metadata_name, resolution, dataset)
    assert old in PARAMETERS or old in LEFT_THE_TABLE
    assert new in PARAMETERS
    assert _find(dataset_model.parameters, old) is None
    assert _find(dataset_model.parameters, new) is not None
    # one that holds in every dataset belongs in RENAMED_PARAMETERS
    assert old not in RENAMED_PARAMETERS


def test_a_rename_in_a_dataset_is_declared_for_a_dataset_of_the_provider() -> None:
    """The keys name a metadata declaration, a resolution and a dataset that exist."""
    names = {metadata.name for metadata in ALL_METADATA}
    assert sorted(set(RENAMED_PARAMETERS_IN_DATASET) - names) == []
    for metadata_name, datasets in RENAMED_PARAMETERS_IN_DATASET.items():
        for resolution, dataset in datasets:
            # raises a KeyError naming what is missing
            _find_dataset(metadata_name, resolution, dataset)


@pytest.mark.parametrize(
    ("metadata", "value", "message"),
    [
        # GH-2644: the old name stays valid elsewhere (NOAA's multiday maximum, the 12 h maximum of DWD's
        # other datasets), so the answer is the rename in this dataset and not the closest spelling, which
        # was `temperature_air_max_2m_mean` (the mean of the daily maxima: 10.4 for 15.7)
        (
            AemetObservationMetadata,
            "monthly/data/temperature_air_max_2m_multiday",
            "It was renamed to 'temperature_air_max_2m' in this dataset.",
        ),
        (
            AemetObservationMetadata,
            "annual/data/temperature_air_min_2m_multiday",
            "It was renamed to 'temperature_air_min_2m' in this dataset.",
        ),
        (
            DwdMosmixMetadata,
            "hourly/large/temperature_air_max_2m",
            "It was renamed to 'temperature_air_max_2m_last_12h' in this dataset.",
        ),
        (
            DwdDmoMetadata,
            "hourly/icon_eu/temperature_air_min_2m",
            "It was renamed to 'temperature_air_min_2m_last_12h' in this dataset.",
        ),
        (
            ChmiObservationMetadata,
            "monthly/data/temperature_air_max_2m",
            "It was renamed to 'temperature_air_max_2m_mean' in this dataset.",
        ),
        (
            KnmiObservationMetadata,
            "hourly/data/wind_direction",
            "It was renamed to 'wind_direction_mean_last_10min' in this dataset.",
        ),
        # GH-2836: the 10-minute gust of four providers, whose plain `wind_gust_max` is the interval's
        (
            FmiObservationMetadata,
            "hourly/data/wind_gust_max",
            "It was renamed to 'wind_gust_max_last_10min' in this dataset.",
        ),
        (
            MeteoFranceSynopMetadata,
            "subdaily/data/wind_gust_max",
            "It was renamed to 'wind_gust_max_last_10min' in this dataset.",
        ),
        (
            MetOfficeObservationMetadata,
            "hourly/weather/wind_gust_max",
            "It was renamed to 'wind_gust_max_last_10min' in this dataset.",
        ),
        (
            NwsObservationMetadata,
            "hourly/data/wind_gust_max",
            "It was renamed to 'wind_gust_max_last_10min' in this dataset.",
        ),
        # GH-2837: the ASOS's 2-minute averages
        (
            NwsObservationMetadata,
            "hourly/data/wind_speed",
            "It was renamed to 'wind_speed_mean_last_2min' in this dataset.",
        ),
        (
            NwsObservationMetadata,
            "hourly/data/wind_direction",
            "It was renamed to 'wind_direction_mean_last_2min' in this dataset.",
        ),
        # GH-2840, GH-2842: the altimeter setting and the reduced pressure of MOSMIX and DMO
        (
            NwsObservationMetadata,
            "hourly/data/pressure_air_site",
            "It was renamed to 'pressure_air_site_reduced' in this dataset.",
        ),
        (
            DwdMosmixMetadata,
            "hourly/small/pressure_air_site_reduced",
            "It was renamed to 'pressure_air_sea_level' in this dataset.",
        ),
        (
            DwdDmoMetadata,
            "hourly/icon/pressure_air_site_reduced",
            "It was renamed to 'pressure_air_sea_level' in this dataset.",
        ),
        # GH-2843, GH-2844: names no dataset has any more
        (
            DwdMosmixMetadata,
            "hourly/large/probability_radiation_global_last_1h",
            "It was renamed to 'radiation_global_relative_last_1h'.",
        ),
        (DwdPoiMetadata, "hourly/data/weather_last_3h", "It was renamed to 'weather_past'."),
        (DwdPoiMetadata, "hourly/data/weather_secondary_last_3h", "It was renamed to 'weather_secondary_past'."),
        # GH-3017: the count of the days behind the mean of the daily extremes, and its normal; names no dataset has
        (
            EcccObservationMetadata,
            "monthly/data/count_days_valid_temperature_air_mean_2m",
            "It was renamed to 'count_days_valid_temperature_air_mean_minmax_2m'.",
        ),
        (
            EcccObservationMetadata,
            "monthly/data/temperature_air_mean_2m_normal",
            "It was renamed to 'temperature_air_mean_minmax_2m_normal'.",
        ),
        # GH-2845, GH-2846, GH-2847
        (
            DwdSwsmosMetadata,
            "hourly/data/precipitation_amount_last_6h",
            "It was renamed to 'precipitation_amount_liquid_last_6h' in this dataset.",
        ),
        (
            RmiObservationMetadata,
            "10_minutes/data/temperature_air_mean_0_05m",
            "It was renamed to 'temperature_surface_mean' in this dataset.",
        ),
        (
            MeteoswissObservationMetadata,
            "daily/data/evapotranspiration_potential_grass_fao_last_24h",
            "It was renamed to 'evapotranspiration_potential_grass_fao' in this dataset.",
        ),
        (
            DwdDerivedMetadata,
            "daily/soil/evapotranspiration_potential_grass_haude_last_24h",
            "It was renamed to 'evapotranspiration_potential_grass_haude' in this dataset.",
        ),
        # GH-2839: the mean of the daily extremes, (max + min) / 2, is no mean of the day's readings
        (
            EcccObservationMetadata,
            "daily/data/temperature_air_mean_2m",
            "It was renamed to 'temperature_air_mean_minmax_2m' in this dataset.",
        ),
        (
            EcccObservationMetadata,
            "monthly/data/temperature_air_mean_2m",
            "It was renamed to 'temperature_air_mean_minmax_2m' in this dataset.",
        ),
        (
            GeosphereObservationMetadata,
            "daily/data/temperature_air_mean_2m",
            "It was renamed to 'temperature_air_mean_minmax_2m' in this dataset.",
        ),
        # GH-2841: the METAR's precipitation group, a running total, no amount of the hour; `precipitation_amount`
        # stays valid in the daily dataset of GHCN and everywhere else
        (
            NoaaGhcnMetadata,
            "hourly/data/precipitation_amount",
            "It was renamed to 'precipitation_amount_since_last_routine_report' in this dataset.",
        ),
        (
            NwsObservationMetadata,
            "hourly/data/precipitation_amount",
            "It was renamed to 'precipitation_amount_since_last_routine_report' in this dataset.",
        ),
        # GH-2614: the road sensors stand at 4 to 5 m and the humidity states no mean; IPMA's two are hourly means
        (
            DwdRoadMetadata,
            "15_minutes/data/temperature_air_2m",
            "It was renamed to 'temperature_air' in this dataset.",
        ),
        (
            DwdRoadMetadata,
            "15_minutes/data/temperature_dew_point_2m",
            "It was renamed to 'temperature_dew_point' in this dataset.",
        ),
        (
            DwdRoadMetadata,
            "15_minutes/data/humidity_relative_mean",
            "It was renamed to 'humidity_relative' in this dataset.",
        ),
        (
            IpmaObservationMetadata,
            "hourly/data/humidity_relative",
            "It was renamed to 'humidity_relative_mean' in this dataset.",
        ),
        (
            IpmaObservationMetadata,
            "hourly/data/pressure_air_sea_level",
            "It was renamed to 'pressure_air_sea_level_mean' in this dataset.",
        ),
        # GH-3263, GH-3264: SWSMOS states no height and has its own road condition codes, DWD's derived sheets say
        # winter cereals, and CHMI's `Fmax` is the maximum speed
        *[
            (DwdSwsmosMetadata, f"hourly/data/{old}", f"It was renamed to '{new}' in this dataset.")
            for old, new in (
                ("temperature_air_2m", "temperature_air"),
                ("temperature_air_mean_2m", "temperature_air"),
                ("temperature_dew_point_2m", "temperature_dew_point"),
                ("temperature_dew_point_mean_2m", "temperature_dew_point"),
                ("road_surface_condition", "road_surface_condition_forecast"),
            )
        ],
        (
            DwdDerivedMetadata,
            "daily/soil/soil_moisture_winter_wheat_sand_00cm_60cm",
            "It was renamed to 'soil_moisture_winter_cereals_sand_00cm_60cm' in this dataset.",
        ),
        (
            DwdDerivedMetadata,
            "monthly/soil/soil_moisture_winter_wheat_loamy_silt_00cm_60cm",
            "It was renamed to 'soil_moisture_mean_winter_cereals_loamy_silt_00cm_60cm' in this dataset.",
        ),
        # GH-3276: the misspellings of before 0.139.0 are renamed to the daily name, which the monthly dataset has
        # as a mean: the answer follows both renames and is no guess at a near spelling
        *[
            (DwdDerivedMetadata, f"monthly/soil/{old}", f"It was renamed to '{new}'.")
            for old, new in (
                ("soil_moisture_gras_sand_00cm_60cm", "soil_moisture_mean_grass_sand_00cm_60cm"),
                ("soil_moisture_gras_loamysilt_10cm_20cm", "soil_moisture_mean_grass_loamy_silt_10cm_20cm"),
                ("soil_moisture_corn_loamysilt_00cm_60cm", "soil_moisture_mean_corn_loamy_silt_00cm_60cm"),
                ("soil_moisture_winterwheat_sand_00cm_60cm", "soil_moisture_mean_winter_cereals_sand_00cm_60cm"),
                (
                    "soil_moisture_winterwheat_loamysilt_00cm_60cm",
                    "soil_moisture_mean_winter_cereals_loamy_silt_00cm_60cm",
                ),
            )
        ],
        # the daily name of winter cereals, which the monthly dataset has as a mean
        (
            DwdDerivedMetadata,
            "monthly/soil/soil_moisture_winter_cereals_sand_00cm_60cm",
            "It was renamed to 'soil_moisture_mean_winter_cereals_sand_00cm_60cm' in this dataset.",
        ),
        (
            DwdDerivedMetadata,
            "monthly/soil/soil_moisture_mean_winter_wheat_sand_00cm_60cm",
            "It was renamed to 'soil_moisture_mean_winter_cereals_sand_00cm_60cm'.",
        ),
        (
            DwdDerivedMetadata,
            "daily/soil/evaporation_amount_winter_wheat_loamy_silt",
            "It was renamed to 'evaporation_amount_winter_cereals_loamy_silt'.",
        ),
        (
            DwdDerivedMetadata,
            "monthly/soil/evaporation_amount_winter_wheat_sand",
            "It was renamed to 'evaporation_amount_winter_cereals_sand'.",
        ),
        (
            ChmiObservationMetadata,
            "daily/data/wind_speed_max",
            "It was renamed to 'wind_gust_max' in this dataset.",
        ),
        # GH-2614: Geosphere's nine means that kept the plain name of a reading
        (
            GeosphereObservationMetadata,
            "10_minutes/data/radiation_global_intensity",
            "It was renamed to 'radiation_global_intensity_mean' in this dataset.",
        ),
        (
            GeosphereObservationMetadata,
            "10_minutes/data/radiation_sky_short_wave_diffuse_intensity",
            "It was renamed to 'radiation_sky_short_wave_diffuse_intensity_mean' in this dataset.",
        ),
        (
            GeosphereObservationMetadata,
            "10_minutes/data/snow_depth",
            "It was renamed to 'snow_depth_mean' in this dataset.",
        ),
        (
            GeosphereObservationMetadata,
            "10_minutes/data/wind_direction",
            "It was renamed to 'wind_direction_mean' in this dataset.",
        ),
        (
            GeosphereObservationMetadata,
            "10_minutes/data/wind_speed",
            "It was renamed to 'wind_speed_mean' in this dataset.",
        ),
        (
            GeosphereObservationMetadata,
            "hourly/data/radiation_global_intensity",
            "It was renamed to 'radiation_global_intensity_mean' in this dataset.",
        ),
        (
            GeosphereObservationMetadata,
            "hourly/data/wind_direction",
            "It was renamed to 'wind_direction_mean' in this dataset.",
        ),
        (
            GeosphereObservationMetadata,
            "hourly/data/wind_speed",
            "It was renamed to 'wind_speed_mean' in this dataset.",
        ),
        (
            GeosphereObservationMetadata,
            "monthly/data/pressure_air_site",
            "It was renamed to 'pressure_air_site_mean' in this dataset.",
        ),
        # GH-2673: a `_mean_` temperature that moved to the spot name, which difflib took for another
        # quantity: the minimum, the 20 cm soil and the 10 cm grass temperature
        (
            GeosphereObservationMetadata,
            "10_minutes/data/temperature_air_mean_2m",
            "It is named 'temperature_air_2m' here, a reading at one moment, not a mean.",
        ),
        (
            GeosphereObservationMetadata,
            "hourly/data/temperature_soil_mean_2m",
            "It is named 'temperature_soil_2m' here, a reading at one moment, not a mean.",
        ),
        (
            KnmiObservationMetadata,
            "10_minutes/data/temperature_air_mean_2m",
            "It is named 'temperature_air_2m' here, a reading at one moment, not a mean.",
        ),
        (
            DwdObservationMetadata,
            "hourly/temperature_air/temperature_air_mean_2m",
            "It is named 'temperature_air_2m' here, a reading at one moment, not a mean.",
        ),
        (
            DwdSwsmosMetadata,
            "hourly/data/temperature_surface_mean",
            "It is named 'temperature_surface' here, a reading at one moment, not a mean.",
        ),
        # a name the dataset never had and no rule maps keeps the closest spelling
        (
            DwdObservationMetadata,
            "daily/kl/temperature_air_mean_200",
            "Did you mean 'temperature_air_mean_2m'?",
        ),
    ],
)
def test_a_name_a_dataset_lacks_is_answered_with_the_name_it_has(
    metadata: MetadataModel, value: str, message: str, caplog: pytest.LogCaptureFixture
) -> None:
    """The warning for a parameter a dataset does not have names the one it has under another name."""
    assert parse_parameters(value, metadata, on_unknown="warn") == []
    assert message in caplog.text
    # not a guess besides the answer
    assert caplog.text.count("Did you mean") == int("Did you mean" in message)


@pytest.mark.parametrize(
    ("metadata", "value"),
    [
        # GH-2924: the closest spelling was the air temperature, which is no dew point
        (DwdObservationMetadata, "daily/kl/temperature_dew_point_mean_2m"),
        # only `hourly/large` holds the error, `temperature_air_2m` is the temperature
        (DwdMosmixMetadata, "hourly/small/error_absolute_temperature_air_mean_2m"),
        # `error_absolute_` is the error of a quantity, not the quantity: the wind speed is no wind gust
        (DwdMosmixMetadata, "hourly/large/error_absolute_wind_gust_max"),
        # GH-3009: the direction of the hour's gust is no direction of the mean wind (`wind_direction_mean_last_10min`),
        # which is all that is left of it since the hourly DXY is no longer served (GH-2836)
        (MeteoFranceObservationMetadata, "hourly/core/wind_direction_gust_max"),
    ],
)
def test_a_name_of_another_quantity_is_not_guessed_at(
    metadata: MetadataModel, value: str, caplog: pytest.LogCaptureFixture
) -> None:
    """A dataset without the quantity names none, and the list of what it has is the answer."""
    assert parse_parameters(value, metadata, on_unknown="warn") == []
    if value == "hourly/small/error_absolute_temperature_air_mean_2m":
        # the dataset has no error, and the one that has it is named whole (GH-4466)
        assert "Did you mean 'hourly/large/error_absolute_temperature_air_2m'?" in caplog.text
    else:
        assert "Did you mean" not in caplog.text
    assert re.search(r"(Available|Closest) parameters( \(source code in brackets\))?:", caplog.text)


@pytest.mark.parametrize(
    ("value", "guess"),
    [
        ("daily/kl/temperature_air_mean_200", "temperature_air_mean_2m"),
        # a misspelled token in the part that names the quantity is still a typo of it
        ("daily/kl/temperatur_air_mean_2m", "temperature_air_mean_2m"),
        ("daily/kl/wind_sped", "wind_speed_mean"),
        ("daily/kl/humidity_realtive", "humidity_relative_mean"),
        # the source's own name is a candidate too, and a code has no quantity to compare
        ("daily/kl/tmkk", "tmk"),
        ("daily/kl/rsx", "rsk"),
        # a missing underscore is a typo of the whole name
        ("daily/kl/windspeed", "wind_speed_mean"),
        ("daily/kl/wind_gustmax", "wind_gust_max"),
        # a misspelled gust is still a gust
        ("daily/kl/wind_gsut_max", "wind_gust_max"),
        ("daily/kl/temperatureair_mean_2m", "temperature_air_mean_2m"),
    ],
)
def test_a_typo_of_a_quantity_the_dataset_has_is_still_guessed_at(
    value: str, guess: str, caplog: pytest.LogCaptureFixture
) -> None:
    """The guess is kept where it is the same quantity spelled differently."""
    assert parse_parameters(value, DwdObservationMetadata, on_unknown="warn") == []
    assert f"Did you mean '{guess}'?" in caplog.text


@pytest.mark.parametrize("value", ["hourly/large/eror_absolute_wind_speed", "hourly/large/error_absolut_wind_speed"])
def test_a_misspelled_error_prefix_is_still_guessed_at(value: str, caplog: pytest.LogCaptureFixture) -> None:
    """`error_absolute_` is part of the name, so a typo in it is a typo of the quantity, not another one."""
    assert parse_parameters(value, DwdMosmixMetadata, on_unknown="warn") == []
    assert "Did you mean 'error_absolute_wind_speed'?" in caplog.text


def test_a_rename_in_a_dataset_answers_attribute_and_item_access_too() -> None:
    """`dataset.<old>` and `dataset["<old>"]` name the new parameter, as a request for the old one does."""
    dataset = AemetObservationMetadata["monthly"]["data"]
    with pytest.raises(AttributeError, match=r"It was renamed to 'temperature_air_max_2m' in this dataset"):
        _ = dataset.temperature_air_max_2m_multiday
    with pytest.raises(KeyError, match=r"It was renamed to 'temperature_air_max_2m' in this dataset"):
        _ = dataset["temperature_air_max_2m_multiday"]


def test_the_road_and_ipma_rows_are_named_for_what_the_source_states() -> None:
    """The road sensors stand at 4 to 5 m and its humidity is a reading; IPMA's humidity and pressure are hourly means.

    The BUFR sensor height of DWD's road messages (0 07 032) reads 4.0, 4.05 or 5.0 m and is missing in four station
    groups, so `_2m` claimed a height no group states (GH-2614); the humidity (0 13 003) has no time significance
    before it, so it is no mean. IPMA writes "média da hora" for `humidade` and `pressao` as for `temperatura`.
    """
    road = {parameter.name_original: parameter.name for parameter in DwdRoadMetadata["15_minutes"]["data"]}
    assert road["airTemperature"] == "temperature_air"
    assert road["dewpointTemperature"] == "temperature_dew_point"
    assert road["relativeHumidity"] == "humidity_relative"
    ipma = {parameter.name_original: parameter.name for parameter in IpmaObservationMetadata["hourly"]["data"]}
    assert ipma["humidade"] == "humidity_relative_mean"
    assert ipma["pressao"] == "pressure_air_sea_level_mean"
    # the table keeps the old names for the datasets that state a 2 m sensor, and the new ones are the same fields
    for height, plain in (
        ("temperature_air_2m", "temperature_air"),
        ("temperature_dew_point_2m", "temperature_dew_point"),
    ):
        for field in ("unit_type", "interpolation", "zero_inflated", "lapse_rate", "barometric"):
            assert getattr(PARAMETERS[plain], field) == getattr(PARAMETERS[height], field), (plain, field)
    # the sensor height is said where the name does not: the road descriptions
    descriptions = {p.name_original: p.description for p in DwdRoadMetadata["15_minutes"]["data"]}
    assert "4 to 5 m above ground" in descriptions["airTemperature"]
    assert "4 to 5 m above ground" in descriptions["dewpointTemperature"]


def test_geosphere_rows_that_state_a_mean_are_named_as_means() -> None:
    """Nine Geosphere rows say "Mittelwert" in the API's own description and are `<name>_mean` (GH-2614).

    The 10-minute and hourly `cglo`, `dd` and `ff`, the 10-minute `chim` and `sh` and the monthly `p`
    ("Monatsmittel der Terminwerte"; `/v1/station/historical/<resource>/metadata`, read 2026-10-21). The rows of the
    same fields that say no mean (the hourly `sh`, the hourly and 10-minute `p`, the extremes and the daily `sh`)
    keep their name, and so does the arithmetic mean of the 10-minute wind speed, which is its own name.
    """
    rows = {
        resolution: {p.name_original: p.name for p in GeosphereObservationMetadata[resolution]["data"]}
        for resolution in ("10_minutes", "hourly", "daily", "monthly")
    }
    assert {key: rows["10_minutes"][key] for key in ("cglo", "chim", "dd", "ff", "sh")} == {
        "cglo": "radiation_global_intensity_mean",
        "chim": "radiation_sky_short_wave_diffuse_intensity_mean",
        "dd": "wind_direction_mean",
        "ff": "wind_speed_mean",
        "sh": "snow_depth_mean",
    }
    assert {key: rows["hourly"][key] for key in ("cglo", "dd", "ff")} == {
        "cglo": "radiation_global_intensity_mean",
        "dd": "wind_direction_mean",
        "ff": "wind_speed_mean",
    }
    assert rows["monthly"]["p"] == "pressure_air_site_mean"
    assert rows["10_minutes"]["ffam"] == "wind_speed_arithmetic"
    assert rows["10_minutes"]["p"] == rows["hourly"]["p"] == "pressure_air_site"
    assert rows["hourly"]["sh"] == rows["daily"]["sh"] == "snow_depth"
    assert rows["10_minutes"]["ddx"] == rows["hourly"]["ddx"] == "wind_direction_gust_max"
    # the old names are what each dataset's other rows keep, so a dataset that has them still answers to them
    old = parse_parameters("daily/data/snow_depth", GeosphereObservationMetadata, on_unknown="raise")
    assert [p.name for p in old] == ["snow_depth"]


def test_nws_has_no_24_hour_extremes_but_meteofrance_synop_does() -> None:
    """`maxTemperatureLast24Hours` and `minTemperatureLast24Hours` are no parameters of NWS any more (GH-2614).

    api.weather.gov served null in all 49,688 observations of 108 stations (the last 500 of each, read 2026-10-21),
    so a request for them could never return a value; the METAR's 24 hour group exists only in the raw message. The
    canonical names stay in the table because Météo-France's SYNOP declares them (`tn24`, `tx24`).
    """
    names = ("temperature_air_max_2m_last_24h", "temperature_air_min_2m_last_24h")
    declared = {p.name for p in NwsObservationMetadata["hourly"]["data"]}
    assert not declared.intersection(names)
    assert {p.name_original for p in NwsObservationMetadata["hourly"]["data"]}.isdisjoint(
        {"maxtemperaturelast24hours", "mintemperaturelast24hours"}
    )
    synop = {p.name for resolution in MeteoFranceSynopMetadata for d in resolution for p in d.parameters}
    for name in names:
        assert name in PARAMETERS
        assert name in synop
        with pytest.raises(InvalidParameterError, match="not found") as error:
            parse_parameters(f"hourly/data/{name}", NwsObservationMetadata, on_unknown="raise")
        assert "was renamed" not in str(error.value)


def test_imgw_says_that_its_heights_are_not_the_files() -> None:
    """`przy gruncie` is "at the ground", never the 5 cm of the name; the 2 m of the others is a convention (GH-3136).

    The IMGW format files give no height for any of the air temperatures. The name `temperature_air_min_0_05m` stays,
    the description says what the file says.
    """
    ground = two_m = 0
    for resolution in ImgwMeteorologyMetadata:
        for dataset in resolution:
            for parameter in dataset.parameters:
                if parameter.name == "temperature_air_min_0_05m":
                    ground += 1
                    assert "at the ground (przy gruncie)" in parameter.description
                    assert "states no height" in parameter.description
                    assert "never 5 cm" in parameter.description
                elif parameter.name.startswith("temperature_air_") and "_2m" in parameter.name:
                    two_m += 1
                    assert "file states no height" in parameter.description, parameter
                    assert "shelter convention" in parameter.description
    assert (ground, two_m) == (4, 16)


def test_the_swsmos_road_condition_is_not_the_road_stations_and_the_names_say_what_the_sources_state() -> None:
    """SWSMOS's `RC` and the road stations' BUFR 0 20 241 are two code tables, so two parameters (GH-3263, GH-3264).

    A caller reading `road_surface_condition` = 2 got "moist" from SWSMOS (1 dry, 2 moist, 3 snow, ...) and "wet" from
    the road stations (0 dry, 1 moist, 2 wet, ...). Each name carries its own table in its canonical description and in
    the provider's description of the field. DWD's SWSMOS sheet names no height for `TL` and `TD`, the derived sheets
    say "Wintergetreide". (CHMI's `Fmax` was named a speed in between, and is a gust again: GH-4863, below.)
    """
    swsmos = {p.name_original: p for p in DwdSwsmosMetadata["hourly"]["data"]}
    road = {p.name_original: p for p in DwdRoadMetadata["15_minutes"]["data"]}
    assert swsmos["RC"].name == "road_surface_condition_forecast"
    assert road["roadSurfaceCondition"].name == "road_surface_condition"
    assert swsmos["TL"].name == "temperature_air"
    assert swsmos["TD"].name == "temperature_dew_point"
    assert "1 dry, 2 moist, 3 snow" in swsmos["RC"].description
    assert "0 dry, 1 moist, 2 wet" in road["roadSurfaceCondition"].description
    assert "1 dry, 2 moist, 3 snow" in PARAMETERS["road_surface_condition_forecast"].description
    assert "0 dry, 1 moist, 2 wet" in PARAMETERS["road_surface_condition"].description
    assert PARAMETERS["road_surface_condition"].unit_type == PARAMETERS["road_surface_condition_forecast"].unit_type
    # no dataset of the one has the other's name, so nothing treats them as one parameter
    assert "road_surface_condition" not in {p.name for p in swsmos.values()}
    assert "road_surface_condition_forecast" not in {p.name for p in road.values()}
    # every declared winter row of the derived datasets is cereals, and the crop of the phenology is the one left
    derived = {
        parameter.name
        for resolution in DwdDerivedMetadata
        for dataset in resolution
        for parameter in dataset.parameters
        if "winter" in parameter.name
    }
    assert derived
    assert all("winter_cereals" in name and "winter_wheat" not in name for name in derived)
    assert sorted(name for name in PARAMETERS if "winter_wheat" in name) == []


def test_the_chmi_daily_maximum_wind_is_a_gust_again_and_the_speed_name_is_refused(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """CHMI's daily `Fmax` was `wind_gust_max`, then `wind_speed_max` (0.166.0 to 0.206.0), and is a gust (GH-4863).

    The day's value is the highest of the day's 10-minute `Fmax` readings on 14 of 14 days at Praha-Ruzyně and
    Brno-Tuřany (12 to 18 August 2025) and 1.4 to 2.2 times the highest 10-minute mean `Fprum`, so the name of a
    maximum speed said what the number is not. No other CHMI row has either name, the name of 0.139.0 is a name of the
    dataset (no rename leads from it), and the one of 0.166.0 is refused with it.
    """
    chmi = [
        (resolution.name, parameter.name_original, parameter.name)
        for resolution in ChmiObservationMetadata
        for dataset in resolution
        for parameter in dataset.parameters
        if parameter.name in {"wind_gust_max", "wind_speed_max"}
    ]
    assert chmi == [("daily", "Fmax", "wind_gust_max")]
    renames = RENAMED_PARAMETERS_IN_DATASET["ChmiObservationMetadata"][("daily", "data")]
    assert renames["wind_speed_max"] == "wind_gust_max"
    assert "wind_gust_max" not in renames
    assert [p.name for p in parse_parameters("daily/data/wind_gust_max", ChmiObservationMetadata)] == ["wind_gust_max"]
    assert parse_parameters("daily/data/wind_speed_max", ChmiObservationMetadata, on_unknown="warn") == []
    assert "It was renamed to 'wind_gust_max' in this dataset." in caplog.text


def test_the_metoffice_direct_irradiation_is_named_for_its_plane_and_the_old_name_is_refused(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Only Met Office had `radiation_sky_short_wave_direct`, so the table's entry is renamed in place (GH-3316).

    The MIDAS table RO has `direct_irad` measured by a pyrheliometer "at normal incidence", in "Kjoules/ sq metre over
    the observation period", so it is the energy of the hour on a plane perpendicular to the sun's rays: the energy
    sibling of DWD POI's `radiation_sky_short_wave_direct_perpendicular_intensity`.
    """
    old = "radiation_sky_short_wave_direct"
    new = "radiation_sky_short_wave_direct_perpendicular"
    metoffice = {p.name_original: p.name for p in MetOfficeObservationMetadata["hourly"]["radiation"]}
    assert metoffice["direct_irad"] == new
    assert old not in PARAMETERS
    assert RENAMED_PARAMETERS[old] == new
    assert "perpendicular" in PARAMETERS[new].description
    assert PARAMETERS[new].unit_type == PARAMETERS["radiation_global"].unit_type
    # nobody else declares either name
    declared = {
        (metadata.name, parameter.name_original)
        for metadata in ALL_METADATA
        for resolution in metadata
        for dataset in resolution
        for parameter in dataset
        if parameter.name in (old, new)
    }
    assert declared == {("MetOfficeObservationMetadata", "direct_irad")}
    assert parse_parameters(f"hourly/radiation/{old}", MetOfficeObservationMetadata, on_unknown="warn") == []
    assert f"It was renamed to '{new}'." in caplog.text
    with pytest.raises(ValidationError, match=rf"'{old}' is now '{new}'"):
        Options(geo_station_distance={old: 10.0})


def test_the_poi_direct_radiation_is_named_for_its_plane_and_the_old_name_is_refused(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Only DWD POI had the direct radiation names, so the table has no entry any more (GH-3263, GH-3134).

    DWD POI's `direct_solar_radiation_last_hour` is above the global radiation at the French stations (07280 at
    09 UTC on 2026-10-22: 603 against 297 W/m2), so it is the irradiance perpendicular to the sun's rays, WMO-No. 8's
    "direct solar radiation" of a pyrheliometer, and the name says so. `_normal` would read as a climatological normal.
    It is the energy of the hour over 3600 s, so the mean of the hour, and carries `_mean` (GH-3134).
    """
    olds = ("radiation_sky_short_wave_direct_intensity", "radiation_sky_short_wave_direct_perpendicular_intensity")
    new = "radiation_sky_short_wave_direct_perpendicular_intensity_mean"
    poi = {p.name_original: p.name for p in DwdPoiMetadata["hourly"]["data"]}
    assert poi["direct_solar_radiation_last_hour"] == new
    for old in olds:
        assert old not in PARAMETERS
        assert RENAMED_PARAMETERS[old] == new
    assert "perpendicular" in PARAMETERS[new].description
    assert PARAMETERS[new].unit_type == PARAMETERS["radiation_global_intensity_mean"].unit_type
    # nobody else declares any of the names
    declared = {
        (metadata.name, parameter.name_original)
        for metadata in ALL_METADATA
        for resolution in metadata
        for dataset in resolution
        for parameter in dataset
        if parameter.name in (*olds, new)
    }
    assert declared == {("DwdPoiMetadata", "direct_solar_radiation_last_hour")}
    for old in olds:
        caplog.clear()
        assert parse_parameters(f"hourly/data/{old}", DwdPoiMetadata, on_unknown="warn") == []
        assert f"It was renamed to '{new}'." in caplog.text
        with pytest.raises(ValidationError, match=rf"'{old}' is now '{new}'"):
            Options(geo_station_distance={old: 10.0})


def test_the_poi_irradiances_of_the_hour_and_the_nws_visibility_are_named_for_the_mean_they_state(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """DWD POI's three irradiances are the mean of the hour and NWS's visibility a 10-minute mean (GH-3134, GH-3151).

    POI: "Globalstrahlung (letzte Stunde)", "Diffuse Strahlung (letzte Stunde)" and "Direkte Strahlung (letzte
    Stunde)" in W/m2 are the energy of the preceding hour over 3600 s (the 10-minute J/cm2 of the hour times 10000 over
    3600 within 0.9 W/m2 at 250 of 250 values). The plain global and diffuse names have no other row and left the
    table; the dataset answers each old name with the new one. NWS: the ASOS User's Guide, 4.2.2, "ASOS computes a
    running 10-minute harmonic mean once per minute" of the 1-minute visibilities; `visibility` is the source's own
    field name there, so a request for it still selects the row and the answer carries the new name.
    """
    poi = {p.name_original: p.name for p in DwdPoiMetadata["hourly"]["data"]}
    assert poi["global_radiation_last_hour"] == "radiation_global_intensity_mean"
    assert poi["diffuse_solar_radiation_last_hour"] == "radiation_sky_short_wave_diffuse_intensity_mean"
    for old, new in (
        ("radiation_global_intensity", "radiation_global_intensity_mean"),
        ("radiation_sky_short_wave_diffuse_intensity", "radiation_sky_short_wave_diffuse_intensity_mean"),
    ):
        caplog.clear()
        assert parse_parameters(f"hourly/data/{old}", DwdPoiMetadata, on_unknown="warn") == []
        assert f"It was renamed to '{new}' in this dataset." in caplog.text
    nws = {p.name_original: p.name for p in NwsObservationMetadata["hourly"]["data"]}
    assert nws["visibility"] == "visibility_mean_last_10min"
    assert [p.name for p in parse_parameters("hourly/data/visibility", NwsObservationMetadata, on_unknown="raise")] == [
        "visibility_mean_last_10min"
    ]
    # the plain name is still the reading of a source that states no statistic
    readings = {
        metadata.name
        for metadata in ALL_METADATA
        for resolution in metadata
        for dataset in resolution
        for parameter in dataset
        if parameter.name == "visibility"
    }
    assert "NwsObservationMetadata" not in readings
    assert "DwdPoiMetadata" in readings


def test_the_road_humidity_is_a_name_again_that_the_dataset_answers_to() -> None:
    """`humidity_relative` was refused in the road dataset from 0.160.0 to 0.163.0 and is its name again (GH-2614)."""
    found = parse_parameters("15_minutes/data/humidity_relative", DwdRoadMetadata, on_unknown="raise")
    assert [parameter.name for parameter in found] == ["humidity_relative"]
    assert "humidity_relative" not in RENAMED_PARAMETERS_IN_DATASET["DwdRoadMetadata"][("15_minutes", "data")]


def test_a_rename_in_a_dataset_leaves_the_name_alone_in_a_dataset_that_has_it() -> None:
    """The old name still resolves where it is the parameter's own, which is why it is a rename per dataset."""
    # Geosphere's monthly `p` is a mean (GH-2614), the hourly one a reading of the hour
    assert [p.name for p in parse_parameters("hourly/data/pressure_air_site", GeosphereObservationMetadata)] == [
        "pressure_air_site"
    ]
    assert [p.name for p in parse_parameters("hourly/data/wind_speed", LhmtObservationMetadata)] == ["wind_speed"]
    assert parse_parameters("hourly/data/wind_speed", AemetObservationMetadata, on_unknown="warn") == []


def test_a_request_for_several_parameters_names_the_renamed_one_and_keeps_the_rest(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """With on_unknown="warn" the old name is dropped with a hint of its new name, and the others are returned."""
    found = parse_parameters(
        ["hourly/large/temperature_air_max_2m", "hourly/large/temperature_air_2m"],
        DwdMosmixMetadata,
        on_unknown="warn",
    )
    assert [parameter.name for parameter in found] == ["temperature_air_2m"]
    assert "It was renamed to 'temperature_air_max_2m_last_12h' in this dataset." in caplog.text


@pytest.mark.parametrize(
    ("name", "spot"),
    [
        ("temperature_air_mean_2m", "temperature_air_2m"),
        ("temperature_dew_point_mean_2m", "temperature_dew_point_2m"),
        ("temperature_soil_mean_0_05m", "temperature_soil_0_05m"),
        ("temperature_soil_mean_2m", "temperature_soil_2m"),
        ("temperature_surface_mean", "temperature_surface"),
        ("error_absolute_temperature_air_mean_2m", "error_absolute_temperature_air_2m"),
        # the mean of an extreme, or of a window, is no reading's mean: nothing succeeded it
        ("temperature_air_max_2m_mean", None),
        ("temperature_air_min_2m_mean", None),
        ("temperature_air_mean_2m_last_24h", None),
        ("temperature_soil_mean_loamy_sand_0_05m", None),
        ("humidity_relative_mean", None),
        ("temperature_air_2m", None),
    ],
)
def test_the_spot_name_of_a_mean_temperature(name: str, spot: str | None) -> None:
    """A sub-daily `_mean_` temperature of a reading maps to its spot name, any other name to none."""
    assert _spot_name(name) == spot


def test_every_misspelling_of_a_soil_moisture_is_renamed_in_the_monthly_dataset_too() -> None:
    """A global rename whose target the dataset renamed again is followed, not answered with a guess (GH-3276)."""
    dataset = DwdDerivedMetadata["monthly"]["soil"]
    in_dataset = RENAMED_PARAMETERS_IN_DATASET["DwdDerivedMetadata"][("monthly", "soil")]
    misspellings = [old for old, new in RENAMED_PARAMETERS.items() if new in in_dataset]
    assert misspellings
    for old in misspellings:
        message = _not_found("parameters", old, dataset.parameters, dataset=dataset)
        assert f"It was renamed to '{in_dataset[RENAMED_PARAMETERS[old]]}'." in message, old
        assert "Did you mean" not in message


def test_the_hint_never_names_a_parameter_the_dataset_lacks() -> None:
    """A dataset without the name a rule produces is not answered with it.

    `daily/kl` has neither `temperature_dew_point_2m` (the spot name of the mean below) nor
    `visibility` (the rename of `visibility_range`), so neither is offered.
    """
    dataset = DwdObservationMetadata["daily"]["kl"]
    assert _spot_name("temperature_dew_point_mean_2m") == "temperature_dew_point_2m"
    assert _find(dataset.parameters, "temperature_dew_point_2m") is None
    assert RENAMED_PARAMETERS["visibility_range"] == "visibility"
    assert _find(dataset.parameters, "visibility") is None
    for item in ("temperature_dew_point_mean_2m", "visibility_range"):
        message = _not_found("parameters", item, dataset.parameters, dataset=dataset)
        assert "It is named" not in message
        assert "renamed" not in message


def test_the_spot_name_is_offered_for_a_sub_daily_dataset_only(monkeypatch: pytest.MonkeyPatch) -> None:
    """A daily or coarser `_mean_` is the source's mean or one it keeps, not a rename to a reading.

    A coarse dataset that holds a spot name beside the mean it is asked for would otherwise be
    said to have renamed it to a reading at one moment, which the source does not state there.
    """
    daily = DwdObservationMetadata["daily"]["kl"]
    hourly = DwdObservationMetadata["hourly"]["temperature_air"]
    assert _find(hourly.parameters, "temperature_air_2m") is not None
    message = _not_found("parameters", "temperature_air_mean_2m", hourly.parameters, dataset=hourly)
    assert "It is named 'temperature_air_2m' here" in message
    # the same dataset taken for a daily one has its spot name, which is not answered for a mean
    monkeypatch.setattr(hourly, "resolution", daily.resolution)
    assert "It is named" not in _not_found("parameters", "temperature_air_mean_2m", hourly.parameters, dataset=hourly)


@pytest.mark.parametrize("metadata", ALL_METADATA, ids=lambda metadata: metadata.name)
def test_every_resolution_knows_the_declaration_it_belongs_to(metadata: MetadataModel) -> None:
    """The rename of a dataset is looked up by its declaration, so each resolution must carry the name."""
    assert metadata.name
    assert {resolution.metadata_name for resolution in metadata} == {metadata.name}


def test_mosmix_names_the_error_of_a_temperature_after_the_temperature(caplog: pytest.LogCaptureFixture) -> None:
    """The error of `ttt` and `td` is named after `temperature_air_2m` and `temperature_dew_point_2m` (GH-2659).

    A caller pairs a value with its error by name, which `error_absolute_temperature_air_mean_2m`
    did not allow once `ttt` was no mean. The old names answer with the new ones, also as a key of
    `geo_station_distance`.
    """
    # only `large` holds the errors, `small` has `ttt` and `td` alone
    names = {parameter.name_original: parameter.name for parameter in DwdMosmixMetadata["hourly"]["large"]}
    assert names["ttt"] == "temperature_air_2m"
    assert names["e_ttt"] == "error_absolute_temperature_air_2m"
    assert names["td"] == "temperature_dew_point_2m"
    assert names["e_td"] == "error_absolute_temperature_dew_point_2m"
    # the error of a temperature is a difference of temperatures: it has no offset (GH-3688)
    assert PARAMETERS["error_absolute_temperature_air_2m"].unit_type == "temperature_difference"
    assert PARAMETERS["error_absolute_temperature_dew_point_2m"].unit_type == "temperature_difference"
    for old in ("error_absolute_temperature_air_mean_2m", "error_absolute_temperature_dew_point_mean_2m"):
        assert old not in PARAMETERS
        assert parse_parameters(f"hourly/large/{old}", DwdMosmixMetadata, on_unknown="warn") == []
        assert f"It was renamed to '{old.replace('_mean', '')}'." in caplog.text
    with pytest.raises(ValidationError, match=r"'error_absolute_temperature_air_mean_2m' is now 'error_absolute"):
        Options(geo_station_distance={"error_absolute_temperature_air_mean_2m": 10.0})


def test_a_renamed_resolution_is_refused_with_the_new_value_named() -> None:
    """`6_hour` is `6_hours` (GH-2641): not accepted, and the refusal says what it is called now.

    Every rename leads from a value `Resolution` no longer has to one it does, which keeps the old one refused.
    """
    values = {resolution.value for resolution in Resolution}
    assert sorted(old for old in RENAMED_RESOLUTIONS if old in values) == []
    assert sorted(new for new in RENAMED_RESOLUTIONS.values() if new not in values) == []
    assert RENAMED_RESOLUTIONS == {"6_hour": "6_hours"}
    assert Resolution.HOUR_6.value == "6_hours"
    with pytest.raises(ValueError, match="'6_hour' is not a valid Resolution"):
        Resolution("6_hour")

    # the rename's text is as it was; what to write follows it (GH-4319)
    message = (
        r"'6_hour'\. It was renamed to '6_hours'\. Write '6_hours/data' or '6_hours/data/<name>'\. "
        r"Available resolutions( \(source code in brackets\))?:"
    )
    with pytest.raises(InvalidParameterError, match=message):
        parse_parameters("6_hour/data/precipitation_amount", MetnoFrostMetadata)
    assert [parameter.name for parameter in parse_parameters("6_hours/data", MetnoFrostMetadata)] == [
        "precipitation_amount"
    ]
    with pytest.raises(KeyError, match="It was renamed to '6_hours'"):
        MetnoFrostMetadata["6_hour"]
    with pytest.raises(ValidationError, match=r"\['6_hour'\] not in .*\('6_hour' is now '6_hours'\)"):
        Options(geo_station_distance_resolution_factors={"6_hour": 1.0})
    options = Options(geo_station_distance_resolution_factors={"6_hours": 1.0})
    assert options.geo_station_distance_resolution_factors == {"6_hours": 1.0}


@pytest.mark.parametrize(
    ("metadata", "old", "new"),
    [
        (FmiObservationMetadata, "wind_speed_last_10min", "wind_speed_mean_last_10min"),
        (FmiObservationMetadata, "wind_direction_last_10min", "wind_direction_mean_last_10min"),
        (NwsObservationMetadata, "wind_speed_last_2min", "wind_speed_mean_last_2min"),
        (NwsObservationMetadata, "wind_direction_last_2min", "wind_direction_mean_last_2min"),
    ],
)
def test_the_wind_windows_before_the_mean_rule_are_refused_with_the_name_to_use(
    metadata: MetadataModel, old: str, new: str, caplog: pytest.LogCaptureFixture
) -> None:
    """A `_last_10min` / `_last_2min` wind name of the releases before GH-3151 names the one that carries the mean."""
    assert RENAMED_PARAMETERS[old] == new
    assert PARAMETERS[new].unit_type == ("speed" if "speed" in new else "angle")
    assert parse_parameters(f"hourly/data/{old}", metadata, on_unknown="warn") == []
    assert f"It was renamed to '{new}'." in caplog.text


@pytest.mark.parametrize(
    ("metadata", "value", "new"),
    [
        (DwdObservationMetadata, "daily/climate_summary/wind_speed", "wind_speed_mean"),
        (DwdObservationMetadata, "hourly/wind/wind_direction", "wind_direction_mean"),
        (DwdObservationMetadata, "10_minutes/urban_wind/wind_speed", "wind_speed_mean"),
        (MeteoFranceObservationMetadata, "daily/core/wind_speed", "wind_speed_mean"),
        (MeteoFranceObservationMetadata, "hourly/core/wind_speed", "wind_speed_mean_last_10min"),
        (KnmiObservationMetadata, "10_minutes/data/wind_direction", "wind_direction_mean"),
        (MetOfficeObservationMetadata, "hourly/wind/wind_speed", "wind_speed_mean"),
        (NwsObservationMetadata, "hourly/data/wind_speed", "wind_speed_mean_last_2min"),
    ],
)
def test_a_plain_wind_name_is_refused_in_a_dataset_whose_source_states_the_mean(
    metadata: MetadataModel, value: str, new: str, caplog: pytest.LogCaptureFixture
) -> None:
    """The plain name stays for the datasets that state no statistic and names the mean one in the others (GH-3151)."""
    assert parse_parameters(value, metadata, on_unknown="warn") == []
    assert f"It was renamed to '{new}' in this dataset." in caplog.text


def test_the_knmi_daily_sea_level_pressure_is_named_for_the_mean_it_states(caplog: pytest.LogCaptureFixture) -> None:
    """KNMI's daily `PG` is "Daily mean sea level pressure (in 0.1 hPa) calculated from 24 hourly values" (GH-3925).

    The plain name stays for the hourly `P`, a reading, and the 10-minute `pp`, a mean over one minute; in the daily
    dataset the old name is refused with the mean one named.
    """
    knmi = {p.name_original: p.name for p in KnmiObservationMetadata["daily"]["data"]}
    assert knmi["PG"] == "pressure_air_sea_level_mean"
    assert PARAMETERS["pressure_air_sea_level_mean"].aggregation == "mean"
    assert parse_parameters("daily/data/pressure_air_sea_level", KnmiObservationMetadata, on_unknown="warn") == []
    assert "It was renamed to 'pressure_air_sea_level_mean' in this dataset." in caplog.text
    hourly = {p.name_original: p.name for p in KnmiObservationMetadata["hourly"]["data"]}
    assert hourly["P"] == "pressure_air_sea_level"
