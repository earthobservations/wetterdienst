# Alerts

DWD's weather warnings that are in force, one row for each warning, by municipality or district.

<!-- facts -->

| key fact | value |
| --- | --- |
| Country | Germany (national network) |
| Data | Warnings |
| API key | not needed |
| Licence | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/) |
| Credit line | Source: Deutscher Wetterdienst |
| In a request | `DwdWeatherAlertRequest`, `wetterdienst alerts`, `/api/v1/alerts`, MCP `alerts` |

<!-- /facts -->

## A first request

The warnings in force in the middle of Berlin:

<!-- tabs -->

**Python**

```python
from wetterdienst.provider.dwd.alerts import DwdWeatherAlertRequest

result = DwdWeatherAlertRequest(latitude=52.52, longitude=13.40).query()
print(result.df)
```

**Command line**

```bash
wetterdienst alerts \
  --latitude=52.52 \
  --longitude=13.4
```

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/alerts" \
  -d "latitude=52.52" \
  -d "longitude=13.4"
```

**MCP**

The [MCP](../../../../usage/mcp.md) tool `alerts`:

```json
{
  "latitude": 52.52,
  "longitude": 13.4
}
```

<!-- /tabs -->

## What to watch for

- **Ask for a place:** without one the answer is every warning of Germany, which can be large.
- **No warning** is an answer, not a failure: it comes with `no-alerts-for-place`.
- **Names** are DWD's German names; a point is the reliable way to ask. A warning for the sea may have no polygon.
- **Earlier warnings** are kept for about 48 hours.

## Datasets

Warnings come by municipality or by district, in several languages.

<details>
<summary>The products, granularity and place</summary>

#### Overview

The DWD publishes its public weather warnings ("Warnungen") in the
[Common Alerting Protocol (CAP)](https://opendata.dwd.de/weather/alerts/cap/) v1.2 format. Each
warning is a CAP XML document describing a single alert — its event, severity, timing, texts and
affected areas. `wetterdienst` exposes the DWD full-snapshot products, which bundle one CAP file per
currently active warning, and flattens every alert into a single row.

Warnings are available on two spatial granularities, selected via the `granularity` argument:

- `community` (default) — per municipality (Gemeinde, `COMMUNEUNION` products)
- `district` — per district (Landkreis, `DISTRICT` products)

and in several languages via the `language` argument (`de`, `en` (default), `es`, `fr`, `mul`); see
[Languages](#languages) for `mul`, which holds eight.

Because the products are full snapshots, an empty result simply means there are currently no active
warnings (for the place, if one was asked for, see [A place](#a-place)). The data faithfully follows the official
[CAP DWD Profile](https://www.dwd.de/DE/leistungen/opendata/help/warnungen/cap_dwd_profile_en_pdf_1_12.pdf).

#### A place

A snapshot is every warning of Germany, so its size follows the weather: the JSON answers of the 48 hours up to
2026-12-24 were 270 KB to 1.8 MB, by the time, the product and the language. That is more than 25,000 tokens, and more
than an assistant can read (Claude Code saves such a result to a file). Three arguments keep the warnings for one place, on every surface
(`DwdWeatherAlertRequest`, `wetterdienst alerts`, REST `/api/alerts` and the MCP tool `alerts`); without them the answer
is the whole snapshot, as it was.

| Argument | Keeps the warnings |
| --- | --- |
| `latitude` and `longitude` | whose polygons contain the point. They are given together; a point on the edge of a polygon is inside it, and one in a hole (the island in a warning for the sea around it) is outside |
| `name` | with an area of that name, **DWD's German name** (`München`, not `Munich`), its words in any case and in either Unicode form of an umlaut, in every area that has them (`Kiel` is `Stadt Kiel`, not `Kielstau`; `Hamburg` is also `Gemeinde Wentorf bei Hamburg`, and `München` also `Kirchheim b. München`), or of that warn cell id: `101002000`, or its 8-digit municipality key `01002000`, which is the same for a commune (`801002000`) and its district where one cell carries it (a city that the community product splits into quarters, such as Augsburg, `09761000`, has a cell for each: ask for it by name or by point) |

With both, a warning must be for the point and for the name. A `name` of only whitespace names no area and is refused (a
`RequestError` in Python, a 422 of `name` in the REST API, a tool error in MCP, a usage error of `--name`); an empty one
is none. The point test needs no more than the standard library, so it works without the `interpolation` extra.

Three things to know about what a place finds:

- A **point is matched against the polygons** of a warning, the event area DWD draws, which follows the borders of the
  communes or districts it is for. A warning for the **sea** (`Ostfriesische Küste`, `501000001`) of the community
  product has no polygon, only its area and warn cell, so no point is in it: find it by its `name`. In the district
  product the same warning has a polygon.
- A **name is matched against the areas a warning is issued for**, and a place without a warning is in none: a `name`
  that matches nothing says only that no warning has it, not that the place does not exist or that nothing is in force
  there. The names are in German whatever the `language`, and a name matches every area with that word. **A point is the
  reliable way to ask about one place**; use a name for what a point cannot say (a warning for the sea), or a warn cell id.
- A **hole** of a polygon (`EXCLUDE_POLYGON`: the land inside a warning for the sea, the Baden-Baden enclave of Kreis
  Rastatt) is outside the warning, also where the area has several polygons: each hole is attached to the polygon it lies
  in, in the `geometry` of the answer too.

A place without a warning is **an answer, not a failure**: the REST API answers 200 with `"alerts": []`, `counts.rows`
of 0 and a `no-alerts-for-place` warning in `metadata.warnings`. Its message says what was asked and how many warnings
of the snapshot are for other places, in the words of what was asked:

- for a point that no polygon contains, that nothing in force covers it and, where the snapshot holds warnings with no
  polygon (the sea, in the community product), how many, and that a name or `granularity=district` finds them;
- for a name that no area carries, which does not say that nothing is in force there (the names are German);
- for both, how many warnings contain the point and how many list the name, none being both;
- for a snapshot without any warning, that no warning is in force anywhere: the one true all-clear.

An MCP tool's answer for a `name` that matches no area of any warning in force has a second warning, `no-area-matched`
(GH-4338): the name found nothing to filter by, which is no all-clear for the place, so ask by point. It is told when
the snapshot holds warnings and none lists the name; the REST API, the command line and Python tell
`no-alerts-for-place` alone. A tool's answer is also cut to 40,000 characters (see
[The size of an answer](../../../../usage/mcp/answers.md#the-size-of-an-answer)): a warning is mostly its polygon and the list
of its areas, which are left out of each warning where the answer is over, and then the least severe warnings.

Its code is in the `X-Wetterdienst-Warnings` header of a CSV answer, which has no block, and the text in the `metadata`
of the command line's JSON. Nothing is told for a request without a place, nor for a place with a warning. Its
`data_updated_at` is that of the whole snapshot ([Update date](#update-date)).

Measured on 2026-11-12, against the live community snapshot of 16 warnings (JSON, characters): the whole snapshot is
114,240, Kiel 13,260 (one warning), Norderney 19,628 (two) and Munich 1,701 (none, the reason).

```python
from wetterdienst.provider.dwd.alerts import DwdWeatherAlertRequest

