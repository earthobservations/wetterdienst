# Climate of a place

```{include} ../../app/i18n/about/climate.en.md
:end-before:  Choose a station of
```

<p><a class="docs-open-tool" href="/climate">Open Climate of a place</a></p>

Before anything is chosen, the page offers a few examples: press one to see its result. A browser with saved places is
not shown them.

<figure class="docs-figure">
<picture class="docs-shot docs-shot-light">
<source media="(max-width: 640px)" srcset="/shots/climate/result-narrow-light.webp" width="780" height="2366">
<img src="/shots/climate/result-wide-light.webp" alt="The climate chart of Hamburg-Fuhlsbüttel, 1991 to 2020: the mean daily maximum, mean temperature and mean daily minimum of each month as lines over bars of the precipitation" width="1100" height="1018" loading="lazy" :zoom="false">
</picture>
<picture class="docs-shot docs-shot-dark">
<source media="(max-width: 640px)" srcset="/shots/climate/result-narrow-dark.webp" width="780" height="2366">
<img src="/shots/climate/result-wide-dark.webp" alt="The climate chart of Hamburg-Fuhlsbüttel, 1991 to 2020: the mean daily maximum, mean temperature and mean daily minimum of each month as lines over bars of the precipitation" width="1100" height="1018" loading="lazy" :zoom="false">
</picture>
<figcaption>The climate of Hamburg, 1991 to 2020. Data: Deutscher Wetterdienst.</figcaption>
</figure>

## What you can do

The climate of a station also opens from its panel on the [map](map.md), where the measurements chosen are the daily climate data or the station is one of NOAA, and from its [climate stripes](climate-stripes.md) of the temperature, or of any kind for a station of NOAA.

Five steps take you from a place to its climate.

### 1. Choose a station

Search the stations of the German Weather Service by name, or switch to **Worldwide (NOAA)** for the stations of NOAA's GHCN daily. **Map** picks a station on the map.

**Tip:** the address of the page keeps the station and the period, so you can share it.

### 2. Read the chart

Temperatures are lines and are read on the left, in °C; precipitation is the bars, read on the right, in mm. Both scales start from one zero line. **Show as table** under the chart lists the same figures month by month, and the year.

### 3. Change the period

**Reference period** takes the averages over 1991 to 2020, over 1961 to 1990 or over the station's whole record.

### 4. See the threshold days

**Threshold days** shows a bar for every year of the record: frost days, ice days, summer days, hot days and tropical nights, as far as the station measures the daily minimum and maximum. The dashed line is the average of the reference period. Tap a bar, or move to it with the arrow keys, for a year's number; a hollow bar is a year with missing days, whose number reads "at least". A threshold that no day of the record has passed is said in a sentence in place of its chart. **Show as table** lists every year.

<figure class="docs-figure">
<picture class="docs-shot docs-shot-light">
<source media="(max-width: 640px)" srcset="/shots/climate/days-narrow-light.webp" width="780" height="1512">
<img src="/shots/climate/days-wide-light.webp" alt="The threshold days of Hamburg-Fuhlsbüttel: one chart of bars for each of frost, ice, summer and hot days and tropical nights, a bar a year, with the average of 1991 to 2020 as a dashed line" width="1100" height="408" loading="lazy" :zoom="false">
</picture>
<picture class="docs-shot docs-shot-dark">
<source media="(max-width: 640px)" srcset="/shots/climate/days-narrow-dark.webp" width="780" height="1512">
<img src="/shots/climate/days-wide-dark.webp" alt="The threshold days of Hamburg-Fuhlsbüttel: one chart of bars for each of frost, ice, summer and hot days and tropical nights, a bar a year, with the average of 1991 to 2020 as a dashed line" width="1100" height="408" loading="lazy" :zoom="false">
</picture>
<figcaption>The threshold days of Hamburg. Data: Deutscher Wetterdienst.</figcaption>
</figure>

### 5. Look up the records

**Records** lists the five warmest and coldest and wettest years and months of the station's measured and complete months, and how far each is from the average of the reference period. Under the lists the page says what is not ranked for missing days.

<figure class="docs-figure">
<picture class="docs-shot docs-shot-light">
<source media="(max-width: 640px)" srcset="/shots/climate/records-narrow-light.webp" width="780" height="1600">
<img src="/shots/climate/records-wide-light.webp" alt="The records of Hamburg-Fuhlsbüttel: tables of the warmest, coldest and wettest years and months, each with its value and its difference to the average of 1991 to 2020" width="1100" height="1230" loading="lazy" :zoom="false">
</picture>
<picture class="docs-shot docs-shot-dark">
<source media="(max-width: 640px)" srcset="/shots/climate/records-narrow-dark.webp" width="780" height="1600">
<img src="/shots/climate/records-wide-dark.webp" alt="The records of Hamburg-Fuhlsbüttel: tables of the warmest, coldest and wettest years and months, each with its value and its difference to the average of 1991 to 2020" width="1100" height="1230" loading="lazy" :zoom="false">
</picture>
<figcaption>The records of Hamburg. Data: Deutscher Wetterdienst.</figcaption>
</figure>

**Show me how** leads you through the page in five steps with the climate of Hamburg-Fuhlsbüttel: the station, the chart, the threshold days, the records and the link to share.

## Example

```{include} ../../app/i18n/about/climate.en.md
:start-after: ## Example
:end-before: ## Questions
```

## What you see

| On the page | What it means |
| --- | --- |
| **Mean daily maximum** and **minimum** | The average warmest and coldest temperature of a day of the month |
| **Mean temperature** | The average of the daily means, at a station of the German Weather Service |
| **Mean of maximum and minimum** | Their midpoint, at a station of GHCN daily |
| **Precipitation** | The average sum of the month |

## More details

<details>
<summary>

### What the page reads

</summary>

Two requests of [`statistics`](../usage/restapi.md) by year and month, and a third at a station of GHCN daily that has no month with both a maximum and a minimum; the browser averages the months over the period, so changing the period asks for nothing. The records are made of the same answers. A station of GHCN daily is listed while it still reports and has a long temperature record; one that stopped opens by a link with its id.

</details>

## Questions

<details>
<summary>

### How is an average made?

</summary>

```{include} ../../app/i18n/about/climate.en.md
:start-after: ### How is an average made?
:end-before: ### Why is a month missing?
```

</details>

<details>
<summary>

### Why is a month missing?

</summary>

```{include} ../../app/i18n/about/climate.en.md
:start-after: ### Why is a month missing?
:end-before: ### Why is the scale different at some places?
```

</details>

<details>
<summary>

### Why is the scale different at some places?

</summary>

```{include} ../../app/i18n/about/climate.en.md
:start-after: ### Why is the scale different at some places?
:end-before: ### What is different outside Germany?
```

</details>

<details>
<summary>

### What is different outside Germany?

</summary>

```{include} ../../app/i18n/about/climate.en.md
:start-after: ### What is different outside Germany?
:end-before: ### What are threshold days?
```

</details>

<details>
<summary>

### What are threshold days?

</summary>

```{include} ../../app/i18n/about/climate.en.md
:start-after: ### What are threshold days?
:end-before: ### What counts as a record?
```

</details>

<details>
<summary>

### What counts as a record?

</summary>

```{include} ../../app/i18n/about/climate.en.md
:start-after: ### What counts as a record?
```

</details>
