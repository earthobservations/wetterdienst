# Forecast

```{include} ../../app/i18n/about/forecast.en.md
:end-before:  The chart has a panel
```

<p><a class="docs-open-tool" href="/meteogram">Open the Forecast</a></p>

Before anything is chosen, the page offers a few examples: press one to see its result. A browser with saved places is
not shown them.

<figure class="docs-figure">
<picture class="docs-shot docs-shot-light">
<source media="(max-width: 640px)" srcset="/shots/forecast/result-narrow-light.webp" width="780" height="1408">
<img src="/shots/forecast/result-wide-light.webp" alt="The forecast of Hamburg-Fuhlsbüttel: the chart on a wide screen, the day cards on a phone" width="1100" height="952" loading="lazy" :zoom="false">
</picture>
<picture class="docs-shot docs-shot-dark">
<source media="(max-width: 640px)" srcset="/shots/forecast/result-narrow-dark.webp" width="780" height="1408">
<img src="/shots/forecast/result-wide-dark.webp" alt="The forecast of Hamburg-Fuhlsbüttel: the chart on a wide screen, the day cards on a phone" width="1100" height="952" loading="lazy" :zoom="false">
</picture>
<figcaption>The forecast of Hamburg-Fuhlsbüttel, as it stood on 29 December 2026. Data: Deutscher Wetterdienst.</figcaption>
</figure>

## What you can do

Three steps take you from an empty page to the weather of the coming days.

### 1. Pick a station

Under **Station**, search by the name or number of a station, or by the name of a town. You can also switch to **Map**, or press **Use my location**.

Once a station is shown, the choice folds into one line with its name and **Save place**, so that the forecast comes next. **Change** opens it again, and **Done** folds it. It stays open where there is more to do or to read in it: after you pick a town, after **Use my location** or a saved place, and where the station shown is far from the town.

#### Your default place

