

# Explorer

```{include} ../../app/i18n/about/explorer.en.md
:end-before:  Choose a provider
```

<p><a class="docs-open-tool" href="/explorer">Open the Explorer</a></p>

<picture class="docs-shot docs-shot-light">
<source media="(max-width: 640px)" srcset="/shots/explorer/result-narrow-light.webp" width="780" height="1400">
<img src="/shots/explorer/result-wide-light.webp" alt="The Explorer's chart of the daily rain and mean temperature at Zinnwald-Georgenfeld in August 2002: 312 mm of rain on 12 August" width="1100" height="760" loading="lazy">
</picture>
<picture class="docs-shot docs-shot-dark">
<source media="(max-width: 640px)" srcset="/shots/explorer/result-narrow-dark.webp" width="780" height="1400">
<img src="/shots/explorer/result-wide-dark.webp" alt="The Explorer's chart of the daily rain and mean temperature at Zinnwald-Georgenfeld in August 2002: 312 mm of rain on 12 August" width="1100" height="760" loading="lazy">
</picture>

*Data in the pictures: Deutscher Wetterdienst.*

## What you can do

### Choose the data

A provider and a network, then a resolution, a dataset and parameters.

<picture class="docs-shot docs-shot-light">
<source media="(max-width: 640px)" srcset="/shots/explorer/data-narrow-light.webp" width="780" height="968">
<img src="/shots/explorer/data-wide-light.webp" alt="The Data card: provider, network, resolution, dataset and parameters" width="1030" height="478" loading="lazy">
</picture>
<picture class="docs-shot docs-shot-dark">
<source media="(max-width: 640px)" srcset="/shots/explorer/data-narrow-dark.webp" width="780" height="968">
<img src="/shots/explorer/data-wide-dark.webp" alt="The Data card: provider, network, resolution, dataset and parameters" width="1030" height="478" loading="lazy">
</picture>

### Choose stations or a point

Stations on the map or from the search, or a point for an interpolation or a summary.

### Read the chart

