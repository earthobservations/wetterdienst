# Ask the weather

**Ask the weather** answers five everyday questions from live data, on the home page of the app.

<p><a class="docs-open-tool" href="/">Ask the weather</a></p>

<figure class="docs-figure">
<picture class="docs-shot docs-shot-light">
<source media="(max-width: 640px)" srcset="/shots/ask-the-weather/result-narrow-light.webp" width="780" height="1774">
<img src="/shots/ask-the-weather/result-wide-light.webp" alt="The answer to whether it will rain tomorrow at Hamburg-Fuhlsbüttel: yes, with a bar for each hour" width="1100" height="833" loading="lazy" :zoom="false">
</picture>
<picture class="docs-shot docs-shot-dark">
<source media="(max-width: 640px)" srcset="/shots/ask-the-weather/result-narrow-dark.webp" width="780" height="1774">
<img src="/shots/ask-the-weather/result-wide-dark.webp" alt="The answer to whether it will rain tomorrow at Hamburg-Fuhlsbüttel: yes, with a bar for each hour" width="1100" height="833" loading="lazy" :zoom="false">
</picture>
<figcaption>The answer for DWD's station Hamburg-Fuhlsbüttel, as it stood on 29 December 2026. Data: Deutscher Wetterdienst.</figcaption>
</figure>

## What you can do

Three steps take you to an answer.

### 1. Pick the place

