# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tests for metadata models."""

import logging
import re
from enum import Enum

import pytest

from wetterdienst.exceptions import InvalidEnumerationError, InvalidParameterError
from wetterdienst.metadata.resolution import Frequency, Resolution
from wetterdienst.model.metadata import (
    ParameterModel,
    ParameterSearch,
    group_parameters_by_dataset,
    parse_parameters,
)
from wetterdienst.provider.dwd.observation.metadata import DwdObservationMetadata


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("daily/climate_summary", ParameterSearch("daily", "climate_summary")),
        (
            "daily/climate_summary/temperature_air_mean_2m",
            ParameterSearch("daily", "climate_summary", "temperature_air_mean_2m"),
        ),
        (("daily", "climate_summary"), ParameterSearch("daily", "climate_summary")),
        (
            ("daily", "climate_summary", "temperature_air_mean_2m"),
            ParameterSearch("daily", "climate_summary", "temperature_air_mean_2m"),
        ),
        (DwdObservationMetadata.daily.climate_summary, ParameterSearch("daily", "climate_summary")),
        (
            DwdObservationMetadata.daily.climate_summary.temperature_air_mean_2m,
            ParameterSearch("daily", "climate_summary", "temperature_air_mean_2m"),
        ),
        # other separators
        ("daily.climate_summary", ParameterSearch("daily", "climate_summary")),
        ("daily:climate_summary", ParameterSearch("daily", "climate_summary")),
    ],
)
def test_parameter_search(value: str | ParameterModel, expected: ParameterModel) -> None:
    """Test parsing of parameters into a search object."""
    parameter_template = ParameterSearch.parse(value)
    assert parameter_template == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("daily/climate_summary", [*DwdObservationMetadata.daily.climate_summary]),
        (
            "daily/climate_summary/temperature_air_mean_2m",
            [DwdObservationMetadata.daily.climate_summary.temperature_air_mean_2m],
        ),
        (("daily/climate_summary",), [*DwdObservationMetadata.daily.climate_summary]),
        (
            ("daily/climate_summary/temperature_air_mean_2m",),
            [DwdObservationMetadata.daily.climate_summary.temperature_air_mean_2m],
        ),
        (("daily", "climate_summary"), [*DwdObservationMetadata.daily.climate_summary]),
        (
            ("daily", "climate_summary", "temperature_air_mean_2m"),
            [DwdObservationMetadata.daily.climate_summary.temperature_air_mean_2m],
        ),
        ([("daily", "climate_summary")], [*DwdObservationMetadata.daily.climate_summary]),
        (
            [("daily", "climate_summary", "temperature_air_mean_2m")],
            [DwdObservationMetadata.daily.climate_summary.temperature_air_mean_2m],
        ),
        # other
        # lowercase/uppercase
        ("DAILY/CLIMATE_SUMMARY", [*DwdObservationMetadata.daily.climate_summary]),
        ("DAILY/climate_summary", [*DwdObservationMetadata.daily.climate_summary]),
        ("daily/CLIMATE_SUMMARY", [*DwdObservationMetadata.daily.climate_summary]),
        # original names
        ("1_minute/precipitation", [*DwdObservationMetadata.minute_1.precipitation]),
        ("daily/kl", [*DwdObservationMetadata.daily.climate_summary]),
        ("daily/kl/rsk", [DwdObservationMetadata.daily.climate_summary.precipitation_amount]),
        # models
        (DwdObservationMetadata.daily.climate_summary, [*DwdObservationMetadata.daily.climate_summary]),
        (
            DwdObservationMetadata.daily.climate_summary.temperature_air_mean_2m,
            [DwdObservationMetadata.daily.climate_summary.temperature_air_mean_2m],
        ),
        ((DwdObservationMetadata.daily.climate_summary,), [*DwdObservationMetadata.daily.climate_summary]),
        (
            (DwdObservationMetadata.daily.climate_summary.temperature_air_mean_2m,),
            [DwdObservationMetadata.daily.climate_summary.temperature_air_mean_2m],
        ),
        # other separators
        ("daily.climate_summary", [*DwdObservationMetadata.daily.climate_summary]),
        ("daily:climate_summary", [*DwdObservationMetadata.daily.climate_summary]),
        (("daily.climate_summary",), [*DwdObservationMetadata.daily.climate_summary]),
        (
            ("daily.climate_summary.temperature_air_mean_2m",),
            [DwdObservationMetadata.daily.climate_summary.temperature_air_mean_2m],
        ),
        (("daily:climate_summary",), [*DwdObservationMetadata.daily.climate_summary]),
        (
            ("daily:climate_summary:temperature_air_mean_2m",),
            [DwdObservationMetadata.daily.climate_summary.temperature_air_mean_2m],
        ),
    ],
)
def test_parse_parameters(value: str | ParameterModel, expected: ParameterModel) -> None:
    """Test parsing of parameters."""
    assert parse_parameters(value, DwdObservationMetadata) == expected


