# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Which parameters a `summarize` covers, which is more than an `interpolate` does (GH-4812).

A summary takes the nearest station's value and blends nothing, so it answers a category, a count and a date,
which have no value between two stations. The table says it per name (`CanonicalParameter.summary`, the
class of the quantity's decorrelation, which sets the radius). A name an interpolation leaves out is either answered
by a summary, for a kind of reason named here, or is left out of it for another, named here as well: every name must
fall under one of the two, so a parameter that is added is decided when it is added, not by accident.
"""

import re

import pytest

from wetterdienst.metadata.parameter_table import (
    INTERPOLATABLE_PARAMETERS,
    PARAMETER_TABLE,
    PARAMETERS,
    SUMMARIZABLE_PARAMETERS,
    CanonicalParameter,
)

#: a kind of quantity that a summary answers by the nearest station's value, with the class of its radius
SUMMARIZED = (
    (
        "a code of the weather or of a phenomenon, of precipitation or fog",
        r"^(weather_(last_6h|significant)|precipitation_(form|index|type_flags)|visibility_index)",
        "heterogeneous",
    ),
    (
        "a count of the days of a kind of weather, of precipitation or of snow",
        r"^count_(weather_type_|days_(?!valid_|multiday_).*(precipitation|snow))",
        "heterogeneous",
    ),
    (
        "a count of the days or hours of another kind",
        r"^count_(days|hours)_(?!valid_|in_month|multiday_)",
        "homogeneous",
    ),
    ("the day of a phenological phase, DWD's Jultag as it is given", r"^phenology_", "homogeneous"),
    (
        "the highest UV index of the day and the code of the soil's state",
        r"^(uv_index_max|soil_state_index)$",
        "homogeneous",
    ),
)

#: why a name no summary covers is left out: it says nothing about the point when it is taken from a station elsewhere,
#: or it is no quantity at all
LEFT_OUT = (
    ("the error or uncertainty of a station's own reading", r"^error_absolute_|_uncertainty$"),
    (
        "a quantity of one body of water",
        r"^(discharge|stage|temperature_water|groundwater|wave_|flow_|oxygen_level|ph_value|electric_conductivity|turbidity|volume_reservoir|distance_river|ice_on_water|clearance_height)",
    ),
    (
        "an event the source records only where it happened, so that a null is none and no gap",
        r"^(weather_type_|count_days_multiday_)",
    ),
    (
        "a direction, which a provider nulls in a calm, so that a summary takes the next station's bearing",
        r"^wind_direction",
    ),
    (
        "a code written only where something was reported, so that a null is nothing to report",
        r"^weather(_past|_secondary_past)?$",
    ),
    ("a class given for regions that have no position, which no station is nearest to", r"^pollen_load_"),
    ("a road station's condition", r"^(road_surface_condition|water_film_thickness)"),
    (
        "a layer of the station's own sky or ground, where no layer is a null",
        r"^(cloud_.*layer\d|cloud_density|frozen_ground_layer|thawing_thickness)",
    ),
    (
        "a value computed from the position or kept for the record",
        r"^(sun_zenith_angle|true_local_time_offset|count_days_valid_|count_days_in_month|count_hours_in_month|climate_correction_factor|temperature_wet_ice_formation)",
    ),
    ("the method of a measurement", r"_measurement_method$"),
    (
        (
            "a running total since a date of the source's own (the water year's 1 October), read by its differences: "
            "a summary takes the next station's total where the nearest has a gap, so the series jumps between two"
        ),
        r"^precipitation_amount_water_year$",
    ),
    (
        "a soil temperature of an unrecorded cover, and the wetness of leaves",
        r"^(temperature_soil_(max|min)_unknown_|leaf_wetness_duration)",
    ),
)


def _reasons_for_inclusion(name: str) -> list[tuple[str, str]]:
    return [(reason, radius) for reason, pattern, radius in SUMMARIZED if re.search(pattern, name)]


def test_a_summary_covers_every_name_an_interpolation_does_and_more() -> None:
    """The interpolatable names are summarizable, and the summarizable ones are a larger set."""
    assert INTERPOLATABLE_PARAMETERS < SUMMARIZABLE_PARAMETERS
    assert {p.name for p in PARAMETER_TABLE if p.interpolation or p.summary} == SUMMARIZABLE_PARAMETERS


def test_a_summary_class_is_set_only_where_an_interpolation_gives_none() -> None:
    """The class of a name that is interpolated is its `interpolation`: a second one would be a second answer."""
    both = [p.name for p in PARAMETER_TABLE if p.interpolation and p.summary]
    assert not both, f"names with an interpolation and a summary class: {both}"
    flags = [p.name for p in PARAMETER_TABLE if p.quality_flag and p.summary]
    assert not flags, f"quality marks are no quantity to summarize: {flags}"


@pytest.mark.parametrize("parameter", [p for p in PARAMETER_TABLE if p.summary], ids=lambda p: p.name)
def test_a_name_a_summary_covers_beyond_interpolation_is_one_of_the_kinds_answered(
    parameter: CanonicalParameter,
) -> None:
    """Each is of a kind a nearest value answers, with the class of radius the kind has."""
    reasons = _reasons_for_inclusion(parameter.name)
    assert reasons, f"{parameter.name} is summarized for no reason named here"
    assert parameter.summary in {radius for _, radius in reasons}, parameter.name


@pytest.mark.parametrize(
    "parameter",
    [p for p in PARAMETER_TABLE if not p.interpolation and not p.summary and not p.quality_flag],
    ids=lambda p: p.name,
)
def test_a_name_neither_estimate_covers_is_left_out_for_a_reason_named_here(parameter: CanonicalParameter) -> None:
    """Each is of a kind a nearest value says nothing for, and none is of a kind that is answered."""
    name = parameter.name
    left_out = [reason for reason, pattern in LEFT_OUT if re.search(pattern, name)]
    assert left_out, f"{name} is left out of a summary for no reason named here: decide it in the table"
    assert not _reasons_for_inclusion(name), f"{name} is of a kind a summary answers, and is left out"


def test_the_dates_and_categories_a_blend_cannot_give_are_summarized_and_the_directions_are_not() -> None:
    """A direction blends to south, so no interpolation; a calm is a null, so no summary: it takes another's."""
    assert "wind_direction_mean" not in INTERPOLATABLE_PARAMETERS
    assert "wind_direction_mean" not in SUMMARIZABLE_PARAMETERS
    assert "phenology_flowering_beginning" in SUMMARIZABLE_PARAMETERS
    assert "precipitation_form" in SUMMARIZABLE_PARAMETERS
    # a direction of water is a current, tied to one river: no summary either
    assert "flow_direction" not in SUMMARIZABLE_PARAMETERS


def test_the_quality_marks_are_covered_by_neither() -> None:
    """A quality mark is not a quantity: it comes back in `quality_flags` and is never requested."""
    marks = {p.name for p in PARAMETER_TABLE if p.quality_flag}
    assert marks
    assert not marks & SUMMARIZABLE_PARAMETERS


def test_the_radius_of_a_summarized_name_follows_the_class_of_the_table() -> None:
    """The class sets the radius as it does for an interpolated name: 20 km at hourly resolution or 40 km."""
    from wetterdienst.options import Options  # noqa: PLC0415

    options = Options()
    for name in ("precipitation_form", "weather_significant", "count_weather_type_fog"):
        assert PARAMETERS[name].correlation == "heterogeneous"
        assert options.geo_station_distance_for(name, "hourly") == 20.0
    for name in ("phenology_flowering_beginning", "count_days_frost", "uv_index_max"):
        assert PARAMETERS[name].correlation == "homogeneous"
        assert options.geo_station_distance_for(name, "hourly") == 40.0
