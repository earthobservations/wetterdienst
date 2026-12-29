# REST API

One HTTP API for the weather, climate and hydrology data of many national providers. The [web app](../web-app/index.md)
and the [MCP server](mcp.md) use it, and the [command line](cli.md) renders through the same functions.
Start it with `wetterdienst restapi`, or use the hosted one at [wetterdienst.eobs.org](https://wetterdienst.eobs.org).

The daily mean temperature of one station on one day:

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/climate_summary/temperature_air_mean_2m" \
  -d "stations=01048" \
  -d "timestamp=2020-01-01"
```

## Endpoints

| Page | Route |
| --- | --- |
| [Find stations](restapi/stations.md) | `/api/v1/stations` |
| [Get values](restapi/values.md) | `/api/v1/values` |
| [Choose the rows](restapi/choose-the-rows.md) | `filter`, `sort`, `first` of `values` |
| [Interpolate to a point](restapi/interpolate.md) | `/api/v1/interpolate` |
| [Summarize around a point](restapi/summarize.md) | `/api/v1/summarize` |
| [Get statistics](restapi/statistics.md) | `/api/v1/statistics` |
| [Read a station's history](restapi/history.md) | `/api/v1/history` |
| [Look up station ids](restapi/station-ids.md) | `/api/v1/station-ids` |
| [List the providers](restapi/providers.md) | `/api/v1/providers` |
| [List a network's parameters](restapi/coverage.md) | `/api/v1/coverage` |
| [Look up a parameter](restapi/glossary.md) | `/api/v1/glossary` |
| [List forecast runs](restapi/issues.md) | `/api/v1/issues` |
| [Get weather warnings](restapi/alerts.md) | `/api/v1/alerts` |
| [Get storm cells](restapi/storm-cells.md) | `/api/v1/storm-cells` |
| [Get design rainfall](restapi/kostra.md) | `/api/v1/kostra` |
| [Get radar images](restapi/radar.md) | `/api/v1/radar/frames`, `/radar/frame` |
| [Ask about the server](restapi/server.md) | `/api/v1/version`, `settings`, `auth`, `/health`, `/ready` |

## Topics

| Page | For |
| --- | --- |
| [Name stations and time](restapi/requests.md) | names, ids, regions, time windows, the one vocabulary |
| [The answer and its metadata](restapi/answers.md) | licence, warnings, GeoJSON, headers, compact text |
| [Partial answers and warnings](restapi/partial-answers.md) | what is missing and why |
| [From JavaScript](restapi/javascript.md) | `fetch`, errors, retries, streaming |
| [Errors](restapi/errors.md) | problem types, codes, retrying |
| [Limits and timeouts](restapi/limits.md) | what is refused, an answer in part |
| [Streaming](restapi/streaming.md) | `ndjson` and `csv`, row by row |
| [Caching](restapi/caching.md) | `ETag` and `Cache-Control` |
| [Charts and image size](restapi/charts.md) | chart formats |
| [SQL filters](restapi/sql-filters.md) | removed, and what to use |
| [Versions and the OpenAPI document](restapi/versioning.md) | `/api/v1`, deprecation |
| [Run it for others](restapi/running.md) | hosts, settings, security |

To see the failures explained by what you see, read [Troubleshooting](troubleshooting.md).

<details>
<summary>Where the old sections went</summary>

#### Web App

The [web app](../web-app/index.md).

#### What every endpoint shares

[GeoJSON](restapi/answers.md#geojson), [names, ids and windows](restapi/requests.md).

#### Versioning

[Versions](restapi/versioning.md).

#### Deprecation

[Deprecation](restapi/versioning.md#deprecation).

#### Response metadata

[The answer and its metadata](restapi/answers.md), [warnings](restapi/partial-answers.md).

#### The OpenAPI document

[The OpenAPI document](restapi/versioning.md#the-openapi-document).

#### One vocabulary

[One vocabulary](restapi/requests.md#one-vocabulary).

#### Examples

[The endpoints](#endpoints).

#### Providers

[List the providers](restapi/providers.md).

#### Coverage

[List a network's parameters](restapi/coverage.md).

#### Extent

[Extent](restapi/providers.md#extent).

#### Glossary

[Look up a parameter](restapi/glossary.md).

#### Settings

[Settings](restapi/server.md#settings).

#### Stations

[Find stations](restapi/stations.md).

#### Station ids (a WMO, WIGOS or ICAO id at every provider)

[Look up station ids](restapi/station-ids.md).

#### Issues (available model-run datetimes)

[List forecast runs](restapi/issues.md).

#### History

[Read a station's history](restapi/history.md).

#### Alerts

[Get weather warnings](restapi/alerts.md).

#### Storm cells

[Get storm cells](restapi/storm-cells.md).

#### Precipitation radar

[Get radar images](restapi/radar.md).

#### Kostra

[Get design rainfall](restapi/kostra.md).

#### Values

[Get values](restapi/values.md).

#### Interpolate and summarize

[Interpolate to a point](restapi/interpolate.md), [summarize around a point](restapi/summarize.md).

#### Choose the rows

[Choose the rows](restapi/choose-the-rows.md).

#### The grammar

[The grammar](restapi/choose-the-rows.md#the-grammar).

#### What the options do

[What the options do](restapi/choose-the-rows.md#what-the-options-do).

#### Parameters as columns

[Parameters as columns](restapi/choose-the-rows.md#parameters-as-columns).

#### What was searched

[What was searched](restapi/choose-the-rows.md#what-was-searched).

#### Limits and streaming

[Limits and streaming](restapi/choose-the-rows.md#limits-and-streaming).

#### What is not evaluated

[What is not evaluated](restapi/choose-the-rows.md#what-is-not-evaluated).

#### Statistics

[Get statistics](restapi/statistics.md).

#### How complete a group is

[How complete a group is](restapi/statistics.md#how-complete-a-group-is).

#### Which aggregate for which parameter

[Which aggregate for which parameter](restapi/statistics.md#which-aggregate-for-which-parameter).

#### The answer

[The answer of `statistics`](restapi/statistics.md#the-answer).

#### Examples

[More examples](restapi/statistics.md#more-examples).

#### SQL filters

[SQL filters](restapi/sql-filters.md).

#### Charts

[Charts and image size](restapi/charts.md).

#### Image size

[Image size](restapi/charts.md#image-size).

#### Limits

[Limits and timeouts](restapi/limits.md).

#### Compact

[Compact text](restapi/answers.md#compact-text).

#### Streaming

[Streaming](restapi/streaming.md).

#### Caching

[Caching](restapi/caching.md).

#### Timeout

[Timeout](restapi/limits.md#timeout).

#### A client that stops reading

[A client that stops reading](restapi/limits.md#a-client-that-stops-reading).

#### An answer in part

[An answer in part](restapi/limits.md#an-answer-in-part).

#### Concurrency

[A busy server](restapi/limits.md#a-busy-server), [what a host sets](restapi/running.md#concurrency).

#### Rows in flight

[Rows in flight](restapi/running.md#rows-in-flight).

#### Allowed hosts

[Allowed hosts](restapi/running.md#allowed-hosts).

#### Running it for others

[Run it for others](restapi/running.md).

#### Health and readiness

[Health and readiness](restapi/server.md#health-and-readiness).

#### Errors

[Errors](restapi/errors.md).

#### The `code` of a problem

[The `code` of a problem](restapi/errors.md#the-code-of-a-problem).

#### MCP endpoint

[MCP server](mcp.md).

</details>

```{toctree}
:hidden:

restapi/stations.md
restapi/values.md
restapi/choose-the-rows.md
restapi/interpolate.md
restapi/summarize.md
restapi/statistics.md
restapi/history.md
restapi/station-ids.md
restapi/providers.md
restapi/coverage.md
restapi/glossary.md
restapi/issues.md
restapi/alerts.md
restapi/storm-cells.md
restapi/kostra.md
restapi/radar.md
restapi/server.md
restapi/requests.md
restapi/javascript.md
restapi/answers.md
restapi/partial-answers.md
restapi/errors.md
restapi/limits.md
restapi/streaming.md
restapi/caching.md
restapi/charts.md
restapi/sql-filters.md
restapi/versioning.md
restapi/running.md
```
