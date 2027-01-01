# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The warning codes of an answer, each with what it means and what to do about it (GH-3419).

An answer's `metadata.warnings` name what it is missing, or what a caller should read twice, by a `code` that stays
(`util/response_warnings.py`). This is the list of those codes: `uv run poe docs:generate` writes the entries of the
page `docs/usage/warnings.md` from it (its `warning-codes` directive), with one anchor for each code, and
`tests/test_warning_codes_documented.py` holds it to the code in both directions: a code that is told and has no
entry fails, and so does an entry no code tells.

The errors of the REST API are not here. They are problems with a `type` of their own and a status
(`ui/problems.py`, `PROBLEMS`), which `docs/usage/restapi/errors.md` lists and its own test holds.

What a text says is true of the code that tells the code. A new code is an entry here, in the group it belongs to,
written from the place that raises it. Nothing here imports anything of the library: the command line's start and
`import wetterdienst` stay as light as they were.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class WarningCode:
    """One code of `metadata.warnings`: what it says, where it is told and what a caller can do about it."""

    #: the `code` of the warning, as the answer has it, which is also the anchor of its entry in the docs
    code: str
    #: the `slug` of the group of `WARNING_GROUPS` the code is listed under
    group: str
    #: what the warning says, in the terms of the answer
    meaning: str
    #: what the caller can do, or that there is nothing to do and why
    what_to_do: str
    #: the requests and surfaces that tell it: only those it can appear on, as far as the code that tells it knows
    where: str
    #: pages of the docs that say more, as `(title, path)`; the path is from the root of `docs/`
    see: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class WarningGroup:
    """A kind of warning, to read the list by."""

    slug: str
    title: str
    intro: str


#: the groups of the page, in its order
WARNING_GROUPS: tuple[WarningGroup, ...] = (
    WarningGroup(
        "stations",
        "Which stations were read",
        "The selection of stations is not the answer's: a station named is not there, the window leaves one out, or "
        "nothing was read.",
    ),
    WarningGroup(
        "parameters",
        "Parameters and periods",
        "The request asked for something that does not apply, or that the source does not hold.",
    ),
    WarningGroup(
        "source",
        "Files and the source",
        "The provider did not or could not give everything, so the answer may be missing values it would have.",
    ),
    WarningGroup(
        "nulls",
        "Readings that are null",
        "A value is null although the source wrote something there. Each of these counts the readings for the whole "
        "request and names the first stations that have some.",
    ),
    WarningGroup(
        "size",
        "The size and time of an answer",
        "The answer is a part of what matched, by a limit of the request or of the surface.",
    ),
    WarningGroup(
        "statistics",
        "Statistics and flagged readings",
        "What a group of `statistics`, or a row that was put first, is made of.",
    ),
    WarningGroup(
        "estimates",
        "Estimates",
        "`interpolate` and `summarize` give a reason where the answer is empty or null, or built on less than the "
        "source holds.",
    ),
    WarningGroup(
        "lists",
        "Lists of stations and networks",
        "A list, or a network of a search, could not be read in full.",
    ),
    WarningGroup(
        "places",
        "Alerts, storm cells and radar",
        "An empty answer for a place is rarely an all-clear, and an old scan or run is no picture of now.",
    ),
)

_COUNTED = "The warning is for the whole request, never one for each station: the message gives the total."

