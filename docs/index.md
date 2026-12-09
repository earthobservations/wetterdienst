# Wetterdienst

Wetterdienst gives you weather, climate and hydrology data from 22 national services through one request
model. Use it from Python, on the command line, over REST and MCP, or in the
[web app](web-app/index.md). One way to find a station, one way to ask for values, one shape of
result.

![Warming stripes for Hohenpeißenberg, Germany: one stripe per year from 1781 to the last complete year, blue for cold years and red for warm ones](https://wetterdienst.eobs.org/stripes.svg?station=02290&start_year=1781)

Hohenpeißenberg, Germany, 1781 to the last complete year: the mean air temperature of each year. Draw the stripes of a DWD or NOAA
station with the [climate stripes of the web app](https://wetterdienst.eobs.org/stripes).

**Global warming is not an opinion.** *Erderwärmung ist keine Meinung.*

## Two ways in

- **[Web app](web-app/index.md)**: pick a station on a map, read a forecast, draw climate stripes and download data at
  [wetterdienst.eobs.org](https://wetterdienst.eobs.org/), with no code. One page for each tool, and how to run your own.
- **[Library & API](usage/quickstart.md)**: the same data from Python, the command line, REST and MCP. It starts with
  an install and a first request, below.

## Install and make a first request

```bash
pip install wetterdienst
```

You need Python 3.11 or newer. No account or key is needed for the German Weather Service (DWD). This asks for
the daily precipitation in millimetres at Zinnwald-Georgenfeld during the flood of August 2002. The frame
has more columns; this shows the two that matter:

```python
from wetterdienst.provider.dwd.observation import DwdObservationRequest

request = DwdObservationRequest(
    parameters=[("daily", "climate_summary", "precipitation_amount")],
    start="2002-08-11",
    end="2002-08-13",
)
stations = request.filter_by_station_id(station_id="05779")
stations.values().all().df.select("timestamp", "value")
# ┌─────────────────────────┬───────┐
# │ timestamp               ┆ value │
# │ ---                     ┆ ---   │
# │ datetime[μs, UTC]       ┆ f64   │
# ╞═════════════════════════╪═══════╡
# │ 2002-08-11 00:00:00 UTC ┆ 67.9  │
# │ 2002-08-12 00:00:00 UTC ┆ 312.0 │
# │ 2002-08-13 00:00:00 UTC ┆ 26.3  │
# └─────────────────────────┴───────┘
```

The same request on the command line:

```bash
wetterdienst values --provider=dwd --network=observation \
  --parameters=daily/climate_summary/precipitation_amount \
  --stations=05779 --start=2002-08-11 --end=2002-08-13
```

And over REST, once `wetterdienst restapi` is running (the `restapi` extra):

```bash
curl -G "http://localhost:7890/api/v1/values" \
  -d provider=dwd -d network=observation \
  -d parameters=daily/climate_summary/precipitation_amount \
  -d stations=05779 -d timestamp=2002-08-11/2002-08-13
```

The [Quickstart](usage/quickstart.md) takes you through it step by step, with the extras, an assistant and the app.

## Start here

- [Quickstart](usage/quickstart.md): install, and a first request from Python, the command line, REST, an assistant and the app.
- [Concepts](usage/concepts.md): providers, networks, resolutions, datasets, parameters and stations, in one page.
- [Choose your surface](usage/index.md): which page fits what you want to do.

## Do something

- [Find a station](usage/python-api.md#stations): by name, id, distance from a point, bounding box or rank.
- [Get values](usage/python-api.md#values): observations and forecasts for the stations you picked.
- [Count frost days per year](usage/restapi.md#statistics): counts, means, sums and extremes per year, month, day or hour.
- [Interpolate to a point](usage/interpolation.md): a series for a place between stations.
- [Find a station by WMO, WIGOS or ICAO id](usage/station_ids.md): one id, every provider that lists it.
- [Read a station's history](usage/station_history.md): renames, instrument changes and moves.
- [Export to a file or a database](usage/export.md): CSV, Excel, Parquet, SQLite, PostgreSQL and more.
- [Get more than the limit](usage/large-requests.md): narrow, stream or ask in slices.
- [Read weather alerts](data/provider/dwd/alerts/index.md): DWD warnings by place, with their geometry.
- [Follow thunderstorm cells](data/provider/dwd/storm_cells/index.md): DWD cells near a place, with outline and track.

## Look something up

- [Python API](usage/python-api.md): requests, stations, values, formats and errors.
- [Generated reference](library/index.md): every public class and function.
- [Command line](usage/cli.md): what holds for every command, and examples.
- [REST API](usage/restapi.md): the endpoints, the response metadata, limits and [errors](usage/restapi.md#errors); the
  [OpenAPI document](usage/restapi.md#the-openapi-document) and the interactive reference are described there.
- [MCP server](usage/mcp.md): the same data as tools for an assistant.
- [For an assistant that reads](usage/mcp.md#use-the-hosted-endpoint): every page as `.md`, `/llms.txt` and `/llms-full.txt`.
- [Settings and options](usage/settings.md): the host's settings and a request's options.
- [Warning codes](usage/warnings.md): every code of `metadata.warnings`, what it means and what to do.
- [Parameters](data/parameters.md): what each quantity is, and its unit.
- [Providers at a glance](data/overview.md): who serves what, and where.

## Run it yourself

- [Docker](usage/docker.md): the image, Compose, and the REST API and the app from it.
- [Scheduling](usage/scheduling.md): a request on a timer, with cron, systemd or launchd.
- [Troubleshooting](usage/troubleshooting.md): an empty answer, credentials, outages and limits.

## Stay current

- [Compatibility](usage/compatibility.md): what is stable, and how a break is announced.
- [Migrating from 0.139.0](usage/migrating.md): what to change to upgrade.
- [Changelog](changelog.md): what changed in each release.

## The project

Wetterdienst is open source. [Contribute](contribution/index.md) a fix or a provider, read the [licence](license.md),
open an [issue](https://github.com/earthobservations/wetterdienst/issues) for what you miss, or see who supports it
and whom we thank in the [README](https://github.com/earthobservations/wetterdienst#readme).

```{toctree}
:hidden:
:caption: Overview
:section: Web app

Overview <web-app/index.md>
```

```{toctree}
:hidden:
:caption: Tools

web-app/forecast.md
web-app/explorer.md
web-app/climate-stripes.md
web-app/radar.md
web-app/history.md
web-app/map.md
web-app/heavy-rainfall.md
web-app/query.md
```

```{toctree}
:hidden:
:caption: Using the app

web-app/ask-the-weather.md
web-app/search-and-settings.md
web-app/reference-pages.md
web-app/embedding.md
```

```{toctree}
:hidden:
:caption: Run your own

web-app/run-your-own.md
```

```{toctree}
:hidden:
:caption: Get started
:section: Library & API

usage/quickstart.md
usage/concepts.md
Choose your surface <usage/index.md>
```

```{toctree}
:hidden:
:caption: Guides

usage/python-examples.md
usage/interpolation.md
usage/station_history.md
usage/station_ids.md
usage/units.md
usage/export.md
usage/large-requests.md
```

```{toctree}
:hidden:
:caption: Reference

usage/python-api.md
Generated reference <library/index.md>
usage/cli.md
usage/restapi.md
usage/mcp.md
usage/settings.md
usage/compact.md
usage/warnings.md
```

```{toctree}
:hidden:
:caption: Run and fix

usage/docker.md
usage/scheduling.md
usage/troubleshooting.md
known_issues.md
```

```{toctree}
:hidden:
:caption: Project

usage/compatibility.md
usage/migrating.md
changelog.md
contribution/index.md
license.md
```

```{toctree}
:hidden:
:caption: Data
:section: Data

data/index.md
```
