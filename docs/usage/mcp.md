# MCP server

The [Model Context Protocol](https://modelcontextprotocol.io/) (MCP) lets an assistant use wetterdienst as tools. It
finds a station, reads its measurements, and answers from them instead of from memory.

The server is part of the [REST API](restapi.md). Its tools are made from the REST routes, so they read the same data
and keep the same limits.

## Use the hosted endpoint

The hosted server needs no account and no API key:

```text
https://wetterdienst.eobs.org/mcp/v1
```

### Claude and Claude Desktop

1. Open the connectors page and choose "+ Add", then "Add custom connector".
2. Enter the address above and choose "Continue", then "Add". The server needs no sign-in.

On a Team or Enterprise plan an owner adds it under "Organization settings" and then "Connectors", and each member
connects. Claude reaches the server from Anthropic's side, so your own server must be public on HTTPS port 443. These
steps are from
[Claude's help page](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp).

### Claude Code

```bash
claude mcp add --transport http wetterdienst https://wetterdienst.eobs.org/mcp/v1
```

`claude mcp list` shows whether it connected.

### VS Code (GitHub Copilot)

Add this to `.mcp.json` in the root of your project. To have the server in all projects, run "MCP: Add Server" from
the command palette instead and choose "Global".

```json
{
  "mcpServers": {
    "wetterdienst": {
      "type": "http",
      "url": "https://wetterdienst.eobs.org/mcp/v1"
    }
  }
}
```

### Other clients

Any client that speaks the streamable-HTTP transport takes the address. A client that is set up with a JSON file
usually wants this:

```json
{
  "mcpServers": {
    "wetterdienst": {
      "url": "https://wetterdienst.eobs.org/mcp/v1"
    }
  }
}
```

## Ask a first question

Ask in words: "How warm was it in Kiel on 26 December 2025?" The assistant makes two calls. First it looks for the
station:

```text
stations(provider="dwd", network="observation", parameters="daily/kl", name="Kiel")
```

```text
station_id,name,latitude,longitude,elevation_m,start_timestamp,end_timestamp,wmo_id
02564,Kiel-Holtenau,54.3776,10.1424,28,1974-01-01,2026-12-24,10046
02565,Kiel-Kronshagen,54.3378,10.0929,17,1940-01-01,1988-10-15,10045
02961,Leuchtturm Kiel,54.4996,10.2737,0,1998-01-01,2026-08-01,10044
```

Then it reads the value of the station it picked (`daily/kl` is a short name for `daily/climate_summary`):

```text
values(provider="dwd", network="observation",
       parameters="daily/climate_summary/temperature_air_max_2m",
       stations="02564", timestamp="2025-12-26")
```

```text
## values daily/climate_summary station=02564
# flags: 9 (all rows)
timestamp,temperature_air_max_2m(°C)
2025-12-26,3.1
```

So the answer is: at most 3.1 °C. Both answers are shortened here. A real one starts with a header that names the
source, the licence and the [warnings](warnings.md), see [What a tool answers](mcp/answers.md).

## The tools

| Task | Tool | What it does |
| --- | --- | --- |
| Find a station | [`stations`](restapi/stations.md) | by name, id, point, box or the nearest ones |
| Find a station | [`station_ids`](restapi/station-ids.md) | by a WMO, WIGOS or ICAO id, across providers |
| Find a station | [`history`](restapi/history.md) | how a station changed: name, place, instruments. Not weather |
| Read weather | [`values`](restapi/values.md) | measurements or forecasts of stations: "what was the weather" |
| Read weather | [`statistics`](restapi/statistics.md) | counts, sums, means and percentiles per year, month, day or hour |
| Estimate a point | [`interpolate`](restapi/interpolate.md) | an estimate between stations. Only when asked for |
| Estimate a point | [`summarize`](restapi/summarize.md) | the nearest station with data at each time. Only when asked for |
| Warnings and rain | [`alerts`](restapi/alerts.md) | DWD weather warnings |
| Warnings and rain | [`storm_cells`](restapi/storm-cells.md) | DWD thunderstorm cells, now or in the last 48 hours |
| Warnings and rain | [`kostra`](restapi/kostra.md) | how much rain to expect at a point in Germany, and how often |
| Look things up | [`providers`](restapi/providers.md) | providers, networks, licences and credit lines |
| Look things up | [`coverage`](restapi/coverage.md) | the datasets and parameters of one network |
| Look things up | [`glossary`](restapi/glossary.md) | what a parameter means, and its unit |
| Look things up | [`issues`](restapi/issues.md) | the model runs of a forecast network |
| Look things up | [`auth`](restapi/server.md) | whether the server's key for a provider works |

Each link goes to the REST page of the same data, which lists the arguments. A tool takes them under the same names,
written with underscores (see [one vocabulary](restapi/requests.md#one-vocabulary)). The precipitation radar and the
server's own routes are not tools.

[Arguments and errors](mcp/arguments.md) says where a tool differs from its route.

## Run your own

```bash
pip install "wetterdienst[mcp]"
wetterdienst restapi
```

The server is then at `http://localhost:7890/mcp/v1`. [Run an MCP server](mcp/server.md) has Docker, keys and limits.

## For assistants that read the docs

Every docs page is also served as Markdown: add `.md` to its address. `https://wetterdienst.eobs.org/llms.txt` lists
the pages with a line each, and `https://wetterdienst.eobs.org/llms-full.txt` holds them all in one file. These come
from the [app](../web-app/run-your-own.md): an app of your own serves them too, the REST API alone does not.

<details>
<summary>Where the old sections went</summary>

#### What a tool does not take

[What a tool does not take](mcp/arguments.md#what-a-tool-does-not-take).

#### Descriptions of the options

For contributors: [what a tool says about itself](../contribution/architecture.md#what-a-tool-says-about-itself).

#### Descriptions of the tools

For contributors: [what a tool says about itself](../contribution/architecture.md#what-a-tool-says-about-itself).

#### A forecast starts at now

[A forecast starts at now](mcp/answers.md#a-forecast-starts-at-now).

#### The size of an answer

[The size of an answer](mcp/answers.md#the-size-of-an-answer).

#### Text from the providers

[Text from the providers](mcp/answers.md#text-from-the-providers).

#### Stateless

[Stateless](mcp/server.md#stateless).

#### Versioning

[Versioning](mcp/server.md#versioning).

</details>

```{toctree}
:hidden:

What a tool answers <mcp/answers.md>
Arguments and errors <mcp/arguments.md>
Run an MCP server <mcp/server.md>
```