WARNING_CODES: tuple[WarningCode, ...] = (
    # -- which stations were read
    WarningCode(
        "unknown-station",
        "stations",
        "A station id the request named is no station of the network for the requested parameters and periods: an "
        "id of `stations`, or a `wmo_id`, `wigos_id` or `icao_id`. It is left out of the answer. For `issues` it is "
        "a station that the product (DWD DMO's, or MOSMIX-L) does not cover, so its runs are `[]`.",
        "Check the id: `stations` lists the stations of the network, and `station-ids` finds the networks that "
        "have a WMO, WIGOS or ICAO id.",
        "Every request that selects stations by id, and `issues`. Not `interpolate` or `summarize` at a station, "
        "where an unknown id is an error.",
        see=(("Find a station by id", "usage/station_ids.md"),),
    ),
    WarningCode(
        "station-without-rows",
        "stations",
        "Stations the request named by id (`stations`, `wmo_id`, `wigos_id` or `icao_id`) returned no rows while "
        "other named stations did. Where at least one named station was read, it also names the ones that were not "
        "read at all, because their station list begins after the window's end: naming a station by id does not read "
        "one of those. `stations` has their ids, the first ten.",
        "Look at the window and at what the message says narrowed the request (`periods`, a run, a lead time): the "
        "values may be in what was left out. A station with no value in the window has none to return.",
        "`values` and `statistics` for stations named by id. A point, a bounding box, a name, `all`, `interpolate` "
        "and `summarize` do not tell it: empty stations are their ordinary case.",
    ),
    WarningCode(
        "stations-outside-window",
        "stations",
        "Stations of the selection are not read because the window leaves them out: their station list ends more "
        "than 366 days before the window (732 for annual data), or begins after it. The answer has none of their "
        "rows. The message gives how many of how many, and names the first ten of each kind.",
        "To read a station whose list ended before the window, name it by id (`stations`). A station whose list "
        "begins after the window is not read even then.",
        "`values` and `statistics`. Not told for ids, a `rank` or a `name`.",
        see=(("Which stations are read", "usage/restapi/limits.md#which-stations-are-read"),),
    ),
    WarningCode(
        "no-station-read",
        "stations",
        "The walk of a `values` or `statistics` request ran to its end and read no station, so the answer has no "
        "rows. Every station of the selection was left out because its station list begins after the window, or the "
        "selection holds no station: a name, a bounding box, a distance, a region, an SQL filter (command line and "
        "library) or a network list that matches or holds none. The request did not fail.",
        "Read the message: it names the stations and says whether the window or the selection is the cause. Move "
        "the window, or change the selection.",
        "`values` and `statistics`. Not told where `stations-outside-window`, `unknown-station`, "
        "`positions-unavailable` or `file-skipped` already says it, nor for `interpolate` and `summarize`.",
        see=(("Which stations are read", "usage/restapi/limits.md#which-stations-are-read"),),
    ),
    WarningCode(
        "station-skipped",
        "stations",
        "A station is left out because the share of actual values in its rows is below `min_coverage`.",
        "Lower `min_coverage`, or leave it out, to have the station's rows.",
        "Requests that read values, with `min_coverage`; `drop_nulls` does not matter.",
    ),
    WarningCode(
        "positions-unavailable",
        "stations",
        "A search by place (`rank`, `distance` or a bounding box), or `interpolate` or `summarize` by a point, finds "
        "no station of a network or dataset whose source gives its stations no position: `dwd/pollen`, and "
        "`monthly/climate_correction_factor` of `dwd/derived`. No station is near or far; the data has no place. "
        "The stations of the other datasets of the request are found.",
        "Find the stations by `name`, or by id (`stations`); `monthly/climate_correction_factor` has no station "
        "names, so by id only.",
        "Searches by place and estimates by a point on those networks. A search by name or id, and the whole list, "
        "do not tell it.",
    ),
    # -- parameters and periods
    WarningCode(
        "parameter-without-rows",
        "parameters",
        "The request succeeded and the answer has no values of a parameter that was asked for, at any station: the "
        "source holds none of it in the window, or, for a monthly or annual parameter, the window holds no moment its "
        "values are dated at. It carries `parameter` and the stations it was asked at, the first ten. For a dataset "
        "asked for whole it is told only where no station has a row of any of its parameters. The message gives the "
        "window, where the request has one, and says where the request narrowed itself (`periods`, a run, a lead "
        "time). A monthly or annual value is dated 00:00 UTC on the first day of its month or year: where the window "
        "lies inside one and does not hold that moment, the message says so instead of blaming the source, and names "
        "the month or year to ask.",
        "It is no failure: do not ask again in a loop. Widen the window, or ask for the other period, run or lead "
        "time the message names, or for the month or year it names. A source that is behind cannot be told from one "
        "that never reports the parameter.",
        "`values` and `statistics`. Not told for `interpolate` and `summarize`, for which a station without a "
        "parameter is the ordinary case.",
    ),
    WarningCode(
        "parameter-ended",
        "parameters",
        "The window reaches years in which the source no longer publishes a parameter (the hourly "
        "`pressure_air_site` of `chmi/observation` after 2024), so there are no values of it from the first of them "
        "on. The message says what the source publishes instead.",
        "Shorten the window to the years the source publishes.",
        "`values`, `statistics`, `interpolate` and `summarize` of `chmi/observation`.",
    ),
    WarningCode(
        "period-not-published",
        "parameters",
        "A period in `periods` is not published for the requested datasets, so it is skipped. The message lists the "
        "periods that are. Where none of the periods asked for is published the request fails instead.",
        "Ask for one of the periods the message lists, or leave `periods` out.",
        "Every request that takes `periods`.",
    ),
    WarningCode(
        "period-not-narrowing",
        "parameters",
        "The provider does not read its data per period, so asking for these `periods` does not narrow what is "
        "returned: every period the requested datasets publish is read.",
        "Leave `periods` out, it has no effect for this provider.",
        "Every request that takes `periods`, for a provider that does not read per period.",
    ),
    WarningCode(
        "deprecated-parameter",
        "parameters",
        "The request used the old name of a parameter that was renamed, which is accepted as an alias, or gave a "
        "parameter that is gone and ignored until 1.0 (`min_gain_of_value_pairs`, `num_additional_stations`). For a "
        "rename the message gives the new name, the release that renamed it, and the earliest release that may remove "
        "the alias: an alias lasts at least two minor releases and is removed only in a major release. No alias is "
        "declared today: a name renamed before 1.0 is refused with an error that names the new one, so as for a rename "
        "this warning begins with the first one after 1.0.",
        "Use the new name, or leave the ignored parameter out. A REST answer to an old name carries the `Deprecation` "
        "header as well, and Python a `DeprecationWarning`.",
        "Every request that names a parameter.",
        see=(("Parameter names", "usage/compatibility.md#parameter-names-units-and-timestamps"),),
    ),
    WarningCode(
        "deprecated-option",
        "parameters",
        "The request named a query parameter as it was called before 1.0.0, such as `skip_empty` or `limits`. It was "
        "read as the parameter the message gives. The answer carries the `Deprecation` header as well.",
        "Write the new name. The old names are read until 1.0.0.",
        "REST requests to `stations`, `values`, `interpolate`, `summarize` and `settings`.",
        see=(("Renamed options", "usage/settings.md#renamed-options"),),
    ),
    # -- files and the source
    WarningCode(
        "file-skipped",
        "source",
        "The answer may be missing values for want of a file the provider let go: a download that failed or was "
        "refused, a file withdrawn since the listing, an error page or an empty body answered in its place, a file "
        "that would not parse, a file that holds nothing of the station (`dwd/pollen`, `dwd/uvi`), or a directory "
        "found empty. The walk of values tells one warning for the request, with the stations whose file was let go "
        "(the first ten) and the datasets read at them. The lookup of the stations of `dwd/observation`, "
        "`dwd/derived` and `hungaromet/observation` also tells it, without stations and once for each directory, "
        "for a directory of the source that is missing or empty, and for `dwd/observation` one that lists no "
        "description of its stations. "
        "`history` of `dwd/observation` tells it once for each directory that came back empty or missing, with the "
        "stations whose history was not read (the first ten). `dwd/road` tells it, without stations, for a group "
        "report withdrawn since it was listed.",
        "For a failed download, a withdrawn file, an error page, an empty directory or a directory without its "
        "description, try again later. For a "
        "refused download, a file that would not parse and a file with no forecast of the station retrying will not "
        "help: report it to the provider.",
        "`values` and `statistics`, for the providers that tell the walk of a file they let go (they are listed under "
        "partial answers); the lookup of the stations of `dwd/observation`, `dwd/derived` and "
        "`hungaromet/observation`, for any request; "
        "the station list of `dwd/road`; `history` of `dwd/observation`. Not for each "
        "station of `interpolate` and `summarize`: `source-data-left-out`.",
        see=(("Files that were let go", "usage/restapi/partial-answers.md#files-that-were-let-go"),),
    ),
    WarningCode(
        "source-fallback",
        "source",
        "The provider read the file of some stations from its secondary source because the first failed: for the "
        "daily data of `noaa/ghcn` the file of NCEI could not be read and the values are those of the AWS mirror, "
        "whose files of some stations are older, so the most recent days may be missing. The message gives how many "
        "stations and names the first ten. A 429 is never a fallback.",
        "If the most recent days matter, ask again later where the message says the failure may heal: a refused "
        "download of NCEI's file stays refused.",
        "`values`, `statistics`, `interpolate` and `summarize` of `noaa/ghcn`.",
    ),
    WarningCode(
        "unreadable-timestamp",
        "source",
        "Rows of a file were not read because the date they carry is no time of day: the hourly file of `noaa/ghcn` "
        "for Tokyo (`JAI0000RJTD`) holds a row dated `T24:00:00` on the third of each month from April to December "
        "2026, between the rows of 23:00 and of the next 00:00 and with values of neither. The count is of the rows of "
        "the files read, whatever the window and the parameters asked for, so the answer may hold every reading it "
        "could. The message gives how many rows and names the first stations. " + _COUNTED,
        "Nothing: the readings of the hours around the row are in the answer, and the row is no reading of any of "
        "them. A file in which more than half of the rows, or of the last thousand, are no time of day is not read "
        "at all (a 502): the format has changed.",
        "`values`, `statistics`, `interpolate` and `summarize` of the hourly data of `noaa/ghcn`.",
    ),
    WarningCode(
        "other-window-left-out",
        "source",
        "The source has no value of the window a parameter is on some dates, and the answer leaves them out, since "
        "a value of another window would be wrong under the parameter's name. `metno/frost` keeps more than one "
        "series of the daily and monthly precipitation and mean temperature and of the daily temperature extremes, "
        "and holds values of the other series for those dates; `metoffice/observation` has days with only one of "
        "the two 12 hour windows its daily temperature needs, and holds no value of the 24 hours for them (the "
        "one day the next release completes, 1 January after the last release, is `window-not-closed`'s). It "
        "carries `parameter` and the first ten stations; the message gives the number of dates at each station and "
        "says which of the two it is.",
        "Read the message: it says whether the source holds values of another series for those dates (they are "
        "not read) or has no value of the parameter's window there. Either way a value of another window would be "
        "wrong under the parameter's name.",
        "`values` and `statistics` of `metno/frost` and `metoffice/observation`, once for each parameter.",
    ),
    WarningCode(
        "window-not-closed",
        "source",
        "The source served values of a window that had not closed when the request was served, and does not mark "
        "them: the day, the month or the year still going on (`metno/frost`, `dmi/observation`). A daily value is "
        "left out of the answer. A monthly or annual value is returned with `completeness:Incomplete` in its "
        "`quality_flags`. The message says how many values at which stations, and when the earliest window closes "
        "(UTC). A window that no clock closes is the Met Office's 1 January after the last MIDAS Open release "
        "(`metoffice/observation`): its daily temperature has the 09-21Z half ending 21:00 on 31 December and not "
        "the 21-09Z half that the next release brings (a 24 hour station has no row of the day, which the next "
        "release brings; the grass minimum of a 12 hour station, whose row ending 21:00 on 31 December is an `NA`, "
        "is the same day), so it is left out, and the message names the next release (published about once a year) "
        "and the version read, and no date.",
        "Ask again after the window has closed, or after the next release where the message names one. The values "
        "are not missing for good.",
        "`values` and `statistics` of `metno/frost`, `dmi/observation` and `metoffice/observation`, once for each "
        "parameter.",
    ),
    # -- readings that are null
    WarningCode(
        "missing-value-marker",
        "nulls",
        "Readings are null because the source wrote a marker for a missing value (`-999`, `99.9`, a text such as "
        "`---`). The message gives how many, and the first five stations with their count. " + _COUNTED,
        "With `drop_nulls` the readings are not in the answer, and this counts them. Without it the `raw:` token "
        "of their `quality_flags` keeps the text the source wrote.",
        "`values` and `statistics`. Not `interpolate` or `summarize`, which do not count them.",
        see=(("Special values", "data/special_values.md"),),
    ),
    WarningCode(
        "calm-wind-direction",
        "nulls",
        "Wind directions are null because the source wrote 0 for a calm, which has no direction. No reading is "
        "missing. It is counted apart from the markers. " + _COUNTED,
        "With `drop_nulls` the readings are not in the answer, and this counts them. Without it `raw:0` in their "
        "`quality_flags` keeps them.",
        "`values` and `statistics`. Not `interpolate` or `summarize`, which do not count them.",
    ),
    WarningCode(
        "rejected-by-plausibility",
        "nulls",
        "Values are null because a hard plausibility check rejected the number the source wrote. The message gives "
        "the count per check; a value that several checks rejected is counted under each. " + _COUNTED,
        "With `drop_nulls` they are not in the answer. Without it `rejected:<check>` and the number the source "
        "wrote (`raw:`) are in their `quality_flags`. Set the check to `soft` to keep the values: a soft check "
        "keeps the value and marks it `suspect:<check>` in its `quality_flags`.",
        "`values` and `statistics`. Not `interpolate` or `summarize`, which tell them in `source-data-left-out`.",
        see=(("Plausibility checks", "data/plausibility.md"),),
    ),
    # -- the size and time of an answer
    WarningCode(
        "rows-capped",
        "size",
        "`max_rows` cut the answer: more rows of `values` matched what `filter`, `sort` and `first` chose, or more "
        "groups of `statistics`, than the answer returns. The message says how many of how many; "
        "`metadata.search` counts all that matched.",
        "Raise `max_rows`, or narrow the request with `filter`, `sort` and `first`.",
        "`values` where rows are chosen, and `statistics`. It is not `answer-truncated`, which is the budget of an "
        "MCP tool.",
        see=(("Choose the rows", "usage/restapi/choose-the-rows.md"),),
    ),
    WarningCode(
        "answer-truncated",
        "size",
        "An MCP tool's answer was cut to 40,000 characters. The message says how much is in the answer (rows, "
        "entries, warnings or cells, as the tool cuts), the range it covers and how to ask for the rest: the "
        "`timestamp` to ask for next where the rows are cut by time (with the `stations` to name, where the request "
        "selected them otherwise), otherwise a narrower request. The `next` member of the warning has the arguments "
        "where one request gives exactly the rest.",
        "Ask for the rest as the message says, or narrow the request.",
        "An MCP tool's answer only: the REST API, the command line and Python answer all of it. A tool's CSV has the "
        "message in the sentence of the result (`Truncated:`). A tool's JSON `coverage` and `glossary` have it in the "
        "`warnings` of their `metadata` block.",
        see=(("The size of an answer", "usage/mcp.md#the-size-of-an-answer"),),
    ),
    WarningCode(
        "forecast-from-now",
        "size",
        "An MCP tool's `values` answer for a forecast network starts at the current period of its resolution (the "
        "current hour, or for `dwd/pollen` and `dwd/uvi` the current day): the rows stamped before it are left out. "
        "The message names the `timestamp` window of those rows.",
        "To have the rows before now, ask for that `timestamp` window, or, for `dwd/mosmix`, `dwd/dmo` and "
        "`dwd/swsmos`, for an earlier run by its `issue`.",
        "An MCP tool's `values` answer for the latest run of a forecast network, without a `timestamp` or with whole "
        "days around now. "
        "The REST API, the command line and Python answer the whole run. A tool's CSV has the message in the "
        "sentence of the result (`Forecast:`).",
        see=(("A forecast starts at now", "usage/mcp.md#a-forecast-starts-at-now"),),
    ),
    WarningCode(
        "timeout-partial",
        "size",
        "The request ran out of time and is answered with the stations it read instead of a 504. The message says "
        "how many stations were read (of how many, except for a `rank`), and names the stations that were not as the "
        "`stations=` that asks "
        "for them next. Rows chosen across stations (`sort` and `first`), and groups of `statistics` ranked across "
        "them, are the best of the stations read. The `next` member of the warning has the stations where asking for "
        "them gives exactly the rest.",
        "Ask again with the `stations=` the message gives (the `stations` member of the warning has them too, up to "
        "200), in place of the request's own selection (a `rank`, a box, a name), which `stations` cannot be "
        "combined with. A request that read no station is still the 504.",
        "`values` and `statistics` answered in one body, over REST and in an MCP tool. A stream, `interpolate`, "
        "`summarize`, Python and the command line have no deadline. A CSV or a chart carries the message, cut to "
        "about 1,000 characters, as the header `X-Wetterdienst-Timeout-Partial` (the whole list of stations comes "
        "with the same request as `json`), and a tool's CSV or NDJSON answer carries it in the sentence of the "
        "result (`Partial:`).",
        see=(("An answer in part", "usage/restapi/limits.md#an-answer-in-part"),),
    ),
    # -- statistics and flagged readings
    WarningCode(
        "incomplete-groups",
        "statistics",
        "Groups of `statistics` have fewer values than expected. Their `complete` is false, `searched` and "
        "`expected` say how many values there are and should be, their `mean`, `sum` and percentiles are null (a gap "
        "that "
        "`max_missing` (and `max_missing_run`, where given) allows makes the group complete instead, which is "
        "`gaps-allowed`), and the other aggregates "
        "are of the values there are. A group with no value has none of the aggregates. "
        "It is always told when a group is incomplete, whatever is asked.",
        "To have `mean`, `sum` and percentiles of the values there are, pass the `max_missing` the message names (with "
        "`max_missing_run` it names none: raise the limit you accept). Groups that "
        "lack more than the limit keep none whatever it is; ask for fewer values with a narrower `by` or a shorter "
        "window.",
        "`statistics`.",
        see=(("How complete a group is", "usage/restapi/statistics.md#how-complete-a-group-is"),),
    ),
    WarningCode(
        "gaps-allowed",
        "statistics",
        "Groups of `statistics` lack values and are in the answer, or ranked, because `max_missing` (and "
        "`max_missing_run`, where given) allows it. Their `complete` is true, which says only that at most "
        "`max_missing` values lack (and at most `max_missing_run` in a row). The message gives how many groups, the "
        "most one lacks and what all lack.",
        "With `mean`, `sum` or a percentile, keep `max_missing` at 0 to rank only groups that have every value. "
        "For `count`, "
        "`min`, `max`, `earliest`, `latest` and `longest_run`, which do not depend on `max_missing`, use "
        "`having=complete` with "
        "`max_missing` 0. Leave `max_missing_run` out then: it is refused with `max_missing` 0.",
        "`statistics`, with a `max_missing` above 0.",
        see=(("How complete a group is", "usage/restapi/statistics.md#how-complete-a-group-is"),),
    ),
    WarningCode(
        "no-values-in-groups",
        "statistics",
        "Groups of `statistics` lie before the first or after the last value of their series, so they are not "
        "listed. They are no gaps of the readings: the series has no value there. The search totals (`groups`) "
        "count them.",
        "Nothing to change: no value is missing there.",
        "`statistics`.",
    ),
    WarningCode(
        "completeness-unknown",
        "statistics",
        "How many values a group should have is not known for some series: a forecast, a resolution without a "
        "fixed step, a series whose step is coarser than its resolution, or with `timezone` readings stamped between "
        "the steps. Their groups count as complete.",
        "Do not read `complete` as proof that no value is missing for those series.",
        "`statistics`.",
    ),
    WarningCode(
        "ties-not-shown",
        "statistics",
        "More groups tie with the last one shown (the same value of every `sort` column) and are not shown: `first` "
        "keeps exactly N, in the order of `by` and then of the station.",
        "Add a second `sort` column, or raise `first`.",
        "`statistics`, with `first`.",
    ),
    WarningCode(
        "reference-incomplete",
        "statistics",
        "Groups of `statistics` with a `reference` have no `normal`, so no `anomaly`: too few reference years have a "
        "value for a month or day the group holds (80 % are needed, 24 of 30, WMO-No. 1203). The message gives how "
        "many groups.",
        "See `reference_years` and `series[].reference` for how many years there are, and ask for a `reference` period "
        "the station covers.",
        "`statistics`, with `reference`.",
    ),
    WarningCode(
        "trend-not-homogenised",
        "statistics",
        "A trend of `statistics` is of one station's readings, which can change without the climate: stations are "
        "moved and re-equipped and their surroundings change, and nothing is homogenised. Said with every answer that "
        "has `trend`.",
        "Read `history`, where the network has it, for when the station was moved or its instruments changed.",
        "`statistics`, with `trend`.",
    ),
    WarningCode(
        "trend-unavailable",
        "statistics",
        "A series of `statistics` with `trend` has no slope, range or `p_value`: fewer than 10 years have a complete "
        "group, or fewer than 80 % of the years from the first to the last.",
        "See `n` and `missing_years`, and widen `timestamp`, or narrow it to years without the long gap.",
        "`statistics`, with `trend`.",
    ),
    WarningCode(
        "trend-autocorrelated",
        "statistics",
        "A year follows the one before closely in a trend of `statistics` (`lag1` above 1.96 divided by the root of "
        "`n`). The test takes the years to be independent and `p_value` is not corrected, so it is smaller than it "
        "should be.",
        "Do not call a trend certain on a `p_value` just under 0.05.",
        "`statistics`, with `trend`.",
    ),
    WarningCode(
        "trend-zero-slope",
        "statistics",
        "A trend of `statistics` has a slope of 0, usually because most years have the same number, often none: the "
        "years may still differ in how often it happens.",
        "Read `p_value` and the groups; `mean` over the years before and after says more than the slope.",
        "`statistics`, with `trend`.",
    ),
    WarningCode(
        "source-flags-unknown",
        "statistics",
        "The plausibility check `source` is `hard` for a dataset or a parameter in which no flag of the source that "
        "says a value failed its check is read, so it leaves out nothing there.",
        "Do not read the values as quality controlled by the source; its own documentation says what was checked.",
        "`statistics`, with the check `source` in the mode `hard`.",
    ),
    WarningCode(
        "extreme-flagged",
        "statistics",
        "An extreme the answer puts first is a reading whose `quality_flags` mark it as doubtful: `suspect:<check>`, "
        "`completeness:Incomplete`, or a code the provider words as an estimate or an incomplete value. That is a "
        "row that `sort` (by `value` or a parameter's name) and `first` of `values` chose (also the first row of each "
        "series for such a `sort` alone), or the `min` or `max` of a group of `statistics` (with `window`, a "
        "reading inside the extreme's window). The message "
        "names the station, the date, the value and the flag. It does not depend on the completeness of a group.",
        "Read the flag before you use the value as a record.",
        "`values` with a `sort` by `value` or a parameter's name, and `statistics` where `min` or `max` is among "
        "the aggregates.",
        see=(("A flagged extreme", "data/quality-flags.md#a-flagged-extreme"),),
    ),
    # -- estimates
    WarningCode(
        "source-data-left-out",
        "estimates",
        "The estimate was made from less than the source holds. One warning for the answer says, at how many of the "
        "stations the walk read, which of these happened: a file the provider let go (the cases of `file-skipped`), "
        "dates of another series or of half a window left out (`other-window-left-out`), values of a window that "
        "had not closed or that the next release completes (`window-not-closed`), and values a hard plausibility "
        "check rejected (`rejected-by-plausibility`). It carries the first ten stations that were affected.",
        "Read the cause it names. Where a file was let go, the advice is that of `file-skipped`: a failed download "
        "may be back later, a refused one or a file that would not parse will not change. Dates of another series "
        "are not missing at the source, and dates of half a window have no value of the window there; a window "
        "that had not closed comes back once it has closed (the Met Office's, once the next release is out).",
        "`interpolate` and `summarize`. A file let go is told only by the providers that report one (listed under "
        "partial answers), dates of another series or of half a window only by `metno/frost` and "
        "`metoffice/observation`, a window that had not closed only by `metno/frost`, `dmi/observation` and "
        "`metoffice/observation`: an "
        "estimate without the warning is no proof that every file was read.",
        see=(("Files that were let go", "usage/restapi/partial-answers.md#files-that-were-let-go"),),
    ),
    WarningCode(
        "no-station-within-distance",
        "estimates",
        "No station of a parameter's dataset with a record in the window is within the distance of the point, so "
        "the answer has no rows for the parameter. The message names the distance and the option that set it, the "
        "nearest station with a record in the window and how far it is (not that it has a value of the parameter, "
        "which the list does not say), and the value of the option that reaches it. Where no station of the list has "
        "a record in the window it says so and suggests no distance. One warning for the parameters of a dataset "
        "that share a distance.",
        "Raise the option the message names to the value it gives: `estimate_radius_smooth`, "
        "`estimate_radius_patchy` or the per-parameter `estimate_radius`. Where the message gives no value, no "
        "distance reaches a station: move the window as it says, or for a resolution factor of 0 change "
        "`estimate_radius_factors` (the library's option; over REST and in a tool it is the host's "
        "setting). Where the list holds no station with a position for the dataset, no distance helps either.",
        "`interpolate` and `summarize`. Not told where stations are in reach and hold nothing for the window, nor "
        "where `positions-unavailable` says the stations have no position.",
        see=(("Interpolation", "usage/interpolation.md#when-the-answer-is-empty-or-null"),),
    ),
    WarningCode(
        "point-not-surrounded",
        "estimates",
        "The stations within the distance, or those of them that gave a value, do not surround the point, so every "
        "row of a parameter is null. The message says how many stations are listed within the distance, how near the "
        "nearest is and, where a wider distance may help, which option widens it.",
        "Widen the distance where the message says so, or use `summarize`, which needs no station around the point.",
        "`interpolate`. Not told where the stations with a value at some time, taken together, surround the point: "
        "the nulls are gaps of the readings then.",
        see=(("Interpolation", "usage/interpolation.md#when-the-answer-is-empty-or-null"),),
    ),
    WarningCode(
        "parameter-not-estimated",
        "estimates",
        "A parameter asked for is not one the estimate covers, so it is left out: the answer has no rows for it, and "
        "is empty where every parameter asked for is one, which is answered before any station is ranked. An "
        "interpolation covers a quantity that varies between two stations and leaves out a category such as "
        "`precipitation_form`, a count of days or a phenology date, which a summary takes from the "
        "nearest station (the message says so); a summary leaves out what says nothing about the point from another "
        "place, such as a water temperature, the error of a station's own reading or a cloud layer. One warning for "
        "the request names every such parameter, whatever the distance or the window.",
        "Ask `stations` for the stations near the point, then `values` for the parameter: both serve any parameter, "
        "or ask `summarize` for a parameter the message says it answers. No option changes the list of parameters an "
        "estimate covers.",
        "`interpolate` and `summarize`, each with its own list. A dataset asked for whole (`daily/kl`) names the "
        "parameters of it that are left out, though the request spelled none.",
        see=(("Interpolation", "usage/interpolation.md#when-the-answer-is-empty-or-null"),),
    ),
    WarningCode(
        "elevation-unknown",
        "estimates",
        "The stations of unknown elevation had to be left out of an estimate at an elevation, and what remains "
        "cannot answer the parameters the message names at that elevation. Where something else was answered, the "
        "rest of the result stands.",
        "Ask without `elevation`, which leaves no station out for it. For an estimate at a station, ask by its "
        "coordinates instead. Where an interpolation has fewer than three stations in reach, that alone answers only "
        "from a station within 1 km: widen the station distance, or use `summarize`.",
        "`interpolate` and `summarize` with an `elevation`, or at a station (`station`), which asks at the station's "
        "own elevation.",
    ),
    # -- lists of stations and networks
    WarningCode(
        "network-failed",
        "lists",
        "A network that `station-ids` asked could not be read or imported, so it is left out of the search and the "
        "others answer. `searched` names it with the reason. If every network that was asked fails, the answer is a "
        "502; so it is for an `icao_id` search without `wmo_id` or `wigos_id` whose every list that holds ICAO codes "
        "failed, whatever the other networks answered.",
        "Ask again later: the reason is in the message and in `searched`.",
        "`station-ids`.",
        see=(("Find a station by id", "usage/station_ids.md"),),
    ),
    WarningCode(
        "network-rate-limited",
        "lists",
        "A network that `station-ids` asked answered 429, so it is left out of the search and the others answer. "
        "`searched` names it with the wait the provider asks for. If every network that was asked failed or was "
        "rate-limited, with a 429 among them, the answer is the 503 of a provider's rate limit, with `Retry-After`; "
        "so it is for an `icao_id` search without `wmo_id` or `wigos_id` whose every list that holds ICAO codes "
        "failed.",
        "Ask again after the wait the message names.",
        "`station-ids`.",
        see=(("Find a station by id", "usage/station_ids.md"),),
    ),
    WarningCode(
        "network-not-configured",
        "lists",
        "A keyed network that `station-ids` would ask needs credentials the server does not hold, so it is not "
        "asked. It is never a failure.",
        "Give the server the credentials of the provider (`WD_AUTH__*`) to have it searched.",
        "`station-ids`.",
        see=(("Settings and options", "usage/settings.md"),),
    ),
    WarningCode(
        "station-file-unchecked",
        "lists",
        "A hit of `station-ids` is at a network that checks the data file of a station (`noaa/ghcn`), and the file "
        "could not be checked, or the hit is beyond the eight checked for the network. The station stays in the "
        "answer and may have no data. `stations` names them.",
        "Ask for the station's values to see whether it has data, or narrow the search so that fewer hits are checked.",
        "`station-ids`.",
        see=(("Find a station by id", "usage/station_ids.md"),),
    ),
    WarningCode(
        "unknown-parameter",
        "lists",
        "No parameter of the glossary holds the text of `parameter` in its name, so the answer has no entry. The "
        "message names the closest ones.",
        "Ask with a name the message offers, or with a shorter part of the name.",
        "`glossary`.",
        see=(("Look up a parameter", "usage/restapi/glossary.md"),),
    ),
    WarningCode(
        "network-not-importable",
        "lists",
        "A network cannot be imported on this server, so it is left out of the list of `providers` or of a parameter's "
        "`networks` in `glossary`. The message "
        "names the module that is missing where one is.",
        "Install the extra the network needs. Nothing else is affected.",
        "`providers`, `glossary`.",
    ),
    WarningCode(
        "wmo-ids-unavailable",
        "lists",
        "The stations of `dwd/observation` and `dwd/derived` are listed without `wmo_id`, because DWD's "
        "Stationslexikon could not be read or is no longer the table the reader expects.",
        "Select the stations by their own ids. Where the table could not be read, ask again later: the failure is "
        "remembered by the process for a few minutes only. A table that is no longer the one the reader expects "
        "stays so: report it.",
        "Every answer that lists the stations of `dwd/observation`, or of the datasets of `dwd/derived` that use "
        "DWD station ids.",
        see=(("WMO numbers", "data/provider/dwd/observation/index.md#wmo-numbers-of-the-stations"),),
    ),
    WarningCode(
        "wigos-ids-unavailable",
        "lists",
        "The stations of `dwd/observation`, `dwd/derived`, `fmi/observation` and `dmi/observation` are listed "
        "without the `wigos_id` that WMO's register OSCAR/Surface gives them, because it could not be read or is no "
        "longer the register of the country.",
        "Select the stations by their own ids. Where the register could not be read, ask again later; one that is "
        "no longer the register of the country stays so: report it.",
        "Every answer that lists the stations of `dwd/observation`, `fmi/observation` or `dmi/observation`, or of "
        "the datasets of `dwd/derived` that use DWD station ids.",
        see=(("WIGOS ids", "data/provider/dwd/observation/index.md#wigos-ids-of-the-stations"),),
    ),
    WarningCode(
        "station-codes-unavailable",
        "lists",
        "The stations of `imgw/meteorology` are listed without `short_code`, because IMGW's `wykaz_stacji.csv` could "
        "not be read or is no longer the list. A request for the `synop` dataset, whose stations the list picks, "
        "fails instead.",
        "Select the stations by their own ids. Where the list could not be read, ask again later; one that is no "
        "longer the list stays so: report it.",
        "Every answer that lists the stations of `imgw/meteorology`.",
    ),
    # -- alerts, storm cells and radar
    WarningCode(
        "no-alerts-for-place",
        "places",
        "`alerts` was asked for a place, a point or a name, that no warning of the snapshot is for. It is an "
        "answer, not an error. The message says how many warnings the snapshot holds for other places.",
        "For a point it says that no polygon of a warning in force contains it, apart from the warnings with no "
        "polygon (the sea, in the community product), which a point cannot find: ask by `name`, or with "
        "`granularity=district`. A `name` that matches no area says nothing of the place: the names are DWD's "
        "German ones, so ask by point. Only where the snapshot holds no warning at all is it an all-clear.",
        "`alerts`.",
        see=(("Alerts, a place", "data/provider/dwd/alerts/index.md#a-place"),),
    ),
    WarningCode(
        "no-area-matched",
        "places",
        "An MCP tool's `alerts` answer for a `name` that matches no area of any warning in force: the name found "
        "nothing to filter by, which is no all-clear for the place. It is told beside `no-alerts-for-place`, while "
        "the snapshot holds warnings for other places: with none in force, `no-alerts-for-place` alone says it is an "
        "all-clear.",
        "Ask by point (`latitude` and `longitude`), which gives the warnings for the place; with a point already "
        "given, ask again without the name.",
        "An MCP tool's `alerts` answer. The REST API, the command line and Python tell `no-alerts-for-place` alone.",
        see=(("Alerts, a place", "data/provider/dwd/alerts/index.md#a-place"),),
    ),
    WarningCode(
        "no-storm-cells-for-place",
        "places",
        "`storm_cells` was asked for a place (a point or a bounding box) or a `min_severity` that leaves no cell of "
        "a scan that has some. It is an answer, not an error, and no quiet sky: the message says how many cells the "
        "scan holds.",
        "Widen the place, or lower `min_severity`, to see the cells the scan holds.",
        "`storm_cells`.",
        see=(("Storm cells, an empty answer", "data/provider/dwd/storm_cells/index.md#an-empty-answer"),),
    ),
    WarningCode(
        "scan-stale",
        "places",
        "The newest scan of `storm_cells` is more than 20 minutes older than the time asked for. DWD publishes one "
        "every 5 minutes, so scans are missing: DWD's run or its files have stopped, or the time asked for is past "
        "the last scan. Cells that were there since are not in the answer.",
        "Do not read an empty answer as an all-clear. Ask again later; for a past `timestamp` the scans of that "
        "time are missing and stay so.",
        "`storm_cells`.",
        see=(("Storm cells", "data/provider/dwd/storm_cells/index.md"),),
    ),
    WarningCode(
        "radar-stale",
        "places",
        "The newest run of DWD's RV composite that `radar/frames` lists is more than 20 minutes old. DWD publishes "
        "one every 5 minutes, so runs are missing, the last frame of the loop is not now, and the forecast starts "
        "from that run.",
        "Ask again later. An answer that carries it is not cached.",
        "The frames of the precipitation radar (`radar/frames` of the REST API).",
        see=(("Radar frames", "data/provider/dwd/radar/index.md#radar-frames-on-the-rest-api"),),
    ),
)

#: the entries by code
BY_CODE: dict[str, WarningCode] = {entry.code: entry for entry in WARNING_CODES}