class _Unnamed(Enum):
    """An enumeration whose value is no name, which the metadata cannot be searched for."""

    ONE = 1


@pytest.mark.parametrize(
    ("value", "error", "message"),
    [
        # too few, too many or empty parts
        ("daily", ValueError, "expected 'resolution/dataset'"),
        ("a/b/c/d", ValueError, "expected 'resolution/dataset'"),
        (("daily",), ValueError, "expected 'resolution/dataset'"),
        ("daily/", ValueError, "expected 'resolution/dataset'"),
        # parts that are not names
        (("daily", 1), TypeError, "expected the parts as strings, got int '1'"),
        (("daily", _Unnamed.ONE), TypeError, "expected the parts as strings, got _Unnamed"),
        # an enumeration is no name, `Resolution` included (GH-5139), which says the string to write
        ((Frequency.HOURLY, "kl"), TypeError, "expected the parts as strings, got Frequency"),
        ((Resolution.DAILY, "kl"), TypeError, "got Resolution 'Resolution.DAILY'. Write 'daily/kl' instead."),
        (
            (Resolution.MINUTE_10, "solar", "radiation_global"),
            TypeError,
            "Write '10_minutes/solar/radiation_global' instead.",
        ),
        (Resolution.DAILY, TypeError, "got Resolution. Write 'daily/<dataset>' instead."),
    ],
)
def test_parameter_search_invalid(value: str | tuple, error: type[Exception], message: str) -> None:
    """Test that a malformed parameter says what shape was expected instead of failing to unpack."""
    with pytest.raises(error, match=re.escape(message)):
        ParameterSearch.parse(value)


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("dayly/kl", "'dayly'. Did you mean 'daily'? Write 'daily/<dataset>' or 'daily/<dataset>/<name>'; "),
        ("daily/klx", "'klx'. Did you mean 'kl'? Available datasets:"),
        (
            "daily/kl/temperature_air_mean_200",
            "'temperature_air_mean_200'. Did you mean 'temperature_air_mean_2m'? Available parameters (source code",
        ),
        ("daily/kl/quality_wind", "'quality_wind' is a quality flag."),
        # renamed for 1.0 (GH-2032): the new name, not a guess at a near spelling
        (
            "daily/weather_phenomena/count_weather_type_ripe",
            "'count_weather_type_ripe'. It was renamed to 'count_weather_type_hoar_frost'. Available parameters (",
        ),
    ],
)
def test_parse_parameters_not_found(value: str, message: str) -> None:
    """Test that a parameter that cannot be resolved is refused with the reason, and the close match."""
    with pytest.raises(InvalidParameterError) as excinfo:
        parse_parameters(value, DwdObservationMetadata)
    assert message in str(excinfo.value)


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("dayly/kl", "'dayly'. Did you mean 'daily'? Write 'daily/<dataset>' or 'daily/<dataset>/<name>'; "),
        ("daily/klx", "'klx'. Did you mean 'kl'? Available datasets:"),
        ("daily/kl/quality_wind", "'quality_wind' is a quality flag."),
    ],
)
def test_parse_parameters_not_found_warn(value: str, message: str, caplog: pytest.LogCaptureFixture) -> None:
    """Test that on_unknown="warn" logs the same reason as a warning and returns what resolved."""
    assert parse_parameters(value, DwdObservationMetadata, on_unknown="warn") == []
    assert message in caplog.text
    assert caplog.records[0].levelname == "WARNING"


