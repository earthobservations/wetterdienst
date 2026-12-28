# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The options renamed before 1.0 (GH-5183), old name to new, for every surface.

It imports nothing of the library, as the command line reads it for every command line with an option.
"""

from collections.abc import Callable, Mapping

#: the options renamed, old name to new. `skip_empty` and `skip_threshold` became one (`min_coverage`), which is told
#: by `coverage_hint`, so they are not in this table
RENAMED_OPTIONS: dict[str, str] = {
    "geo_station_distance_homogeneous": "estimate_radius_smooth",
    "geo_station_distance_heterogeneous": "estimate_radius_patchy",
    "geo_station_distance": "estimate_radius",
    "geo_station_distance_resolution_factors": "estimate_radius_factors",
    "geo_use_nearby_station_distance": "estimate_nearby_radius",
    "skip_criteria": "min_coverage_by",
    "limits": "value_limits",
    "station_window_end_buffer": "station_end_tolerance_days",
}

#: the two options `min_coverage` replaced, and every old name an `Options` or a `WD_TS_*` variable may still hold
COVERAGE_OPTIONS = ("skip_empty", "skip_threshold")
OLD_OPTIONS = (*COVERAGE_OPTIONS, *RENAMED_OPTIONS)

#: what the default of `skip_threshold` was, which `skip_empty` alone meant
SKIP_THRESHOLD_DEFAULT = 0.95


def _radius_parameters(prefix: str) -> dict[str, str]:
    return {
        f"{prefix}_station_distance": "estimate_radius",
        f"{prefix}_station_distance_homogeneous": "estimate_radius_smooth",
        f"{prefix}_station_distance_heterogeneous": "estimate_radius_patchy",
    }


_VALUES_PARAMETERS = {
    "skip_criteria": "min_coverage_by",
    "limits": "value_limits",
    "station_window_end_buffer": "station_end_tolerance_days",
}
_INTERPOLATE_PARAMETERS = {
    **_radius_parameters("interpolation"),
    "use_nearby_station_distance": "estimate_nearby_radius",
}
_SUMMARIZE_PARAMETERS = _radius_parameters("summary")

#: the query parameters of the REST API that were renamed (GH-5183), by route, old name to new. The REST API reads
#: these until 1.0 (`ui.renamed_query`), the command line and the MCP tools refuse them and name the new one. The
#: two of `skip_empty` are not here, as they become one parameter (`COVERAGE_OPTIONS`)
RENAMED_OPTION_PARAMETERS: dict[str, dict[str, str]] = {
    "stations": {"station_window_end_buffer": "station_end_tolerance_days"},
    "values": _VALUES_PARAMETERS,
    "interpolate": _INTERPOLATE_PARAMETERS,
    "summarize": _SUMMARIZE_PARAMETERS,
    "settings": {**_VALUES_PARAMETERS, **_INTERPOLATE_PARAMETERS, **_SUMMARIZE_PARAMETERS},
}

#: the routes that took `skip_empty` and `skip_threshold`
ROUTES_WITH_COVERAGE = ("values", "settings")


def _is_zero(value: object) -> bool:
    try:
        return float(str(value)) == 0
    except ValueError:
        return False


def coverage_hint(
    given: Mapping[str, object],
    spell: Callable[[str, object], str],
    off: str = "leave it out",
    *,
    variables: bool = False,
) -> str:
    """Say what to write instead of `skip_empty` and `skip_threshold`, with the caller's own values.

    `given` holds the old names the caller used, with the value of each (a `skip_criteria` beside them is not looked
    at). `spell` writes the new option with a value as the surface does, `off` says what to do where nothing is to be
    skipped. A `skip_threshold` without `skip_empty` had an effect only where `WD_TS_SKIP_EMPTY` turned it on.
    With `variables` the old names are those of `WD_TS_*` variables, where a threshold that the host did not switch
    on was still the share of every call that gave `skip_empty=true`.
    """
    skip = given.get("skip_empty")
    threshold = given.get("skip_threshold")
    names = " and ".join(name for name in COVERAGE_OPTIONS if name in given)
    verb = "were" if " and " in names else "was"
    if "skip_empty" not in given and (str(threshold).strip().lower() in {"none", ""} or _is_zero(threshold)):
        return f"{names} {verb} replaced by min_coverage: {off}"
    skip_off = str(skip).strip().lower() in {"0", "off", "f", "false", "n", "no", "none", ""}
    # as a variable, a threshold was the share of every call that turned skipping on, whatever the host left it at
    if variables and ("skip_empty" not in given or skip_off) and threshold is not None and not _is_zero(threshold):
        # no `skip_empty` in these words: the caller writes the variable's name over every one of them
        for_all = (
            f"Where WD_TS_SKIP_EMPTY turned it on for every call, write {spell('min_coverage', threshold)}, else {off}"
            if "skip_empty" not in given
            else f"No other call skipped anything, so {off}"
        )
        return (
            f"{names} {verb} replaced by min_coverage: the threshold was the share of a call that turned skipping on "
            f"itself, so give such a call min_coverage={threshold}. {for_all}"
        )
    if "skip_empty" not in given:
        return (
            f"{names} {verb} replaced by min_coverage: without skip_empty a threshold had an effect only where "
            f"WD_TS_SKIP_EMPTY turned it on. Where it did not, {off}; where it did, or to skip the stations below "
            f"that share, write {spell('min_coverage', threshold)}"
        )
    if skip_off:
        return f"{names} {verb} replaced by min_coverage, and nothing was to be skipped: {off}"
    share = SKIP_THRESHOLD_DEFAULT if threshold is None else threshold
    return f"{names} {verb} replaced by min_coverage: write {spell('min_coverage', share)}"
