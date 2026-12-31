# Station history

A station changes over its lifetime: it is renamed, changes operator, moves, gets other instruments, and has
periods in which a parameter is missing. The station history is what the provider publishes of that, and it is
the place to look when a series has a jump that the weather does not explain.

## Overview

Only DWD observation publishes a history (`DwdObservationRequest`). You get up to one history for each station and dataset,
since DWD publishes its station metadata per dataset. A history has five sections, and every record gives its span as
`valid_from` and `valid_to`.

| Section | What it holds |
| --- | --- |
| `name` | the station's and its operator's names, each with the span it was in use |
| `parameter` | what was measured, with unit and source |
| `device` | instruments, their height and measurement method |
| `geography` | position and elevation over time |
| `missing_data` | a summary and the periods without a value |

<details>
<summary>Networks without a history, and requests for several datasets</summary>

Another network answers a request for a history with a `NotImplementedError` (`History not implemented for ...`), and
the REST API with a 501 of the kind `not-implemented`.

A request for several datasets gives up to one history per station and dataset.

</details>

<details>
<summary>A DWD directory that came back empty</summary>

DWD lists the files of a dataset in directories: `historical`, the `meta_data` of a 1, 5 and 10 minute dataset, the
dataset's own directory for the solar datasets, and `recent` for an urban dataset without a `historical` one.

A directory may come back empty or missing, or list files and no description of its stations, while the stations are
looked up or the history read. The REST API, the MCP tool, the command line and Python then answer with the histories of
the datasets that are listed (a 200, exit 0).

`file-skipped` warnings name the directory and the periods of the dataset that were skipped for it, and, where the
history was to read it, the stations. The answer is partial and carries no cache header. Try again later.

`stations` and `values` do the same for the stations they look up. A station with no file in a listing that is there has
no history of it, which is the source's answer and no warning. A connection that cannot be made, a failing server and a
200 page that is no index of a directory are errors as before.

</details>

<details>
<summary>Compact text</summary>

`format=compact` (`--format=compact`, `to_compact()`) is [a text of a header and tables](compact.md#history): a table
for each section, a row for each record, with all sections usually in under a third of the characters of the JSON that
the REST API and the command line answer. (Python's `to_json()` has no metadata block unless asked, and for a few
records it can be shorter than the text.)

An empty `valid_to` in the text is a name, operator or position that still holds. The MCP tool answers compact text
unless a call asks for `format=json`.

</details>

<details>
<summary>No snapshots</summary>

The history is what the provider lists today. It cannot be asked for "the station as it was on a date"; to find the entry
that applies on a date, filter a section by its `valid_from` and `valid_to`.

</details>

## Python usage

Ask the request for its history, one station or many:

```python
from wetterdienst import Settings
from wetterdienst.provider.dwd.observation import DwdObservationRequest

settings = Settings()

# the history of station 1048, one history for each dataset the request names
request = DwdObservationRequest(
    parameters=["daily/kl"],
    settings=settings
).filter_by_station_id(1048)
history = next(request.history().query())
# the same as JSON, as `/api/history` and `wetterdienst history` return it
print(history.to_json(sections={"name"}))
# access history for climate summary daily station 1048 (Dresden Klotzsche)
# the station it belongs to, "01048" as the stations frame spells it
print(history.history.station_id)
# the resolution and dataset it was read for, "daily" and "climate_summary"
print(history.history.resolution, history.history.dataset)
# naming
for station_name_change in history.history.name.station:
    print(station_name_change)
for operator_name_change in history.history.name.operator:
    print(operator_name_change)
# device changes
for device_change in history.history.device:
    print(device_change)
# geography changes
print(history.history.geography)
# parameter (measurement) changes
print(history.history.parameter)
# missing data periods
print(history.history.missing_data)
```

## Command line

The `history` command takes the stations as `stations`/`values` do (`--stations` or `--all`), and `--sections` narrows
the result.

```bash
# Full history for station 1048 (Dresden-Klotzsche).
wetterdienst history --provider dwd --network observation --parameters daily/kl --stations 1048

# Only the naming and geography sections.
wetterdienst history --provider dwd --network observation --parameters daily/kl \
  --stations 1048 --sections name,geography
```

- **Sections:** `name`, `parameter`, `device`, `geography` and `missing_data`.
- **Format:** JSON by default, or compact text with `--format=compact`.
- **To a file:** `--target file://history.json`; the target must end with `.json`, or `.txt` for compact text.

<details>
<summary>What the records hold</summary>

Each record in a section gives its span as `valid_from` and `valid_to`. For a station or operator name still in use, and
for the station's current position in `geography`, `valid_to` is null in the JSON.

The `valid_from` and `valid_to` of a record are written in the JSON as the timestamps of every other result, ISO 8601 in
UTC to the microsecond, such as `1926-05-01T00:00:00.000000+00:00`.

Each history also gives its station's `station_id` and the `resolution` and `dataset` it belongs to, whichever sections
are asked for. DWD observation publishes station metadata per dataset, so a request for several datasets answers up to
one history per station and dataset.

</details>

## REST API

When the REST API is enabled, station history can be queried via:

GET /api/history?provider={provider}&network={network}&stations={station_ids}&parameters={parameters}&sections={sections}

`sections` can be a set of `name`, `device`, `geography`, `parameter` and `missing_data`.
[Read a station's history](restapi/history.md) has every parameter of the route.

<details>
<summary>What the answer holds</summary>

As on the command line, each history gives its station's `station_id` and the `resolution` and `dataset` it belongs to,
whichever sections are asked for.

The answer is JSON by default, with the `metadata` block of the [REST API](restapi.md#response-metadata) and a list
`histories` with up to one entry for each station and dataset.

</details>

## Notes

- Station history relies on provider-specific metadata; where a provider publishes none the request is refused, see
  [Overview](#overview).
- The responses are cached like any other download, see [Settings](settings.md) for the cache. A listing that came
  back empty or missing is not kept in it.
- In Python the warning about a skipped directory is a log line at level `WARNING`, and `filter_by_station_id` and `all`
  of an empty directory answer the stations of the other periods.

<details>
<summary>Reading that warning in Python</summary>

`wetterdienst.util.response_warnings.recorded_warnings` gives the warning of a skipped directory after
`begin_response()`, as the REST API does.

</details>
