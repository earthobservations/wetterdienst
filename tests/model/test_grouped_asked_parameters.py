# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""A grouped dataset tidies and shapes only the parameters a request asked for, and answers the same (GH-4676).

A grouped dataset is one file of every parameter, which the provider hands over whole. What the core does not need is
not tidied (`DwdObservationValues._tidy_up_df`) or shaped (`shape_provider_frame`, ``only``), and what a check reads
beside a parameter that was asked for (`JudgePlan.read_beside`) still is. None of it may change a value, a flag or a
row of the answer: each test compares the answer of a request for some parameters with the rows of the same parameters
in the answer of a request for the whole dataset, which has nothing left out.
"""

from __future__ import annotations

import datetime as dt
from typing import TYPE_CHECKING

import polars as pl
import pytest

from tests.model.test_relations import MAX, MEAN, MIN, _daily_product
from tests.provider.value_stubs import _dwd_observation
from wetterdienst.model.metadata import DatasetModel
from wetterdienst.model.result import StationsFilter, StationsResult
from wetterdienst.model.values import declared_names_of, grouped_read, shape_provider_frame
from wetterdienst.provider.dwd.observation import DwdObservationRequest
from wetterdienst.provider.dwd.observation.api import DwdObservationValues

if TYPE_CHECKING:
    from collections.abc import Collection

UTC = dt.UTC

#: five days of `daily/more_precip`: a sentinel in the form and in the snow depth, a gap, a quality flag that changes
MORE_PRECIP = (
    "STATIONS_ID;MESS_DATUM;QN_6;RS;RSF;SH_TAG;NSH_TAG;eor\n"
    "      44;20250101;      10;   1.2;   6;   0;   0;eor\n"
    "      44;20250102;      10;   0.0;   0;  -999;   0;eor\n"
    "      44;20250103;       3;  12.5;   8;   4;   2;eor\n"
    "      44;20250104;       3;      ;  -999;   4;   0;eor\n"
    "      44;20250105;       1;   0.3;   6;   2;   1;eor\n"
)
PRECIPITATION = ("daily", "precipitation_more", "precipitation_amount")
FORM = ("daily", "precipitation_more", "precipitation_form")
SNOW = ("daily", "precipitation_more", "snow_depth")


def _more_precip(
    monkeypatch: pytest.MonkeyPatch, parameters: list[tuple[str, ...]] | None, *, drop_nulls: bool = True
) -> pl.DataFrame:
    return _dwd_observation(
        monkeypatch, "daily", "precipitation_more", MORE_PRECIP, parameters=parameters, drop_nulls=drop_nulls
    )


def _rows_of(df: pl.DataFrame, parameters: Collection[str]) -> pl.DataFrame:
    return df.filter(pl.col("parameter").is_in(parameters))


@pytest.mark.parametrize("drop_nulls", [True, False])
@pytest.mark.parametrize("asked", [[PRECIPITATION], [FORM], [SNOW], [PRECIPITATION, SNOW]])
def test_a_request_for_some_parameters_is_the_rows_of_them_in_the_whole_dataset(
    monkeypatch: pytest.MonkeyPatch, asked: list[tuple[str, ...]], *, drop_nulls: bool
) -> None:
    """Flags, `raw:` tokens and nulls of an asked parameter are those it has beside the three that were left out."""
    whole = _more_precip(monkeypatch, None, drop_nulls=drop_nulls)
    some = _more_precip(monkeypatch, asked, drop_nulls=drop_nulls)
    names = {parameter[2] for parameter in asked}
    assert set(some["parameter"].to_list()) == names
    expected = _rows_of(whole, names)
    assert not expected.is_empty()
    assert some.equals(expected)
    # the sentinels the file writes are told as the source wrote them, of the parameter that has one
    if not drop_nulls:
        for parameter in (FORM, SNOW):
            if parameter in asked:
                flags = some.filter(pl.col("parameter") == parameter[2])["quality_flags"].drop_nulls().to_list()
                assert any("raw:-999" in flag for flag in flags), parameter


#: three months of `monthly/more_precip` (QN_6 beside its four parameters, stamped by a begin and an end)
MONTHLY_MORE_PRECIP = (
    "STATIONS_ID;MESS_DATUM_BEGINN;MESS_DATUM_ENDE;QN_6;MO_NSH;MO_RR;MO_SH_S;MX_RS;eor\n"
    "      44;20250101;20250131;      10;   2;  41.2;   9;  12.5;eor\n"
    "      44;20250201;20250228;       3;-999;  -999;  14;   8.0;eor\n"
    "      44;20250301;20250331;       3;   0;  22.0;-999;   5.1;eor\n"
)


@pytest.mark.parametrize("drop_nulls", [True, False])
@pytest.mark.parametrize("parameter", ["precipitation_amount", "snow_depth_sum", "precipitation_amount_max"])
def test_a_monthly_request_for_one_parameter_is_its_rows_in_the_whole_dataset(
    monkeypatch: pytest.MonkeyPatch, parameter: str, *, drop_nulls: bool
) -> None:
    """The same of a monthly dataset, whose quality column is QN_6 and whose stamps are a begin and an end."""
    whole = _dwd_observation(monkeypatch, "monthly", "precipitation_more", MONTHLY_MORE_PRECIP, drop_nulls=drop_nulls)
    one = _dwd_observation(
        monkeypatch,
        "monthly",
        "precipitation_more",
        MONTHLY_MORE_PRECIP,
        parameters=[("monthly", "precipitation_more", parameter)],
        drop_nulls=drop_nulls,
    )
    expected = _rows_of(whole, [parameter])
    assert not expected.is_empty()
    assert one.equals(expected)


def test_the_tidy_up_of_a_dataset_is_handed_only_the_parameters_that_are_read(monkeypatch: pytest.MonkeyPatch) -> None:
    """The four parameters of the dataset are in the file, and the tidy-up is made of the one that was asked for."""
    tidied: list[list[str]] = []
    tidy = DwdObservationValues._tidy_up_df  # noqa: SLF001

    def spy(df: pl.DataFrame, only: Collection[str] | None = None) -> pl.DataFrame:
        out = tidy(df, only)
        tidied.append(sorted(out["parameter"].unique().to_list()))
        return out

    monkeypatch.setattr(DwdObservationValues, "_tidy_up_df", staticmethod(spy))
    _more_precip(monkeypatch, [PRECIPITATION])
    assert tidied == [["rs"]]
    tidied.clear()
    _more_precip(monkeypatch, None)
    assert tidied == [["nsh_tag", "rs", "rsf", "sh_tag"]]


def test_a_request_for_a_parameter_the_file_does_not_have_is_empty_as_it_was(monkeypatch: pytest.MonkeyPatch) -> None:
    """A station whose file lacks the asked column has no row of it, however many of the others it has."""
    product = "STATIONS_ID;MESS_DATUM;QN_6;RSF;SH_TAG;NSH_TAG;eor\n      44;20250101;      10;   6;   0;   0;eor\n"
    df = _dwd_observation(
        monkeypatch, "daily", "precipitation_more", product, parameters=[PRECIPITATION], drop_nulls=False
    )
    assert df.is_empty()


@pytest.mark.parametrize("asked", [MAX, MEAN, MIN, "wind_gust_max", "pressure_air_site_mean"])
def test_a_relation_between_parameters_of_one_dataset_applies_when_one_of_them_is_asked(
    monkeypatch: pytest.MonkeyPatch, asked: str
) -> None:
    """The maximum below the mean is told whichever of the pair is asked, with the partner read and not returned."""
    product = _daily_product("20250101", TXK="10.0", TMK="12.0", TNK="5.0", FX="3.0", FM="9.0")
    whole = _dwd_observation(monkeypatch, "daily", "climate_summary", product, drop_nulls=False)
    alone = _dwd_observation(
        monkeypatch,
        "daily",
        "climate_summary",
        product,
        parameters=[("daily", "climate_summary", asked)],
        drop_nulls=False,
    )
    assert alone["parameter"].to_list() == [asked]
    assert alone.equals(_rows_of(whole, [asked]))
    if asked == MAX:
        assert "suspect:relations" in alone["quality_flags"].to_list()[0]


def test_the_core_shapes_only_the_rows_of_the_parameters_it_is_told_to() -> None:
    """`shape_provider_frame` with ``only`` is the frame without them, down to the name of one in another casing."""
    dataset = DwdObservationRequest(parameters=[("daily", "precipitation_more")]).parameters[0].dataset
    assert isinstance(dataset, DatasetModel)
    df = pl.DataFrame(
        {
            "parameter": ["rs", "RSF", "sh_tag", "rs", "unknown"],
            "timestamp": [dt.datetime(2025, 1, d, tzinfo=UTC) for d in (1, 1, 1, 2, 2)],
            "value": ["1.0", "2.0", "3.0", "4.0", "5.0"],
            "quality_flags": ["a", "b", "c", "d", "e"],
        }
    )
    whole = shape_provider_frame(df, station_id="44", dataset=dataset)
    some = shape_provider_frame(df, station_id="44", dataset=dataset, only={"rs", "rsf"})
    assert some.equals(whole.filter(pl.col("parameter").is_in(["rs", "rsf"])))
    assert some["parameter"].to_list() == ["rs", "rsf", "rs"]
    none = shape_provider_frame(df, station_id="44", dataset=dataset, only={"nsh_tag"})
    assert none.is_empty()
    assert none.schema == whole.schema
    assert declared_names_of(["RSF", "rs", "unknown"], dataset) == {"RSF": "rsf"}


def _values_of_a_dataset() -> tuple[DwdObservationValues, DatasetModel]:
    request = DwdObservationRequest(parameters=[("daily", "precipitation_more")])
    dataset = request.parameters[0].dataset
    values = DwdObservationValues(
        _sr=StationsResult(
            request=request, df=pl.DataFrame(), _df_all=pl.DataFrame(), _stations_filter=StationsFilter.ALL
        ),
    )
    return values, dataset


def test_nothing_is_asked_of_a_dataset_outside_the_call_of_the_core() -> None:
    """A provider called by hand, or by a parameter, tidies everything: only the core's own call names what is read."""
    assert grouped_read() is None