def test_parse_parameters_names_every_unknown_parameter() -> None:
    """Test that a request with several bad entries is refused once, naming all of them."""
    with pytest.raises(InvalidParameterError) as excinfo:
        parse_parameters(
            ["daily/kl/temperature_air_mean_2m", "daily/foo", "dayly/kl", "daily/kl/"],
            DwdObservationMetadata,
        )
    message = str(excinfo.value)
    assert "'foo'" in message
    assert "'dayly'" in message
    assert "'daily/kl/' could not be parsed as a parameter" in message


def test_parse_parameters_warn_keeps_the_others(caplog: pytest.LogCaptureFixture) -> None:
    """Test that on_unknown="warn" is the skipping of old: the parameters that resolved are returned."""
    with caplog.at_level(logging.WARNING):
        parameters = parse_parameters(
            ["daily/kl/temperature_air_mean_2m", "daily/foo"], DwdObservationMetadata, on_unknown="warn"
        )
    assert parameters == [DwdObservationMetadata.daily.climate_summary.temperature_air_mean_2m]
    assert "daily/foo not found" in caplog.text


def test_parse_parameters_refuses_an_unknown_on_unknown() -> None:
    """Test that a value that is neither "raise" nor "warn" is refused with the two listed."""
    with pytest.raises(InvalidEnumerationError, match="Valid values: raise, warn"):
        parse_parameters("daily/kl", DwdObservationMetadata, on_unknown="ignore")  # ty: ignore[invalid-argument-type]


@pytest.mark.parametrize(
    ("value", "written"),
    [
        ((Resolution.DAILY, "climate_summary"), "daily/climate_summary"),
        ([(Resolution.DAILY, "climate_summary")], "daily/climate_summary"),
        ([Resolution.DAILY, "climate_summary"], "daily/climate_summary"),
        (iter([Resolution.DAILY, "climate_summary"]), "daily/climate_summary"),
        ((Resolution.DAILY, "kl", "temperature_air_mean_2m"), "daily/kl/temperature_air_mean_2m"),
        (["daily/kl", (Resolution.HOURLY, "solar")], "hourly/solar"),
        (Resolution.DAILY, "daily/<dataset>"),
        ([Resolution.DAILY], "daily/<dataset>"),
        ([Resolution.DAILY, "daily/kl"], "daily/<dataset>"),
    ],
)
def test_parse_parameters_refuses_a_resolution_member(value: object, written: str) -> None:
    """Test that a `Resolution` member is no name, and that the refusal gives the string to write (GH-5139)."""
    with pytest.raises(TypeError, match=re.escape(f"Write '{written}' instead.")):
        parse_parameters(value, DwdObservationMetadata, on_unknown="warn")  # ty: ignore[invalid-argument-type]


def test_parse_parameters_gives_the_tuple_for_a_name_with_a_separator() -> None:
    """Test that a source name holding a separator is told as a tuple, which the request takes (GH-5139)."""
    value = [(Resolution.MONTHLY, "climate_indices/kl")]
    with pytest.raises(TypeError, match=re.escape('Write [("monthly", "climate_indices/kl")] instead.')):
        parse_parameters(value, DwdObservationMetadata)  # ty: ignore[invalid-argument-type]
    assert parse_parameters([("monthly", "climate_indices/kl")], DwdObservationMetadata)


@pytest.mark.parametrize(
    "value",
    [
        (Resolution.DAILY, "a", "b", "c"),
        (Resolution.DAILY, ""),
        ("kl", Resolution.DAILY),
    ],
)
def test_parse_parameters_gives_no_string_it_cannot_tell(value: object) -> None:
    """Test that nothing is suggested where the parts are not a resolution and its names."""
    with pytest.raises(TypeError) as excinfo:
        parse_parameters(value, DwdObservationMetadata)  # ty: ignore[invalid-argument-type]
    assert "Write '" not in str(excinfo.value)


def test_parse_parameters_deduplicated() -> None:
    """Test that a parameter requested twice, directly and via its dataset, is only returned once."""
    parameters = parse_parameters(
        ["daily/climate_summary", "daily/kl", "daily/kl/temperature_air_mean_2m"],
        DwdObservationMetadata,
    )
    assert parameters == [*DwdObservationMetadata.daily.climate_summary]


def test_parse_parameters_iterator() -> None:
    """Test that an iterator is not exhausted by the checks that classify the argument."""
    parameters = parse_parameters(iter(["daily/kl/temperature_air_mean_2m"]), DwdObservationMetadata)
    assert parameters == [DwdObservationMetadata.daily.climate_summary.temperature_air_mean_2m]


