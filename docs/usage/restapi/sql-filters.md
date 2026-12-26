# SQL filters

The REST API and the MCP tools take no SQL. A request with `sql` or `sql_values` is a 422 that says so.

`sql` and `sql_values` were removed
([GHSA-332g-7w2w-4w59](https://github.com/earthobservations/wetterdienst/security/advisories/GHSA-332g-7w2w-4w59)): they
ran a caller's text in DuckDB on the server.

| Instead of | Use |
| --- | --- |
| choosing stations | `stations`, `name`, `region`, `wmo_id`, `wigos_id`, `icao_id`, a point with `rank` or `distance`, or a box |
| choosing rows of `values` | [`filter`, `sort`, `first` and `by`](choose-the-rows.md) |
| anything else | filter the answer yourself: `json`, `csv` or `ndjson` of `values`, `json` or `csv` of `interpolate` and `summarize` |

A route that never took `sql` or `sql_values` (`history`, `glossary`, ...) answers them as any unknown parameter. The
MCP tools do the same.

<details>
<summary>A server set up with WD_RESTAPI_SQL</summary>

- The setting `restapi_sql` (`WD_RESTAPI_SQL`) is removed, and `Settings(restapi_sql=...)` is refused.
- A server that finds `WD_RESTAPI_SQL` set to a true value, in its environment or in `.env`, warns once as it starts,
  names the variable and runs without SQL. The readiness probe is not affected.
- Set to `false` or to nothing it is left alone. Remove the variable.

</details>

## Where SQL is still there

The command line (`--sql`, `--sql-values`) and the library (`filter_by_sql`, `filtered_by_sql`) keep their SQL filters:
there the caller is the host's own user, who could run the SQL in their own DuckDB. See [Python
API](../python-api/results.md#sql).

> [!WARNING]
> The condition runs on a DuckDB connection that cannot reach files or the network, with a memory limit. That is defence
> in depth, not a sandbox: never pass text from someone you do not trust to the filter. The time a condition runs, memory
> outside DuckDB's limit and the process itself are not protected.

They need DuckDB 1.5.3 or newer (`pip install --upgrade "duckdb>=1.5.3"`); an older one is refused.
