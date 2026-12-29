---
file_format: mystnb
kernelspec:
  name: python3
---

# Quickstart

A year of daily temperatures for a city, as a table, a chart and a CSV file, one step at a time. No account or key is
needed for the German Weather Service (DWD). New to the words? [Concepts](concepts.md) is one page.

## Installation

Python 3.11 or newer. The `plotting` extra draws the chart; in quotes, so that the shell leaves the brackets alone.

```bash
pip install "wetterdienst[plotting]"
```

<details>
<summary>All the extras</summary>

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

</details>

## 1. Find the station of a city

Say what to read and from when to when, then pick a station by its name:

```{code-cell}
from wetterdienst.provider.dwd.observation import DwdObservationRequest

request = DwdObservationRequest(
    parameters=[
        "daily/climate_summary/temperature_air_mean_2m",
    ],
    start="2020-01-01",
    end="2020-12-31",
)
stations = request.filter_by_name("Leipzig")
stations.df.select("station_id", "name", "start_timestamp", "end_timestamp", "elevation")
```

Always look at what was picked. `filter_by_name` takes the best match that has data in the window: here station `02928`,
Leipzig-Holzhausen. To choose yourself, [see more candidates](python-api/select.md).

## 2. Read the year

```{code-cell}
values = stations.values().all()
values.df.select("timestamp", "value")
```

`values.df` is a [polars](https://pola.rs/) DataFrame, a row per day, the temperature in degrees Celsius.

## 3. Draw a chart

```{code-cell}
from pathlib import Path

chart = values.to_image(fmt="svg", width=360, height=270, scale=1.5)
Path("leipzig.svg").write_bytes(chart)
print("wrote leipzig.svg")
```

`width` and `height` lay the chart out small enough to read on a phone, and `scale` sizes it up. `fmt="png"` writes a
picture of pixels, and `values.to_plot()` gives the [Altair](https://altair-viz.github.io/) chart to change.

## 4. Write a CSV

```{code-cell}
values.to_csv(file="leipzig.csv")
print(*Path("leipzig.csv").read_text().splitlines()[:4], sep="\n")
```

[Export](export.md) has Excel, Parquet and databases.

## The same without Python

<!-- tabs -->

**Command line**

The [command line](cli.md) comes with the library:

```bash
wetterdienst values \
  --provider=dwd \
  --network=observation \
  --parameters=daily/climate_summary/temperature_air_mean_2m \
  --name=Leipzig \
  --timestamp=2020 \
  --target=file://leipzig.csv
```

With `--format=svg` in place of the target it prints the chart, to redirect into a file.

**REST**

The hosted server answers the CSV. It draws no [charts](restapi/charts.md):

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/climate_summary/temperature_air_mean_2m" \
  -d "name=Leipzig" \
  -d "timestamp=2020" \
  -d "format=csv" \
  -o leipzig.csv
```

To run your own, see [Docker](docker.md). More on the [REST API](restapi.md) and [from JavaScript](restapi/javascript.md).

**MCP**

Add `https://wetterdienst.eobs.org/mcp/v1` to your assistant as an [MCP server](mcp.md). It then calls the tool
`values` with:

```json
{
  "provider": "dwd",
  "network": "observation",
  "parameters": "daily/climate_summary/temperature_air_mean_2m",
  "name": "Leipzig",
  "timestamp": "2020"
}
```

<!-- /tabs -->

No code? The [web app](../web-app/index.md) has the same data on a map.

## Where to go next

If something fails, [Troubleshooting](troubleshooting.md) lists what each message means.

- **Python**: [Concepts](concepts.md), then the [Python API](python-api.md) (requests, stations, values, formats),
  [Python Examples](python-examples.md) for DWD, [Units](units.md), [Settings and options](settings.md),
  [Interpolation & Summary](interpolation.md) for a point between stations, [Export](export.md) to files and databases.
- **Command line**: the [command line interface](cli.md), [Scheduling](scheduling.md) a recurring acquisition.
- **REST and MCP**: the [REST API](restapi.md), the [MCP server](mcp.md), [Docker](docker.md).
- **App**: the [web app](../web-app/index.md), including how to [run your own](../web-app/run-your-own.md).
- **The data**: [Data](../data/index.md) for every provider and parameter, the [parameter glossary](../data/parameters.md)
  and what the [quality flags](../data/quality-flags.md) mean. DWD [weather alerts](../data/provider/dwd/alerts/index.md),
  [Station history](station_history.md).