kiel = DwdWeatherAlertRequest(granularity="district", latitude=54.32, longitude=10.14).query()
also_kiel = DwdWeatherAlertRequest(granularity="district", name="Kiel").query()
```

</details>

<details>
<summary>Date, languages and earlier snapshots</summary>

#### Update date

The `data_updated_at` of the [`metadata`](../../../../usage/restapi/answers.md#when-the-data-was-updated) of an answer is the newest
`sent` of the warnings of the **whole snapshot**, which DWD states in each of them (a warning that is updated is sent
again). It is the same for a request for a [place](#a-place), whatever its answer holds: a place with a few warnings, or
with none, carries the time of the snapshot that was checked, and a `timestamp` taken from it reads that snapshot. A
snapshot with no warning has none.

#### Languages

`de`, `en`, `es` and `fr` are products of one language: each CAP message has one `<info>` block, in `de-DE`, `en`,
`es` or `fr`. The `mul` product bundles eight in one message, `de-DE` first and then `en`, `fr`, `es`, `ar`, `ru`,
`tr` and `pl`. Measured on the live products (2026-11-06, both granularities, every message of each): the blocks of a
`mul` message differ in four texts, `event`, `headline`, `description` and `instruction`, and now and then in the
`parameters`, where DWD writes a unit in the language's script (`<2 [см]` for the size of hail in Russian, seen
2026-12-31). The times, the event code, the groups and the areas are the same in all eight.

So an alert of `mul` is **one row, the first block's** (German), as for the single languages, and the other seven blocks
are its `translations`: a list, in the order of the message, of the `language` of the block and the fields in which it
differs from the first block: those texts, and `parameters` (the whole list) where one of its entries differs. A field
that is not in a translation is the row's. `translations` is `[]` for a message of one block, so the answer for `de`, `en`, `es` and `fr` holds `"translations": []`
and is 20 bytes an alert larger.

```json
{
  "alert_id": "2.49.0.0.276.0.DWD.PVW.1793919540000.77ce7ce7-312a-495c-97de-d1e9b23b8f85.MUL",
  "language": "de-DE",
  "event": "NEBEL",
  "headline": "Amtliche WARNUNG vor NEBEL",
  "...": "...",
  "translations": [
    {"language": "en", "event": "fog", "headline": "Official WARNING of FOG", "description": "There is a risk of fog (level 1 of 1).\n...", "instruction": "..."},
    {"language": "fr", "event": "Brouillard", "headline": "ALERTE officielle INTEMPÉRIES pour BROUILLARD", "...": "..."}
  ]
}
```

(The real answer has all the fields of an alert and the seven translations; two are shown, cut.) A block that DWD
should ever let differ in more than text would show that too, in the fields an alert has: the field is then in its
translation. (What the parser does not read of a block, such as an `altitude`, the `audience`, the `LICENSE` code or the
description of a polygon area, is not compared; in DWD's messages it is the same in every block.) A text a block lacks
and the first one has is `null` in its translation. `translations` is `[]` on every row, also for a message without any
`<info>`.

What it costs: the texts of the seven languages are **3 to 5 KB an alert**, whatever its geometry, which is held once
and varies from alert to alert. How much that is of an answer depends on the snapshot: on 2026-11-06 the `mul` answer
was 12 % larger than the `de` one on a community snapshot (593 KB against 666 KB as JSON) and 8 % larger on a district
one (819 KB against 882 KB); over the 13 `mul` snapshots of a 48-hour window the district answers were 3.8 to 23.1 %
larger, the community ones 7.0 to 59.8 % (the largest, of a snapshot of 2 small alerts). Ask for the language you read
if you need only one.

#### Historical snapshots

DWD keeps a rolling **~48-hour** window of timestamped snapshots (there is no long-term archive).
Pass a `timestamp` to select the warnings that were active at a point in time — the newest
snapshot produced at or before that moment is used. A naive datetime or ISO string is interpreted
as UTC. A `timestamp` outside the rolling window raises an error. Omit `timestamp` for the current
(latest) snapshot.

```python
import datetime as dt

