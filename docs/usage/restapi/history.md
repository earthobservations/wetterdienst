# Read a station's history

Read how a station changed over its life: its names and operators, moves, instruments and gaps. This is not weather
data: for measurements, [get values](values.md).

`GET /api/v1/history`, and `/api/history` is [the same route](../restapi.md#versioning).

Only `dwd/observation` publishes a history. [What it is and when to look](../station_history.md).

<!-- example -->

## Example

Who has run the station at Zinnwald-Georgenfeld (`05779`)?

<!-- tabs -->

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/history" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/kl" \
  -d "stations=05779" \
  -d "sections=name"
```

**Python**

The library needs no server.

```python
from wetterdienst.provider.dwd.observation import DwdObservationRequest

request = DwdObservationRequest(
    parameters=["daily/kl"],
)
history = next(request.filter_by_station_id("05779").history().query())
for operator in history.history.name.operator:
    print(operator)
```

**Command line**

```bash
wetterdienst history \
  --provider=dwd \
  --network=observation \
  --parameters=daily/kl \
  --stations=05779 \
  --sections=name
```

See [command line](../cli.md).

**MCP**

The [MCP](../mcp.md) tool `history`, which answers [compact text](../compact.md#history) unless told otherwise:

```json
{
  "provider": "dwd",
  "network": "observation",
  "parameters": "daily/kl",
  "stations": "05779",
  "sections": ["name"]
}
```

<!-- /tabs -->

The answer to the REST call, without its `metadata`:

```json
{
  "histories": [
    {
      "station_id": "05779",
      "resolution": "daily",
      "dataset": "climate_summary",
      "name": {
        "station": [
          {
            "station_id": "05779",
            "station_name": "Zinnwald-Georgenfeld",
            "valid_from": "1971-01-01T00:00:00.000000+00:00",
            "valid_to": null
          }
        ],
        "operator": [
          {
            "station_id": "05779",
            "operator_name": "Meteorologischer Dienst der DDR",
            "valid_from": "1971-01-01T00:00:00.000000+00:00",
            "valid_to": "1990-12-31T00:00:00.000000+00:00"
          },
          {
            "station_id": "05779",
            "operator_name": "DWD",
            "valid_from": "1991-01-01T00:00:00.000000+00:00",
            "valid_to": null
          }
        ]
      }
    }
  ]
}
```

<!-- /example -->

## Parameters

A request needs `provider`, `network`, `parameters` and either `stations` or `all`. Separate the entries of a list
with commas.

### What to read

<!-- parameters -->

- **`provider`** · text · required

  The weather service. Example: `provider=dwd`

- **`network`** · text · required

  The network of that service. Example: `network=observation`

- **`parameters`** · list · required

  The datasets whose history to read, as `resolution/dataset`. A single parameter selects its whole dataset.
  Example: `parameters=daily/kl`

<!-- /parameters -->

### Choose the stations

<!-- parameters -->

- **`stations`** · list · optional

  Station ids. An id the requested datasets do not have is left out and named in a warning. Example: `stations=01048,04411`

- **`all`** · true or false · default `false`

  Every station of the requested datasets. Mind the [station limit](#limits). Example: `all=true`

<!-- /parameters -->

### Shape of the answer

<!-- parameters -->

- **`sections`** · list of `name`, `parameter`, `device`, `geography`, `missing_data` · optional

  The sections to include. Left out, all five. Example: `sections=name,geography`

- **`format`** · one of `json`, `compact` · default `json`

  JSON, or [compact text](../compact.md#history). Example: `format=compact`

- **`with_stations`** · true or false · default `false`

  Add the stations asked for, as `stations`. Example: `with_stations=true`

- **`with_metadata`** · true or false · default `false`

  Add the units of the parameters and what the quality flags mean. Example: `with_metadata=true`

- **`pretty`** · true or false · default `false`

  Indent JSON. Example: `pretty=true`

<!-- /parameters -->

## The answer

`metadata` says [where the data is from and what was done](../restapi.md#response-metadata). `histories` has up to one entry
per station and dataset, with its `station_id`, `resolution`, `dataset` and these sections:

| Section | What it holds |
| --- | --- |
| `name` | the names of the station (`station`) and of its operator (`operator`) |
| `parameter` | what was measured, with unit and source |
| `device` | the instruments, their height and method |
| `geography` | position and elevation over time |
| `missing_data` | the number of missing values (`summary`) and the gaps (`periods`) |

- Every record says when it applied, as `valid_from` and `valid_to`, in UTC. A name, operator or position that still
  holds has an empty `valid_to`. An instrument or parameter in use ends at the date DWD's file was written.
- A station with no historical file in a dataset, such as one that began lately, has no history of it, and no warning
  says so.
- An id the requested datasets do not have is named in `metadata.warnings` (`unknown-station`) and has no history.
- If DWD's server lists a directory as empty, the answer is a 200 with what there is and a `file-skipped` warning
  ([more](../station_history.md)).
- `compact` has the sections as tables (`name` and `missing_data` are two each), in fewer characters than the JSON, with
  the same cache headers and an `ETag` of its own.

## Limits

The hosted server reads up to 100 stations for one request, so `all=true` is refused for a dataset that lists more, such
as `daily/kl`. It has 60 seconds for a request. [All limits](../restapi.md#limits).

A history may be kept for an hour (`Cache-Control: public, max-age=3600`), and has an
[`ETag`](../restapi.md#caching). An empty answer, and one with a warning, has neither.

## What can go wrong

An error is a JSON [problem](../restapi.md#errors): read `type` for the kind and `detail` for the reason.

| Status | `type` ends in | Usual cause |
| --- | --- | --- |
| 400 | `request-refused` | a weather parameter or dataset the network does not have |
| 400 | `limit-exceeded` | more than 100 stations |
| 404 | `unknown-network` | no such provider and network |
| 422 | `invalid-parameters` | a query parameter that is unknown or malformed, or not exactly one of `stations` and `all` |
| 429 | `rate-limited` | the hosted server: too many requests from one client, retry after `Retry-After` |
| 500 | `internal-error` | a defect of the server: report it with the `request_id` |
| 501 | `not-implemented` | a network that publishes no history |
| 502, 503, 504 | `upstream-…` | the data provider failed or did not answer: retry |
| 503 | `server-busy` | too many requests at once: retry after `Retry-After` |
| 504 | `request-timeout` | the server ran out of time: ask for less, or retry |

## More examples

```bash
# Where two stations stood, and with what instruments.
curl -G "https://wetterdienst.eobs.org/api/v1/history" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/kl" \
  -d "stations=01048,05779" \
  -d "sections=geography,device"

# The gaps of a station, as compact text.
curl -G "https://wetterdienst.eobs.org/api/v1/history" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/kl" \
  -d "stations=05779" \
  -d "sections=missing_data" \
  -d "format=compact"
```
