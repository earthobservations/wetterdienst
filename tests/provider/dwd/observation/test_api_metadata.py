# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tests for DWD observation metadata."""

import polars as pl
import pytest

from wetterdienst.exceptions import DownloadError, MetaFileNotFoundError, RequestError
from wetterdienst.provider.dwd.observation import (
    DwdObservationRequest,
)
from wetterdienst.util.network import File


def test_dwd_observation_metadata_discover_parameters() -> None:
    """Test DWD observation discover parameters."""
    metadata = DwdObservationRequest.discover()
    expected = {
        "1_minute": {
            "precipitation": [
                {
                    "name": "precipitation_amount",
                    "name_original": "rs_01",
                    "unit_type": "precipitation",
                    "unit": "millimeter",
                },
                {
                    "name": "precipitation_amount_droplet",
                    "name_original": "rth_01",
                    "unit_type": "precipitation",
                    "unit": "millimeter",
                },
                {
                    "name": "precipitation_amount_rocker",
                    "name_original": "rwh_01",
                    "unit_type": "precipitation",
                    "unit": "millimeter",
                },
                {
                    "name": "precipitation_index",
                    "name_original": "rs_ind_01",
                    "unit_type": "dimensionless",
                    "unit": "dimensionless",
                },
            ],
        },
    }
    # compare the fields this test is about rather than a serialised substring, which broke as soon
    # as discover() gained a key
    actual = {
        resolution: {
            dataset: [
                {k: p[k] for k in ("name", "name_original", "unit_type", "unit")} for p in described["parameters"]
            ]
            for dataset, described in entry["datasets"].items()
        }
        for resolution, entry in metadata.items()
        if resolution == "1_minute"
    }
    assert actual == expected
    # descriptions come from the source sheets and are reported alongside, at every level
    precipitation = metadata["1_minute"]["datasets"]["precipitation"]
    assert all(p["description"] for p in precipitation["parameters"])
    assert precipitation["description"]
    assert "06, 12 and 18 UTC" in metadata["subdaily"]["description"]


@pytest.mark.remote
def test_dwd_observation_metadata_describe_fields_kl_daily_english() -> None:
    """Test DWD observation describe fields for daily climate data."""
    metadata = DwdObservationRequest.describe_fields(
        dataset=("daily", "climate_summary"),
        period="recent",
    )
    assert list(metadata.keys()) == [
        "parameters",
        "quality_information",
    ]
    assert list(metadata["parameters"].keys()) == [
        "stations_id",
        "mess_datum",
        "qn_3",
        "fx",
        "fm",
        "qn_4",
        "rsk",
        "rskf",
        "sdk",
        "shk_tag",
        "nm",
        "vpm",
        "pm",
        "tmk",
        "upm",
        "txk",
        "tnk",
        "tgk",
    ]


@pytest.mark.remote
def test_dwd_observation_metadata_describe_fields_kl_daily_german() -> None:
    """Test metadata for daily climate data."""
    metadata = DwdObservationRequest.describe_fields(
        dataset=("daily", "climate_summary"),
        period="recent",
        language="de",
    )
    assert list(metadata.keys()) == [
        "parameters",
        "quality_information",
    ]
    assert list(metadata["parameters"].keys()) == [
        "stations_id",
        "mess_datum",
        "qn_3",
        "fx",
        "fm",
        "qn_4",
        "rsk",
        "rskf",
        "sdk",
        "shk_tag",
        "nm",
        "vpm",
        "pm",
        "tmk",
        "upm",
        "txk",
        "tnk",
        "tgk",
    ]


@pytest.mark.xfail
@pytest.mark.remote
def test_dwd_observation_metadata_describe_fields_solar_hourly() -> None:
    """Test metadata for hourly solar data."""
    metadata = DwdObservationRequest.describe_fields(
        dataset=("hourly", "solar"),
        period="recent",
        language="en",
    )

    assert list(metadata.keys()) == [
        "parameters",
        "quality_information",
    ]

    assert list(metadata["parameters"].keys()) == [
        "stations_id",
        "mess_datum",
        "qn_592",
        "atmo_strahl",
        "fd_strahl",
        "fg_strahl",
        "sd_strahl",
        "zenith",
    ]


@pytest.mark.xfail
@pytest.mark.remote
def test_dwd_observation_metadata_describe_fields_temperature_10minutes() -> None:
    """Test metadata for 10 minute temperature data."""
    metadata = DwdObservationRequest.describe_fields(
        dataset=("minute_10", "temperature_air"),
        period="recent",
    )

    assert list(metadata.keys()) == [
        "parameters",
        "quality_information",
    ]

    assert list(metadata["parameters"].keys()) == [
        "stations_id",
        "mess_datum",
        "qn",
        "pp_10",
        "tt_10",
        "tm5_10",
        "rf_10",
        "td_10",
    ]


def test_dwd_observation_no_declared_parameter_is_dropped() -> None:
    """Test that nothing is declared as a parameter and dropped from the data at the same time.

    A parameter listed in the metadata is offered everywhere the metadata is read -- `discover()`,
    the REST coverage endpoint, the MCP tools, the docs tables -- so dropping its column means
    advertising a field that answers every request with an empty frame. Seven did exactly that
    before this check existed.
    """
    from wetterdienst.provider.dwd.observation.metadata import DwdObservationMetadata  # noqa: PLC0415
    from wetterdienst.provider.dwd.observation.parser import DROPPABLE_PARAMETERS  # noqa: PLC0415

    declared = {
        (resolution.name, dataset.name, parameter.name_original)
        for resolution in DwdObservationMetadata
        for dataset in resolution
        for parameter in dataset.parameters
    }
    both = sorted(site for site in declared if site[2] in DROPPABLE_PARAMETERS)
    assert not both, f"declared as parameters but dropped from the data: {both}"


