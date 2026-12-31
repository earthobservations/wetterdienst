# Reference pages

Providers, Glossary, Measurement, Methods and API are under **Reference** in the header of the app, where the Documentation (these pages) is listed too.

<p><a class="docs-open-tool" href="/measurement">Open How weather is measured</a></p>

<figure class="docs-figure">
<picture class="docs-shot docs-shot-light">
<source media="(max-width: 640px)" srcset="/shots/reference-pages/result-narrow-light.webp" width="780" height="1408">
<img src="/shots/reference-pages/result-wide-light.webp" alt="The page How weather is measured at its entry on wind" width="1100" height="720" loading="lazy" :zoom="false">
</picture>
<picture class="docs-shot docs-shot-dark">
<source media="(max-width: 640px)" srcset="/shots/reference-pages/result-narrow-dark.webp" width="780" height="1408">
<img src="/shots/reference-pages/result-wide-dark.webp" alt="The page How weather is measured at its entry on wind" width="1100" height="720" loading="lazy" :zoom="false">
</picture>
<figcaption>The entry on wind of “How weather is measured”.</figcaption>
</figure>

## What you can do

Three steps take you from a number to what stands behind it.

### 1. See who publishes the data

[Providers](/providers) lists each provider with its country and licence; a provider's own page has the credit line to cite.

### 2. Look up a parameter

Search the [Glossary](/glossary) by name or quantity for what a parameter measures and its unit.

<picture class="docs-shot docs-shot-light">
<img src="/shots/reference-pages/glossary-light.webp" alt="The Glossary on a phone at the entry of the mean air temperature at 2 m" width="390" height="600" loading="lazy" :zoom="false">
</picture>
<picture class="docs-shot docs-shot-dark">
<img src="/shots/reference-pages/glossary-dark.webp" alt="The Glossary on a phone at the entry of the mean air temperature at 2 m" width="390" height="600" loading="lazy" :zoom="false">
</picture>

### 3. Read how it is measured and worked out

[Measurement](/measurement) explains how a quantity is measured, [Methods](/methods) how the answers of **Ask the weather** are worked out, and [API](/api) how to read the same data from code.

## The pages

| Page | Address |
| --- | --- |
| Providers | `/providers` |
| Glossary | `/glossary` |
| Measurement | `/measurement` |
| Methods | `/methods` |
| API | `/api` |

## More details

<details>
<summary>

### Providers

</summary>

Who publishes the data: the country, the licence and the credit line to cite, and what the networks offer (their resolutions and datasets, shown when you ask for them), with a link into the explorer. A provider's page starts with links to the tools that show its data: Forecast, Radar, Warnings, Measurements (the Explorer, set to the network), Heavy rainfall and Climate stripes, each where the provider's networks serve it; a network that needs a key the server does not have gets no link. Where a provider has several measurement networks, each link is named by what the network holds.

</details>

<details>
<summary>

### Glossary

</summary>

What each parameter measures and the unit it comes back in, searchable by name and quantity (`?q=` starts the field with a search, `#temperature_air_mean_2m` goes to an entry).

</details>

<details>
<summary>

### Measurement

</summary>

**Measurement** (`/measurement`, "How weather is measured") explains how a quantity is measured, how a reading becomes a value, what the number can and cannot tell and where providers differ, one entry for each quantity with an anchor (`/measurement#wind`) and the sources it rests on: the WMO Guide to Instruments and Methods of Observation (WMO-No. 8: Volumes I, II and III of 2024, Volume V of 2023, the current editions) by volume and chapter, and the providers' own files. The entries are air and soil temperature, pressure, humidity and dew point, wind, precipitation, radiation, sunshine duration, visibility, evaporation, soil moisture, present weather and the state of the ground, clouds, snow, automatic weather stations, radar (with a link to the Radar tool), urban stations, road weather stations, how a value is formed (means, sums, maxima and minima), climate normals, time, observation, forecast and derived data, and data quality (the flags of the sources and the plausibility checks). The Glossary links each parameter it can to its entry ("How is this measured?"), and the entry links back to its parameters (`/glossary?topic=wind`). The texts are written in German and English; in another language an entry is shown in English, with a note (in German for Low German and Luxembourgish).

</details>

<details>
<summary>

### Methods

</summary>

**Methods** (`/methods`, "How the answers are worked out") is the reference page behind **Ask the weather**: one section for each of its questions, with an anchor (`/methods#season`), written from the question's own definition, so a new question appears on it with no edit of the page. A section has the method step by step, the formula where there is one, every period, threshold, statistic and fallback rule with the published work it comes from (the WMO Guide to Instruments and Methods of Observation, WMO-No. 8, Volume I, 2024; the WMO Guidelines on the Calculation of Climate Normals, WMO-No. 1203, 2017; DWD's own pages and dataset descriptions) and the place in it, the data, the terms (linked to "How weather is measured" and the Glossary instead of being written twice) and the limits of the answer. A choice that no published work makes is marked **wetterdienst's own choice**, with the reasoning. The page ends with the list of the works cited, each with what it is, who issues it and what the methods take from it. Under each answer a button, **How was this worked out?** (`aria-expanded`, a region it controls), opens the same in short for that answer: the station and its distance, the period and how many years or days it covers, the thresholds, the provider, dataset and licence with a link that opens the same data in the Explorer, the terms and the limits, and links to the section and the works. The texts are written in German and English, like those of Measurement; the titles of the works stay in their own language.

</details>

<details>
<summary>

### API

</summary>

The endpoints, the formats and the [MCP](../usage/mcp.md) endpoint of the instance, with examples.

</details>