from wetterdienst.provider.dwd.alerts import DwdWeatherAlertRequest

# warnings that were active ~6 hours ago
six_hours_ago = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=6)
request = DwdWeatherAlertRequest(granularity="district", timestamp=six_hours_ago)
result = request.query()
print(result.snapshot)  # UTC production time of the selected snapshot
```

</details>

## Output and interfaces

Python gives a data frame, Python and the command line write files, and REST and MCP answer too.

<details>
<summary>Data frames, files, command line and REST</summary>

#### As DataFrame

`DwdWeatherAlertRequest.query()` returns a `DwdWeatherAlertResult` whose `.df` attribute is a
[polars](https://pola.rs/) DataFrame with one row per alert. Each row carries the alert/info fields
(event, severity, urgency, certainty, timing, headline, description, ...), the DWD event code and
groups, the `parameters` (an ordered list of `{name, value}`, since a name such as `wind direction`
may repeat), the `translations` (the further languages of a `mul` alert, see [Languages](#languages)),
the affected `warncell_ids` / area names, and a GeoJSON `MultiPolygon` `geometry`
combining all of the alert's polygon areas (`null` for alerts that only reference warn cells without
polygons). The result's `.snapshot` attribute holds the UTC production time of the selected snapshot
(`None` for the latest one).

```python
from wetterdienst.provider.dwd.alerts import DwdWeatherAlertRequest

