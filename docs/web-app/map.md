# Map

```{include} ../../app/i18n/about/map.en.md
:end-before:  NOAA's GHCN daily is the third layer
```

<p><a class="docs-open-tool" href="/map">Open the Map</a></p>

<figure class="docs-figure">
<picture class="docs-shot docs-shot-light">
<source media="(max-width: 640px)" srcset="/shots/map/map-narrow-light.webp" width="780" height="1062">
<img src="/shots/map/map-wide-light.webp" alt="A map of northern Germany with DWD's measuring stations, grouped into numbered circles, and Hamburg-Fuhlsbüttel marked in yellow" width="1029" height="576" loading="lazy" :zoom="false">
</picture>
<picture class="docs-shot docs-shot-dark">
<source media="(max-width: 640px)" srcset="/shots/map/map-narrow-dark.webp" width="780" height="1062">
<img src="/shots/map/map-wide-dark.webp" alt="A map of northern Germany with DWD's measuring stations, grouped into numbered circles, and Hamburg-Fuhlsbüttel marked in yellow" width="1029" height="576" loading="lazy" :zoom="false">
</picture>
<figcaption>DWD's measuring stations around Hamburg. Map © <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a> (ODbL). Station data: Deutscher Wetterdienst.</figcaption>
</figure>

## What you can do

Four steps take you from the map to the weather of a place.

### 1. Choose the stations

Press the layers button at the top right of the map and pick a layer. For DWD's measurements you also choose a resolution and a dataset.

<picture class="docs-shot docs-shot-light">
<img src="/shots/map/map-layers-light.webp" alt="The choice of the layer, with the resolution and the dataset" width="390" height="442" loading="lazy" :zoom="false">
</picture>
<picture class="docs-shot docs-shot-dark">
<img src="/shots/map/map-layers-dark.webp" alt="The choice of the layer, with the resolution and the dataset" width="390" height="442" loading="lazy" :zoom="false">
</picture>

### 2. Pick a place

Click a station, or any other point of the map. A numbered circle stands for many stations: click it to zoom in. You can also find a station by name in the panel.

**Tip:** the address of the page keeps what you picked, so you can share it or bookmark it.

### 3. Read the panel

Beside the map (under it on a phone) you find the warnings, the forecast day by day and the climate stripes, and links to the measurements and the station's history.

<figure class="docs-figure">
<picture class="docs-shot docs-shot-light">
<img src="/shots/map/panel-light.webp" alt="The panel of Hamburg-Fuhlsbüttel with the warnings line and the forecast day by day" width="390" height="1166" loading="lazy" :zoom="false">
</picture>
<picture class="docs-shot docs-shot-dark">
<img src="/shots/map/panel-dark.webp" alt="The panel of Hamburg-Fuhlsbüttel with the warnings line and the forecast day by day" width="390" height="1166" loading="lazy" :zoom="false">
</picture>
<figcaption>The panel of Hamburg-Fuhlsbüttel, as it stood on 29 December 2026. Data: Deutscher Wetterdienst.</figcaption>
</figure>

### 4. Turn on the warnings

The chip **Warnings** draws DWD's weather warnings on the map. Press **Back to the stations** to see the list of them.

## Example

```{include} ../../app/i18n/about/map.en.md
:start-after: ## Example
:end-before: ## Questions
```

## The layers

| Layer | What it shows |
| --- | --- |
| **Forecast stations** | The points DWD makes its forecast for (MOSMIX) |
| **DWD measurements** | The stations that measure, for the resolution and dataset you choose |
| **NOAA GHCN daily** | More than 130,000 stations worldwide |

## More details

<details>
<summary>

### The tour

</summary>

**Show me how**, a chip over the map, leads you through it in four steps with the station Hamburg-Fuhlsbüttel: the layers, the picked station, the links to its values and history, and the warnings.

Your own map is kept and comes back when the tour ends. End it at any time with the X or the Escape key. If the data cannot be loaded, the tour says so and offers **Retry**.

</details>

<details>
<summary>

### The page

</summary>

```{include} ../../app/i18n/about/map.en.md
:start-after: you choose in the layers menu of the map.
:end-before: ## Example
```

DWD's stations on a map, with a panel beside it (a sheet under it on a phone).

The layers button, at the top right of the map, chooses the layer: the **forecast stations** (MOSMIX) or the **DWD measurements**, whose resolution and dataset you choose there too. The chip **Warnings** adds DWD's weather warnings over the stations (see [Weather warnings](#weather-warnings)).

Pick a station, or click any point: the panel shows the warnings for the place, the forecast of the nearest forecast station as day rows and the climate stripes of the nearest station that has them, and links to the measurements in the Explorer and to the station history, each at the nearest station of the layer's resolution and dataset, already chosen.

</details>

<details>
<summary>

### Which station is offered

</summary>

The station that is offered is the nearest within 100 km of the place; one that still reports before one that has stopped, and the nearest closed one only where none that reports is within reach, with the years it measured.

A station reports where the REST API's `end_timestamp` of it, the day of its last value, is within 90 days of the newest end of the list it is in (that list is the clock of its dataset: the daily climate summary is a day or two behind today, the solar radiation 38 days, the snow water equivalent 215 days, the annual datasets about 300), and the list itself is running, its newest end no more than 450 days ago (a list that ended long ago has every station closed).

A station with no end has an unknown status: it is not taken for one that reports, and no "since" is told for it.

The clock is one station's end: a single end far ahead of the others, but not later than today, takes the stations that are behind it out of the tolerance, which the lists do not show today.

#### Clicks and the keyboard

