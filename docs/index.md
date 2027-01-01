# Wetterdienst

<!-- intro -->

**Weather and climate data, asked for one way**

Observations and forecasts from 21 national services, through Python, the command line, REST or an
assistant. No account or key is needed for the German Weather Service (DWD).

- [Quickstart](usage/quickstart.md)
- [Browse the data](data/index.md)

<!-- /intro -->

<!-- demo -->

How much rain fell at Zinnwald-Georgenfeld (station `05779`) in the flood of August 2002?

<!-- tabs -->

**Python**

```python
# pip install wetterdienst
from wetterdienst.provider.dwd.observation import (
    DwdObservationRequest,
)

request = DwdObservationRequest(
    parameters=[
        "daily/climate_summary/precipitation_amount",
    ],
    start="2002-08-11",
    end="2002-08-13",
)
values = request.filter_by_station_id("05779").values().all()
print(values.df)
```

**Command line**

```bash
wetterdienst values \
  --provider=dwd \
  --network=observation \
  --parameters=daily/climate_summary/precipitation_amount \
  --stations=05779 \
  --timestamp=2002-08-11/2002-08-13
```

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/climate_summary/precipitation_amount" \
  -d "stations=05779" \
  -d "timestamp=2002-08-11/2002-08-13"
```

**MCP**

Add `https://wetterdienst.eobs.org/mcp/v1` to your assistant as an MCP server. It then calls the tool `values` with:

```json
{
  "provider": "dwd",
  "network": "observation",
  "parameters": "daily/climate_summary/precipitation_amount",
  "stations": "05779",
  "timestamp": "2002-08-11/2002-08-13"
}
```

<!-- /tabs -->

The result, shortened to two of its columns:

| timestamp | precipitation, mm |
| --- | ---: |
| 2002-08-11 | 67.9 |
| 2002-08-12 | 312.0 |
| 2002-08-13 | 26.3 |

<!-- /demo -->

![Warming stripes for Hohenpeißenberg, Germany: one stripe per year from 1781 to the last complete year, blue for cold years and red for warm ones](https://wetterdienst.eobs.org/stripes.svg?station=02290&start_year=1781)

Hohenpeißenberg, Germany, 1781 to the last complete year: the mean air temperature of each year. **Global warming is not
an opinion.** *Erderwärmung ist keine Meinung.*

## Pick how you want to work

<!-- cards -->

- **[Python](usage/python-api.md)**

  Requests, stations and values as polars data frames.

- **[Command line](usage/cli.md)**

  One command from a question to a file.

- **[REST API](usage/restapi.md)**

  Ask the hosted server, or run your own.

- **[Assistants (MCP)](usage/mcp.md)**

  Let an assistant read the data.

<!-- /cards -->

No code? The [web app](web-app/index.md) has the same data on a map, with forecasts, downloads and
[climate stripes](https://wetterdienst.eobs.org/stripes).

## Common tasks

<!-- tasks -->

- **[Find a station](usage/python-api/select.md)**

  By name, id, distance or area.

- **[Get values](usage/restapi/values.md)**

  For a day, a year or the whole record.

- **[Count frost days per year](usage/restapi/statistics.md)**

  Sums, means and extremes by period.

- **[Interpolate to a point](usage/interpolation.md)**

  A series for a place between stations.

- **[Export to a file or database](usage/export.md)**

  CSV, Excel, Parquet, SQL and more.

- **[Read weather alerts](data/provider/dwd/alerts/index.md)**

  DWD warnings for a place.

- **[Get more than the limit](usage/large-requests.md)**

  Narrow, stream or ask in slices.

- **[Run your own server](usage/docker.md)**

  With Docker, on your own host.

- **[Upgrade to a new version](usage/migrating.md)**

  What changed and what to do.

- **[Understand a warning](usage/warnings.md)**

  Every code of an answer's warnings.

<!-- /tasks -->

Wetterdienst is open source: [contribute](contribution/index.md) a fix or a provider, read the [licence](license.md),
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
web-app/climate.md
web-app/compare.md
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
usage/metrics.md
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