request = DwdWeatherAlertRequest(granularity="community", language="en")
result = request.query()
print(result.df)
```

The result can also be rendered directly:

```python
result.to_dict()                    # {"snapshot": ..., "alerts": [...]} with nested geometry/parameters
result.to_ogc_feature_collection()  # GeoJSON FeatureCollection (geometry = MultiPolygon, + snapshot)
result.to_geojson()                 # GeoJSON string
result.to_csv()                     # CSV (list columns comma-joined, nested fields JSON-encoded)
result.to_compact()                 # a text of a header and tables, see below
result.to_format("GeoJSON", indent=2, with_metadata=True)  # "json", "geojson", "csv" or "compact", in any case
```

`to_json` and `to_geojson` take `indent` (a number of spaces, `True` for 4, `False` or `None` for one line, which is
the default here) and `with_metadata`, which puts the `metadata` block (provider, licence, credit line and the date of
the data) first, as the other results do; CSV has no place for it. The result is outside the
[frozen results](../../../../usage/compatibility.md#python-api) of the Python API.

`to_compact()` (`wetterdienst alerts --format=compact`, `format=compact` of the REST route) is [a text of a header and tables](../../../../usage/compact.md#alerts):
the header says what was asked (`granularity`, `language`, the point and the name), the snapshot and every warning of the answer, the table
`alerts` has a row for each warning (event, severity, urgency, certainty, times, headline, description, instruction), and the areas,
`parameters`, `translations` and polygon of each warning are tables of their own. An MCP tool answers it where a call gives no `format`.

#### To a file

`result.to_target("file://alerts.csv")` writes the alerts to a file, in the format its extension names, as
`to_target` of the other results does ([Export](../../../../usage/export.md)):

| File | Holds |
| --- | --- |
| `.json` | what the REST API answers for `format=json`: `metadata`, `snapshot`, `alerts`; an alert has its areas, `parameters`, `translations` and `geometry` nested, as `to_dict` has them |
| `.geojson` | the `FeatureCollection` of `to_geojson`, with `metadata` and `snapshot` as foreign members |
| `.csv` | `to_csv`, bare: no `metadata` block, which `with_metadata=True` writes beside it |

A JSON or GeoJSON file is on one line, as the answer is (a district snapshot is about 614 KB so and 3.7 MB indented);
`pretty=True` (`--pretty` on the command line) indents it with 4 spaces. A CSV file has nothing to indent.

Nothing else is written. A database target (`duckdb://`, `sqlite://`, ...) is refused with an `ExportRefusedError`, as
are `.parquet`, `.xlsx` and the other file types, with the message naming the three the result is written as: an
alert is nested (one alert has several areas, `parameters`, `translations` and a polygon), and there is no table for it yet.
`if_exists` is `replace` (the default), `fail` or `skip`; `append` is refused for a file, as for the other results.

**A row of the CSV is an alert**, the row of `result.df`: one CAP message, so one line per warning, whatever number
of areas it covers. Its columns are the 29 of `df`, in its order (`alert_id`, `status`, ..., `parameters`, `warncell_ids`, `area_names`,
`geometry`, `references`, `language`, `translations`), written as follows:

- text and the codes (`event`, `severity`, `event_code`, ...) as they are; a gap is an empty field;
- `effective`, `onset`, `expires` and `sent` as ISO 8601 strings in UTC, `2026-07-26T07:23:00.000000+00:00`;
- the areas are two fields, `warncell_ids` and `area_names`, each the values of all the alert's entity areas joined
  with a comma: `809272121,809276148` and `Gemeinde Grainet,Stadt Zwiesel`. A name that itself holds a comma cannot be told
  from two names, so read the ids, or use JSON, which keeps both as lists;