A click is on a station's dot, and is that station whatever its status, within the dot as it is drawn and 2 px more, and a click on the yellow disc of the station picked (10.5 px, and 2 px more) keeps it; a tap of a finger (a coarse pointer) reaches 12 px, and in that ring a station that reports comes before the nearest dot.

Closed stations stay on the map.

Where no station is within 100 km, the panel says so.

Changing the layer or the dataset keeps the place, not the number of the station (a forecast point and a measuring station can share a number): the station for the place is picked again in the new list.

The panel finds a station by name or number, or by [another name of its place](search-and-settings.md#other-names-of-a-place), and lists the ones near the centre of the map. By keyboard the arrow keys move the map and **Pick the centre of the map** picks the station within half a kilometre of the centre, else the station for the place at it (the same as a click of a mouse that is not on a dot).

</details>

<details>
<summary>

### The address

</summary>

The address holds what is shown (`?layer=`, `resolution`, `dataset`, `station`, `lat`, `lon`), so a link opens the same map, and `?q=` starts the panel's search on a text (what the search's "more" of a network opens); `?lat=&lon=` alone (what the search writes for a position typed in) moves the map to the position and picks the station for that place once the list is there; where no station is within reach, or the list fails, the map is at the position all the same and the address keeps it.

</details>

<details>
<summary>

### The search of the header and the tiles

</summary>

The header's search finds stations by name or number and positions by their numbers, not towns.

The tiles are OpenStreetMap's, as on the station pickers.

</details>

<details>
<summary>

### Weather warnings

</summary>

The app shows DWD's official weather warnings ([Alerts](../data/provider/dwd/alerts/index.md): `GET /api/alerts`, the
community product, the whole snapshot of Germany) in three places, and in no other (the widget has none):

- **The map.** The chip **Warnings** over the map (`/map?warnings=1`) draws the outline of each warning that has a polygon,
  under the station dots, in DWD's colour of its level with an edge that is dotted (level 1), dashed (2), solid (3) or
  a double line (4), and dash-dotted for DWD's preliminary information on severe weather; the legend, in the panel of the layers
  button, says each in words. The panel lists every warning in force or announced, the most severe first; each row opens to
  DWD's own text (type, level, times, issue time, areas, headline, description, instruction) and is drawn stronger on the
  map. A warning that DWD gives by area name alone (the sea and the coast, which the community product has no polygon for)
  is listed under "Warnings for areas the map cannot draw" and is never given an outline.
- **The station or place picked, and the Forecast.** A banner lists the warnings whose polygon contains the position (the
  place picked on the map where a click picked one, else the station's position; in the Forecast the forecast point),
  tested in the browser against the snapshot (an edge counts as inside, a hole as outside). On a quiet day it is one line
  ("No DWD warning for this position · Checked: 14:07 · Source: Deutscher Wetterdienst", with a button for the notes), so
  that the chart under it does not move; a warning opens it. The warnings that name only an area are not matched to a
  position: the banner says that there are some and where the map lists them. Outside Germany and the sea round it (the box
  of the network, 3° to 16° E and 47° to 56° N) there is no banner, and nothing is asked for; the Forecast's credits say
  instead, for every station, "Weather warnings: Germany only, from DWD".
- **Ask the weather.** "Are there warnings here?" says whether a warning of DWD has an area that contains the place, quotes
  each in DWD's words and says that they are DWD's own; it rates nothing and says what to do only as DWD does. Its
  rules are on `/methods#warnings`: each is DWD's CAP profile, with the place in it, or marked as wetterdienst's own.

The snapshot is asked for while a page that shows warnings is open and in front, and again every 5 minutes, which is how long the
backend keeps it (a request that does not answer in 30 seconds is given up, and the next is scheduled); the clock the warnings are
judged by is the server's and moves every minute without a request, so a warning that begins or ends changes on the page at once.
A refresh that fails keeps what is shown and says so, and a snapshot more than 15 minutes old is said to be old: both are said where
both hold. Nothing is asked for a place outside the box of DWD's network. DWD's polygons are per municipality and the backend does not
read the height limits of a warning (a warning for heights above 1000 m, say): in the app it is for the whole municipality, and its
description says the height. The heat and UV warnings are drawn in DWD's own colours for them, with the edge of their level.
Each warning shows the time DWD issued it, and the page the time it last asked. The texts come in the language of the page
where DWD writes them (German, English, Spanish and French as products of their own, Polish from the multilingual one);
in any other language DWD's German text is shown, with a note. The link carries the chip (`warnings=1`).

The warnings for a place are also a badge, an image for a README or a status page: see [Weather warnings as a badge](embedding.md#weather-warnings-as-a-badge) (`/warnings.svg`). With a place picked on the map (a click on a station's dot names none) and the warnings on, **Copy address of the warnings image** under the place's warnings copies its address.

</details>

## Questions

<details>
<summary>

### Which station does a click pick?

</summary>

```{include} ../../app/i18n/about/map.en.md
:start-after: ### Which station does a click pick?
:end-before: ### Can I share what I see?
```

</details>

<details>
<summary>

### Can I share what I see?

</summary>

```{include} ../../app/i18n/about/map.en.md
:start-after: ### Can I share what I see?
:end-before: ### Where do the warnings come from?
```

</details>

<details>
<summary>

### Where do the warnings come from?

</summary>

```{include} ../../app/i18n/about/map.en.md
:start-after: ### Where do the warnings come from?
:end-before: ### Can I use the map with the keyboard?
```

</details>

<details>
<summary>

### Can I use the map with the keyboard?

</summary>

```{include} ../../app/i18n/about/map.en.md
:start-after: ### Can I use the map with the keyboard?
```

</details>