With a [saved place](search-and-settings.md#saved-places), the Forecast opens on your default place, with the line "Your default place · My places" under its name. It does so where the address names no station and no place, and the address stays `/meteogram` until you pick a station, a place or a model run. **Share** and the address of the forecast image still carry the place, so a link you send shows it to whoever opens it. No map is loaded by this, also where you last used **Map**: it comes back with **Change**.

**Tip:** you get the newest forecast. **Model run** shows an earlier one.

<picture class="docs-shot docs-shot-light">
<img src="/shots/forecast/station-light.webp" alt="The Station card opened, with the station, the search and the choice of the model run" width="390" height="263" loading="lazy" :zoom="false">
</picture>
<picture class="docs-shot docs-shot-dark">
<img src="/shots/forecast/station-dark.webp" alt="The Station card opened, with the station, the search and the choice of the model run" width="390" height="263" loading="lazy" :zoom="false">
</picture>

### 2. Read the forecast

A phone starts with a card for each day (**Compact**), a wider screen with the chart. **Table** lists the values. In the chart, **24h**, **3d**, **7d** and **All** set how far ahead you look, and the round buttons under **Panels** hide a panel or show it again.

**Tip:** drag a box over the chart, or pinch it, to zoom in on a few hours.

<picture class="docs-shot docs-shot-light">
<img src="/shots/forecast/chart-light.webp" alt="The chart on a phone, with its buttons, and the panels for wind, precipitation and cloud cover" width="390" height="973" loading="lazy" :zoom="false">
</picture>
<picture class="docs-shot docs-shot-dark">
<img src="/shots/forecast/chart-dark.webp" alt="The chart on a phone, with its buttons, and the panels for wind, precipitation and cloud cover" width="390" height="973" loading="lazy" :zoom="false">
</picture>

### 3. Put it somewhere else

Two icons beside the station's name give you the chart for a website (a frame) or for a README or an e-mail (an image): see [Embedding](embedding.md).

## Example

```{include} ../../app/i18n/about/forecast.en.md
:start-after: ## Example
:end-before: ## Questions
```

## What the chart shows

| Panel | What you see |
| --- | --- |
| Temperature | Temperature and dew point, and the highest and lowest temperature |
| Wind | Speed and gusts, with wind barbs |
| Precipitation | Amounts, as rain, mixed or snow, and the chance of a thunderstorm where it is 10 % or more |
| Snow | New snow, snow depth and the chance of new snow, only for a few stations in the Alps |
| Cloud cover | Cloud at low, middle and high level, and in total |
| Pressure | Air pressure |

The symbols over the hours are Yr's weather symbols, and day and night are shaded.

## More details

<details>
<summary>

### The page

</summary>

```{include} ../../app/i18n/about/forecast.en.md
:start-after: locations in Germany and worldwide.
:end-before: ## Example
```

The MOSMIX forecast of a DWD station as a meteogram: temperature and dew point, wind with barbs, precipitation by phase, cloud cover and pressure, with Yr's weather symbols over the hours.

Each panel has a fixed height and each hour a fixed width, so on a phone the chart scrolls sideways with its axes in view; a dragged box, a pinch or the buttons zoom all panels at once, and the arrow keys step through the hours (`+`, `-` and `0` zoom and reset).

`/widget?station=<id>` is the same chart without the page around it, for embedding (`&theme=dark` or `&theme=light` sets the colours), and `/meteogram.svg?station=<id>` is it as an image for a README or an e-mail (see [Embedding](embedding.md#embed-the-forecast-on-another-site)).

</details>

<details>
<summary>

### Places

</summary>

The station search also finds **places** by name: the closest forecast station within 50 km is picked, with the stations near it listed by distance and height, and where none is within 50 km the page says so and shows no forecast as the place's (see [Places in the tools](search-and-settings.md#places-in-the-tools)); the link carries `lat`, `lon`, `placeName` and `placeRegion` beside `station`.

The station search of the list also finds a station by [another name of its place](search-and-settings.md#other-names-of-a-place). It also finds places, in a group "Places" before the stations (a place chosen is handed over; no station is picked by it). A place chosen shows its name and where it lies, then its closest forecast stations (MOSMIX, up to five within 50 km) each with its distance and its height, and the height of each against the closest one's, since a place has no height of its own; the closest one is picked and its forecast shown, and another of them on a press (the place stays). Where none is within 50 km the page says so, names the nearest with its distance, shows no forecast as the place's, and offers that station as a station on a press ("Show anyway": the box then says "Shown: the forecast of X, 681 km from Paris. It is not the forecast of Paris."). A station picked by name, on the map or by position takes the place away. Once a station is shown the whole choice is a line, "Bad Tölz (BAD TOELZ, 1 km)" for a place, with **Change** and Save; it stays open after a place is chosen, and where the link's station was not found, the stations near the place could not be looked up or the station shown is more than 50 km from the place. The link: `/meteogram?station=…&lat=…&lon=…&placeName=…&placeRegion=…`; a link with a place and no station picks the closest, and a link whose station is not found (the backend answers that there is none) shows the place's closest station and says that the station of the link was not found. A lookup that no answer came to (the backend is busy, or does not answer) is no such answer: the page says "The station in the link could not be looked up just now.", leaves the address as it is, shows no other station in its place, and **Retry** asks again and then loads the forecast. A forecast whose values could not be read shows the backend's words, or "Request failed" where nothing answered, with a **Retry** that asks for them again; the widget does the same, and its notice wraps to the width of the frame (320 px). The search's list has two groups, "Places" and "Forecast stations", each a named group of its own while it is short (up to 300 stations; a longer one is one virtualised list without headings).

</details>

<details>
<summary>

### Warnings and units

</summary>

A banner over the chart lists the DWD warnings for the forecast point: see [Weather warnings](map.md#weather-warnings). The forecast asks for the units that the Settings page chooses: see [Units in the tools](search-and-settings.md#units-in-the-tools).

</details>

<details>
<summary>

### On another site

</summary>

The chart can be framed on a website or drawn as an image: see [Embedding](embedding.md). The two icons beside the station's name open the frame and copy the image's address (**Copy address of the forecast image**).

</details>

<details>
<summary>

### The tour

</summary>

**Show me how** leads you through the page in three steps with the forecast of Hamburg-Fuhlsbüttel: the place, the curves and which forecast run is shown, with its age.

The button stands in the empty area. Once a station is chosen it is in the head of the page, on a phone at the end of the line above the title, so that the forecast does not move down.

Your own station and view are kept and come back when the tour ends. The tour always shows the chart. End it at any time with the X or the Escape key. If the data cannot be loaded, the tour says so and offers **Retry**.

</details>

## Questions

<details>
<summary>

### How often is the forecast renewed?

</summary>

```{include} ../../app/i18n/about/forecast.en.md
:start-after: ### How often is the forecast renewed?
:end-before: ### Can I look up my town instead of a station?
```

</details>

<details>
<summary>

### Can I look up my town instead of a station?

</summary>

```{include} ../../app/i18n/about/forecast.en.md
:start-after: ### Can I look up my town instead of a station?
:end-before: ### Can I put the forecast on my website or in a README?
```

</details>

<details>
<summary>

### Can I put the forecast on my website or in a README?

</summary>

```{include} ../../app/i18n/about/forecast.en.md
:start-after: ### Can I put the forecast on my website or in a README?
```

</details>
