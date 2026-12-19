# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Every GeoJSON wetterdienst writes is a `FeatureCollection` that RFC 7946 reads (GH-4891).

Until 0.205.0 the GeoJSON of `stations`, `values`, `interpolate` and `summarize` had no `type` at its top, since it was
`{"metadata": ..., "data": {"type": "FeatureCollection", ...}}`, and QGIS, geopandas and Leaflet refused it. The rules
are those of the RFC's sections 3.1 to 3.3, which a reader needs: the object has `type` `FeatureCollection` and a
`features` array; a feature has `type` `Feature`, a `geometry` that is null or a position of numbers (longitude within
-180 and 180, latitude within -90 and 90, an optional elevation), and `properties` an object or null; foreign members
(`metadata`, `settings`) are allowed (6.1) and no member is NaN or an infinity, which JSON does not have.

Held to the library, the REST API (the body is what the command line prints, `tests/ui`) and a `.geojson` file target.
"""

from __future__ import annotations

import json
import math
from typing import Any

import pytest

from tests.model.test_results import _every_result


def _is_position(position: object) -> bool:
    """Tell whether `position` is a position as RFC 7946 3.1.1 has it: two or three numbers, longitude first."""
    if not isinstance(position, list) or len(position) not in (2, 3):
        return False
    if not all(isinstance(number, int | float) and not isinstance(number, bool) for number in position):
        return False
    longitude, latitude = position[0], position[1]
    return math.isfinite(longitude) and math.isfinite(latitude) and -180 <= longitude <= 180 and -90 <= latitude <= 90


def check_feature_collection(document: Any) -> None:  # noqa: ANN401
    """Raise an `AssertionError` that says what in `document` an RFC 7946 reader would refuse."""
    assert isinstance(document, dict), "a GeoJSON text is one object"
    # 3.3: the top-level object is a FeatureCollection, and it says so
    assert document.get("type") == "FeatureCollection", f"no `type` of FeatureCollection at the top: {list(document)}"
    assert isinstance(document.get("features"), list), "a FeatureCollection has an array `features`"
    for index, feature in enumerate(document["features"]):
        where = f"feature {index}"
        assert isinstance(feature, dict), where
        assert feature.get("type") == "Feature", f"{where} has no `type` of Feature"
        # 3.2: both members are there, the geometry null for an unlocated feature
        assert "geometry" in feature, f"{where} has no `geometry`"
        geometry = feature["geometry"]
        if geometry is not None:
            assert geometry.get("type") == "Point", f"{where}: the geometry of a station is a Point"
            assert _is_position(geometry.get("coordinates")), f"{where}: {geometry.get('coordinates')} is no position"
        assert "properties" in feature, f"{where} has no `properties`"
        assert feature["properties"] is None or isinstance(feature["properties"], dict), where


def _read_strictly(text: str) -> Any:  # noqa: ANN401
    """Parse as a strict reader does: `NaN`, `Infinity` and `-Infinity` are no JSON."""

    def refuse(constant: str) -> None:
        msg = f"{constant} is no JSON"
        raise AssertionError(msg)

    return json.loads(text, parse_constant=refuse)


def _at_one_time(document: dict[str, Any]) -> dict[str, Any]:
    """Give the collection as it is but for the time its block was made."""
    if "metadata" not in document:
        return document
    return {**document, "metadata": {**document["metadata"], "retrieved_at": None}}


@pytest.mark.parametrize("name", ["stations", "values", "interpolated", "summarized"])
@pytest.mark.parametrize("with_metadata", [False, True])
def test_to_geojson_is_a_feature_collection(name: str, *, with_metadata: bool) -> None:
    """The text of `to_geojson` is the collection, with the block a foreign member where it is asked for."""
    result: Any = _every_result()[name]

    document = _read_strictly(result.to_geojson(with_metadata=with_metadata))

    check_feature_collection(document)
    collection = _read_strictly(json.dumps(result.to_ogc_feature_collection(with_metadata=with_metadata)))
    # two asks of the same thing differ in the time of the block only
    assert _at_one_time(document) == _at_one_time(collection)
    assert document["features"], "the stations of the fixture are in it"
    assert ("metadata" in document) is with_metadata
    # the type comes first, as a reader that stops at it needs
    assert next(iter(document)) == "type"


@pytest.mark.parametrize("name", ["stations", "values", "interpolated", "summarized"])
def test_a_station_is_named_station_id_as_everywhere_else(name: str) -> None:
    """`station_id` in `properties`, the name of JSON, CSV and the frames; `id` is gone (GH-4891)."""
    result: Any = _every_result()[name]

    for feature in result.to_ogc_feature_collection()["features"]:
        assert "station_id" in feature["properties"]
        assert "id" not in feature["properties"]


@pytest.mark.parametrize("name", ["stations", "values", "interpolated", "summarized"])
def test_a_geojson_file_is_the_same_collection(name: str, tmp_path: Any) -> None:  # noqa: ANN401
    """`file://x.geojson` holds what `to_geojson` returns, the document a GIS opens."""
    result: Any = _every_result()[name]
    path = tmp_path / "result.geojson"

    result.to_target(f"file://{path}")

    written = _read_strictly(path.read_text(encoding="utf-8"))
    check_feature_collection(written)
    assert written == _read_strictly(result.to_geojson())


def test_the_checker_refuses_what_a_reader_refuses() -> None:
    """The check is no formality: the shape of 0.205.0 and each missing member fail it."""
    feature = {"type": "Feature", "geometry": {"type": "Point", "coordinates": [13.5, 48.8]}, "properties": {}}
    check_feature_collection({"type": "FeatureCollection", "features": [feature]})
    check_feature_collection({"type": "FeatureCollection", "features": [{**feature, "geometry": None}]})
    refused = [
        {"metadata": {}, "data": {"type": "FeatureCollection", "features": [feature]}},
        {"type": "FeatureCollection"},
        {"type": "FeatureCollection", "features": [{"geometry": None, "properties": {}}]},
        {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {}}]},
        {"type": "FeatureCollection", "features": [{"type": "Feature", "geometry": None}]},
        {
            "type": "FeatureCollection",
            "features": [{**feature, "geometry": {"type": "Point", "coordinates": [48, 200]}}],
        },
        {"type": "FeatureCollection", "features": [{**feature, "geometry": {"type": "Point", "coordinates": [1]}}]},
        [feature],
    ]
    for document in refused:
        with pytest.raises(AssertionError):
            check_feature_collection(document)