**Asking about** names the place. Press it to pick one of your [saved places](search-and-settings.md#saved-places), a DWD station or a town, or press **Use my location**.

### 2. Pick a question

<picture class="docs-shot docs-shot-light">
<img src="/shots/ask-the-weather/questions-light.webp" alt="The place and the five questions" width="382" height="621" loading="lazy" :zoom="false">
</picture>
<picture class="docs-shot docs-shot-dark">
<img src="/shots/ask-the-weather/questions-dark.webp" alt="The place and the five questions" width="382" height="621" loading="lazy" :zoom="false">
</picture>

### 3. Read the answer

Rain, a season and a day come with their numbers and a chart, warnings with DWD's own text, and downloads with a list of services.

**Tip:** **How was this worked out?** says what the answer rests on.

## Example

[Will it rain tomorrow at Hamburg-Fuhlsbüttel?](/?ask=rain&place=01975) The link opens the question with the answer of the day.

## The five questions

| Question | What it looks at |
| --- | --- |
| Will it rain tomorrow? | The forecast of the nearest forecast point |
| Was a season warmer than usual? | A season against a 30-year normal |
| What was a day like? | Wind, sunshine, rain, heat and cold, or snow |
| Are there warnings here? | DWD's warnings for the place |
| Where can I download hourly temperatures? | Which services publish them |

## More details

<details>
<summary>

### The page

</summary>

The home page of the app (`/`) shows the ten [tools](index.md#the-tools) and **Ask the weather**, five questions that it answers from live data. The method behind each answer is on the [Methods](reference-pages.md#methods) page. On a phone the questions come first and the tools follow them, two to a row; on a wider screen the tools are above the questions.

</details>

<details>
<summary>

### The questions

</summary>

**Ask the weather** is five suggestions (will it rain tomorrow, was a season warmer than usual, what a day was like, are there warnings here, where hourly temperatures can be downloaded) that are answered on the page from live data, with the numbers and a chart behind the verdict, a link into the tool that holds the data and, under it, how the answer was worked out and what it rests on (see [Methods](reference-pages.md#methods)).

The place they are about is a DWD station that can be changed.

#### The download question

The list of services that publish hourly air temperature asks each measurement network for its hourly coverage. A network that answers that it has none is left out; a network that did not answer (the backend is busy or does not answer) is not known to have none, so the answer says "Not every network could be checked, so the list may be incomplete." under the list, with no button, and where no service was found but one could not be checked it says that and not that none publishes it. A list that is short of a network is not kept for the visit: the next question looks the networks up again.

#### The season question

The season question has two choices under it, as labelled selects: the **season** (spring, summer, autumn or winter, the winter being December to February with the December before it) and the **reference period**, every complete WMO 30-year normal from 1961–1990 on (1961–1990 to 1991–2020 in 2026; each later one is added on 1 January after it ends, so 2001–2030 appears in 2031).

Only a complete season is compared (a winter counts from 1 March), and a season or a normal the station has too little of (fewer than 20 of a normal's 30 seasons) is greyed out with the count in its option, with a line under the choices that says why.

The question opens on the season completed most recently that has enough data and on the newest normal with enough seasons; a link that names a greyed-out one gets that default and the line says so.

The link carries them (`?ask=season&season=winter&ref=1961-1990`); a value that is none gives the defaults, and the older `?ask=summer` is the summer.

#### The day question

The day question has two choices under it, as labelled selects: the **measure** (wind, sunshine, rain, heat and cold, or snow) and the **day** (the same date last year when the link names none, 28 February for a 29 February; any day up to yesterday).

The question and the verdict follow the measure, and one request fetches every measure, so a change of it asks nothing new.

Each measure has its scale, named in the disclosure with its source or marked as wetterdienst's own: the wind by the Beaufort force of the strongest gust (calm, breezy, windy, stormy); the sun by the share of the sunshine that was possible at the station's latitude that day (dull below 30 %, mixed, sunny from 70 %; the ranges of WMO-No. 8, §8.1.3); the rain by the day's precipitation (dry below 0.1 mm, light, wet from 1 mm, very wet from 10 mm); heat and cold by the days DWD names (hot day from 30 °C, summer day from 25 °C, tropical night from 20 °C, ice day with a maximum below 0 °C, frost day with a minimum below 0 °C); the snow by the snow depth (snow on the ground above 0 cm), with the fresh snow where the station reports it.

A measure the station has no reading of for the day is greyed out with the reason in its option, and a line under the choices says why.

The link carries them (`?ask=day&measure=sun&day=2025-12-26`); the older `?ask=wind&day=2025-12-26` is the wind of that day.

#### When something is fetched

Nothing is fetched until a question is picked, apart from the look-up of a place that the link names.

#### Places

The place dialog lists your [saved places](search-and-settings.md#saved-places) as it opens, and links to [My places](search-and-settings.md#my-places), where they are managed. Its search also finds towns (OpenStreetMap's places), before the stations. A town chosen is the place of the questions (`?lat=&lon=&placeName=&placeRegion=`, in place of `?place=`): the questions are worded for it, the measurements are read at the DWD station nearest to it that still reports (one of the twenty nearest; a station whose last value is over two years old is passed over), and the answer says which ("Read at Andechs-Rothenfeld (00125), the weather station nearest to Bad Tölz, 37 km away."); the forecast names its point and the distance as it did, and the download question labels DWD's row with that station and its distance from the town ("Andechs-Rothenfeld, 37 km from Bad Tölz"; beyond 50 km the row opens the service with no station). Where the station is farther than 50 km, the answer says there is no weather station within 50 km, names the nearest and gives none; the same for the forecast point. No question uses an estimate between stations, so none of them has to say the temperature is not corrected for height. While the station or town of a link is looked up, nothing is answered for the place before; where that takes a moment the five questions cannot be picked, none is shown as picked, and "Working out the answer …" stands where the answer comes. A town of a link that no station could be found for is said by name and nothing is answered, for it or for the place before, until a place is chosen. A place that could not be looked up because no answer came (the backend is busy or does not answer; the station of a link, a town, a saved town, or the station nearest to the reader's position) is told apart from one that is not there: "The place could not be looked up just now." with a **Retry** that repeats that lookup; for a link or a town nothing is answered meanwhile, as for a town with no station, and the five questions, which are worded for the place before, cannot be picked until the lookup works or another place is chosen; for a position the place before stays. "The place in the link was not found" and "No weather station could be found" are kept for an answer that says there is none. The rules are those of [Places in the tools](search-and-settings.md#places-in-the-tools).

</details>

<details>
<summary>

### Warnings

</summary>

The question "Are there warnings here?" is one of the three places that show DWD's warnings: see [Weather warnings](map.md#weather-warnings).

</details>
