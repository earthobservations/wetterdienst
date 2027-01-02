# Climate stripes

Climate stripes, also called warming stripes, show how the climate of one station has changed. Each stripe is one
year: blue for a year cooler than the reference, red for a warmer one.

<p><a class="docs-open-tool" href="/stripes">Open the Climate stripes</a></p>

Before anything is chosen, the page offers a few examples: press one to see its result. A browser with saved places is
not shown them.

<figure class="docs-figure">
<picture class="docs-shot docs-shot-light">
<source media="(max-width: 640px)" srcset="/shots/climate-stripes/result-narrow-light.webp" width="780" height="1408">
<img src="/shots/climate-stripes/result-wide-light.webp" alt="The climate stripes of Hohenpeißenberg from 1781 to 2025: blue in the early years, deep red in the latest" width="1100" height="913" loading="lazy" :zoom="false">
</picture>
<picture class="docs-shot docs-shot-dark">
<source media="(max-width: 640px)" srcset="/shots/climate-stripes/result-narrow-dark.webp" width="780" height="1408">
<img src="/shots/climate-stripes/result-wide-dark.webp" alt="The climate stripes of Hohenpeißenberg from 1781 to 2025: blue in the early years, deep red in the latest" width="1100" height="913" loading="lazy" :zoom="false">
</picture>
<figcaption>Temperature at Hohenpeißenberg from 1781 to 2025. Data: Deutscher Wetterdienst.</figcaption>
</figure>

## What you can do

Four steps take you from a station to a picture of its climate.

### 1. Pick a station

Choose the **Weather element**, temperature or precipitation, and the **Data source**: DWD for Germany, or NOAA's GHCN daily for the world. Then search for a station, or pick it on the map.

**Tip:** **Available** shows the years the station has. Leave **Start year** and **End year** empty for all of them.

<picture class="docs-shot docs-shot-light">
<img src="/shots/climate-stripes/station-light.webp" alt="The choice of the station and of the first and last year" width="382" height="321" loading="lazy" :zoom="false">
</picture>
<picture class="docs-shot docs-shot-dark">
<img src="/shots/climate-stripes/station-dark.webp" alt="The choice of the station and of the first and last year" width="382" height="321" loading="lazy" :zoom="false">
</picture>

### 2. Read the stripes

Press **Show**. Each stripe is one year. Blue is cooler than the reference and red is warmer. For precipitation, brown is drier and teal is wetter.

**Tip:** a long record is easier to read after zooming in with the buttons above the chart.

### 3. See the numbers

Switch to **Table** for each year's value, its difference from the reference and its class. You can save the table as CSV.

<picture class="docs-shot docs-shot-light">
<img src="/shots/climate-stripes/table-light.webp" alt="The table with year, value, anomaly and class" width="390" height="482" loading="lazy" :zoom="false">
</picture>
<picture class="docs-shot docs-shot-dark">
<img src="/shots/climate-stripes/table-dark.webp" alt="The table with year, value, anomaly and class" width="390" height="482" loading="lazy" :zoom="false">
</picture>

### 4. Take the picture with you

**Download image** saves it as PNG, JPG or SVG, and copies the address of an image for a website. **Get this data** gives you the request behind a DWD station's stripes.

## Example

```{include} ../../app/i18n/about/stripes.en.md
:start-after: ## Example
:end-before: ## Questions
```

## Ways to look at the years

| View | What you see |
| --- | --- |
| **Stripes** | One coloured stripe for each year |
| **Bars** | The same years as bars, as tall as their difference from the reference |
| **Bars with scale** | The bars with an axis for the difference and one for the years |
| **Table** | Every year with its value, anomaly and class |

## More details

<details>
<summary>

### The page

</summary>

```{include} ../../app/i18n/about/stripes.en.md
:start-after: show how the climate of one station has changed.
:end-before: ## Example
```

The warming stripes of a DWD station or of a station of NOAA's GHCN daily, for temperature or precipitation, which the app makes itself of the annual values of the API (see [How the app makes the stripes](#how-the-app-makes-the-stripes)).

