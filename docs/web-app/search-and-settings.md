# Search and settings

The search of the header finds a page, a station, a place, a word of the app or a section of the documentation. The Settings page keeps what the reader chooses in the browser: the language, the theme, the units and the tools of the tab bar.

<p><a class="docs-open-tool" href="/settings">Open the settings</a></p>

<figure class="docs-figure">
<picture class="docs-shot docs-shot-light">
<source media="(max-width: 640px)" srcset="/shots/search-and-settings/result-narrow-light.webp" width="780" height="1408">
<img src="/shots/search-and-settings/result-wide-light.webp" alt="The search of the header with “hamburg” typed in: the city of Hamburg and stations named after it" width="1100" height="720" loading="lazy" :zoom="false">
</picture>
<picture class="docs-shot docs-shot-dark">
<source media="(max-width: 640px)" srcset="/shots/search-and-settings/result-narrow-dark.webp" width="780" height="1408">
<img src="/shots/search-and-settings/result-wide-dark.webp" alt="The search of the header with “hamburg” typed in: the city of Hamburg and stations named after it" width="1100" height="720" loading="lazy" :zoom="false">
</picture>
<figcaption>A search for “hamburg”. Places © OpenStreetMap contributors, via Photon.</figcaption>
</figure>

## What you can do

Three steps make the app find your places and speak your units.

### 1. Search

Press **Search** in the header, or Ctrl+K or ⌘K, and type the name or number of a station, the name of a town or a word of the app. Choose a result to open it.

**Tip:** a position such as `52.52, 13.40` opens the map at that point.

### 2. Save a place