def test_parse_parameters_wrong_type() -> None:
    """Test that a parameter of an unsupported type is named as such."""
    with pytest.raises(TypeError, match="got int"):
        parse_parameters(1, DwdObservationMetadata)
    with pytest.raises(TypeError, match="expected the parts as strings, got _Unnamed"):
        parse_parameters([("daily", _Unnamed.ONE)], DwdObservationMetadata)


@pytest.mark.parametrize(
    "item",
    ["climate_summary", "CLIMATE_SUMMARY", "kl", "KL", " kl "],
)
def test_lookup_case_insensitive(item: str) -> None:
    """Test that item and attribute lookup accept either name in any case."""
    assert DwdObservationMetadata.daily[item] == DwdObservationMetadata.daily.climate_summary
    assert getattr(DwdObservationMetadata.daily, item) == DwdObservationMetadata.daily.climate_summary


@pytest.mark.parametrize(
    "lookup", [lambda: DwdObservationMetadata.daily["klx"], lambda: DwdObservationMetadata.daily.klx]
)
def test_lookup_suggests(lookup: object) -> None:
    """Test that a failed lookup suggests the closest name."""
    with pytest.raises((KeyError, AttributeError), match="Did you mean 'kl'"):
        lookup()


def test_parse_parameters_malformed_is_refused_like_an_unknown_one() -> None:
    """Test that a malformed parameter is refused, not answered with the others and a log line.

    A trailing separator is easy to produce from CLI or REST input and used to be answered with
    the whole dataset, then with the parameters next to it and no word of what was left out.
    """
    with pytest.raises(InvalidParameterError, match="'daily/kl/' could not be parsed as a parameter"):
        parse_parameters(["daily/kl/", "daily/solar"], DwdObservationMetadata)
    parameters = parse_parameters(["daily/kl/", "daily/solar"], DwdObservationMetadata, on_unknown="warn")
    assert parameters == [*DwdObservationMetadata.daily.solar]


def test_group_parameters_by_dataset_groups_a_dataset_asked_for_twice() -> None:
    """A dataset interleaved with another must form one group, not one per run.

    ``parse_parameters`` keeps the order the caller asked in, so ``itertools.groupby`` -- which
    only groups consecutive items -- split ``climate_summary`` into two groups here. Downstream
    that fetched and parsed it twice, and put a duplicate station row in the frames built from it.
    """
    parameters = parse_parameters(
        [
            "daily/kl/temperature_air_mean_2m",
            "daily/more_precip/precipitation_amount",
            "daily/kl/precipitation_amount",
        ],
        DwdObservationMetadata,
    )

    groups = group_parameters_by_dataset(parameters)

    assert [(dataset.name, [parameter.name for parameter in grouped]) for dataset, grouped in groups] == [
        ("climate_summary", ["temperature_air_mean_2m", "precipitation_amount"]),
        ("precipitation_more", ["precipitation_amount"]),
    ]


def test_a_dataset_lists_the_same_parameters_wherever_it_lists_them() -> None:
    """The iterator, `discover()` and the list of a failed lookup leave out the quality flags (GH-2641).

    The flags are in `dataset.parameters`, and a name asked for is found whatever it is, but a list of what the dataset
    offers had them in the message of a failed lookup, `quality_wind/qn_3` first, and not in the iterator.
    """
    dataset = DwdObservationMetadata.daily.climate_summary
    assert any(parameter.name.startswith("quality") for parameter in dataset.parameters)
    offered = [parameter.name for parameter in dataset]
    assert offered
    assert not any(name.startswith("quality") for name in offered)

    for lookup in (lambda: dataset["klx"], lambda: dataset.klx):
        with pytest.raises((KeyError, AttributeError)) as raised:
            lookup()
        # the 14 that fit, closest first, and none is a flag
        listed = str(raised.value).split("Available parameters (source code in brackets): ", 1)[1].rstrip("'\"")
        assert sorted(name.split(" (")[0] for name in listed.split(", ")) == sorted(offered)

    # a flag asked for by name is still found, and answered as a flag where it is requested
    assert dataset["quality_wind"] is dataset.quality_wind
    with pytest.raises(KeyError, match="is a quality flag"):
        DwdObservationMetadata.search_parameter(ParameterSearch("daily", "climate_summary", "quality_wind"))
