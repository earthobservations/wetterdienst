# Query

```{include} ../../app/i18n/about/query.en.md
```

## The tour

**Show me how** leads you through the page in five steps, with the query of the example above: the yearly mean temperature at Hamburg-Fuhlsbüttel and Potsdam. It runs the query when you press **Run** in the hint.

The button stands in the empty result area, and on a phone under the head of the page. Once you have a result, it is in the head of the page.

Your own query and result is kept and comes back when the tour ends. End it at any time with the X or the Escape key. If the data cannot be loaded, the tour says so and offers **Retry**.

## The tables

A query names its tables as `wetterdienst.<provider>.<network>.stations` or `wetterdienst.<provider>.<network>.<resolution>.<dataset>` (for example `wetterdienst.dwd.observation.daily.climate_summary`); `wetterdienst` is the first word of every name, so no table, alias or CTE of a query may be called that.

A table with no alias of its own goes by its whole name, which is its alias for DuckDB (so `wetterdienst.dwd.observation.stations.name`, `wetterdienst.dwd.observation.stations.*` and DuckDB's errors all use it).

A dataset's table is wide: `station_id`, `resolution`, `dataset`, `timestamp` (UTC) and a column for each parameter of the dataset, in the unit of the REST API's answer, with no quality flags.

Add `.long` (`wetterdienst.dwd.observation.daily.climate_summary.long`) for a row for each value as the REST API's long `values` answer has it (`station_id`, `resolution`, `dataset`, `parameter`, `timestamp`, `value`, `quality_flags`), which is where the quality flags are.

The stations table has the columns of `stations`.

## What is asked of the server

The page reads from the query which stations, parameters and dates it names (conditions on the station's id, name, region, WMO, WIGOS or ICAO id, position and elevation, on `parameter` of a long table, and on `timestamp` or `year(timestamp)`, as an `AND` of the `WHERE` or of an inner join's `ON`, or an `OR` of such conditions of one table), asks the REST API for exactly those with `GET /api/stations` (the whole list, once) and one `GET /api/values` for each values table, and runs the whole query, every condition included, on the rows that come.

Of a wide table only the parameters the query names as columns are asked for, in any clause (`SELECT`, `WHERE`, `ORDER BY`, a window, an `ON`); where it takes whole rows (`*`, `t.*`, `COLUMNS(…)`, `count(*)`, a row used as a value, a column by its place (`#8`, anywhere in the query), a list that renames the columns, a `NATURAL` join, a `PIVOT`) or names no column, every parameter of the dataset is.

A row of a wide table is a station and a timestamp at which one of the parameters asked for has a value, so a null is a value that is not there.

## The plan and the refusals

Where the coverage of a network or its station list cannot be read during a run, the panel shows the backend's own words ("Backend error 503: The server is busy, try again in 30 seconds."), as it does for the values, and the next run asks again; a query that DuckDB could not run keeps "The query failed: …". Where the list of providers cannot be read, the tables say "The tables could not be loaded." with a **Retry**; where the datasets of an opened network cannot be read, its entry says "The datasets of this network could not be loaded." with a **Retry**.

A plan under the editor shows the request, the parameters and an upper bound of its values and of the rows of the table before it is made, and which conditions were sent and which only filter in the browser.

A query is refused, naming what to add, where a values table has no condition that names stations, or (for a network of observations) no time window, where a name is none of the tables (with the names that are close to it), where a table is named anywhere but as a source of a `FROM` or a `JOIN` or as the qualifier of one of its columns (`(TABLE t)`, `WITH … TABLE t`, `UNION ALL BY NAME TABLE t`, `(SUMMARIZE t)`, `(DESCRIBE t)`, `PIVOT t …`, `(SHOW t)`, the name alone as a value: the page would plan no request for it, so write a `SELECT`), or where the stations or the rows are over the server's limits: the server is never asked for everything, and nothing is cut silently.

A forecast network is read for its latest issue and needs no window.

## Editing and running

Suggestions offer the names of the tables after `wetterdienst.` (the providers, networks, resolutions, datasets, `stations` and `long`), the columns of the tables of the query (the parameters with their unit and the glossary's words), the parameters of a long table's `parameter =`, and the names, ids (`station_id`, `wmo_id`, `wigos_id` and `icao_id`, where the station list has them) and regions of stations; **Run** is Ctrl+Enter (Cmd+Enter), **Plan** shows the plan without asking for the values.

## The result

The result is shown as a **Table** (the first 1,000 rows), a **Chart** or the statistics of its **Columns**.

The chart is lines over time for a result with one time or date column and number columns (a line for each value of a text column such as `station_id` or `name`, up to 12 lines), lines over the integers for a result whose first column is whole numbers (a year), bars for a text and a number (the first 50), and points for two numbers; a result over time or years is bars (on the same axis, to scale, so a missing day is a gap) instead of lines where every number column is a sum parameter or an aggregate of one (a parameter whose `aggregation` in the coverage is `sum`, `count` or `occurrence`: precipitation, sunshine duration, and `sum(...)`, `avg(...)`, `max(...)` of it), no text column splits it and no two rows share a time; above it the reader picks its type (**Lines**, **Bars** or **Points**: lines need a time, a date or a number for the x axis, points a number, bars take a time or a number as an axis and the values of any other column as categories), the column of the x axis, the number columns of the y axis (one or more) and what splits it (every text column beside the x axis, which is the default, one of them, or none), each starting on the automatic choice, with a button back to it; a type that cannot draw the columns says why in a line; a pick is kept for the result while a query has the same columns, goes when its columns differ, and is not stored; it draws every row it reads, the first 1,000,000 at most (the table and the CSV are not held to that, and the chart says when it is cut); lines with more rows than pixels show each pixel column's lowest and highest value, and bars the one that stands out from 0, so no peak is left out, and the chart says so; points are drawn on canvas above a few thousand, shows the values under the pointer with their units on hover (Escape closes it), names its axes by the columns and gives the unit where a column is a parameter of a wide table, and reads the result in the browser and asks the server for nothing.

The columns view is DuckDB's `SUMMARIZE` of the result, read when the view is opened: type, rows, rows with no value, smallest and largest, mean and standard deviation of a number, and how many different values (counted for a result of up to 500,000 rows, else DuckDB's estimate, written with ≈ and never above the rows that have a value); the numbers of an integer column (a year, an id) are written with no thousands separator, those of a column of decimals with it.

The result downloads as CSV (all rows, with the credit as comment lines). No SQL is sent to the server.

DuckDB loads no extension and reads no file or address, so there is no Parquet and no time zone (`now()` and `TIMESTAMPTZ` functions are not there).