- `groups` joined with a comma in the same way;
- `parameters` (the ordered `{name, value}` list, which repeats a name such as `wind direction` where DWD does),
  `translations` (the further languages of a `mul` alert: a list of the `language` and the texts that differ, `[]` for
  a single language) and `geometry` (the `MultiPolygon` of all the polygon areas, empty for an alert of warn cells
  alone) as JSON text in one field, which `json.loads` reads. A geometry is long: that of a large warning passes the 32,767 characters that
  Excel keeps of a cell (4 of the 11 on one district snapshot), and the 131,072 that Python's `csv` module reads of a
  field unless `csv.field_size_limit` is raised, where it raises `_csv.Error: field larger than field limit`. Read
  the geometry from the `.json` or `.geojson` file.

```text
alert_id,status,event,severity,sent,parameters,warncell_ids,area_names,geometry
2.49.0.0.276.0.DWD.PVW.1785050580000.6bd1534c-....ENG,Actual,gale-force gusts,Moderate,2026-07-26T07:23:00.000000+00:00,"[{""name"": ""gusts"", ""value"": ""65-75 [km/h]""}, {""name"": ""wind direction"", ""value"": ""west""}]","809272121,809276148","Gemeinde Grainet,Stadt Zwiesel","{""type"": ""MultiPolygon"", ""coordinates"": [[[[12.0, 49.0], ...]]]}"
```

(The real file has all 29 columns; 9 are shown, in their order, and the geometry is cut.) What a row holds is what
the frame holds, in every format: the fields of the first `<info>` block of the CAP message, and its further blocks as
`translations`. A `mul` message of eight languages is still one row of the CSV, with the seven others as JSON text in
its `translations` field, as the same list is in a JSON or GeoJSON file
([#3801](https://github.com/earthobservations/wetterdienst/issues/3801)).

A snapshot without a warning is written as it is: `"alerts": []` beside the `metadata` block in JSON, no features
in GeoJSON and the header alone in CSV, where the other results leave a target as it is for an empty result. No warning is an answer, and a file
that a schedule rewrites must not keep the warnings of the run before.

The JSON and the GeoJSON file carry the licence, the credit line and the date of the data in their `metadata` block. A
CSV file has no place for it, so `with_metadata=True` writes the block beside any of the three, as
`alerts.csv.metadata.json`, the block `/api/alerts` answers with:

```python
result.to_target("file://alerts.csv", with_metadata=True)  # alerts.csv and alerts.csv.metadata.json
```

#### CLI

```bash
# all current warnings on community basis as JSON
wetterdienst alerts

# district basis, German, as GeoJSON
wetterdienst alerts --granularity=district --language=de --format=geojson

# warnings active 6 hours ago (UTC, within the rolling ~48h window; GNU date)
wetterdienst alerts --granularity=district --timestamp="$(date -u -d '6 hours ago' +%Y-%m-%dT%H:%M:%S)"

# the warnings for a place: a point, or a name or warn cell id (a few warnings, not the whole of Germany; but
# a warning is mostly its polygon and areas, so a place with a warning over a large area is large: on 2026-11-23
# the REST answer for Kiel was 184,612 characters for three warnings)
wetterdienst alerts --latitude=54.32 --longitude=10.14
wetterdienst alerts --granularity=district --name=Kiel

# write current warnings to a GeoJSON file, or a CSV one with its metadata beside it
wetterdienst alerts --target=file://alerts.geojson
wetterdienst alerts --target=alerts.csv --with-metadata
```

With `--target` the extension (`.json`, `.geojson` or `.csv`) decides the format, as it does for `stations` and
`values`, so a `--format` that names another one, or a file of another type, is a usage error (exit code 2), and a
database `--target` is refused. `--pretty` indents a JSON or GeoJSON file. `--if-exists` is `replace` by default, and `--with-metadata` writes
`<file>.metadata.json` beside the file, so it needs a `--target`. A file that cannot be written, or that `--if-exists=fail`
finds there, is an error with exit code 1.

#### REST API

```bash
wetterdienst restapi
```

```bash
curl "http://localhost:7890/api/alerts?granularity=community&format=geojson"

# the warnings for a place
curl "http://localhost:7890/api/alerts?latitude=54.32&longitude=10.14"
curl "http://localhost:7890/api/alerts?granularity=district&name=Kiel"
```

`latitude` without `longitude` (or the reverse) is a 422.

</details>
