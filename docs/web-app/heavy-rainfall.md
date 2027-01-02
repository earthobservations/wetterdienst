# Heavy rainfall

```{include} ../../app/i18n/about/kostra.en.md
:end-before:  The values are those of KOSTRA-DWD
```

<p><a class="docs-open-tool" href="/kostra">Open Heavy rainfall</a></p>

Before anything is chosen, the page offers a few examples: press one to see its result. A browser with saved places is
not shown them.

<figure class="docs-figure">
<picture class="docs-shot docs-shot-light">
<source media="(max-width: 640px)" srcset="/shots/heavy-rainfall/result-narrow-light.webp" width="780" height="1428">
<img src="/shots/heavy-rainfall/result-wide-light.webp" alt="The design rainfall of a point in Berlin: a curve for each return period, and on a wide screen the table under it" width="1100" height="1030" loading="lazy" :zoom="false">
</picture>
<picture class="docs-shot docs-shot-dark">
<source media="(max-width: 640px)" srcset="/shots/heavy-rainfall/result-narrow-dark.webp" width="780" height="1428">
<img src="/shots/heavy-rainfall/result-wide-dark.webp" alt="The design rainfall of a point in Berlin: a curve for each return period, and on a wide screen the table under it" width="1100" height="1030" loading="lazy" :zoom="false">
</picture>
<figcaption>The design rainfall of a point in Berlin. Data: Deutscher Wetterdienst.</figcaption>
</figure>

## What you can do

Three steps take you from a place to its heavy rain.

### 1. Choose the point

Search for a town or a DWD station, click the map, or press **Use my location**. The coloured square is the cell of DWD's grid that holds your point.

**Tip:** the address of the page keeps the point you searched for or clicked, so you can share it.

<figure class="docs-figure">
<picture class="docs-shot docs-shot-light">
<img src="/shots/heavy-rainfall/map-point-light.webp" alt="The card for choosing the point, and the map with the grid cell that holds it" width="386" height="732" loading="lazy" :zoom="false">
</picture>
<picture class="docs-shot docs-shot-dark">
<img src="/shots/heavy-rainfall/map-point-dark.webp" alt="The card for choosing the point, and the map with the grid cell that holds it" width="386" height="732" loading="lazy" :zoom="false">
</picture>
<figcaption>The point and its grid cell. Map © <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a> (ODbL). Data: Deutscher Wetterdienst.</figcaption>
</figure>

### 2. Read the values

Each row is a duration, from 5 minutes to 7 days (up to 3 days in 2010R). Each column is a return period: how often, on average, such a rain comes back. The small figure under a value is DWD's tolerance.

**Tip:** switch from **Depth (mm)** to **Intensity (l/(s·ha))** if your plan asks for it.

### 3. Pick the version

**2020** is the current one. Take **2010R** only where a plan, a standard or an approval names it.

## Example

```{include} ../../app/i18n/about/kostra.en.md
:start-after: ## Example
:end-before: ## Questions
```

## The two versions

| Version | Grid | What you get |
| --- | --- | --- |
| **2020** (current) | 5 km | Depth, intensity and tolerance, for 22 durations |
| **2010R** (older) | About 8 km | Depth and a derived intensity, for 18 durations |

## More details

<details>
<summary>

### The page

</summary>

```{include} ../../app/i18n/about/kostra.en.md
:start-after: are sized with these values.
:end-before: ## Example
```

The field lists two groups, **Places** and **DWD stations**, and **Use my location** rounds your position to about 1 km in the browser. A point you searched for or clicked is kept in the address of the page (`?lat=&lon=`), so that the page can be shared. Your own position is the exception: it is kept in the memory of the page and never in the address, which has it only from **Share**, on your press (the notice says that the link holds your position).

Over the table is a depth-duration curve for each return period, and the map outlines the cell. The values are DWD's estimates for the cell, not measurements at the point. A point outside DWD's grid (outside Germany and a border of about 10 km, or in the sea) is told in words, not as a failure.

</details>

<details>
<summary>

### The versions

</summary>

The version of KOSTRA-DWD is chosen with a switch and kept in the address (`?version=2010R`; the current one, 2020, is the default and is left out of it). The page says in words that 2010R has no uncertainty. One version is shown at a time.

</details>

<details>
<summary>

### The data

</summary>

The values are read from the DWD tables by the backend (`GET /api/kostra`); see [KOSTRA heavy rainfall](../data/provider/dwd/kostra/index.md) for the grids, the durations and the return periods of both versions.

</details>

<details>
<summary>

### The tour

</summary>

**Show me how** leads you through the page in four steps with a point in Berlin: the point, the grid cell, the table and the uncertainty.

The button stands in the empty area, and on a phone under the head of the page. Once you chose a point, it is in the head of the page.

Your own point is kept and comes back when the tour ends. End it at any time with the X or the Escape key. If the data cannot be loaded, the tour says so and offers **Retry**.

</details>

## Questions

<details>
<summary>

### Is this a measurement or a forecast?

</summary>

```{include} ../../app/i18n/about/kostra.en.md
:start-after: ### Is this a measurement or a forecast?
:end-before: ### Which version do I use?
```

</details>

<details>
<summary>

### Which version do I use?

</summary>

```{include} ../../app/i18n/about/kostra.en.md
:start-after: ### Which version do I use?
:end-before: ### Why is there nothing for my point?
```

</details>

<details>
<summary>

### Why is there nothing for my point?

</summary>

```{include} ../../app/i18n/about/kostra.en.md
:start-after: ### Why is there nothing for my point?
:end-before: ### What are the depth and the intensity?
```

</details>

<details>
<summary>

### What are the depth and the intensity?

</summary>

```{include} ../../app/i18n/about/kostra.en.md
:start-after: ### What are the depth and the intensity?
```

</details>
