# Ask the weather

The home page of the app (`/`) shows the eight [tools](index.md#the-tools) and **Ask the weather**, five questions that it answers from live data. The method behind each answer is on the [Methods](reference-pages.md#methods) page.

## The questions

**Ask the weather** is five suggestions (will it rain tomorrow, was a season warmer than usual, what a day was like, are there warnings here, where hourly temperatures can be downloaded) that are answered on the page from live data, with the numbers and a chart behind the verdict, a link into the tool that holds the data and, under it, how the answer was worked out and what it rests on (see [Methods](reference-pages.md#methods)).

The place they are about is a DWD station that can be changed.

### The season question

The season question has two choices under it, as labelled selects: the **season** (spring, summer, autumn or winter, the winter being December to February with the December before it) and the **reference period**, every complete WMO 30-year normal from 1961–1990 on (1961–1990 to 1991–2020 in 2026; each later one is added on 1 January after it ends, so 2001–2030 appears in 2031).

Only a complete season is compared (a winter counts from 1 March), and a season or a normal the station has too little of (fewer than 20 of a normal's 30 seasons) is greyed out with the count in its option, with a line under the choices that says why.

The question opens on the season completed most recently that has enough data and on the newest normal with enough seasons; a link that names a greyed-out one gets that default and the line says so.

The link carries them (`?ask=season&season=winter&ref=1961-1990`); a value that is none gives the defaults, and the older `?ask=summer` is the summer.

### The day question

The day question has two choices under it, as labelled selects: the **measure** (wind, sunshine, rain, heat and cold, or snow) and the **day** (the same date last year when the link names none, 28 February for a 29 February; any day up to yesterday).

The question and the verdict follow the measure, and one request fetches every measure, so a change of it asks nothing new.

Each measure has its scale, named in the disclosure with its source or marked as wetterdienst's own: the wind by the Beaufort force of the strongest gust (calm, breezy, windy, stormy); the sun by the share of the sunshine that was possible at the station's latitude that day (dull below 30 %, mixed, sunny from 70 %; the ranges of WMO-No. 8, §8.1.3); the rain by the day's precipitation (dry below 0.1 mm, light, wet from 1 mm, very wet from 10 mm); heat and cold by the days DWD names (hot day from 30 °C, summer day from 25 °C, tropical night from 20 °C, ice day with a maximum below 0 °C, frost day with a minimum below 0 °C); the snow by the snow depth (snow on the ground above 0 cm), with the fresh snow where the station reports it.

A measure the station has no reading of for the day is greyed out with the reason in its option, and a line under the choices says why.

The link carries them (`?ask=day&measure=sun&day=2025-12-26`); the older `?ask=wind&day=2025-12-26` is the wind of that day.

### When something is fetched

Nothing is fetched until a question is picked, apart from the look-up of a place that the link names.

### Places

The place can be a **town** found by its name (the dialog also searches OpenStreetMap's places): the questions are worded for it, the measurements are read at the DWD station nearest to it with that station and its distance named under the answer, and a town with no station within 50 km is told so with no answer (see [Places in the tools](search-and-settings.md#places-in-the-tools)).

The place dialog's search also finds towns, before the stations. A town chosen is the place of the questions (`?lat=&lon=&placeName=&placeRegion=`, in place of `?place=`): the questions are worded for it, the measurements are read at the DWD station nearest to it that still reports (one of the twenty nearest; a station whose last value is over two years old is passed over), and the answer says which ("Read at Andechs-Rothenfeld (00125), the weather station nearest to Bad Tölz, 37 km away."); the forecast names its point and the distance as it did, and the download question labels DWD's row with that station and its distance from the town ("Andechs-Rothenfeld, 37 km from Bad Tölz"; beyond 50 km the row opens the service with no station). Where the station is farther than 50 km, the answer says there is no weather station within 50 km, names the nearest and gives none; the same for the forecast point. No question uses an estimate between stations, so none of them has to say the temperature is not corrected for height. A town of a link that no station could be found for is said by name and nothing is answered, for it or for the place before, until a place is chosen.

## Warnings

The question "Are there warnings here?" is one of the three places that show DWD's warnings: see [Weather warnings](map.md#weather-warnings).