The stripes ask for the unit that the Settings page chooses for their kind; see [Units in the tools](search-and-settings.md#units-in-the-tools). The stripes of a station are also an image for another site: see [Climate stripes as an image](embedding.md#climate-stripes-as-an-image). Its address is in the **Download image** menu under the stripes (**Copy image address**; **Copy address of the stripes image** in the views with bars).

</details>

<details>
<summary>

### How the app makes the stripes

</summary>

The climate stripes are made by the app, from the annual values of the generic API: the stations of
`/api/stations` and the years of `/api/values` (`dwd/observation`, `annual/climate_summary` and
`annual/precipitation_more`), with the colour scale (the mean of 1971-2000, the standard deviation of 1901-2000)
calculated in the browser. NOAA's GHCN daily has daily values only, so the app's own server builds the years from them,
by the rules of WMO-No. 1203, and lists the stations that have a record long enough:

- `GET /_ghcn/annual?kind=temperature&station=USW00094728` (`kind` is `temperature` or `precipitation`, `unit_targets`
  optional, as `/api/values` takes it) answers one row for each year, the value `null` where the year fails the rules,
  with the unit, the way the days of a temperature were calculated (`midrange` of the daily maximum and minimum, or
  `tavg`) and the provider's credit and licence. It reads the station's days from `/api/values` of the backend (up to about
  25 MB of JSON for a record of 150 years, a third less with `drop_nulls=true`, which it asks for), and answers a few kilobytes.
- `GET /_ghcn/stations?kind=temperature` answers the stations of GHCN daily that still report (their record has no end or
  reaches into last year) and span ten complete years or more in the elements the kind is made of (an open record counts up
  to last year), which is the picker's list. It
  combines the lists `/api/stations` gives for one daily parameter each, with that element's span (backend 0.194.0): for the
  precipitation `precipitation_amount`; for the temperature `temperature_air_mean_2m` taken with the years
  `temperature_air_max_2m` and `temperature_air_min_2m` have in common, and reads them one after another (8 to 21 MB of
  JSON each).

Both are kept in the memory of the server for twelve hours, as the backend keeps the files of NOAA: a station's years
(at most 1,000 stations, the one used longest ago going first) and the list of the stations of each kind. A station asked
for by several clients at once is read once, and a failure is not kept. The two stripes routes run at most four reads of the
backend between them, side by side (a read holds up to 80 MB of memory while it is parsed); another 16 may wait for their turn, for 30 seconds at the
most, and a read beyond that is answered `503` with a `Retry-After` of 10 seconds. A read whose client has closed the
connection is given up, in the queue or under way, unless another client waits for the same station, and a read the backend
does not answer in 90 seconds is a `504`. Neither route is part of the backend's API: a deployment that serves the app serves them, one that serves the backend
alone does not.

</details>

<details>
<summary>

### The tour

</summary>

**Show me how** leads you through the page in four steps with the temperature of Hohenpeißenberg: the station, what the colours mean, the years and the picture to take with you.

The button stands in the empty area, and on a phone under the head of the page. Once you have a result, it is in the head of the page.

Your own choice and result are kept and come back when the tour ends. End it at any time with the X or the Escape key. If the data cannot be loaded, the tour says so and offers **Retry**.

</details>

## Questions

<details>
<summary>

### Why is a year blank?

</summary>

```{include} ../../app/i18n/about/stripes.en.md
:start-after: ### Why is a year blank?
:end-before: ### Which temperature do the stripes of GHCN daily use?
```

</details>

<details>
<summary>

### Which temperature do the stripes of GHCN daily use?

</summary>

```{include} ../../app/i18n/about/stripes.en.md
:start-after: ### Which temperature do the stripes of GHCN daily use?
:end-before: ### Can I show the stripes of a station in a README or on a web page?
```

</details>

<details>
<summary>

### Can I show the stripes of a station in a README or on a web page?

</summary>

```{include} ../../app/i18n/about/stripes.en.md
:start-after: ### Can I show the stripes of a station in a README or on a web page?
:end-before: ### How are the colours chosen?
```

</details>

<details>
<summary>

### How are the colours chosen?

</summary>

```{include} ../../app/i18n/about/stripes.en.md
:start-after: ### How are the colours chosen?
:end-before: ### What do the bars and the table show?
```

</details>

<details>
<summary>

### What do the bars and the table show?

</summary>

```{include} ../../app/i18n/about/stripes.en.md
:start-after: ### What do the bars and the table show?
```

</details>
