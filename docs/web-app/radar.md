# Radar

```{include} ../../app/i18n/about/radar.en.md
:end-before:  DWD joins its radars
```

<p><a class="docs-open-tool" href="/radar">Open the Radar</a></p>

<figure class="docs-figure">
<picture class="docs-shot docs-shot-light">
<source media="(max-width: 640px)" srcset="/shots/radar/map-narrow-light.webp" width="780" height="1154">
<img src="/shots/radar/map-wide-light.webp" alt="The radar over Germany on the map, with showers in the north and the south, and the time of the picture at the top" width="1100" height="858" loading="lazy" :zoom="false">
</picture>
<picture class="docs-shot docs-shot-dark">
<source media="(max-width: 640px)" srcset="/shots/radar/map-narrow-dark.webp" width="780" height="1154">
<img src="/shots/radar/map-wide-dark.webp" alt="The radar over Germany on the map, with showers in the north and the south, and the time of the picture at the top" width="1100" height="858" loading="lazy" :zoom="false">
</picture>
<figcaption>The radar over Germany, as it stood on 29 December 2026 at 20:50 UTC. Radar data: Deutscher Wetterdienst. Map © <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a> (ODbL).</figcaption>
</figure>

## What you can do

Three steps take you from the map to the rain over your head.

### 1. Watch the loop

The loop starts by itself once its pictures are loaded, unless your system asks for less motion. The button under the map pauses it and plays it again. It shows the last two hours and the forecast of the next two. The bar under the map is solid where the radar measured and hatched where the picture is a forecast.

**Tip:** the two arrows step through the pictures one at a time.

<figure class="docs-figure">
<picture class="docs-shot docs-shot-light">
<img src="/shots/radar/player-light.webp" alt="The play button, the two arrows, the time bar and the legend of the colours" width="378" height="251" loading="lazy" :zoom="false">
</picture>
<picture class="docs-shot docs-shot-dark">
<img src="/shots/radar/player-dark.webp" alt="The play button, the two arrows, the time bar and the legend of the colours" width="378" height="251" loading="lazy" :zoom="false">
</picture>
<figcaption>The player and the legend. Data: Deutscher Wetterdienst.</figcaption>
</figure>

### 2. Read the colours

The darker the colour, the harder it rains: from pale green to dark blue. The legend gives the rate of each colour in mm/h. Where there is no colour, it rains less than 0.1 mm/h or there is no data.

### 3. Look for thunderstorms

DWD's thunderstorm cells are drawn on the map, on the pictures within 15 minutes of DWD's latest scan and never on the forecast. The card **Thunderstorm cells** says when there are none.

**Tip:** **Use my location** marks where you are. Your position is not sent anywhere.

<picture class="docs-shot docs-shot-light">
<img src="/shots/radar/cells-light.webp" alt="The card of the thunderstorm cells, with its switch" width="390" height="364" loading="lazy" :zoom="false">
</picture>
<picture class="docs-shot docs-shot-dark">
<img src="/shots/radar/cells-dark.webp" alt="The card of the thunderstorm cells, with its switch" width="390" height="364" loading="lazy" :zoom="false">
</picture>

## Example

```{include} ../../app/i18n/about/radar.en.md
:start-after: ## Example
:end-before: ## Questions
```

## What you see

| On the page | What it means |
| --- | --- |
| **Observed** | What the radar measured |
| **Forecast** | DWD's forecast, the recent movement of the rain carried forward |
| Colours | The rate of rain over 5 minutes, in classes |
| Thunderstorm cells | The cells of DWD's latest scan |

## More details

<details>
<summary>

### The page

</summary>

```{include} ../../app/i18n/about/radar.en.md
:start-after: with a player, the legend in mm/h and DWD's thunderstorm cells on top.
:end-before: ## Example
```

"Use my location" marks your position on the map and centres it there (rounded to about 1 km in the browser, kept only if you tick "Remember my position", sent to no request) and the marker can be hidden.

</details>

<details>
<summary>

### The frames

</summary>

The frames are PNG images that the backend draws: `GET /api/radar/frames` lists them and `GET /api/radar/frame` is one. The player loads them 5 at a time into the browser's cache, drops a frame that fails, and the loop starts by itself once they are all in hand, unless the system asks for less motion. The list is asked for again every 5 minutes, and so are the cells while they are on. A radar that is more than 20 minutes behind is told stale, and cells of a scan over 20 minutes old are not drawn. The images of the frames are counted by the [rate limit](run-your-own.md#rate-limit) in a bucket of their own.

</details>

<details>
<summary>

### The tour

</summary>

**Show me how** leads you through the page in four steps with the radar of now: playing the loop, what is measured and what is forecast, the colours and your position.

The button is a chip over the map. The tour never asks for your position.

Your own picture stops updating while the tour runs and goes on when it ends. End it at any time with the X or the Escape key. If the data cannot be loaded, the tour says so and offers **Retry**.

</details>

## Questions

<details>
<summary>

### How far from a radar can I trust it?

</summary>

```{include} ../../app/i18n/about/radar.en.md
:start-after: ### How far from a radar can I trust it?
:end-before: ### How good is the forecast?
```

</details>

<details>
<summary>

### How good is the forecast?

</summary>

```{include} ../../app/i18n/about/radar.en.md
:start-after: ### How good is the forecast?
:end-before: ### Does the page send my position anywhere?
```

</details>

<details>
<summary>

### Does the page send my position anywhere?

</summary>

```{include} ../../app/i18n/about/radar.en.md
:start-after: ### Does the page send my position anywhere?
:end-before: ### How does a radar measure rain?
```

</details>

<details>
<summary>

### How does a radar measure rain?

</summary>

```{include} ../../app/i18n/about/radar.en.md
:start-after: ### How does a radar measure rain?
:end-before: ### What disturbs the picture?
```

</details>

<details>
<summary>

### What disturbs the picture?

</summary>

```{include} ../../app/i18n/about/radar.en.md
:start-after: ### What disturbs the picture?
```

</details>
