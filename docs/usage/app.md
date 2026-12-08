# Web app

The web app is the way into the data for anyone who would rather click than write code: pick a station on a map,
choose what to read, look at the numbers and download them. It is a single-page app (Nuxt, Vue 3, server-side
rendering off) that calls the [REST API](restapi.md) and nothing else, so everything it shows is what the API
answers, with the same [licence and credit line](restapi.md#response-metadata) for the data. Its server serves the
pages, the documentation (`/docs`), Swagger UI (`/docs/rest-api/reference`) and proxies `/api`, `/mcp` and
`/openapi.json` to the backend, so a browser only ever calls the origin it loaded the page from.

The hosted instance, with the app and the backend, is at [wetterdienst.eobs.org](https://wetterdienst.eobs.org).
Its pages are shown in the language of the browser or the one chosen in the settings (English, German, French,
Spanish, Italian, Polish, Dutch, Czech, Danish, Luxembourgish and Hamburgisch).

## What is in it

The eight tools, Forecast, Explorer, Climate stripes, Radar, History, Map, Heavy rainfall and Query, are tabs in the header (the ones that do not fit are under **More**); Providers, Glossary,
Measurement, Methods and API are under **Reference**; the project's pages (about, support, the legal notices, the documentation) are in the
footer, the same on every page. On a narrow screen (below 64 rem, 1024 px at the default text size) four of the tools
are a tab bar at the foot of the screen (under the header in a window lower than 30 rem, such as a phone on its side)
and its **Menu** opens the rest: a bar holds four tools and the Menu. Until you choose, the four are Forecast,
Explorer, Climate stripes and Radar, and History, the Map, Heavy rainfall and Query are in the Menu's sheet. **Arrange tools** (a link in the Menu,
and a card of the Settings) lets you choose which four, and in which order: a list of all the tools, the four of the
bar above a line and the ones that are only in the Menu below it, with a preview of the bar that follows the list.
The Menu lists the tools in that order, the four of the bar first, each with a short line in the bar's blue, then the
ones that are only in the Menu, each with a shorter, fainter line.
Drag a tool by its handle, or press the arrow buttons on its row (they do the same, by keyboard, screen reader or
single tap, and say what moved); a tool moved into the bar pushes the one at the line out of it, so the bar always has
four. The choice stays in the browser. The header of a wide screen shows the tools as tabs in the same order (the
ones that do not fit are under **More**), and there the list is one list of eight, with no bar and no Menu. The
Menu's tab is marked, as the page you are on, on every page that is in its sheet and has no tab: a tool that is not in
your bar, Providers, Glossary, Measurement, Methods and API, About, Support, the Settings and the Documentation. The home page and the legal notices mark
nothing, and a tool that is in the bar marks its own tab. **Search** (the button in the header, or Ctrl+K
or ⌘K) goes to any page, to a station by its name or number or to a provider,
and sets the theme or the language. It also finds the app's own words, in the language you read it in and in English,
folding case and accents (`taupunkt` finds "Taupunkt", `munchen` "München"): the entries of "How weather is measured" and the sections
and works of the methods, the glossary (by the label you see, the English one, the parameter's name and its description), the cards of About and Support, each
setting (the units, plain-language labels, the tab bar) and the questions of Ask the weather, which open on the home page.
The documentation is a group of its own: a page, or a `##` or `###` section of it, by its heading (the documentation is English whatever
the language you read the app in, so `interpolate` finds the Interpolation page and `rate limit` the section of that name), which opens at the heading.
A position typed in (`52.52, 13.40`, `-33.87 151.21`, `52°31'N 13°24'E`; the hemisphere letters of your language, so `O` is east in German and
west in French, `V` is west in Danish and Czech has `S J V Z`; two whole numbers are no position, so `1,5` and `10384 10147` are not) is a place that opens the map at that point, and picks the station for it as a click on the map would
(`/map?lat=52.5200&lon=13.4000`). The results are in groups, the group with the best match first: a point typed in is always first; what a text
names exactly (`dark`, `deutsch`, `language`; the English words for the theme and the languages work in every language of the interface, as do the names it has for them: `dunkel`, `sprache`) comes before anything that only mentions it, and an entry whose title is the text
(`docker`, the Docker page) before a station whose name starts with it. A place of OpenStreetMap is ranked by its name and its kind: a
town, a county or another settlement or area named as the text is as good as a page of that title (and a tie puts the places first), one whose name starts with it a
little less, anything else (a mountain, a river) is below a page. Groups that match alike keep a fixed order (places, stations,
pages, the words of the app, the documentation, the settings, the theme and the language). A group shows
a few results and, where its page has more, a last option ("5 more in Glossary") that opens the page (the glossary with
your words in its own field). A result leads to its anchor: an entry (`/measurement#wind`), a glossary parameter
(`/glossary#temperature_air_mean_2m`), a setting (`/settings#settings-friendly-labels`). The index of the pages is built from the
sources when the app is built, one file for each language, and loaded the first time the search is opened, not with the page; the glossary
is the one the glossary page loads, asked for at that moment; the index of the documentation's sections is one file for all languages
(`/docs-search.json`, about 215 kB compressed), loaded then too; nothing is sent anywhere else.

**Stations in the search** (from three letters on, a moment after the last key) looks in the lists that you choose in the settings, under
"Stations in the search" (kept in the browser like the other settings): the forecast's points (DWD MOSMIX), DWD's measuring stations (the daily
climate summary's list) and NOAA GHCN daily (133k stations). **MOSMIX and GHCN are on, DWD's measuring stations are off** until you turn them on.
Each list is a group of its own, with the provider and the network on every result. Of GHCN daily and DWD's measuring stations three stations are shown,
the best first (a name that starts with the words before one that holds them, a station that reports before one that has stopped, with the year it
ended in), and a last option ("11 more on the map (NOAA GHCN daily)") opens the map's own search of the layer on what you typed
(`/map?layer=ghcn&q=hamburg`). The forecast's points are the backend's best five for the name, all shown, with no "more" (the backend gives no count);
the backend matches names only, so a number such as `10147` is found in them through "Search all networks for …" and not by this search. A result opens the
map with the station picked, on the layer of its network (`/map?station=10147`, `/map?layer=measured&station=01975`, `/map?layer=ghcn&station=GM000010147`).
In GHCN daily and DWD's measuring stations the names are matched in either spelling of an umlaut (`Fuhlsbüttel` and `FUHLSBUETTEL`, `München` and
`MUENCHEN`), and an id or a WMO number matches as it is written in the lists (`1975` is `01975`). The map's own search of the panel is the same matcher (one function, `matchStations`), so it finds the
same stations in the same order, in either spelling and by WMO number, lists the best 20 and says "Showing the first 20 of N stations" where there are
more; the header's "N more" is that total less the three it shows. Where the matching runs: the forecast's points are asked of the backend by name
(`GET /api/stations?provider=dwd&network=mosmix&name=`, its best five), as they always were, and the server of the app keeps none of them. GHCN daily
and DWD's measuring stations are matched by the server of the app, which keeps each in its memory for a day and is told which to look in:
`GET /_search/stations?q=hamburg&limit=4&lists=measured,ghcn` answers the best few of each with how many there are, 2 kB for a key, so the browser
never downloads a list. The GHCN list is the one the map's own route keeps (`/_ghcn/map-stations`), read once for both as a stream of CSV
(`format=csv`) into columns; DWD's measuring stations (1,284 stations, a few hundred kilobytes) are read the same way, but only the first time a search
asks for them, which is when someone has turned them on. A list that is not there yet (the first read after a start: GHCN daily's takes seconds) is named in
the answer as `pending`, which the search says and asks again for after a pause, 25 times at most and then says it could not be read; one that could not
be read is `failed`, and not asked for again for 30 s. A **WMO number** (five digits, `10381`), a **WIGOS identifier** (`0-20000-0-10381`,
`0-276-3-…`) or an **ICAO code** (four letters, `EDDH`) typed in also offers "Search all networks for 10381", **whatever the settings choose**: it is run
on Enter or a click and never for a key (it asks the backend's `GET /api/station-ids`, which reads about 30 MB of station lists: about 9 s the first time,
a second after), says "Searching all networks …" while it runs, is given up when you type something else, and lists the stations of every network that
carries the id, each with its provider, network and id: a network the map shows leads to the map with the station picked, any other to the Explorer with the
provider, network, resolution, dataset and station chosen (it says "opens the Explorer"). Four letters are a word as often as a code (`wind`, `kiel`):
unless they are typed in capitals, the offer for them is made only where nothing else answers the text and every list has answered, and it never comes
before what the text finds, so Enter does not take it.

**Places in the search** (from three letters, 400 ms after the last key) finds a place by its name in OpenStreetMap's data, as a group "Places" after a
point typed in and before the stations, each with what it is (town, county, mountain, airport, …) and where it lies (`Bad Tölz`, Town · Bayern, Germany). A
place opens the map at its point (`/map?lat=47.7614&lon=11.5583`), which picks the nearest station as a click there would. The group is shown with the
credit that OpenStreetMap's licence (ODbL) asks for and "via Photon". A text with fewer than three letters, or that looks like a position (a decimal number, a degree or minute sign, two numbers, a single letter next to a number, or a word for latitude or longitude with a number: `47.76 N`, `N 47.7 E`, `47°45′N`, `lat 47`, `A12`), is no name and is never looked up, whole or partial. The places arrive after the stations; where they lead the list, the option you are on stays the one you are on. The
places come from Photon (photon.komoot.io, run by komoot; the public server asks for fair use, states no limit and promises no availability), **asked by
the app's own server and not by your browser**: `GET /_search/places?q=bad%20tölz&lang=de` asks `https://photon.komoot.io/api/?q=&lang=&limit=` with a
User-Agent that names the project (`wetterdienst-app (+https://github.com/earthobservations/wetterdienst)`) and sends no header of yours, no address
and no cookie, so komoot sees the server and the text. The route answers the few places the search shows (settlements, regions, countries, mountains,
waters and airports; not streets or shops; the same town twice once), in `lang` where Photon has it (`de`, `en`, `fr`; Luxembourgish is asked for in German, every other locale in
English, since Photon's public server refuses a language it has not), or the problem it could not (`urn:wetterdienst:problem:places-busy`,
`places-unavailable`, `places-timeout`, `places-unreachable`, `places-unexpected-answer`, `invalid-parameters` as a 422; a `Retry-After` where there is a
time to wait). To be fair to Photon the server keeps the answers for 24 h by the text (case and spaces ignored) and the language, up to 5,000 of them,
asks at most 3 times a second in all (a request that would wait over 1.5 s is refused with a 503, not queued) and for one client at most 3 at once and then one
a second (a 429; the answers of the cache do not use up that share, and it is not held where `NUXT_RATE_LIMIT_ENABLED=false`), times a request out after 4 s, and
leaves Photon alone after a 429 or 403 for as long as its `Retry-After` says (a minute where it says none, ten at most), also for the requests that were waiting
for their turn, and for 10 s after any other failure. A request to Photon that has been sent is let finish and its answer kept, even where the browser has gone.
The requests count against the limit of the client like the other `/_search` routes: one bucket with every data route, 300 in 5 minutes by default.
Nothing of a request is logged. The operator switches the places off with `NUXT_PLACES_SEARCH=off` (the route then answers
`state: "off"` and asks nobody, and the search shows no group; `on`, `true`, `1`, `yes` and `enabled` leave it on, and any other text switches it off, so
a typing mistake never leaves it running, and the server says so once when it starts, naming the value); `NUXT_PLACES_PHOTON_BASE` is the address of Photon's API, empty for komoot's public server (a Photon of your own,
or a stand-in in tests, which never ask komoot).

**Places in the tools** (GH-3791): the same places, asked for by the same route and under the same rules (from three letters, after a pause, never a position, with the
credit shown and `NUXT_PLACES_SEARCH=off` honoured), are found in three more places. What is typed in them goes to Photon through the app's server, as it does in the search.
A place is no station and has no measurements, so it is used for **the closest station** and never stretched into more: a station farther than **50 km** from a place
is not its weather (a shower is 10 to 20 km across, the temperature of a valley and of a ridge 50 km away differ by what the height says, about 6 K for 1000 m, and 50 km is about
twice the spacing of DWD's stations in Germany), so there the tool says that no station is near, names the nearest and its distance, and gives no answer. An estimate between
stations is not offered in their place. A link carries a place as `lat`, `lon`, `placeName` and `placeRegion` (the position to four decimals, its name and where it lies), so that it
shows the place without asking OpenStreetMap's search again; the key `place` is not used, since on the home page it names a station.

- **Forecast.** The station search of the list also finds places, in a group "Places" before the stations (a place chosen is handed over; no station is picked by it).
  A place chosen shows its name and where it lies, then its closest forecast stations (MOSMIX, up to five within 50 km) each with its distance and its height, and the height of each
  against the closest one's, since a place has no height of its own; the closest one is picked and its forecast shown, and another of them on a press (the place stays). Where none is
  within 50 km the page says so, names the nearest with its distance, shows no forecast as the place's, and offers that station as a station on a press ("Show anyway": the box then says "Shown: the forecast of X, 681 km from Paris. It is not the forecast of Paris."). A station
  picked by name, on the map or by position takes the place away. The link: `/meteogram?station=…&lat=…&lon=…&placeName=…&placeRegion=…`; a link with a place and no station picks the closest, and a link whose station is not found (or whose lookup fails) shows the place's closest station and says that the station of the link was not found. The search's list has two groups, "Places" and "Forecast stations", each a named group of its own while it is short (up to 300 stations; a longer one is one virtualised list without headings).
- **Ask the weather.** The place dialog's search also finds towns, before the stations. A town chosen is the place of the questions (`?lat=&lon=&placeName=&placeRegion=`, in place of `?place=`):
  the questions are worded for it, the measurements are read at the DWD station nearest to it that still reports (one of the twenty nearest; a station whose last value is over two years old is passed over), and the answer says which ("Read at Andechs-Rothenfeld (00125), the weather station nearest to Bad
  Tölz, 37 km away."); the forecast names its point and the distance as it did, and the download question labels DWD's row with that station and its distance from the town ("Andechs-Rothenfeld, 37 km from Bad Tölz"; beyond 50 km the row opens the service with no station). Where the station is farther than 50 km, the answer says there is no weather station within 50 km, names the nearest and
  gives none; the same for the forecast point. No question uses an estimate between stations, so none of them has to say the temperature is not corrected for height. A town of a link that no station could be found for is said by name and nothing is answered, for it or for the place before, until a place is chosen.
- **Explorer, Interpolation and Summary.** With the point given as coordinates, a field "Find a place" fills the latitude and longitude with the position of the place (four decimals) and shows the place with
  where it lies. A place has no height: no elevation is taken from it and one that was there is cleared, and the temperature is then not corrected for height, which is said beside the point (an elevation typed after is the
  reader's own, and the note goes). A coordinate typed over, or a station as the source, ends the place. The link: `lat`, `lon` (as before), `placeName`, `placeRegion`.

**Measurement** (`/measurement`, "How weather is measured") explains how a quantity is measured, how a reading becomes
a value, what the number can and cannot tell and where providers differ, one entry for each quantity with an anchor
(`/measurement#wind`) and the sources it rests on: the WMO Guide to Instruments and Methods of Observation (WMO-No. 8:
Volumes I, II and III of 2024, Volume V of 2023, the current editions) by volume and chapter, the Guide to Hydrological Practices
(WMO-No. 168, Volume I) for water level and discharge, and the providers' own files. The entries are air and soil temperature, pressure,
humidity and dew point, wind, precipitation, radiation, sunshine duration, visibility, evaporation, soil moisture,
present weather and the state of the ground, clouds, snow, automatic weather stations, radar (with a link to the Radar tool), urban stations,
road weather stations, how a value is formed (means, sums, maxima and minima), climate normals, water level and discharge, time,
observation, forecast and derived data, and data quality (the flags of the sources and the plausibility checks). The
Glossary links each parameter it can to its entry ("How is this measured?"), and the entry links back to its
parameters (`/glossary?topic=wind`). The texts are written in German and English; in another language an entry is
shown in English, with a note (in German for Low German and Luxembourgish).

**Methods** (`/methods`, "How the answers are worked out") is the reference page behind **Ask the weather**: one section
for each of its questions, with an anchor (`/methods#season`), written from the question's own definition, so a new
question appears on it with no edit of the page. A section has the method step by step, the formula where there is one,
every period, threshold, statistic and fallback rule with the published work it comes from (the WMO Guide to Instruments
and Methods of Observation, WMO-No. 8, Volume I, 2024; the WMO Guidelines on the Calculation of Climate Normals,
WMO-No. 1203, 2017; DWD's own pages and dataset descriptions) and the place in it, the data, the terms (linked to
"How weather is measured" and the Glossary instead of being written twice) and the limits of the answer. A choice that
no published work makes is marked **wetterdienst's own choice**, with the reasoning. The page ends with the list of the
works cited, each with what it is, who issues it and what the methods take from it. Under each answer a button, **How
was this worked out?** (`aria-expanded`, a region it controls), opens the same in short for that answer: the station and
its distance, the period and how many years or days it covers, the thresholds, the provider, dataset and licence with a
link that opens the same data in the Explorer, the terms and the limits, and links to the section and the works. The
texts are written in German and English, like those of Measurement; the titles of the works stay in their own language.

| Page | What it does |
| --- | --- |
| Home | The six tools, and **Ask the weather**: five suggestions (will it rain tomorrow, was a season warmer than usual, what a day was like, are there warnings here, where hourly temperatures can be downloaded) that are answered on the page from live data, with the numbers and a chart behind the verdict, a link into the tool that holds the data and, under it, how the answer was worked out and what it rests on (see Methods). The place they are about is a DWD station that can be changed. The season question has two choices under it, as labelled selects: the **season** (spring, summer, autumn or winter, the winter being December to February with the December before it) and the **reference period**, every complete WMO 30-year normal from 1961–1990 on (1961–1990 to 1991–2020 in 2026; each later one is added on 1 January after it ends, so 2001–2030 appears in 2031). Only a complete season is compared (a winter counts from 1 March), and a season or a normal the station has too little of (fewer than 20 of a normal's 30 seasons) is greyed out with the count in its option, with a line under the choices that says why. The question opens on the season completed most recently that has enough data and on the newest normal with enough seasons; a link that names a greyed-out one gets that default and the line says so. The link carries them (`?ask=season&season=winter&ref=1961-1990`); a value that is none gives the defaults, and the older `?ask=summer` is the summer. The day question has two choices under it, as labelled selects: the **measure** (wind, sunshine, rain, heat and cold, or snow) and the **day** (the same date last year when the link names none, 28 February for a 29 February; any day up to yesterday). The question and the verdict follow the measure, and one request fetches every measure, so a change of it asks nothing new. Each measure has its scale, named in the disclosure with its source or marked as wetterdienst's own: the wind by the Beaufort force of the strongest gust (calm, breezy, windy, stormy); the sun by the share of the sunshine that was possible at the station's latitude that day (dull below 30 %, mixed, sunny from 70 %; the ranges of WMO-No. 8, §8.1.3); the rain by the day's precipitation (dry below 0.1 mm, light, wet from 1 mm, very wet from 10 mm); heat and cold by the days DWD names (hot day from 30 °C, summer day from 25 °C, tropical night from 20 °C, ice day with a maximum below 0 °C, frost day with a minimum below 0 °C); the snow by the snow depth (snow on the ground above 0 cm), with the fresh snow where the station reports it. A measure the station has no reading of for the day is greyed out with the reason in its option, and a line under the choices says why. The link carries them (`?ask=day&measure=sun&day=2025-12-26`); the older `?ask=wind&day=2025-12-26` is the wind of that day. Nothing is fetched until a question is picked, apart from the look-up of a place that the link names. The place can be a **town** found by its name (the dialog also searches OpenStreetMap's places): the questions are worded for it, the measurements are read at the DWD station nearest to it with that station and its distance named under the answer, and a town with no station within 50 km is told so with no answer (see Places in the tools). |
| Explorer | Pick a provider and network, a resolution, dataset and parameters, then stations on the map. Three modes: **Station** reads the measurements of the stations, **Interpolation** estimates the values of a point (see [Interpolation & Summary](interpolation.md)), **Summary** takes the nearest station with data at each timestamp. A data viewer shows the table and a chart and downloads the result as CSV, JSON or GeoJSON. Its **Values Details** give count, min, max, mean and sum of each parameter, one row for each station chosen (named by its name and id, with the unit of the parameter in a column), in the order the stations are listed (a link keeps its order). A sum is shown only for a parameter that adds up, one whose `aggregation` in the answer is `sum`, `count` or `occurrence` (precipitation, sunshine duration, days with an event); for a temperature, a mean or a reading it is a dash, and so it is for a parameter whose name states a window longer than its rows (`precipitation_amount_last_6h` in hourly rows), whose windows overlap, while a window as long as the row (`_last_1h` hourly) still sums. Rows the query panel has rewritten get no unit and no sum. An interpolation or a summary is one series and has no station column. The downloads do not carry the details. In **Interpolation** and **Summary** the point given as coordinates can be found by the name of a place (the field "Find a place"), which fills the coordinates, shows the place with where it lies and says the temperature is not corrected for height (a place has none); the link carries `placeName` and `placeRegion` beside `lat` and `lon` (see Places in the tools). |
| Forecast | The MOSMIX forecast of a DWD station as a meteogram: temperature and dew point, wind with barbs, precipitation by phase, cloud cover and pressure, with Yr's weather symbols over the hours. Each panel has a fixed height and each hour a fixed width, so on a phone the chart scrolls sideways with its axes in view; a dragged box, a pinch or the buttons zoom all panels at once, and the arrow keys step through the hours (`+`, `-` and `0` zoom and reset). `/widget?station=<id>` is the same chart without the page around it, for embedding (`&theme=dark` or `&theme=light` sets the colours), and `/meteogram.svg?station=<id>` is it as an image for a README or an e-mail (see "Embed the forecast on another site"). The station search also finds **places** by name: the closest forecast station within 50 km is picked, with the stations near it listed by distance and height, and where none is within 50 km the page says so and shows no forecast as the place's (see Places in the tools); the link carries `lat`, `lon`, `placeName` and `placeRegion` beside `station`. |
| Climate stripes | The warming stripes of a DWD station or of a station of NOAA's GHCN daily, for temperature or precipitation, which the app makes itself of the annual values of the API (see "What the app serves itself" below). |
| Radar | DWD's precipitation radar over Germany on the map: a loop of the last two hours and DWD's forecast of the next two, with a player, the legend in mm/h and DWD's thunderstorm cells on top. "Use my location" marks your position on the map and centres it there (rounded to about 1 km in the browser, kept only if you tick "Remember my position", sent to no request) and the marker can be hidden. |
| History | The station history of DWD observation, see [Station history](station_history.md). |
| Map | DWD's stations on a map, with a panel beside it (a sheet under it on a phone). Chips over the map choose the layer: the **forecast stations** (MOSMIX) or the **DWD measurements**, whose resolution and dataset are chosen beside the chips. The chip **Warnings** adds DWD's weather warnings over the stations (see [Weather warnings](#weather-warnings)). Pick a station, or click any point: the panel shows the warnings for the place, the forecast of the nearest forecast station as day rows and the climate stripes of the nearest station that has them, and links to the measurements in the Explorer and to the station history, each at the nearest station of the layer's resolution and dataset, already chosen. **Which station is offered:** the nearest within 100 km of the place; one that still reports before one that has stopped, and the nearest closed one only where none that reports is within reach, with the years it measured. A station reports where the REST API's `end_timestamp` of it, the day of its last value, is within 90 days of the newest end of the list it is in (that list is the clock of its dataset: the daily climate summary is a day or two behind today, the solar radiation 38 days, the snow water equivalent 215 days, the annual datasets about 300), and the list itself is running, its newest end no more than 450 days ago (a list that ended long ago has every station closed). A station with no end has an unknown status: it is not taken for one that reports, and no "since" is told for it. The clock is one station's end: a single end far ahead of the others, but not later than today, takes the stations that are behind it out of the tolerance, which the lists do not show today. A click is on a station's dot, and is that station whatever its status, within the dot as it is drawn and 2 px more, and a click on the yellow disc of the station picked (10.5 px, and 2 px more) keeps it; a tap of a finger (a coarse pointer) reaches 12 px, and in that ring a station that reports comes before the nearest dot. Closed stations stay on the map. Where no station is within 100 km, the panel says so. Changing the layer or the dataset keeps the place, not the number of the station (a forecast point and a measuring station can share a number): the station for the place is picked again in the new list. The panel finds a station by name or number and lists the ones near the centre of the map; by keyboard the arrow keys move the map and **Pick the centre of the map** picks the station within half a kilometre of the centre, else the station for the place at it (the same as a click of a mouse that is not on a dot). The address holds what is shown (`?layer=`, `resolution`, `dataset`, `station`, `lat`, `lon`), so a link opens the same map, and `?q=` starts the panel's search on a text (what the search's "more" of a network opens); `?lat=&lon=` alone (what the search writes for a position typed in) moves the map to the position and picks the station for that place once the list is there; where no station is within reach, or the list fails, the map is at the position all the same and the address keeps it. The header's search finds stations by name or number and positions by their numbers, not towns. The tiles are OpenStreetMap's, as on the station pickers. |
| Query | SQL over the data of every provider, run in your browser with DuckDB. A query names its tables as `wetterdienst.<provider>.<network>.stations` or `wetterdienst.<provider>.<network>.<resolution>.<dataset>` (for example `wetterdienst.dwd.observation.daily.climate_summary`); `wetterdienst` is the first word of every name, so no table, alias or CTE of a query may be called that. A table with no alias of its own goes by its whole name, which is its alias for DuckDB (so `wetterdienst.dwd.observation.stations.name`, `wetterdienst.dwd.observation.stations.*` and DuckDB's errors all use it). A dataset's table is wide: `station_id`, `resolution`, `dataset`, `timestamp` (UTC) and a column for each parameter of the dataset, in the unit of the REST API's answer, with no quality flags. Add `.long` (`wetterdienst.dwd.observation.daily.climate_summary.long`) for a row for each value as the REST API's long `values` answer has it (`station_id`, `resolution`, `dataset`, `parameter`, `timestamp`, `value`, `quality_flags`), which is where the quality flags are. The stations table has the columns of `stations`. The page reads from the query which stations, parameters and dates it names (conditions on the station's id, name, region, WMO, WIGOS or ICAO id, position and elevation, on `parameter` of a long table, and on `timestamp` or `year(timestamp)`, as an `AND` of the `WHERE` or of an inner join's `ON`, or an `OR` of such conditions of one table), asks the REST API for exactly those with `GET /api/stations` (the whole list, once) and one `GET /api/values` for each values table, and runs the whole query, every condition included, on the rows that come. Of a wide table only the parameters the query names as columns are asked for, in any clause (`SELECT`, `WHERE`, `ORDER BY`, a window, an `ON`); where it takes whole rows (`*`, `t.*`, `COLUMNS(…)`, `count(*)`, a row used as a value, a column by its place (`#8`, anywhere in the query), a list that renames the columns, a `NATURAL` join, a `PIVOT`) or names no column, every parameter of the dataset is. A row of a wide table is a station and a timestamp at which one of the parameters asked for has a value, so a null is a value that is not there. A plan under the editor shows the request, the parameters and an upper bound of its values and of the rows of the table before it is made, and which conditions were sent and which only filter in the browser. A query is refused, naming what to add, where a values table has no condition that names stations, or (for a network of observations) no time window, where a name is none of the tables (with the names that are close to it), where a table is named anywhere but as a source of a `FROM` or a `JOIN` or as the qualifier of one of its columns (`(TABLE t)`, `WITH … TABLE t`, `UNION ALL BY NAME TABLE t`, `(SUMMARIZE t)`, `(DESCRIBE t)`, `PIVOT t …`, `(SHOW t)`, the name alone as a value: the page would plan no request for it, so write a `SELECT`), or where the stations or the rows are over the server's limits: the server is never asked for everything, and nothing is cut silently. A forecast network is read for its latest issue and needs no window. Suggestions offer the names of the tables after `wetterdienst.` (the providers, networks, resolutions, datasets, `stations` and `long`), the columns of the tables of the query (the parameters with their unit and the glossary's words), the parameters of a long table's `parameter =`, and the names, ids and regions of stations; **Run** is Ctrl+Enter (Cmd+Enter), **Plan** shows the plan without asking for the values. The result is shown as a **Table** (the first 1,000 rows), a **Chart** or the statistics of its **Columns**. The chart is lines over time for a result with one time or date column and number columns (a line for each value of a text column such as `station_id` or `name`, up to 12 lines), lines over the integers for a result whose first column is whole numbers (a year), bars for a text and a number (the first 50), and points for two numbers; a result over time or years is bars (on the same axis, to scale, so a missing day is a gap) instead of lines where every number column is a sum parameter or an aggregate of one (a parameter whose `aggregation` in the coverage is `sum`, `count` or `occurrence`: precipitation, sunshine duration, and `sum(...)`, `avg(...)`, `max(...)` of it), no text column splits it and no two rows share a time; above it the reader picks its type (**Lines**, **Bars** or **Points**: lines need a time, a date or a number for the x axis, points a number, bars take a time or a number as an axis and the values of any other column as categories), the column of the x axis, the number columns of the y axis (one or more) and what splits it (every text column beside the x axis, which is the default, one of them, or none), each starting on the automatic choice, with a button back to it; a type that cannot draw the columns says why in a line; a pick is kept for the result while a query has the same columns, goes when its columns differ, and is not stored; it draws every row it reads, the first 1,000,000 at most (the table and the CSV are not held to that, and the chart says when it is cut); lines with more rows than pixels show each pixel column's lowest and highest value, and bars the one that stands out from 0, so no peak is left out, and the chart says so; points are drawn on canvas above a few thousand, shows the values under the pointer with their units on hover (Escape closes it), names its axes by the columns and gives the unit where a column is a parameter of a wide table, and reads the result in the browser and asks the server for nothing. The columns view is DuckDB's `SUMMARIZE` of the result, read when the view is opened: type, rows, rows with no value, smallest and largest, mean and standard deviation of a number, and how many different values (counted for a result of up to 500,000 rows, else DuckDB's estimate, written with ≈ and never above the rows that have a value); the numbers of an integer column (a year, an id) are written with no thousands separator, those of a column of decimals with it. The result downloads as CSV (all rows, with the credit as comment lines). No SQL is sent to the server. DuckDB loads no extension and reads no file or address, so there is no Parquet and no time zone (`now()` and `TIMESTAMPTZ` functions are not there). |
| API | The endpoints, the formats and the [MCP](mcp.md) endpoint of the instance, with examples. |
| Providers | Who publishes the data: the country, the licence and the credit line to cite, and what the networks offer (their resolutions and datasets, shown when you ask for them), with a link into the explorer. |
| Glossary | What each parameter measures and the unit it comes back in, searchable by name and quantity (`?q=` starts the field with a search, `#temperature_air_mean_2m` goes to an entry). |
| Settings | Kept in the browser: the language, light or dark, which four tools are in the tab bar of a phone (see above), plain-language labels for the parameters, and whether and in which units the values are converted. Where the browser refuses its storage the settings hold for the visit and are the defaults at the next. |

The settings of a request that the explorer offers are the [options](settings.md#options) of the library
(`shape`, `skip_empty`, `drop_nulls`, the interpolation distances), under the names the REST API takes them by.
Its `humanize`, `convert_units` and `unit_targets` are the app's Settings page's (plain-language labels, whether
values are converted, and the unit of each type), which the Explorer names in one line with a link to the page;
every request names all three, so the unit of a type does not depend on the server's `WD_TS_UNIT_TARGETS`. An
Explorer link of an earlier version may carry `humanize` and `convertUnits`: where they differ from the Settings
page they apply to that view over it, and "Use my app settings" in the Explorer's Settings drops them; a link copied
now carries neither, so its recipient's settings apply. A visitor with no saved settings starts from the server's
(`GET /api/settings`: `humanize`, `convert_units`, and the `unit_targets` of the types the page lists); the page is
not held for the answer, and where it is slow or fails the defaults of the app apply. The next load tries again, field
by field and only for a setting still at the app's default, until the server has answered (its settings, or a 404);
from then on the settings are the visitor's own, whatever the server says. A link of an earlier version is compared
with the settings once the server has answered for them. **Reset** on the Settings page goes back to the server's
settings where it has answered in that load, and else to the defaults of the app, and the next load asks the server
again. The climate stripes, on their page and in the map's panel, ask for the unit the Settings page chooses for
their kind (`unit_targets` of `/api/values`, or of the app's own `/_ghcn/annual` for GHCN daily) and write the unit the answer names in the sentence, the table
and the hover texts; the colours are relative and do not change with it. The forecast, its widget, the
forecast in the map's panel, and the home page's questions ask in the units the Settings page chooses too (and for
the values as the source has them where conversion is off), and write the unit the answer reports for each
parameter (`with_metadata`) in their axes, tables and sentences. What they compare a value with (rain or snow, the
weather of a day, the wind barbs, "hotter than usual", "stormy") is judged in millimetres, degrees Celsius and metres
per second, so a verdict is the same in every unit. The widget has no unit parameter in its address: it takes the
units from the settings of the browser it runs in.

### Weather warnings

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

The warnings for a place are also a badge, an image for a README or a status page: see "What the app serves itself" below (`/warnings.svg`).

### Large selections

The Explorer asks the REST API, so a request it makes is held to the [limits](restapi.md#limits) of the backend, and it
meets them in three ways:

- **It starts a range that fits.** A selection of stations whose whole record is more than 90 % of what the server
  sends as one answer (500,000 rows by default) starts with the newest window that fits in the date range: at most
  that 90 %, rounded down to whole days, months or years. A note under the date fields says so ("Default range: the newest data
  (8 months, about 440,000 rows) ..."). **Clear date range** empties the range and keeps it empty (`range=all` in
  the link), to ask for everything. Dates you type, apply or share in a link are never replaced, as long as the selection stays within one
  dataset (another dataset starts over). For the values of stations, a range that is required (1, 5 and 10 minute
  data) starts with the newest window of at most 100,000 values, which its form accepts, where one day of it fits
  (otherwise the whole span, which the form asks you to narrow); a range that is required has no button to clear it.
- **It shows a refusal as a state of the table.** A request the server refuses over its limit (too many rows for one
  answer, or too many stations for a series of stations) is not a red error: the table area says, in the language of
  the page, how many rows (or stations) the request comes to against the limit, and what can be narrowed (a shorter
  date range, fewer parameters, fewer stations; an interpolation or a summary names no stations). For the rows it
  offers, where one fits, **Show only the newest data (...)**, which applies the newest window that fits to the date
  range and asks again, and, for the values of stations, **Download everything as CSV**.
- **It streams a CSV.** The download is the request again as `format=csv`, which the server holds to the higher
  `stream_rows` limit (10,000,000 by default) instead of `rows`, and it is offered where the rows fit that. The browser
  saves the file as it arrives, so the app does not hold it in memory, and the app does not read it: whether a refused
  or a cut download is saved is the browser's decision (Chrome reports both as failed). An interpolation or a summary
  has no stream and no such button.

Any other answer that is not data (a provider that is down, a limit the page has no wording for) shows what the backend
answered, and the request can be made again. See [Troubleshooting](troubleshooting.md) for what the answers mean. To
get more than a limit allows, see [Getting more than the limit](large-requests.md#from-the-app).

## Embed the forecast on another site

The forecast of a station can be put on another page in two ways: as a **frame** (`/widget`) on a website, and as an
**image** (`/meteogram.svg`) everywhere else.

| | The frame, `/widget` | The image, `/meteogram.svg` |
|---|---|---|
| For | a website that may put another page in a frame | everything that shows an image and nothing else: the README of a repository, a wiki, an e-mail, a chat message, a status page |
| Shows | the live chart of the Forecast page, which a visitor can zoom, scroll and read the values of; the day cards in a narrow frame | the same chart drawn once, as it is at the next run: it does not move and has no zoom or hover, and its texts and credits are in the image |
| Needs | the frame allowed by the site (its Content Security Policy's `frame-src`) and scripts in the frame | an `<img>`, or `![]()` in Markdown |
| Brings it up to date | the page asks the backend when it opens | the server draws the newest run, and a browser or proxy keeps it until the next run is due |
| Looks | the app's own fonts, and the visitor's setting (`theme` forces one) | a fixed `theme`, `light` or `dark`, drawn on its own paper, in the face of the system |

[The frame](#the-forecast-in-a-frame) is described first, [the image](#the-forecast-as-an-image) after it.

### The forecast in a frame

`/widget` is the one page of the app that another site may put in a frame; every other page answers
`frame-ancestors 'self'`. It shows the MOSMIX forecast of one station and nothing else: it reads the data, and the
only things in it that can be clicked are its two links (the full forecast and the project), which open in a new tab,
and the buttons that draw the chart again or reload the frame if it could not be drawn. Pick the station on the
Forecast page: its address ends in `?station=<station-id>`. Then put this on your page, with the address of your
instance in place of the hosted one if you run your own (`/widget` is open to every site on any instance, there is no
setting for it):

```html
<iframe
  src="https://wetterdienst.eobs.org/widget?station=<station-id>&theme=light"
  title="Weather forecast"
  width="100%" height="1050"
  style="border: 0"
  loading="lazy"
  referrerpolicy="strict-origin-when-cross-origin"></iframe>
```

- The height of the frame depends on what the forecast shows. In a frame wider than 40 rem (640 px at the usual text
  size) the widget draws the chart, whose height is that of the panels it shows: 674 px for the wind, the
  precipitation, the cloud cover, the temperature and the pressure with the weather symbols above them, and 744 px
  where a thunderstorm has a probability of 10 % or more in the forecast, which adds a panel of 70 px (its plot and
  the gap above it). With the frame's header, the credits and the legend under the chart, the provider's credit line
  and the processing note under it, and the footer, the document is about 900 px high without that panel and about
  1000 px with it (measured in Chrome at 641 to 1280 px), and about 1020 px where the credit and the note wrap to
  two lines, as in German and French just above 640 px, a little more where the browser shows scroll bars or the
  legend wraps: `height="1050"` holds all of them. In a frame of 40 rem or less the widget shows the day cards (about
  350 px high), and the document is about 450 px high at 640 px and about 500 px at 320 px, where the credit takes
  more lines. The widget picks the chart or the cards once, when it loads, and keeps
  them when the frame is resized later, so a frame whose width can change (a phone turned) needs the chart's height.
  A larger text size in the visitor's browser makes the text under the chart taller.
- `theme=dark` or `theme=light` sets the colours; leave it out to follow the visitor's setting. The browser keeps the
  colours it was last given in the frame's own storage, so a visitor who has seen `theme=dark` keeps it until a
  `theme` says otherwise, even if you drop the parameter later.
- If your page has a Content Security Policy of its own, it has to allow the app's origin in `frame-src` (or
  `child-src`).
- If you add `sandbox`, give it `allow-scripts allow-same-origin allow-popups allow-popups-to-escape-sandbox`. Without
  `allow-same-origin` the frame has an opaque origin, and the widget's own scripts and stylesheet (loaded with
  `crossorigin` and an integrity hash) and its requests to `/api` are cross-origin requests, which the app does not
  answer with a CORS header (see below), so nothing is drawn; the two popup tokens let its links open.
- `/widget` is sent with `Cross-Origin-Resource-Policy: same-origin`, which a page that sets
  `Cross-Origin-Embedder-Policy: require-corp` or `credentialless` is refused the frame by. A page that sets none,
  which is most, is not affected.
- The app is served from the root of its origin: it asks for `/api/...` and its files at absolute paths, and a base
  path (`NUXT_APP_BASE_URL`, or a proxy that serves it under `/wd/`) is not supported. `/widget` is the only address
  that is open to other sites, so `/wd/widget` is not, and a frame of it stays blank.

If a reverse proxy in front of the app rewrites the path before it forwards it (decodes `%77`, collapses `//`, resolves
`..`), the app cannot see what was asked for. The widget's page therefore also refuses to draw anything outside
`/widget` while it is framed by another site (by any ancestor of another origin, not only the top window), so such an
address shows a blank frame.

### The forecast as an image

`GET /meteogram.svg?station=10147` answers the chart of the Forecast page for a station of MOSMIX-L as an SVG image, for a
place that can show an image and not a page or a frame. It is the page's chart, not a second drawing of it: the model, the
frame, the panels and the ECharts option are those the page builds (`app/app/utils/meteogram-chart.ts`), and the server
draws that option with ECharts' own SVG renderer, in the process, with no browser and no canvas. A test holds the SVG it
makes to the SVG of the page's chart for the same forecast, in the light and the dark scheme, to be the same one. The weather
symbols of Yr are inline SVG (each is defined once and placed where it is used), so the image loads nothing, and a heading
with the station, the provider's credit line, the model run and the credit that Yr's licence asks for are in the image.

| Parameter | |
|---|---|
| `station` | The id of the station, as the Forecast page's address ends in it (`?station=10147`). Required. |
| `theme` | `light` (the default) or `dark`: the colours of the page's own chart in that scheme, on the paper of it. An image has no page behind it that is known to be light or dark, so the paper is part of it. |
| `width` | The most the image may be wide, in px: 800 by default, 320 to 2,400. The panels have a fixed height and each hour a width of 10 to 22 px, as on the page, so the chart is as wide as its hours need up to this: 48 hours fill 800 px and are no wider than 1,130 px (22 px for each hour) in a larger image. |
| `hours` | How many hours of the run, from its start, the chart shows: 48 by default, 6 to 264 (a run is 247 hours long). The page's `horizon`. All of them are in the image, however narrow it is: the page opens on as many hours as its plot holds at its spacing and scrolls to the rest, an image cannot scroll, so more hours than `width` holds at 10 px each are drawn closer, as on the page zoomed right out, and their labels, symbols and wind barbs thin out. |
| `language` | `en` (the default) or another language of the app (`de`, `fr`, `es`, `it`, `pl`, `nl`, `cs`, `da`, `lb`, `de-hh`): the words of the chart and its credits, and how days, hours and numbers are written. |
| `panels` | The panels shown, a list of `temp`, `wind`, `precip`, `cloud` and `pressure`; all of them by default. The thunderstorm band is drawn with the precipitation where a thunderstorm has a probability of 10 % or more. The snow forecast (MOSMIX-SNOW) is not drawn: it is a request of its own for a few stations in the Alps, which the widget does not make either. |

The height is that of the panels, as on the page: 674 px for the five panels with the symbols (744 px with the thunderstorm
band), and a heading above and two lines of credit below. The chart starts at the run's first hour and has no line for
the moment it is, so the image is the same until the next run, and shows the hours that have passed since the run was issued, as the page's chart does.
The default image is about 70 kB of SVG, and the whole run (240 hours) at 1,400 px about 200 kB. To show it in Markdown (the README of a repository, a wiki) or in HTML, and
in the dark theme for a reader whose setting is dark (GitHub's READMEs follow `prefers-color-scheme` in a `<picture>`):

```markdown
![Weather forecast for Hamburg-Fuhlsbüttel](https://wetterdienst.eobs.org/meteogram.svg?station=10147)
```

```html
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://wetterdienst.eobs.org/meteogram.svg?station=10147&amp;theme=dark">
  <img src="https://wetterdienst.eobs.org/meteogram.svg?station=10147" alt="Weather forecast for Hamburg-Fuhlsbüttel" width="800"/>
</picture>
```

MOSMIX-L has a run every 6 hours (03, 09, 15 and 21 UTC), and `data_updated_at` in the metadata of the backend's answer is the run's issue.
The server keeps what it read of a station until the **next run is due**, six hours after the issue, and no longer, and keeps the images it drew of it for
the same time (at most 60 stations and 120 images, the one used longest ago going first), so that every view between two runs, in any size, theme and
language, asks the backend once for the station. The answer carries `Cache-Control: public, max-age=` what is left of that time, so that a browser or
proxy never holds an image beyond the next run, and an `ETag` that is a hash of the image (it names the run in its text, so it changes with the run;
a request that holds it is a `304`). The backend itself reads the newest MOSMIX run through a listing it keeps for 5 minutes, so an image can lag a new run by up to about 15 minutes (those 5 and the up to 10 of the overdue case below). DWD publishes a run an hour or two after its issue: where the next run is due and the backend still has the old one, the
server keeps the old forecast for 10 minutes only and asks again, and the image says which run it is of; a forecast whose answer names no run is kept for 5 minutes.
Only a forecast that is whole is kept: a station the backend does not know, an answer that says a listing of DWD's server was skipped, one with no values, or one that is no answer is passed on
as a failure and read again by the next request, and a station that is not there is remembered for five minutes only.

Each image takes two reads of the backend, the station (its name and position, which the time zone and the bands of daylight are worked out from) and its values, made side by side, each in a place of
a queue of the route's own, apart from the queues of the other image routes and the `/_ghcn` routes: two run at a time (that is what protects the backend) and 32 wait, for 30 seconds at the most (a waiting read holds a closure and nothing else), and a read beyond that is a `503`
image with a `Retry-After` of 10 seconds. A page that shows up to 17 different stations at once is thus drawn whole on a cold server (a cold image is two reads), and any number of sizes of one station is one read. A read whose client has closed the connection is given up, unless another client waits for the same station. The drawing has a queue of its own as well, one image at a time (it is synchronous work, some 20 ms, and holds the chart's model and option while it runs) with 32 waiting for 10 seconds at the most, and the model and option are built inside its place, after a turn of the event loop that lets what arrived meanwhile in (the cheap requests, and the refusals of a full queue): a client that asks for many distinct images (a width, hours, language and panels each) of a station that is kept gets the `503` image with a `Retry-After` of 10 seconds for what does not fit, while an image that is kept, and every other route, is answered at once (on the built app, 200 distinct images asked for at once are answered in 1.7 s, 34 drawn and 166 refused, and a cheap request sent meanwhile in 0.2 s; without the queue the same flood took 6.5 s and held that request for 5.6 s). The route is not counted by the limit per client
(a refusal would be a `429` with a JSON body where an image stands). Every answer, a failure and a `304` too, carries
`Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'`, `X-Content-Type-Options: nosniff` and the `X-Request-ID` of the request.

Where the image cannot be made the answer is a small SVG that says so (in English), in the theme and at the width asked for where they are valid, with the status of the failure:
`404` for a station that is not there (or one that has no series of the panels asked for), `422` for a parameter that is not valid (the image names it, not its value),
and `502`, `503`, `504` or `429` for a backend that failed, answered something that is no answer, said that it left a part out, or is busy
(`Cache-Control: no-store` and a `Retry-After`; a `404` and a `422` are kept for five minutes). The first image after the server starts loads ECharts (about 100 MB more resident
memory than a server that has drawn none, measured; it is not loaded before), and an image of 800 px is drawn in some 20 ms. Like the other routes of the app's server it is not part of the backend's API.

## Run your own

The app needs a backend. The simplest is the Docker image of each, from the registry of the project, on a network
of their own so that the app can reach the backend by its name:

```bash
docker network create wetterdienst
docker run -d --network wetterdienst --name backend ghcr.io/earthobservations/wetterdienst
docker run -d --network wetterdienst --name app --publish=4000:4000 \
    --env NUXT_API_BASE=http://backend:7890/api \
    ghcr.io/earthobservations/wetterdienst-app
```

The app is then at <http://localhost:4000>. `NUXT_API_BASE` is the backend's `/api` (or `/api/v1`) URL, as the
app's server reaches it: only the server reads it (no page carries it), the browser only talks to the app, which
proxies `/api`, `/openapi.json` and the [MCP endpoint](mcp.md) `/mcp/v1` to the backend (the interactive API reference,
at `/docs/rest-api/reference`, is a page of the app that reads the `/openapi.json`).
The image of the backend listens on port 7890, see [Docker](docker.md). Every other option below is an environment
variable too, read when the server starts: no rebuild.

```{note}
`NUXT_API_BASE` was `NUXT_PUBLIC_API_BASE` before the backend URL became private. The old name is still read when
`NUXT_API_BASE` is not set, and the server logs a warning when it starts; it will be removed in a future release.
Rename the variable in your deployment, the value stays the same.
```

From a checkout of the repository, Docker Compose builds both and reloads them when the sources change:

```bash
docker compose --profile full up       # backend on port 7890 and app on port 4000
docker compose --profile backend up    # the backend alone
docker compose --profile app up        # the app alone
```

The ports are published on `127.0.0.1`; `WETTERDIENST_BIND_HOST=0.0.0.0` in front of the command
opens them to the network, see [Docker](docker.md#docker-compose).

Without Docker, the backend is `wetterdienst restapi` (it listens on port 7890) and the app is run with Node 26 and
pnpm from the `app` directory (`pnpm install`, then `pnpm dev` for a development server or `pnpm build` and
`pnpm preview`):

```bash
cd app
pnpm install
pnpm dev    # port 4000 on localhost, looking for the backend at http://localhost:7890/api
```

The app is written against TypeScript 7 (`pnpm typecheck` runs `tsc` on the `.ts` code), but TypeScript 7 has no
classic JavaScript API, which `vue-tsc`, typescript-eslint and `openapi-typescript` still load. Each of them gets
TypeScript 6.0.3 as a dependency of its own (`app/.pnpmfile.cjs`), and `pnpm typecheck` checks the `.vue` files with
`vue-tsc` on that copy. An editor's Vue language server needs the classic API too: point its TypeScript at the 6.0.3
copy (in VS Code, `typescript.tsdk` set to `app/node_modules/.pnpm/vue-tsc@<version>/node_modules/typescript/lib`),
not at the workspace's TypeScript 7.

The app looks for the backend at `http://localhost:7890/api` unless `NUXT_API_BASE` says otherwise.
The development server (with Nuxt DevTools) listens on `localhost`; `HOST=0.0.0.0 pnpm dev` opens it to the network.

The app is released on its own, with its own [changelog](https://github.com/earthobservations/wetterdienst/blob/main/CHANGELOG_APP.md),
as a pair with the backend: run versions of the two that were released together, as an app that is older than its
backend can fail on a request the backend has since changed.

## Search engines

The pages are drawn by script, so the server writes what a crawler or a link preview that runs none needs into the
HTML it sends: the title, the description, the canonical link and the `og:` and `twitter:` tags of the path, and a
`<noscript>` text with links to the pages, `<html lang>`, and structured data (JSON-LD: `WebSite`, `SoftwareApplication` and
`Organization` on the home page, a `BreadcrumbList` on every other page that is in the index). Every page of the
documentation has its own title, description and canonical link, with no query string, and `og:image` is a
1200 x 630 picture of the app's icon and name (`pnpm gen:og-image` draws it). The server writes them in the language the page will
show: it picks it as the app does at startup, the language of the `wd_lang` cookie if the visitor chose one, else
the first language of the `Accept-Language` header that the app has, else German. A request with no
`Accept-Language` at all, as a crawler sends (a browser always sends one), gets English, the language of the page a
crawler renders. One URL has one language for the HTML and for the page. `/sitemap.xml` lists
the pages worth finding (the explorer, the forecast, the climate stripes, the API, the providers, the glossary, the measurement page, the
project and legal pages, the page of each provider and every page of the documentation) and `/robots.txt` names it. A
`<lastmod>` is written only where a date can be backed: the app's pages have the day of the release the build is of (from
`CHANGELOG_APP.md`, and none for a build with unreleased entries; `NUXT_APP_LASTMOD` sets it at run time), a page of the documentation
the day of the last commit of the page's source and of the files it includes (from git where the build has the whole history, else from
the `.docs-dates.json` that the image's workflow writes; none for a page whose text the code generates, and the recorded outputs of its
code cells are not tracked), a page of a provider none. `pnpm check:seo <url>` fetches every URL of a server's sitemap as Googlebot and reports the
words, title and canonical link of each; `/llms.txt` lists the pages of the documentation with a line
each and `/llms-full.txt` holds them all as Markdown, both with this instance's own address (`NUXT_PUBLIC_SITE_URL`); the 4 MB of the second are sent as brotli or gzip to a client that accepts them. The page of a provider
(`/providers/dwd`) has its own title and description; the server reads the list of providers from the backend's
`/api/providers` and keeps it for an hour. While the backend cannot be reached it goes on with the list it read last;
only a server that has read none since it started writes the generic head and lists the fixed pages only.
`/widget` and `/settings` ask not to be indexed, and a path
that ends in `.xml` or `.txt` and is none of the app's files is a 404. The addresses the documentation had at Read the Docs answer a 301:
`/docs/usage/restapi.html` leads to `/docs/usage/restapi` (and `/docs/usage/index.html` to `/docs/usage`, the fragment kept by the browser),
and what Sphinx published that the app has no page for (`genindex.html`, `search.html`, `py-modindex.html`, `_sources/`, `apidocs/`, `_static/`, `objects.inv`) leads to `/docs`.

Both files, and the canonical links, use the address that `NUXT_PUBLIC_SITE_URL` gives, which is
`https://wetterdienst.eobs.org` unless you set it. Set it to the address your instance is reached at
(`https://weather.example.org`, no path) if it is open to search engines; the variable is read when the server
starts, no rebuild.

To verify the site in Google Search Console with the HTML-file method, set `NUXT_GOOGLE_SITE_VERIFICATION` to the
name Google gives for the file (`google54ae9a07758f51bd`; a trailing `.html` is accepted). The server then answers
`/google54ae9a07758f51bd.html` with the one line Google looks for, and nothing else; any other path, and every
path while the variable is empty (the default), is answered as before. A value that is not `google` and lower-case
hex is ignored, and the server logs a warning when it starts. The variable is read when the server starts, no
rebuild. It is a setting and not a file of the build so that an instance does not serve the token of another's
Google account.

## Rate limit

The server limits what costs something, per client. It counts the requests to

- `/api/values`, `/api/stations`, `/api/interpolate`, `/api/summarize` and `/api/history`,
  and any other route under `/api` that is not one of the catalogue routes below,
- `/mcp` (a session is many small calls), and
- `/_ghcn/*`, the app's own routes for NOAA's GHCN daily (the list of its stations for the map, which costs the
  backend a 44 MB answer the first time, and the climate stripes' annual values and station lists, see below),
- `/_search/*`, the stations and places the search finds by name (`GET /_search/stations`, matched in the GHCN and DWD measuring station lists the server keeps,
  and `GET /_search/places`, which asks Photon; a key of the search is a request, so it is counted with the others),

and answers the one past the limit with `429 Too Many Requests` and a problem of the kind
`urn:wetterdienst:problem:rate-limited`, with `Retry-After` (seconds). It does not count the pages, the assets,
`/docs` (the interactive API reference included) and `/openapi.json`, nor the catalogue routes that every page asks for: `/api/version`, `/api/settings`,
`/api/providers`, `/api/coverage`, `/api/glossary`, `/api/auth` and `/api/health`. The routes count together, one
limit for a client. The images of the Radar tool's frames (`/api/radar/frame`) are the exception: they are counted in a bucket
of their own, in the same window, with a larger limit (`NUXT_RATE_LIMIT_FRAME_TOKENS`), since one page of the tool asks for 49 of them and
the browser keeps them for an hour; the list of the frames (`/api/radar/frames`) is counted with the others.

Every counted answer carries `X-RateLimit-Limit`, `X-RateLimit-Remaining` and `X-RateLimit-Reset` (when the window
ends, in seconds since the epoch).

| Variable | Default | |
|---|---|---|
| `NUXT_RATE_LIMIT_TOKENS` | `300` | Requests per client in a window |
| `NUXT_RATE_LIMIT_WINDOW_SECONDS` | `300` | The window: 300 in 300 seconds is 60 a minute |
| `NUXT_RATE_LIMIT_FRAME_TOKENS` | `1000` | Requests per client in a window for the radar's frame images, a bucket of their own |
| `NUXT_RATE_LIMIT_ENABLED` | `true` | `false` switches the limit off |
| `NUXT_RATE_LIMIT_CLIENT_IP_HEADER` | empty | See below |

The count is kept in the memory of the server process: a restart resets it, and several instances count
separately.

### Who the client is

By default the client is the **address of the connection**, the one thing a client cannot choose. That is right when
users reach the app directly; behind a reverse proxy or a load balancer (and on some container networks) it
is the proxy's address, and all users share one count.

Name the header your proxy sets with `NUXT_RATE_LIMIT_CLIENT_IP_HEADER` (for instance `x-forwarded-for`,
`x-real-ip`, `cf-connecting-ip`) and the app reads the client from it instead. **Only do so when every request
reaches the app through that proxy, and the proxy sets the header itself.** Any client can write any header: if the
app can be reached without the proxy, or the proxy passes on what the client sent, a client picks its own address
and the limit is gone. A list (`x-forwarded-for: a, b, c`) is read from its end, the address the nearest proxy saw,
so a proxy that appends is as good as one that overwrites, but one proxy only: with more in a chain, name the header
the outermost one sets alone. A request without the header is counted under the address of the connection.

A limit in the proxy in front of the app and the backend is the real protection: the app limits what passes through
it, and a backend that is also reachable directly has no limit of its own.

## Other origins (CORS)

The app answers **no** `Access-Control-Allow-Origin` unless told to: only its own pages can read it. The app used to
answer `*` on everything, which let any web page read the API through the app, and a local instance be read by every
page its user visited.

`NUXT_CORS_ALLOWED_ORIGINS` lists the origins whose pages may read the app, separated by commas
(`https://dashboard.example,https://other.example`), and the app then answers them and their preflights. `*` is the
old behaviour. **If a page of another origin reads your instance, set it, or that page gets a CORS error after the
update.**

## What the app serves itself

Nothing the browser runs comes from a CDN. The query panel's DuckDB-wasm (about 35 MB, about 5 MB over the wire)
and Swagger UI (about 1.6 MB) at `/docs/rest-api/reference` are files of the app (`/_nuxt/` and `/_swagger-ui/`), so the Content
Security Policy allows no script or worker from any other origin, and no `'unsafe-eval'`. The icons are the app's
own too (`/_nuxt_icon`), and so are the map's marker images (Leaflet's own). The app calls OpenStreetMap for map tiles
and GitHub for the avatars on the About page, nothing else.

The licences of the packages the browser is served (the copyright notices their MIT, BSD, ISC and Apache terms ask to
go with the code) are one file, `/third-party-licenses.txt`, linked from the footer. The production build writes it
from the packages the bundle holds, so it is in the Docker image and in the release tarball, and the development server
answers a note in its place.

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
- `GET /_ghcn/stations?kind=temperature` answers the stations of GHCN daily that still report (their record reaches into
  this or the last year) and span ten years or more in the elements the kind is made of, which is the picker's list. It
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

The stripes of a station are also an image, for a page that can show an image and not a page of the app (a README, a blog, a
chat): `GET /stripes.svg?station=02290` answers SVG, drawn from the same years, the same colours (the palette of the page,
whole-pixel edges, a year with no value left blank) and the same reference as the Climate stripes page, made by the app's
server and nothing else (no browser, no chart library). The query names what the page's link does: `station` (required: DWD's
number, or the id of a station of GHCN daily with `provider=noaa&network=ghcn`), `kind` (`temperature`, the default, or
`precipitation`), `start_year` and `end_year` (the window; the colours are the whole record's whatever it is), and `width` and
`height` in px (1600 by 200 by default, 100 to 4000 by 20 to 2000) and `label`, a line of up to 120 characters under the stripes.
Without an `end_year` the stripes end with the last complete year (the year before the current one), so a picture follows the data
as the years end and never shows a running year; an `end_year` that is asked for is taken as it is.
The image names the station, the years, what the colours are relative to and the provider's credit in its title and description.

To show it in Markdown (the README of a repository, a wiki) or in HTML:

```markdown
![Warming stripes for Hohenpeißenberg, 1781 to the last complete year](https://wetterdienst.eobs.org/stripes.svg?station=02290&start_year=1781)
```

```html
<img src="https://wetterdienst.eobs.org/stripes.svg?station=02290&amp;start_year=1781" alt="Warming stripes for Hohenpeißenberg" width="640" height="80"/>
```

It is answered with `Cache-Control: public, max-age=86400` and an `ETag` (a request that holds it is a `304`), since GitHub's image
proxy fetches the address again now and then, and with `Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'`
and `X-Content-Type-Options: nosniff`, as an image nothing runs in. The server keeps what the backend answered for twelve hours
(at most 200 answers, the one used longest ago going first; GHCN's years are the cache of `/_ghcn/annual`), so any window, size
and label of a station is one read. Only an answer that is data is kept: one that says a listing of DWD's server was skipped, that
says the station is unknown, or that has no rows is an outage or an absence that may pass, so the next request reads again, and a
station that is not there is remembered for five minutes only. The reads of this route wait in a queue of their own, two at a time
with eight waiting (a read beyond that is a `503` image with a `Retry-After`), apart from the queue of the two `/_ghcn` routes and
the map, so that a client that asks for many stations can starve this route and no other. Where the stripes cannot be made the
answer is a small SVG that says so, with the status of the failure: `404` for a station that is not there, `422` for a parameter
that is not valid (the image names it, not its value), `400` for a record too short for stripes, and `502`, `503` or `504` for a
backend that failed, answered something that is no answer, or is busy (`Cache-Control: no-store`, and `Retry-After`); the others are kept for five
minutes. The route is not counted by the limit per client (a refusal would be a `429` with a JSON body where an image stands).
Like the other routes of the app's server it is not part of the backend's API.

DWD's weather warnings for a place are a badge too, for a page that can show an image and no script (a README, a wiki, a status
page, an e-mail): `GET /warnings.svg?lat=53.55&lon=9.99` answers a small SVG in the style of a badge of shields.io, 20 px high,
the label on the left and the answer on the right. It asks the backend's `GET /api/alerts` (the community product, as the
[Weather warnings](#weather-warnings) of the app do) with the rules of the API: a point (`lat` and `lon`, both or none, rounded to
four decimals, 11 m, from any decimal), a `name` as `alerts` takes it (DWD's German names, matched as words in the areas of the warnings in force, or a
warn cell id), or both, and `language` (`en`, the default, `de`, `es`, `fr` or `mul`: the language of DWD's names of the events in the
description; the words of the badge are English). `label` replaces the left part, which is "DWD" and the name (or the point) otherwise,
up to 32 characters.

| The badge says | Fill | When |
|---|---|---|
| `no warnings` | green | a point whose zone is Germany's (`Europe/Berlin`, `Europe/Busingen`) that no warning of DWD in force or announced has an area for. The warnings without a polygon, which are the sea areas, are not for a point on land. A point in the outline DWD gives of a coastal-water warn area (see below) is green where no warning is in force for that area either; a point on the open sea (zone `Etc/GMT`, outside every outline) with none is green only where the backend names no warning in force that has no polygon; water outside the outlines whose zone is Germany's is on the land rule |
| `2 warnings, orange` | DWD's colour of the highest level in force (yellow, orange, red, dark red) and the word of it (`level n/a` where DWD gives none) | the warnings the backend found for the place, **whatever the zone of the point says**, and for a point in a coastal water the warnings issued for that area, which have no polygon; a level that is announced and higher than any in force follows in a few words (`1 warning, yellow · red announced`); `1 announced, red` where none is in force yet. DWD's preliminary information on severe weather is counted apart and has no part in these counts (`preliminary info` where it is all there is, in its own colour) |
| `none found` | blue | a `name` (alone or with a point) that no warning lists: a name is matched with the areas of the warnings in force and with no other, so a place without a warning and a name that is not DWD's own (`München`, not `Munich`) look alike. Also a point that nothing matched and **whose zone is not Germany's**: a neighbour's, or the fuzz of the border (the badge says the point may lie outside DWD's area), and a point **on the open sea** (the zone is `Etc/GMT`, outside every coastal-water area) while the backend says that warnings in force name only an area (the sea areas have no polygon, which a point is never matched to; the backend counts them in its `no-alerts-for-place` message). This is no all-clear, and the badge is not green: look the sea up by name (`name=`, DWD's German names) |
| `Germany only` | blue | a point outside the box of DWD's network (3° to 16° E and 47° to 56° N), where no source of warnings covers it; the backend is not asked. Inside the box the backend is always asked, Amsterdam, Zürich and Prague included, which are blue `none found` where nothing matches |
| `unavailable` | grey | the badge could not be made (see below), and an answer that says a part of the data was skipped is told so: it may leave out a warning, so it is never drawn calm or kept |
| `invalid request` | grey | a parameter is not valid (the badge names it, not its value) |

Both parts carry their own colours, so the badge reads on a light page and on a dark one (the text is white or near black as the
fill needs, 4.5:1 at least; level 3's red is a shade darker than DWD's, `#d32f2f` for `#e53935`, for that). The text is in the
image, in its `<title>` (the label and the answer, as the accessible name has to hold the words that are seen) and in its `<desc>`:
what DWD has for the place, how many are in force and how many announced, the highest level in force and a higher one that is announced, the events with their levels (up to
six), when DWD last issued a warning, and DWD's credit line and licence. A point on land or on the open sea is not matched to the warnings that
name only an area (the sea, a coast), which the description says; a point in a coastal water is, as the next paragraph says.

The zone of a point is the time zone of its position that `tz-lookup` finds (the lookup of the Forecast's Today and of the UV and pollen panel), and it
decides the **colour of a point that nothing matched** and nothing else: never whether the backend is asked, and never what it found, because the border
it follows is simplified. In 59 towns at the border, 13 read as another country's (Heringsdorf, Bansin and Ahlbeck on Usedom as Warsaw, Hiddensee and
Süderlügum as Copenhagen, Füssen and Kiefersfelden as Vienna, Meersburg, Reichenau, Gailingen and Waldshut as Zurich, Furth im Wald and Philippsreut as
Prague), and so does the Pomeranian Bay: a warning there is shown, and without one the badge is blue and not green. Kleinwalsertal and
Jungholz, Austrian places that are reached from Germany only, read as Germany's and may be green.

**Coastal waters** (GH-4589) are not told by the zone: the lookup puts the Ostfriesische Küste in `Europe/Berlin` and the waters east of Fehmarn in
`Europe/Copenhagen`, so a time zone cannot say which point is in the water DWD warns for. DWD's own outlines do. DWD warns for eight coastal-water
areas (warn cells of type 5: `Ostfriesische Küste`, `Nordfriesische Küste`, `Helgoland`, `Elbe-/Wesermündung`, `Elbe von Hamburg bis Cuxhaven`,
`Flensburg bis Fehmarn`, `Östlich Fehmarn bis Rügen`, `Östlich Rügen`), and the community product gives their warnings no polygon: in 36 hours of real
snapshots every warning without a polygon was for one of them and none for a commune. A point inside the outline of one of these areas, an edge
included, is matched to the warnings issued for it: besides the read for the point the route asks the backend for the area by its warn cell id
(`name=501000001`, one more read for each area the point is in), counts the warnings found with no polygon together with those of the point's own read, and is
green only if there is none. Each read has a place of the route's queue to itself, none holds one while another waits, and a point's reads run side by side as the
queue lets (two at a time). An area's read is kept for 5 minutes for every point in it (by warn cell and language, at most 40 areas; a failure is kept by nobody),
so three points in one area cost three reads for the points and one for the area; an island is a hole of its area (the outline is DWD's), so a point on one, Helgoland's town or Sylt's, and a coastal town such
as Cuxhaven or Norddeich, stays on the land rule. Water outside the outlines is told by the zone of the lookup: the open sea where it is `Etc/GMT` (the German Bight beyond them) is still blue while any warning
with no polygon is in force, and water outside them whose zone is `Europe/Berlin` (`54.002, 7.498` and `54.4, 7.898`, just outside Helgoland's area) stays on the land rule
and is green where nothing matched. The outlines are in the app, not asked for: they are the layer `Warngebiete_Kueste` of DWD's geoserver
(`https://maps.dwd.de/geoserver/dwd/ows`, WFS, GeoJSON), 8 areas and about 1,300 points (24 kB) as DWD serves them, at four decimals (about 10 m), turned from
longitude, latitude to latitude, longitude and not simplified or moved, in `app/app/utils/coastal-waters-data.ts`. DWD's open data are CC BY 4.0
(<https://www.dwd.de/copyright>), and the outlines' own credit is "© Deutscher Wetterdienst, GeoBasis-DE / BKG 2021 (data modified)". The file is
generated: `node scripts/refresh-coastal-waters.mjs` (in `app/`, with the network) writes it and the recorded answer that `tests/unit/coastal-waters.test.ts`
builds it from again, byte for byte; `--check` fetches and fails if DWD serves something else. DWD's outlines of small islands are coarse: a point on a dune or a
sandbank that the outline does not cut out reads as in the water, and so do island towns inside the outlines (Baltrum, Vitte on Hiddensee, the island of Scharhörn),
which errs towards more warnings, and the outlines end at the shore line, so a point within a kilometre of it is in or out as DWD's
outline says (Norddeich's centre, `53.6247, 7.1608`, is land; the same place rounded to `53.63, 7.16` is in the Ostfriesische Küste: give four decimals).

To show it in Markdown (the README of a repository, a wiki) or in HTML:

```markdown
![DWD weather warnings for Hamburg](https://wetterdienst.eobs.org/warnings.svg?lat=53.55&lon=9.99&label=Hamburg)
```

```html
<img src="https://wetterdienst.eobs.org/warnings.svg?lat=53.55&amp;lon=9.99&amp;label=Hamburg" alt="DWD weather warnings for Hamburg" height="20"/>
```

Warnings change within minutes, and DWD renews its snapshot every five: the server keeps what it read of a place for five minutes and no
longer, so that many views of one badge ask the backend once (at most 500 places, the one used longest ago going first; what is kept is the
warnings without their outlines, and only an answer that is whole: a backend that failed, answered something that is no answer or
said that a part of the data was skipped is passed on, as a failure, and read again by the next request). The answer carries an
`ETag` (a request that holds it is a `304`) and `Cache-Control: public, max-age=` what is left of those five minutes, so that a browser never
keeps a badge beyond the life of the answer it was made from. A badge is thus at most ten minutes behind the backend's snapshot of DWD
(five of the backend's own cache, five of the server's memory, and a browser's share of the same five), plus the time DWD takes to publish it. The time in the description is that of DWD's last issue, not of the reading, so the `ETag` stays the same until the
warnings change. A failure, an incomplete answer included, is `Cache-Control: no-store` with a `Retry-After` (`502`, `503` for a busy server, `504`, `429`);
a request that is wrong (`422`, the badge names the parameter, not its value) is kept five minutes, and a place outside Germany an hour.
Every answer carries `Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'` and `X-Content-Type-Options: nosniff`.
As the stripes' image, the route is not counted by the limit per client (a refusal would be a `429` with a JSON body where an image
stands); its reads wait in a queue of its own, two at a time with eight waiting (a read beyond that is a `503` badge with a
`Retry-After` of 10 seconds), apart from the queues of the stripes and the `/_ghcn` routes. Like them it is not part of the
backend's API.

The app does not forward the cookies or the `Authorization` of a client to the backend, on `/api` or on `/mcp`.
The `/api` and `/mcp` proxies are for their own path of the backend and nothing else: a request whose path resolves
to somewhere else (`/api/../health`, `/mcp/../health`) is a `404`, and the backend is not asked.