**Save place**, the star beside the name of what a tool shows (see [which tools have it](#saved-places)), keeps it in your browser. [Ask the weather](ask-the-weather.md) starts at your default place, and the [Forecast](forecast.md#your-default-place) opens on it.

### 3. Choose language, theme and units

On the Settings page choose the language, light or dark, the units and the tools of the tab bar. They are kept in your browser.

<picture class="docs-shot docs-shot-light">
<img src="/shots/search-and-settings/units-light.webp" alt="The Units card of the Settings page on a phone" width="390" height="540" loading="lazy" :zoom="false">
</picture>
<picture class="docs-shot docs-shot-dark">
<img src="/shots/search-and-settings/units-dark.webp" alt="The Units card of the Settings page on a phone" width="390" height="540" loading="lazy" :zoom="false">
</picture>

## More details

<details>
<summary>

### Search

</summary>

**Search** (the button in the header, or Ctrl+K or ⌘K) goes to any page, to a station by its name or number or to a provider, and sets the theme or the language.

It also finds the app's own words, in the language you read it in and in English, folding case and accents (`taupunkt` finds "Taupunkt", `munchen` "München"): the entries of "How weather is measured" and the sections and works of the methods, the glossary (by the label you see, the English one, the parameter's name and its description), the cards of About and Support, each setting (the units, plain-language labels, the tab bar) and the questions of Ask the weather, which open on the home page.

The documentation is a group of its own: a page, or a `##` or `###` section of it, by its heading (the changelog by version, and a version comes after the pages unless its number is searched for; the documentation is English whatever the language you read the app in, so `interpolate` finds the Interpolation page and `rate limit` the section of that name), which opens at the heading.

A position typed in (`52.52, 13.40`, `-33.87 151.21`, `52°31'N 13°24'E`; the hemisphere letters of your language, so `O` is east in German and west in French, `V` is west in Danish and Czech has `S J V Z`; two whole numbers are no position, so `1,5` and `10384 10147` are not) is a place that opens the map at that point, and picks the station for it as a click on the map would (`/map?lat=52.5200&lon=13.4000`).

The results are in groups, the group with the best match first: a point typed in is always first; what a text names exactly (`dark`, `deutsch`, `language`; the English words for the theme and the languages work in every language of the interface, as do the names it has for them: `dunkel`, `sprache`) comes before anything that only mentions it, and an entry whose title is the text (`docker`, the Docker page) before a station whose name starts with it. A place of OpenStreetMap is ranked by its name and its kind: a town, a county or another settlement or area named as the text is as good as a page of that title (and a tie puts the places first), one whose name starts with it a little less, anything else (a mountain, a river) is below a page. Groups that match alike keep a fixed order (places, stations, pages, the words of the app, the documentation, the settings, the theme and the language).

A group shows a few results and, where its page has more, a last option ("5 more in Glossary") that opens the page (the glossary with your words in its own field).

A result leads to its anchor: an entry (`/measurement#wind`), a glossary parameter (`/glossary#temperature_air_mean_2m`), a setting (`/settings#settings-friendly-labels`).

The index of the pages is built from the sources when the app is built, one file for each language, and loaded the first time the search is opened, not with the page; the glossary is the one the glossary page loads, asked for at that moment; the index of the documentation's sections is one file for all languages (`/docs-search.json`, about 260 kB compressed), loaded then too; nothing is sent anywhere else.

</details>

<details>
<summary>

### Stations in the search

</summary>

From three letters on, a moment after the last key, the search looks in the lists that you choose in the settings, under "Stations in the search" (kept in the browser like the other settings): the forecast's points (DWD MOSMIX), DWD's measuring stations (the daily climate summary's list) and NOAA GHCN daily (133k stations). **MOSMIX and GHCN are on, DWD's measuring stations are off** until you turn them on.

Each list is a group of its own, with the provider and the network on every result. Of GHCN daily and DWD's measuring stations three stations are shown, the best first (a name that starts with the words before one that holds them, a station that reports before one that has stopped, with the year it ended in), and a last option ("11 more on the map (NOAA GHCN daily)") opens the map's own search of the layer on what you typed (`/map?layer=ghcn&q=hamburg`). The forecast's points are the backend's best five for the name, all shown, with no "more" (the backend gives no count); the backend matches names only, so a number such as `10147` is found in them through "Search all networks for …" and not by this search. A result opens the map with the station picked, on the layer of its network (`/map?station=10147`, `/map?layer=measured&station=01975`, `/map?layer=ghcn&station=GM000010147`).

In GHCN daily and DWD's measuring stations the names are matched in either spelling of an umlaut (`Fuhlsbüttel` and `FUHLSBUETTEL`, `München` and `MUENCHEN`), and an id or a WMO number matches as it is written in the lists (`1975` is `01975`).

The map's own search of the panel is the same matcher (one function, `matchStations`), so it finds the stations of a layer in the same order, in either spelling and by WMO number, lists the best 20 and says "Showing the first 20 of N stations" where there are more; the header's "N more" is that total less the three it shows. The map's search also finds stations by [other names of their place](#other-names-of-a-place), which the header's does only for the forecast's points (the backend matches those).

Where the matching runs: the forecast's points are asked of the backend by name (`GET /api/stations?provider=dwd&network=mosmix&name=`, its best five), as they always were, and the server of the app keeps none of them. GHCN daily and DWD's measuring stations are matched by the server of the app, which keeps each in its memory for a day and is told which to look in: `GET /_search/stations?q=hamburg&limit=4&lists=measured,ghcn` answers the best few of each with how many there are, 2 kB for a key, so the browser never downloads a list. The GHCN list is the one the map's own route keeps (`/_ghcn/map-stations`), read once for both as a stream of CSV (`format=csv`) into columns; DWD's measuring stations (1,284 stations, a few hundred kilobytes) are read the same way, but only the first time a search asks for them, which is when someone has turned them on.

A list that is not there yet (the first read after a start: GHCN daily's takes seconds) is named in the answer as `pending`, which the search says and asks again for after a pause, 25 times at most and then says it could not be read; one that could not be read is `failed`, and not asked for again for 30 s.

A **WMO number** (five digits, `10381`), a **WIGOS identifier** (`0-20000-0-10381`, `0-276-3-…`) or an **ICAO code** (four letters, `EDDH`) typed in also offers "Search all networks for 10381", **whatever the settings choose**: it is run on Enter or a click and never for a key (it asks the backend's `GET /api/station-ids`, which reads about 30 MB of station lists: about 9 s the first time, a second after), says "Searching all networks …" while it runs, is given up when you type something else, and lists the stations of every network that carries the id, each with its provider, network and id: a network the map shows leads to the map with the station picked, any other to the Explorer with the provider, network, resolution, dataset and station chosen (it says "opens the Explorer"). Four letters are a word as often as a code (`wind`, `kiel`): unless they are typed in capitals, the offer for them is made only where nothing else answers the text and every list has answered, and it never comes before what the text finds, so Enter does not take it. The one exception is a documentation page that only has an id in its text: the offer comes before it for a WMO number, a WIGOS identifier and a code in capitals, so Enter does not open that page. Capitals that are no code, such as `PRCP`, are treated the same.

</details>

<details>
<summary>

### Places in the search

</summary>

From three letters, 400 ms after the last key, the search finds a place by its name in OpenStreetMap's data, as a group "Places" after a point typed in and before the stations, each with what it is (town, county, mountain, airport, …) and where it lies (`Bad Tölz`, Town · Bayern, Germany). A place opens the map at its point (`/map?lat=47.7614&lon=11.5583`), which picks the nearest station as a click there would. The group is shown with the credit that OpenStreetMap's licence (ODbL) asks for and "via Photon".

A text with fewer than three letters, or that looks like a position (a decimal number, a degree or minute sign, two numbers, a single letter next to a number, or a word for latitude or longitude with a number: `47.76 N`, `N 47.7 E`, `47°45′N`, `lat 47`, `A12`), is no name and is never looked up, whole or partial. The places arrive after the stations; where they lead the list, the option you are on stays the one you are on.

The places come from Photon (photon.komoot.io, run by komoot; the public server asks for fair use, states no limit and promises no availability), **asked by the app's own server and not by your browser**: `GET /_search/places?q=bad%20tölz&lang=de` asks `https://photon.komoot.io/api/?q=&lang=&limit=` with a User-Agent that names the project (`wetterdienst-app (+https://github.com/earthobservations/wetterdienst)`) and sends no header of yours, no address and no cookie, so komoot sees the server and the text. The route answers the few places the search shows (settlements, regions, countries, mountains, waters and airports; not streets or shops; the same town twice once), in `lang` where Photon has it (`de`, `en`, `fr`; Luxembourgish is asked for in German, every other locale in English, since Photon's public server refuses a language it has not), or the problem it could not (`urn:wetterdienst:problem:places-busy`, `places-unavailable`, `places-timeout`, `places-unreachable`, `places-unexpected-answer`, `invalid-parameters` as a 422; a `Retry-After` where there is a time to wait).

To be fair to Photon the server keeps the answers for 24 h by the text (case and spaces ignored) and the language, up to 5,000 of them, asks at most 3 times a second in all (a request that would wait over 1.5 s is refused with a 503, not queued) and for one client at most 3 at once and then one a second (a 429; the answers of the cache do not use up that share, and it is not held where `NUXT_RATE_LIMIT_ENABLED=false`), times a request out after 4 s, and leaves Photon alone after a 429 or 403 for as long as its `Retry-After` says (a minute where it says none, ten at most), also for the requests that were waiting for their turn, and for 10 s after any other failure. A request to Photon that has been sent is let finish and its answer kept, even where the browser has gone.

The requests count against the limit of the client like the other `/_search` routes: one bucket with every data route, 300 in 5 minutes by default.

Nothing of a request is logged. The operator switches the places off with `NUXT_PLACES_SEARCH=off` (the route then answers `state: "off"` and asks nobody, and the search shows no group; `on`, `true`, `1`, `yes` and `enabled` leave it on, and any other text switches it off, so a typing mistake never leaves it running, and the server says so once when it starts, naming the value); `NUXT_PLACES_PHOTON_BASE` is the address of Photon's API, empty for komoot's public server (a Photon of your own, or a stand-in in tests, which never ask komoot).

</details>

<details>
<summary>

### Places in the tools

</summary>

The same places (GH-3791), asked for by the same route and under the same rules (from three letters, after a pause, never a position, with the credit shown and `NUXT_PLACES_SEARCH=off` honoured), are found in three more places. What is typed in them goes to Photon through the app's server, as it does in the search.

A place is no station and has no measurements, so it is used for **the closest station** and never stretched into more: a station farther than **50 km** from a place is not its weather (a shower is 10 to 20 km across, the temperature of a valley and of a ridge 50 km away differ by what the height says, about 6 K for 1000 m, and 50 km is about twice the spacing of DWD's stations in Germany), so there the tool says that no station is near, names the nearest and its distance, and gives no answer. An estimate between stations is not offered in their place.

A link of the tools below carries a place as `lat`, `lon`, `placeName` and `placeRegion` (the position to four decimals, its name and where it lies), so that it shows the place without asking OpenStreetMap's search again; the key `place` is not used, since on the home page it names a station.

The places are used in [Forecast](forecast.md#places), [Ask the weather](ask-the-weather.md#places) and the [Explorer](explorer.md#places). [Compare](compare.md#places) takes a place too, with its own rule for the station.

</details>

<details>
<summary>

### Other names of a place

</summary>

The station lists of the tools (Forecast, Map, Climate stripes, Comparison, Explorer, History) match the text against the names they hold, so `Munich` is in none of them. Where a list matches fewer than five stations of its own, the app also asks the backend (`GET /api/stations?name=`, backend 0.209.0 or later) after a short pause in typing, and lists what it finds behind the list's own matches: `Munich` finds the stations of München. A lookup that fails or takes long leaves the list as it is.

</details>

<details>
<summary>

### Saved places

</summary>

Up to ten places are kept in the browser (`localStorage` `wd-places`: in no link, and sent nowhere), as a town found by its name or a station, in the order you give them; the first, or the one you make the default, is where [Ask the weather](ask-the-weather.md) starts and what the [Forecast opens on](forecast.md#your-default-place). A list that the browser will not keep (a private window blocks its storage) is the visit's, and the notice says so.

A place is kept with the **Save place** button, a star with a word (on a phone the star alone on the Forecast and Climate of a place), which stands beside the name of what a tool shows: Ask the weather's place, the Forecast's place or station, the station of the climate stripes and of Climate of a place, each side of the Comparison, the station panel of the Map, and the place or DWD station that Heavy rainfall's point was searched by. A station that need not have the daily climate summary that Ask the weather reads (a precipitation station of Heavy rainfall or of the precipitation stripes, a station of another dataset on the Map) is kept as a place by its position, so that the tools that read it find the nearest station of their own. One press keeps it ("Saved") and the next takes it out; each says so in a notice with **Undo**, which puts the list back as it was, the order and the default too (the Undo of a removal is also offered where an entry is removed on [My places](#my-places)). A press on a full list keeps nothing and leads to **My places**.

The button does not offer a second entry for what the list has already: the same station or town, the nearest station a saved town was kept with, and the same site under another network's number (a station of another network within 1 km of a saved station, as the Forecast's point for the airport of a saved DWD station) show "Saved"; two stations of one network are two places. It is not offered for Ask the weather's start place, Kiel-Holtenau, until you choose it, nor for the station found for your own position while it is the position's (the Map keeps that station as the reader's own once the position is forgotten, and then offers it), nor for a point that has no name (a click on Heavy rainfall's map).

The dropdown "Saved places" in the station searches chooses an entry and links to [My places](#my-places); it is not there while nothing is saved.

The [place dialog of Ask the weather](ask-the-weather.md#places) lists the saved places as it opens, the default one first, each marked with a star; **My places** below the list leads to the page of the list. While you type, there and in the search of the header, the saved places of which a word of a name (yours or the place's own) starts with what you typed come before the towns and stations, which do not list them a second time. Five are shown and **Show all saved places** lists the rest. In the search of the header a saved station of a network the map shows opens the map with it picked; a saved town, and a station of any other network, open the map at that point.

</details>

<details>
<summary>

### My places

</summary>

**My places** (`/places`) is where the saved places are managed. On a phone the star in the header leads to it (the Menu lists it too); on a wide screen it is in the **More** menu of the header; and the "Saved places" dropdown and the place dialog of Ask the weather link to it.

**Add a place** searches towns and regions by name, as the other place searches do; a weather station is kept with **Save place** where a tool shows it. Each entry links to the Forecast, the Map and, for a place inside the area DWD warns for, its warnings. The menu of an entry moves it up or down, makes it the default, renames it and removes it; a removal has **Undo**. A map shows the places, one marker each: a marker's name shows while it has the pointer or the focus, and choosing it brings its entry into view. The map is there only once a place is saved; its tiles come from OpenStreetMap.

</details>

<details>
<summary>

### Settings and units

</summary>

What the Settings page (`/settings`) holds is kept in the browser: the language, light or dark, which four tools are in the tab bar of a phone (see [Arrange tools](index.md#arrange-tools)), plain-language labels for the parameters, and whether and in which units the values are converted. Where the browser refuses its storage the settings hold for the visit and are the defaults at the next.

</details>

<details>
<summary>

### Request options and the Explorer

</summary>

The settings of a request that the explorer offers are the [options](../usage/settings.md#options) of the library (`shape`, `min_coverage`, `drop_nulls`, the estimate radii), under the names the REST API takes them by.

Its `humanize`, `convert_units` and `unit_targets` are the app's Settings page's (plain-language labels, whether values are converted, and the unit of each type), which the Explorer names in one line with a link to the page; every request names all three, so the unit of a type does not depend on the server's `WD_TS_UNIT_TARGETS`.

The address of an Explorer view, and with it a shared link, holds `shape`, `skipEmpty` and `dropNulls`, and, where they are not the server's own, `skipThreshold`, `skipCriteria`, `useNearbyStationDistance`, `stationDistanceHomogeneous`, `stationDistanceHeterogeneous` and `stationDistancePerParameter` (`precipitation_amount:10,temperature_air_mean_2m:50`). A link without one of the latter takes the server's, and a value the backend would refuse, or a radius of a parameter that is not selected, is ignored.

An Explorer link of an earlier version may carry `humanize` and `convertUnits`: where they differ from the Settings page they apply to that view over it, and "Use my app settings" in the Explorer's Settings drops them; a link copied now carries neither, so its recipient's settings apply.

A visitor with no saved settings starts from the server's (`GET /api/settings`: `humanize`, `convert_units`, and the `unit_targets` of the types the page lists); the page is not held for the answer, and where it is slow or fails the defaults of the app apply. The next load tries again, field by field and only for a setting still at the app's default, until the server has answered (its settings, or a 404); from then on the settings are the visitor's own, whatever the server says.

A link of an earlier version is compared with the settings once the server has answered for them.

**Reset** on the Settings page goes back to the server's settings where it has answered in that load, and else to the defaults of the app, and the next load asks the server again.

</details>

<details>
<summary>

### Units in the tools

</summary>

The climate stripes, on their page and in the map's panel, ask for the unit the Settings page chooses for their kind (`unit_targets` of `/api/values`, or of the app's own `/_ghcn/annual` for GHCN daily) and write the unit the answer names in the sentence, the table and the hover texts; the colours are relative and do not change with it.

The forecast, its widget, the forecast in the map's panel, and the home page's questions ask in the units the Settings page chooses too (and for the values as the source has them where conversion is off), and write the unit the answer reports for each parameter (`with_metadata`) in their axes, tables and sentences.

What they compare a value with (rain or snow, the weather of a day, the wind barbs, "hotter than usual", "stormy") is judged in millimetres, degrees Celsius and metres per second, so a verdict is the same in every unit.

The widget has no unit parameter in its address: it takes the units from the settings of the browser it runs in.

</details>
