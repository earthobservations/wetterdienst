---
file_format: mystnb
kernelspec:
  name: python3
---

# Quickstart

This page takes you from a fresh install to your first weather time series in a few minutes, from Python, from the
command line, from the REST API, from an assistant and from the app. New to the words? Read [Concepts](concepts.md)
first, it is one page. For the full feature set, continue with the [Python API](python-api.md) chapter.

## Installation

Wetterdienst is available on PyPI and requires Python 3.11 or newer. No account or key is needed for the German Weather
Service (DWD).

```bash
pip install wetterdienst
```

The base install keeps dependencies light. What goes beyond the library and the command line is behind an extra,
installed in brackets, in quotes so that the shell leaves them alone:

```bash
pip install "wetterdienst[interpolation,export]"
```

| Extra | What it adds |
| --- | --- |
| `restapi` | the REST API, `wetterdienst restapi` |
| `mcp` | the [MCP server](mcp.md), served by the REST API (brings `restapi`) |
| `interpolation` | `interpolate` and `summarize` for a point, see [Interpolation & Summary](interpolation.md) |
| `sql` | SQL filters on a result (`filtered_by_sql`, `--sql`), by DuckDB |
| `export` | files (Zarr, NetCDF, Excel) and SQL databases as export targets, see [Export](export.md) |
| `duckdb`, `postgresql`, `mysql`, `cratedb`, `influxdb` | the one database of that name as an export target, without the rest of `export` |
| `excel` | Excel (`.xlsx`) as an export target |
| `plotting` | charts and images of a result (`to_plot`, `to_image`): Altair draws them, vl-convert renders them, no browser is needed. vl-convert has wheels for Linux (glibc), macOS and Windows x86-64, and Linux and macOS arm64, for every CPython from 3.7; not for musllinux (Alpine), Windows ARM64 or a free-threaded Python |
| `radar` | the DWD radar products that are HDF5 or NetCDF |
| `radarplus` | the packages that radar data is worked with (wradlib, xradar), as in the radar examples |
| `bufr`, `eccodes` | decoding BUFR, which DWD road weather is (`bufr` brings the reader, `eccodes` only the library bindings). pip also installs the compiled ecCodes library, as the `eccodeslib` wheel with `eccodes` 2.43 or newer, where one exists; the lock of uv (`uv add`, `uv sync`) does not, because it locks `eccodes` without that library ([ecmwf/eccodes-python#150](https://github.com/ecmwf/eccodes-python/issues/150)), so after `uv add "wetterdienst[bufr]"` run `uv add "eccodeslib; sys_platform != 'win32'"` (a requirement of your project then; wheels for x86-64 and arm64 Linux with glibc 2.28 or newer and macOS 15 or newer, CPython 3.11 to 3.15, not free-threaded) or, on any other system and for any installer, install the system's ecCodes (`apt install libeccodes0 libeccodes-data`, `brew install eccodes`) |
| `metrics` | the [usage metrics](metrics.md) of your own REST API, for Prometheus (from 0.210.0) |
| `pdf` | reading the field descriptions of DWD's PDF documents (`describe_fields`) |

Check the installation with `wetterdienst --help`. The [Docker image](docker.md) ships with most of them. A request that
needs an extra that is not installed fails with a `MissingDependencyError` that names it.

## Your first request

A request is defined by the data you want (`parameters`) and, optionally, a time range.
Here we ask the German Weather Service (DWD) for the daily climate summary and then pick a
single station by its id — `1048`, Dresden-Klotzsche:

<!-- tabs -->

**Python**

```{code-cell}
---
mystnb:
  number_source_lines: true
---
from wetterdienst.provider.dwd.observation import DwdObservationRequest

request = DwdObservationRequest(
    parameters=[
        "daily/climate_summary/temperature_air_mean_2m",
    ],
    periods=["recent"],
)
stations = request.filter_by_station_id(station_id="1048")
stations.df
```

`stations.df` holds the station metadata. To fetch the actual measurements, ask the
associated values result:

```{code-cell}
---
mystnb:
  number_source_lines: true
---
values = stations.values().all()
values.df
```

That's it — `values.df` is a [polars](https://pola.rs/) DataFrame you can filter, plot or
export.

**Command line**

Everything the Python API can do is also available via the [CLI](cli.md):

```bash
# List the station's metadata.
wetterdienst stations --provider dwd --network observation \
  --parameters daily/climate_summary --periods recent --stations 1048

# Fetch the values.
wetterdienst values --provider dwd --network observation \
  --parameters daily/climate_summary/temperature_air_mean_2m --periods recent --stations 1048
```

**REST**

Start the API (it needs the `restapi` extra) and ask it, here with [httpie](https://github.com/httpie/cli) (`curl`
works as well, with the query in the URL):

```bash
wetterdienst restapi
```

```bash
http localhost:7890/api/values provider==dwd network==observation parameters==daily/climate_summary/temperature_air_mean_2m periods==recent stations==1048
```

The answer is JSON with the values and a `metadata` block that says where the data comes from, under which licence and
with which credit line. The interactive reference of every endpoint is at <http://localhost:7890/docs>. A hosted
instance is at [wetterdienst.eobs.org](https://wetterdienst.eobs.org). See [REST API](restapi.md).

**MCP**

An assistant that speaks the [Model Context Protocol](mcp.md) reads the same data as tools: add
`https://wetterdienst.eobs.org/mcp/v1` as a server, no account needed, and ask in words. For the request above it calls
the tool `values` with:

```json
{
  "provider": "dwd",
  "network": "observation",
  "parameters": "daily/climate_summary/temperature_air_mean_2m",
  "periods": "recent",
  "stations": "1048"
}
```

<!-- /tabs -->

## From an assistant or the app

An assistant asks through [MCP](mcp.md), as the MCP tab above shows: ask in words how warm it was somewhere. And
the [web app](../web-app/index.md) at [wetterdienst.eobs.org](https://wetterdienst.eobs.org) is the same data on a map, with
forecasts and climate stripes, for anyone who would rather click.

## If something fails

Most failures say what to change; [Troubleshooting](troubleshooting.md) lists what each means: a missing extra, a
provider that needs a key, a provider that is down, an answer that is empty.

## Where to go next

- **Python**: [Concepts](concepts.md), then the [Python API](python-api.md) (requests, stations, values, formats),
  [Python Examples](python-examples.md) for DWD, [Units](units.md), [Settings and options](settings.md),
  [Interpolation & Summary](interpolation.md) for a point between stations, [Export](export.md) to files and databases.
- **Command line**: the [command line interface](cli.md), [Scheduling](scheduling.md) a recurring acquisition.
- **REST and MCP**: the [REST API](restapi.md), the [MCP server](mcp.md), [Docker](docker.md).
- **App**: the [web app](../web-app/index.md), including how to [run your own](../web-app/run-your-own.md).
- **The data**: [Data](../data/index.md) for every provider and parameter, the [parameter glossary](../data/parameters.md)
  and what the [quality flags](../data/quality-flags.md) mean. DWD [weather alerts](../data/provider/dwd/alerts/index.md),
  [Station history](station_history.md).