@pytest.mark.parametrize(
    ("resolution", "dataset", "original", "until"),
    [
        ("10_minutes", "temperature_extreme", "tx5_10", "2009"),
        ("hourly", "temperature_soil", "v_te002", "2019"),
    ],
)
def test_dwd_observation_a_parameter_of_the_historical_files_says_so(
    resolution: str, dataset: str, original: str, until: str
) -> None:
    """Test that a parameter only the historical files fill says where it ends (GH-2852).

    DWD's `recent` (and `now`) files carry `TX5_10` and `V_TE002` as `-999` at every station, as the
    historical files do from 2010 and 2020 on. The parameters stay declared, since the historical period
    delivers them, so what keeps a request for `recent` from reading as a failure is the description.
    """
    from wetterdienst.provider.dwd.observation.metadata import DwdObservationMetadata  # noqa: PLC0415

    parameter = next(p for p in DwdObservationMetadata[resolution][dataset].parameters if p.name_original == original)
    assert "Only the historical files carry a value" in parameter.description
    assert f"up to {until}" in parameter.description


class _Index:
    """Stand in for the lazy listing of a DWD directory, served from memory."""

    def __init__(self, filenames: list[str]) -> None:
        self._frame = pl.DataFrame({"filename": filenames, "url": [f"https://example.invalid/{f}" for f in filenames]})

    def collect(self, *, background: bool) -> pl.DataFrame:  # noqa: ARG002
        return self._frame


def _serve_listing(monkeypatch: pytest.MonkeyPatch, filenames: list[str]) -> None:
    monkeypatch.setattr(
        "wetterdienst.provider.dwd.observation.api._create_file_index_for_dwd_server",
        lambda **_kwargs: _Index(filenames),
    )


def test_describe_fields_without_a_published_description_is_the_upstream_gap(monkeypatch: pytest.MonkeyPatch) -> None:
    """DWD publishes no description PDF of the dataset: a gap at DWD, which no other request closes (GH-4896)."""
    _serve_listing(monkeypatch, ["readme.txt"])

    with pytest.raises(MetaFileNotFoundError, match="No en field description found"):
        DwdObservationRequest.describe_fields(("daily", "climate_summary"), "recent")


def test_describe_fields_with_a_period_the_dataset_lacks_is_a_request_error() -> None:
    """The caller's own mistake is a `RequestError`, a `ValueError` still, and no gap at DWD (GH-4896)."""
    with pytest.raises(RequestError, match="not available for dataset") as raised:
        DwdObservationRequest.describe_fields(("hourly", "cloud_type"), "now")

    assert not isinstance(raised.value, MetaFileNotFoundError)
    assert isinstance(raised.value, ValueError)


def test_describe_fields_in_a_language_that_is_not_offered_is_a_request_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """Another language is the caller's mistake, refused before anything is listed (GH-4920)."""

    def listed(**_kwargs: object) -> None:
        pytest.fail("the directory was listed for a language that is refused")

    monkeypatch.setattr("wetterdienst.provider.dwd.observation.api._create_file_index_for_dwd_server", listed)

    with pytest.raises(RequestError, match="Only language 'en' or 'de'"):
        DwdObservationRequest.describe_fields(("daily", "climate_summary"), "recent", language="fr")  # ty: ignore[invalid-argument-type]


@pytest.mark.parametrize(
    ("dataset", "match"),
    [
        (("daily", "nope"), "nope.*Available datasets"),
        (("nope", "climate_summary"), "nope.*Available resolutions"),
        (("daily", ""), "expected 'resolution/dataset'"),
    ],
)
def test_describe_fields_of_an_unknown_dataset_is_a_request_error(dataset: tuple[str, str], match: str) -> None:
    """A resolution or dataset DWD observation lacks is the caller's mistake, not a `KeyError` (GH-5234)."""
    with pytest.raises(RequestError, match=match) as raised:
        DwdObservationRequest.describe_fields(dataset, "recent")

    assert not str(raised.value).startswith(('"', "'("))


def test_describe_fields_with_a_period_the_dataset_lacks_names_the_dataset_and_no_more() -> None:
    """The message named the whole metadata of the dataset, thousands of characters (GH-5234)."""
    with pytest.raises(RequestError) as raised:
        DwdObservationRequest.describe_fields(("hourly", "cloud_type"), "now")

    assert str(raised.value) == "Period now not available for dataset hourly/cloud_type"


def test_describe_fields_of_a_listed_description_that_is_gone_is_the_upstream_gap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The listing is kept for a while, so it can name a file DWD has removed since (GH-5234)."""
    _serve_listing(monkeypatch, ["DESCRIPTION_x.pdf"])
    url = "https://example.invalid/DESCRIPTION_x.pdf"
    monkeypatch.setattr(
        "wetterdienst.util.pdf.download_file",
        lambda **_kwargs: File(url=url, content=FileNotFoundError(url), status=404),
    )

    with pytest.raises(MetaFileNotFoundError, match="field description of dataset climate_summary is gone"):
        DwdObservationRequest.describe_fields(("daily", "climate_summary"), "recent")


def test_describe_fields_keeps_another_failed_download_as_it_is(monkeypatch: pytest.MonkeyPatch) -> None:
    """A timeout is no gap at DWD: it stays the `DownloadError` it was."""
    _serve_listing(monkeypatch, ["DESCRIPTION_x.pdf"])
    url = "https://example.invalid/DESCRIPTION_x.pdf"
    monkeypatch.setattr(
        "wetterdienst.util.pdf.download_file",
        lambda **_kwargs: File(url=url, content=TimeoutError(), status=0),
    )

    with pytest.raises(DownloadError):
        DwdObservationRequest.describe_fields(("daily", "climate_summary"), "recent")