def test_what_is_read_is_named_during_the_call_of_the_core_and_only_then(monkeypatch: pytest.MonkeyPatch) -> None:
    """The collection sees the parameters that are read, and the next call, or a provider by hand, sees none."""
    seen: list[frozenset[str] | None] = []

    def collect(self, station_id: str, parameter_or_dataset) -> pl.DataFrame:  # noqa: ANN001, ARG001
        seen.append(grouped_read())
        return pl.DataFrame()

    monkeypatch.setattr(DwdObservationValues, "_collect_station_parameter_or_dataset", collect)
    values, dataset = _values_of_a_dataset()
    values._collect_grouped_dataset("00044", dataset, {"rs", "sh_tag"})  # noqa: SLF001
    assert seen == [frozenset({"rs", "sh_tag"})]
    assert grouped_read() is None


def test_what_is_read_is_forgotten_when_the_collection_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    """A collection that fails leaves nothing behind for the next one to be cut by."""

    def collect(self, station_id: str, parameter_or_dataset) -> pl.DataFrame:  # noqa: ANN001, ARG001
        assert grouped_read() == frozenset({"rs"})
        message = "the download failed"
        raise RuntimeError(message)

    monkeypatch.setattr(DwdObservationValues, "_collect_station_parameter_or_dataset", collect)
    values, dataset = _values_of_a_dataset()
    with pytest.raises(RuntimeError, match="the download failed"):
        values._collect_grouped_dataset("00044", dataset, {"rs"})  # noqa: SLF001
    assert grouped_read() is None
