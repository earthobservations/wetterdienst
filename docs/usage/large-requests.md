---
file_format: mystnb
kernelspec:
  name: python3
---

# Getting more than the limit

The REST API and the MCP tools refuse a request that is too large, with a 400 of the kind `limit-exceeded`. The library
and the command line have no limits. This page lists the ways to the data, in the order to try them.

The refusal says which limit and by how much, for instance:

```text
This request would return about 614,866 rows, more than the 500,000 this server sends as one answer.
This request reads 1284 stations, more than the 100 this server allows for one request.
```

| Try | When it fits | The limit it answers |
| --- | --- | --- |
| [Ask for less](#ask-for-less) | you need less than you asked for | all |
| [Stream it](#stream-it) | one large answer, read as it arrives | `rows` |
| [Ask in slices](#ask-in-slices) | still too large, too slow, or a client that cannot stream | `rows`, `stream_rows`, `stations` |
| [Leave the server](#leave-the-server) | a long record or a whole network | `stream_rows`, `stations` |
| [Run your own server](#run-your-own-server) | many people need more than the defaults | all |

An [assistant](#from-an-assistant) and the [app](#from-the-app) ask the same API and meet the same refusals. What the
limits are and how a row is counted is under [Limits](restapi/limits.md); the settings are in [Settings](settings.md).

## Ask for less

A request is counted before any value is downloaded, so a refusal costs nothing. Narrow it by one of these:

- **Window.** `timestamp=2020` is a year, `timestamp=2020-08` a month, `timestamp=2020-08-01/2020-08-05` five days.
  A date covers everything it names, see [Time windows](restapi/values.md#time-windows).
- **Periods.** Without a `timestamp`, a provider read per period (DWD) is counted over the release:
  `periods=recent` is about the last two years.
- **Parameters.** Name one (`daily/climate_summary/temperature_air_mean_2m`), not a whole dataset (`daily/kl`).
- **Stations.** A list of ids, or a smaller `rank`, `distance` or bounding box.

For a few rows out of a long series (the lowest value, the days over a limit, the coldest day of each year), have the
server [choose the rows](restapi/choose-the-rows.md): `sort=value&first=1` or `filter=value>=35`.

`GET /api/version` reports the limits of the instance you talk to, under `limits`. A server sets its own, so size a
request with those.

<details>
<summary>What the rows of a request come to</summary>

```bash
http localhost:7890/api/version
```

The rows of `values` are an estimate and an upper bound (see [Limits](restapi/limits.md)): the readings each station can
hold in the window, times the parameters. Without a `timestamp` they are counted over the record of each station, so
add a window first.

What one parameter of one station comes to with the defaults:

```{code-cell}
from wetterdienst import Settings

settings = Settings()
READINGS_PER_DAY = {"1_minute": 1440, "5_minutes": 288, "10_minutes": 144, "hourly": 24, "daily": 1}

print(f"{'':>10} {'as one body':>12} {'streamed':>12}   years of one parameter of one station")
for resolution, per_day in READINGS_PER_DAY.items():
    body = settings.restapi_max_rows / per_day / 365.25
    streamed = settings.restapi_max_stream_rows / per_day / 365.25
    print(f"{resolution:>10} {body:>12,.2f} {streamed:>12,.2f}")

# rows a day are readings of the resolution, times parameters, times stations: hourly, 5 parameters, 20 stations
print(f"\n{settings.restapi_max_rows // (24 * 5 * 20)} days of 24 * 5 * 20 rows fit in one body")
```

- One body is met by a year of 1-minute readings (525,600 rows) or about five years of 5-minute readings.
- The hourly records of DWD that reach back to the 1890s meet it too: Potsdam's is more than a million rows a
  parameter. With `periods=recent` it is about 17,500.
- A whole dataset multiplies: `daily/kl` is more than a dozen parameters, and Potsdam's whole daily record comes to
  more than 680,000 rows.
- A century of daily readings of one parameter of one station is 36,500 rows and fits.
- In the long shape each parameter adds its rows. In the wide shape a timestamp is one row, so it counts less.

</details>

<details>
<summary>How stations are counted, and how <code>first</code> and <code>filter</code> are limited</summary>

- A `rank` counts as that many stations: `rank=250` of `values` is refused where the limit is 100.
- `all=true` counts every station of the network that can have data in the window. A station that closed more than a
  year before it (two for annual data) is not counted and not read. One named by id is, unless its list begins after the
  window.
- Every ECCC station is counted, though its walk still skips those whose `FIRST_DATE` is after the window.
- The unit is the station: a station asked for three datasets is one.
- A request with `first` or a `filter` may read up to `stream_rows`, whatever its format. What it chooses is held to
  `rows`.
- A `sort` alone holds everything it reads, so it keeps the `rows` limit for what it reads.

</details>

## Stream it

`format=ndjson` and `format=csv` are sent as they are built, one station at a time, so the server does not hold the
answer. A stream is held to `stream_rows` (10,000,000 by default, twenty times `rows`), and a refusal for `rows` says in
its `detail` where a stream would fit. Take CSV for a file:

```bash
curl --fail-with-body -o dresden.csv "http://localhost:7890/api/values?provider=dwd&network=observation&parameters=daily/climate_summary/temperature_air_mean_2m&stations=01048&timestamp=2020&format=csv"
```

`--fail-with-body` makes a refusal an error. Without it the problem is written into the file and the exit code is 0.

| | `format=ndjson` | `format=csv` |
| --- | --- | --- |
| Reads well in | a program that checks what it received | a file, a spreadsheet, polars, DuckDB, `curl -o` |
| Metadata | first line (`metadata`), last line (`end`: counts, every warning) | `X-Wetterdienst-*` headers, sent first: no row count, only warnings known by then |
| Values | JSON numbers and `null` | text, so a reader guesses the types |
| A whole answer | ends with the `end` line | the transfer is complete |
| A failure midway | last line is `error`, with the problem | the connection is cut, and the server logs it |

Take NDJSON when the answer must be known to be complete: a stream with no `end` line was cut short. The lines and
headers are described under [Streaming](restapi/streaming.md).

<details>
<summary>Read the CSV with polars</summary>

The same `curl` line reads ten million rows; here it is a year of one station, so that it runs in a second. A CSV has no
end line, so `curl` exit code 18 (a chunked transfer that stops early) is the only sign of a failure. A client of yours
has to fail on it too.

Polars guesses types from the first rows. It would read `station_id` `01048` as 1048, and `quality_flags` (`10` here,
`G,measurement:T` elsewhere) as a number and fail with a `ComputeError`. Name both as strings:

```python
# needs the dresden.csv of the curl command above
import polars as pl

lazy = pl.scan_csv(
    "dresden.csv",
    schema_overrides={"station_id": pl.String, "quality_flags": pl.String},
    try_parse_dates=True,
)
lazy.select(pl.col("value").mean()).collect()
```

</details>

<details>
<summary>Read NDJSON with the standard library</summary>

One line is in memory at a time. The first line is `metadata` and the last `end`. The rows are saved to a file that
polars scans; `metadata` and `end` stay out of it. An `error` line is raised, and a loop that ends without `end` was cut
short.

The example asks a local server, as the REST samples do; the hosted instance is `https://wetterdienst.eobs.org/api`.

```python
# needs a server on localhost:7890
import json
import urllib.parse
import urllib.request

import polars as pl

BASE = "http://localhost:7890/api"
query = urllib.parse.urlencode(
    {
        "provider": "dwd",
        "network": "observation",
        "parameters": "daily/climate_summary/temperature_air_mean_2m",
        "stations": "01048,04411",
        "timestamp": "2020",
        "format": "ndjson",
    }
)

with urllib.request.urlopen(f"{BASE}/values?{query}") as response, open("rows.ndjson", "w") as out:
    for line in response:
        record = json.loads(line)
        if "metadata" in record:
            continue
        if "error" in record:
            raise RuntimeError(record["error"]["detail"])
        if "end" in record:
            end = record["end"]
            break
        out.write(line.decode())
    else:
        raise RuntimeError("the stream was cut short: it has no `end` line")

print(end["counts"])  # {'stations': 2, 'rows': 732}
pl.scan_ndjson("rows.ndjson").group_by("station_id").agg(pl.col("value").mean()).collect()
```

`requests` and `httpx` do the same with `iter_lines()` on a streamed response (`requests.get(url, stream=True)`,
`httpx.stream("GET", url)`).

</details>

<details>
<summary>Timeouts and what <code>ndjson</code> refuses</summary>

- `ndjson` refuses `with_stations` (a 400).
- A stream may run longer than the timeout, which holds between two chunks.
- The first station is read before the response begins. If it takes longer than the timeout, the answer is a 504: ask
  again, what was downloaded is cached.
- A later station that is too slow is the last line of NDJSON (`error`), or a cut CSV.
- When a stream ends so, or its client leaves, the server stops reading stations for it.

</details>

## Ask in slices

Ask in parts when a request is over `stream_rows`, one station takes longer than the timeout, or your client cannot
stream. Each part fits, a failed part is asked again alone, and downloads are cached, so a second try is cheaper.

- **Windows of `timestamp`.** The rows of a day are readings per day times parameters times stations. One call takes as
  many whole days as fit under `max_rows`. Written as dates (`2020-01-01/2020-01-31`), windows neither overlap nor gap.
- **Batches of station ids**, when there are more stations than one call may read (100 by default).

<details>
<summary>The loop over windows</summary>

The loop writes each window to a file, so running it again resumes where it stopped. It is for a local server:

```python
# needs a server on localhost:7890
import datetime as dt
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import polars as pl

BASE = "http://localhost:7890/api"
# 502, 503 and 504 of the server and 429 of the web app say in `Retry-After` when to ask again
RETRY = {429, 502, 503, 504}


def get(path: str, **query: str) -> dict:
    """Ask the API and give the JSON of the answer; wait and ask again when it says to, up to five times."""
    url = f"{BASE}/{path}?{urllib.parse.urlencode(query)}"
    for _ in range(5):
        try:
            with urllib.request.urlopen(url) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            if error.code not in RETRY:
                # a 400 has to be rephrased: the body is the problem and its `detail` says how
                raise RuntimeError(json.load(error)["detail"]) from error
            time.sleep(int(error.headers.get("Retry-After", 30)))
    raise RuntimeError(f"/{path} was not answered in 5 tries")


limits = get("version")["limits"]

# the readings a day holds at each resolution; the calendar ones hold fewer, so that a day each is on the safe side.
# A parameter is `resolution/dataset/parameter`
READINGS_PER_DAY = {
    "1_minute": 1440,
    "5_minutes": 288,
    "6_minutes": 240,
    "10_minutes": 144,
    "15_minutes": 96,
    "hourly": 24,
    "6_hours": 4,
    "subdaily": 24,
    "daily": 1,
    "monthly": 1,
    "annual": 1,
}


def windows(start: dt.date, end: dt.date, parameters: list[str], stations: int):
    """Cut start..end into runs of whole days that the limit for one answer allows."""
    per_day = sum(READINGS_PER_DAY[parameter.split("/")[0]] for parameter in parameters) * stations
    # a server with no limit (0) is asked for ten years at a time
    days = limits["max_rows"] // per_day if limits["max_rows"] else 3660
    if days < 1:
        raise ValueError("a single day is over the limit: ask for fewer parameters or stations")
    while start <= end:
        stop = min(start + dt.timedelta(days=days - 1), end)
        yield start, stop
        start = stop + dt.timedelta(days=1)


def read_windows(name: str, first: dt.date, last: dt.date, parameters: list[str], stations: list[str]) -> None:
    """Write the readings of the stations for each window to `name-<start>.parquet`, unless an earlier run did."""
    for start, stop in windows(first, last, parameters, len(stations)):
        path = Path(f"{name}-{start}.parquet")
        if path.exists():
            continue
        answer = get(
            "values",
            provider="dwd",
            network="observation",
            parameters=",".join(parameters),
            stations=",".join(stations),
            timestamp=f"{start}/{stop}",
        )
        for warning in answer["metadata"]["warnings"]:
            if warning["code"] in ("timeout-partial", "file-skipped"):
                raise RuntimeError(f"not saved, the answer is partial: {warning['message']}")
        if answer["values"]:
            frame = pl.DataFrame(answer["values"], infer_schema_length=None)
            frame.with_columns(pl.col("timestamp").str.to_datetime(time_zone="UTC")).write_parquet(path)


# 20 years of 10-minute readings: 1,051,200 rows, three calls with the default limit
parameters = ["10_minutes/temperature_air/temperature_air_2m"]
read_windows("slice", dt.date(2000, 1, 1), dt.date(2019, 12, 31), parameters, ["01048"])

paths = sorted(Path().glob("slice-*.parquet"))
df = pl.concat([pl.read_parquet(path) for path in paths], how="vertical_relaxed") if paths else pl.DataFrame()
```

- A server that answers 502, 503 or 504 (the web app: 429, see [Rate limit](../web-app/run-your-own.md#rate-limit)) says
  when to ask again in `Retry-After`. `get()` tries up to five times, then raises.
- A 400 has to be rephrased, and its `detail` says how.
- A window without readings is a 200 with no `values`, and writes no file.
- A 200 can be partial: [out of time](restapi/limits.md#an-answer-in-part), or a
  [file let go](restapi/partial-answers.md#files-that-were-let-go). The loop saves nothing of that window and stops with
  the warning's message: run it again later.
- If the message says retrying will not help, take `file-skipped` out of the check to accept the gap. If time keeps
  running out, ask for fewer stations under a new `name`, after deleting the files written under the old one.

</details>

<details>
<summary>Batches of stations</summary>

A `rank` has no offset (it is the nearest N, at most the limit), so the batches come from a `stations` listing. A
listing is held to its rows, not to the station limit, and with a `timestamp` it names only stations with a record in
the window. Each batch cuts its own windows, so every call fits both limits.

The listing can be partial too: its `file-skipped` warning says that stations may be missing, so the code stops on it.

```python
# needs a server on localhost:7890, and what the example above defines
parameters = ["daily/climate_summary/temperature_air_mean_2m"]
first, last = dt.date(2024, 1, 1), dt.date(2024, 12, 31)

# the nearest 250 stations with a record in the window
listing = get(
    "stations",
    provider="dwd",
    network="observation",
    parameters=",".join(parameters),
    latitude="51.1",
    longitude="13.7",
    rank="250",
    timestamp=f"{first}/{last}",
)
for warning in listing["metadata"]["warnings"]:
    if warning["code"] == "file-skipped":
        raise RuntimeError(f"stations may be missing from the list: {warning['message']}")
ids = [station["station_id"] for station in listing["stations"]]

size = limits["max_stations"] or len(ids)  # 0 is no limit
for i in range(0, len(ids), size):
    read_windows(f"batch{i // size}", first, last, parameters, ids[i : i + size])

paths = sorted(Path().glob("batch*-*.parquet"))
df = pl.concat([pl.read_parquet(path) for path in paths], how="vertical_relaxed") if paths else pl.DataFrame()
```

A request by `rank` or `name` reads stations that you did not name. `metadata.request.stations.ids` lists them, up to
100. Above that it is `null` (on a server with a station limit above 100 or 0) and `counts.stations` says how many;
read the `station_id` column of the `values` for which.

</details>

## Leave the server

The Python library and the command line have no limits: a request is as large as the provider's files. Only where the
answer goes matters.

`values().to_target(...)` reads and writes one station at a time, so memory holds one station, not the answer. A database
takes the stations one after the other. A file takes one frame, so write one file for each station:

```{code-cell}
import tempfile
from pathlib import Path

import duckdb
import polars as pl

from wetterdienst.exceptions import ExportRefusedError
from wetterdienst.provider.dwd.observation import DwdObservationRequest

request = DwdObservationRequest(
    parameters=["daily/climate_summary/temperature_air_mean_2m"],
    start="2019-01-01",
    end="2020-12-31",
)
stations = request.filter_by_station_id(station_id=("01048", "04411"))
directory = Path(tempfile.mkdtemp())

# into a database, a station at a time: the second is appended to the first
database = directory / "weather.duckdb"
stations.values().to_target(f"duckdb:///{database}?table=weather", if_exists="replace")
with duckdb.connect(str(database)) as connection:
    print(connection.sql("SELECT station_id, count(*) AS rows FROM weather GROUP BY station_id ORDER BY 1").pl())

# into files, one for each station, which polars reads as one
for result in stations.values().query():
    station_id = result.df.get_column("station_id")[0]
    result.to_target(f"file://{directory}/{station_id}.parquet")
print(pl.scan_parquet(directory / "*.parquet").group_by("station_id").len().sort("station_id").collect())

# one file for both is refused at the second station, after the first was written
try:
    stations.values().to_target(f"file://{directory}/all.parquet", if_exists="replace")
except ExportRefusedError as error:
    print("refused:", error)
print(pl.read_parquet(directory / "all.parquet").get_column("station_id").unique().to_list())
```

- A database takes the first station with `replace` and appends the rest; SQL does the rest of the work.
- `append` is refused for files, so several stations written to one `file://` target fail at the second, after the first
  is written. Parquet files, one a station, are read together by polars and DuckDB.
- The targets and `if_exists` modes are on [Export](export.md). For an answer that must not be held at all, use the
  `query()` loop or `to_target` to a database. The requests are under [Python API](python-api/read.md).

<details>
<summary>From the command line or a schedule</summary>

`--target` takes the same targets. It writes the whole answer at once, so memory is the size of the answer (the
library's `.all()`). See [Scheduling](scheduling.md).

```bash
wetterdienst values --provider=dwd --network=observation --parameters=daily/climate_summary/temperature_air_mean_2m --stations=01048 --timestamp=2020 --target=file://dresden.parquet
```

</details>

## Run your own server

The limits are settings of the host, so your own server sets them for its users. `0` means no limit. See the
[table of the limits](restapi/limits.md) and [Settings](settings.md); `GET /api/version` reports what a server started with.

- `WD_RESTAPI_MAX_STATIONS`
- `WD_RESTAPI_MAX_ROWS`
- `WD_RESTAPI_MAX_STREAM_ROWS`
- `WD_RESTAPI_MAX_FILES`
- `WD_RESTAPI_MAX_ROWS_IN_FLIGHT`
- `WD_RESTAPI_TIMEOUT`

In a container, pass them as environment variables (`docker run --env ...`), see [Docker](docker.md).

<details>
<summary>Start a server with its own limits, and what they protect</summary>

```bash
WD_RESTAPI_MAX_ROWS=2000000 WD_RESTAPI_MAX_ROWS_IN_FLIGHT=4000000 WD_RESTAPI_MAX_STATIONS=500 WD_RESTAPI_TIMEOUT=300 \
    wetterdienst restapi --listen 0.0.0.0:7890
```

- An answer sent as one body is built in memory. A long JSON row is about 200 bytes, and about 1 KB while built, so
  500,000 rows are about 0.5 GB per request.
- By default there are 20 requests at once and 500,000 rows of answers in all, see
  [Rows in flight](restapi/running.md#rows-in-flight).
- A request holds a thread until its work is done. One that timed out holds it until the station in hand is read, see
  [Timeout](restapi/limits.md#timeout).
- A reverse proxy in front has its own timeout, usually 60 seconds, that a longer `WD_RESTAPI_TIMEOUT` does not move.
- If others reach your server, raise one limit at a time and put a gateway in front that limits each client. See
  [Running it for others](restapi/running.md).

</details>

## From an assistant

The tools of the [MCP server](mcp.md) are REST routes run in process, so they have the same limits. The refusal comes back
to the assistant as text. A tool answers one body and does not stream.

Help it to ask for less:

- Ask for a window ("the daily maximum of 2024"). The assistant can follow the refusal and ask for the next one.
- Ask for fewer stations (the nearest three) or one parameter, not a dataset.
- For a record, a rare value or days over a limit, ask the server to choose the rows
  ([`sort=value&first=1`, `filter=value<=-20`](restapi/choose-the-rows.md)). `metadata.search` says how many values
  were searched.
- For a long series, a whole network or a file, ask it to write a script with the [library](#leave-the-server) or the
  loops above. Every row an assistant reads goes through its context, which holds a small part of 500,000 rows.

<details>
<summary>What a tool refuses, and how long answers are cut</summary>

A refusal through a tool reads `HTTP error 400: Bad Request - This request would return about 614,866 rows, more than
the 500,000 this server sends as one answer. ...`. It names only what works through a tool: a shorter `timestamp`
window, fewer `parameters` or fewer stations.

- `format=ndjson` and `csv` work through a tool as text, but a tool is held to `rows` in every format, not to
  `stream_rows`. What it reads for a `filter` or `first` is the larger of the two, as over REST.
- `interpolate` and `summarize` name no stations (the radius chooses them), have no `ndjson`, and their `csv` is not
  streamed. Their refusal, over REST too, names a shorter window or fewer parameters only.

An answer that is not refused but long is cut to 40,000 characters, `metadata` and the sentence of a CSV included (see
[The size of an answer](mcp/answers.md#the-size-of-an-answer)). The REST API and the library are not cut.

- `values` keeps the end nearest now, or the start of a `timestamp` window. Its `answer-truncated` warning names the
  window to ask for next.
- `stations` without a `name` keeps the first stations (nearest, for `rank` or `distance`) and says how many match, or
  how many the `rank` asked for.
- `alerts` leaves out the polygon and areas of each warning, then the least severe warnings.

</details>

## From the app

The Explorer calls the REST API, so it is held to the backend's limits (see
[Large selections](../web-app/explorer.md#large-selections)). It works with them in three ways:

- **A long record of a selection of stations** starts with the date range set to the newest window that fits in one
  answer, with a note under the fields. **Clear date range** asks for everything.
- **A refused request** is a state of the table, not an error. It says what to narrow, and **Show only the newest
  data** fills in the newest window that fits.
- **Download everything as CSV** is the refused request as `format=csv`, the [stream](#stream-it) behind a button.

<details>
<summary>Details of each, and using the API behind the app</summary>

- For a selection of stations, the newest window is used when their whole record is more than 90 % of one answer. The dates you type or share are never
  replaced, while the selection stays within one dataset.
- For the values of stations, a required range (1, 5 and 10 minute data) starts
  with the newest window of at most 100,000 values, where one day of it fits.
- A refusal over rows (or, for a series of stations, over stations) says, in the page's language, what the request
  comes to and what to narrow: a shorter date range, fewer parameters or, for a series of stations, fewer stations. An
  interpolation or summary names no stations.
- The CSV download is held to `stream_rows` and offered where the rows fit it, for a series of stations only. The browser
  saves it as it arrives.
- The app does not read the file, so the browser decides whether a refused or cut download is
  saved (Chrome reports both as failed). Take NDJSON from the REST API where the answer must be known to be whole.

For more, use the app to find what to read and take the data from its API. The app serves its backend under `/api`, so
the requests above work against it too (`https://wetterdienst.eobs.org/api/...` for the hosted instance), counted by
the app's [rate limit](../web-app/run-your-own.md#rate-limit).

</details>