Press **Show**: the answer comes as a table and a chart, with [values details](#values-details) per station.

### Take it with you

Download it as CSV, JSON or GeoJSON, or take the request with [Get this data](#get-this-data).

<picture class="docs-shot docs-shot-light">
<source media="(max-width: 640px)" srcset="/shots/explorer/take-narrow-light.webp" width="748" height="1028">
<img src="/shots/explorer/take-wide-light.webp" alt="The Get this data dialog with the request as Python" width="672" height="490" loading="lazy">
</picture>
<picture class="docs-shot docs-shot-dark">
<source media="(max-width: 640px)" srcset="/shots/explorer/take-narrow-dark.webp" width="748" height="1028">
<img src="/shots/explorer/take-wide-dark.webp" alt="The Get this data dialog with the request as Python" width="672" height="490" loading="lazy">
</picture>

## Example

```{include} ../../app/i18n/about/explorer.en.md
:start-after: ## Example
:end-before: ## Questions
```

## The page

| Mode | What you read |
| --- | --- |
| **Station** | the measurements of the stations |
| **Interpolation** | the values of a point, estimated ([how](../usage/interpolation.md)) |
| **Summary** | the nearest station with data at each timestamp |

<details>
<summary>The three modes, as the app's About tells them</summary>

```{include} ../../app/i18n/about/explorer.en.md
:start-after: without writing code.
:end-before: ## Example
```

</details>

<details>
<summary>Choosing, and what the page says when something cannot be loaded</summary>

Pick a provider and network, a resolution, dataset and parameters, then stations on the map. Three modes: **Station** reads the measurements of the stations, **Interpolation** estimates the values of a point (see [Interpolation & Summary](../usage/interpolation.md)), **Summary** takes the nearest station with data at each timestamp.

Where the backend does not answer the coverage of the network picked (it is busy or unreachable), the selection says
"The data of this network could not be loaded." with a **Retry** that asks for it again and, once it is in, restores the
resolution, dataset and parameters of the link or of the choice made; a network that has no such data (an answer of "not
found") stays silent as before.

A station list that no answer came to says "The stations could not be loaded.", under the picker and in the open search,
with a **Retry**.

A select with a single option (the network and dataset of `nws`) has it chosen.

Where a range of dates is required and no station says where its record begins (`nws`, or a point), it starts with the
last days, and a note says that the page filled them in: 3 for minute data (fewer with many stations or parameters), 30
for hourly and daily, a year for monthly, ten for annual.

For stations whose records have all ended they are the last days of the record; a forecast starts today and runs ten
days ahead. A required date that is missing is said when **Show** is pressed.

</details>

## The result

A data viewer with the table and the chart; what you do not get is said above it.

<details>
<summary>Loading, units and warnings</summary>

A load of several stations that takes more than a few seconds also shows how many of them are read, as "3 of 12 stations". A load that takes more than a few seconds says how long it has taken and offers **Cancel**, which stops the request and leaves the selection and the result as they were.

A data viewer shows the table and a chart and downloads the result as CSV, JSON or GeoJSON. Pressing **Show** brings it into view once the answer is in. While the selection differs from the one the rows were asked with, it says "Selection changed, press Show to update"; the rows, and their downloads, stay as they were.

The unit of the values is in the header of `value` (or, where the parameters differ in unit, in a column `unit`; in the wide shape in each parameter's header) and on the chart's axis. A CSV has a `# Units:` line in its head (worded in the page's language), a JSON file `metadata.units`, a GeoJSON file the units of its `metadata.parameters`. Rows the query panel has rewritten get no unit.

What the backend says an answer is missing (its `metadata.warnings`, in English) is listed above the result: how many, the first two, and the rest to unfold. An answer with no rows says that the request was made and returned none.

</details>

### Values details

Count, min, max, mean and sum of each parameter and station.

<details>
<summary>How they are worked out</summary>

Its **Values Details** give count, min, max, mean and sum of each parameter, one row for each station chosen (named by its name and id, with the unit of the parameter in a column), in the order the stations are listed (a link keeps its order).

A sum is shown only for a parameter that adds up, one whose `aggregation` in the answer is `sum`, `count` or
`occurrence` (precipitation, sunshine duration, days with an event); for a temperature, a mean or a reading it is a
dash, and so it is for a parameter whose name states a window longer than its rows (`precipitation_amount_last_6h` in
hourly rows), whose windows overlap, while a window as long as the row (`_last_1h` hourly) still sums.

Rows the query panel has rewritten get no unit and no sum.

An interpolation or a summary is one series and has no station column.

The downloads do not carry the details.

</details>

## The tour

**Show me how** leads you through the Explorer in six steps.

<details>
<summary>The tour in detail</summary>

**Show me how** leads you through the Explorer in six steps. It stands in the empty area, and on a phone beside the link to this page. Once you chose a place, the button is in the head of the page.

The tour uses the rain of the August 2002 flood at Zinnwald-Georgenfeld. It fills in everything itself: you only press **Next**. The last step shows where to download.

Your own selection, result and view are kept and come back when the tour ends. End it at any time with the X or the Escape key. If the data cannot be loaded, the tour says so and offers **Retry**.

</details>

## Maps of an interpolation and a summary

A map sets the point, and another shows the stations behind a value.

<details>
<summary>How the two maps work</summary>

**Choose on a map**, under the point's fields, opens a map: a click sets the point, and **Use the centre of the map** does so for a keyboard, after moving the map with the arrow keys and + and -. A click gives no height, so none is kept and the temperature is not corrected for height until you type one.

**Show the stations used on a map**, above the table of the result, shows one time of the answer: the point, the
stations its value was made of with a line to each, and their distance, height, reading (as measured, and brought to the
elevation where the answer was) and weight; for a summary, the station whose value was taken.

Choose the time with the arrows, the slider or a date, and the parameter where several were asked for. A time without a
value says why and shows the stations used at other times, at most twelve.

Each time shown is one request for the readings of its stations (and a second for the positions of those without a
reading then, if any); nothing is requested while the map is closed.

</details>

## Places

A point can be found by the name of a place.

<details>
<summary>What a place fills in</summary>

In **Interpolation** and **Summary** the point given as coordinates can be found by the name of a place (the field "Find a place"), which fills the coordinates, shows the place with where it lies and says the temperature is not corrected for height (a place has none); the link carries `placeName` and `placeRegion` beside `lat` and `lon` (see [Places in the tools](search-and-settings.md#places-in-the-tools)).

With the point given as coordinates, a field "Find a place" fills the latitude and longitude with the position of the
place (four decimals) and shows the place with where it lies.

A place has no height: no elevation is taken from it and one that was there is cleared, and the temperature is then not
corrected for height, which is said beside the point (an elevation typed after is the reader's own, and the note goes).
A coordinate typed over, or a station as the source, ends the place.

The link: `lat`, `lon` (as before), `placeName`, `placeRegion`.

</details>

## Get this data

The request behind the rows, as a link, `curl`, Python, a command or a citation.

<details>
<summary>The five ways</summary>

**Get this data**, beside the downloads of the table, opens the request behind the rows on screen so that you can make it yourself and say where it came from. It has five ways, in a dialog:

- **Link**: the address of the answer, as JSON, on this server (`/api/v1/...`, the path of the contract that does not move with the next version of the API).

- **curl**: the same, one option to a line.

- **Python**: the request as the README writes it: the request class of the network imported from its package (`from
  wetterdienst.provider.dwd.observation import DwdObservationRequest`), its parameters and window, the stations by id or
  the point, and `print(result.df)`.

  Options of the library appear only where they are not its own defaults (`Options(...)`), so a plain request is a short
  snippet. It needs `pip install wetterdienst` (`"wetterdienst[interpolation]"` for an interpolation).

- **CLI**: the same request as a `wetterdienst values`, `interpolate` or `summarize` command.

- **Cite**: the provider's own credit line, the dataset, the stations or the point, the window, the day and the version of wetterdienst, and the licence, as text and as BibTeX.

Python and the command leave out what is the library's own default (a server that sets other defaults, `WD_TS_*`, is
another matter for the library on your machine, not for this one): the options you did not change and the units you did
not change.

The dialog is made when you press the button and asks for nothing of its own on a page's load (the version of
wetterdienst is the footer's).

The History, the climate stripes of DWD's stations (not those of GHCN daily, which the app's own server works out from
the days) and the Heavy rainfall have the same button, for their own request.

</details>

## Settings

The library's request options are settings here too.

<details>
<summary>Which settings, and where they are named</summary>

The Explorer offers the [options](../usage/settings.md#options) of the library as settings of a request, and names the units and the labels of the Settings page in one line with a link to it: see [Request options and the Explorer](search-and-settings.md#request-options-and-the-explorer).

</details>

## Large selections

| A selection too large | What the Explorer does |
| --- | --- |
| before you ask | starts with the newest window that fits |
| the server refuses it | says how much it is, and what to narrow |
| you want all of it | offers a CSV that is streamed |

<details>
<summary>The limits in detail</summary>

The Explorer asks the REST API, so a request it makes is held to the [limits](../usage/restapi/limits.md) of the backend, and it
meets them in three ways:

- **It starts a range that fits.** A selection of stations whose whole record is more than 90 % of what the server sends
  as one answer (500,000 rows by default) starts with the newest window that fits in the date range: at most that 90 %,
  rounded down to whole days, months or years.

  A note under the date fields says so ("Default range: the newest data (8 months, about 440,000 rows) ..."). **Clear
  date range** empties the range and keeps it empty (`range=all` in the link), to ask for everything.

  Dates you type, apply or share in a link are never replaced, as long as the selection stays within one dataset
  (another dataset starts over).

  For the values of stations, a range that is required (1, 5 and 10 minute data) starts with the newest window of at
  most 100,000 values, which its form accepts, where one day of it fits (otherwise the whole span, which the form asks
  you to narrow); a range that is required has no button to clear it.

- **It shows a refusal as a state of the table.**

  A request the server refuses over its limit (too many rows for one answer, or too many stations for a series of
  stations) is not a red error: the table area says, in the language of the page, how many rows (or stations) the
  request comes to against the limit, and what can be narrowed (a shorter date range, fewer parameters, fewer stations;
  an interpolation or a summary names no stations).

  For the rows it offers, where one fits, **Show only the newest data (...)**, which applies the newest window that fits
  to the date range and asks again, and, for the values of stations, **Download everything as CSV**.

- **It streams a CSV.** The download is the request again as `format=csv`, which the server holds to the higher
  `stream_rows` limit (10,000,000 by default) instead of `rows`, and it is offered where the rows fit that.

  The browser saves the file as it arrives, so the app does not hold it in memory, and the app does not read it: whether
  a refused or a cut download is saved is the browser's decision (Chrome reports both as failed). An interpolation or a
  summary has no stream and no such button.

Any other answer that is not data (a provider that is down, a limit the page has no wording for) shows what the backend
answered, and the request can be made again. See [Troubleshooting](../usage/troubleshooting.md) for what the answers mean. To
get more than a limit allows, see [Getting more than the limit](../usage/large-requests.md#from-the-app).

</details>

## Questions

<details>
<summary>Interpolation or Summary, limits, units and tips</summary>

```{include} ../../app/i18n/about/explorer.en.md
:start-after: ## Questions
```

</details>
