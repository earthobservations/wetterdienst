# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

Types of changes:

- `Added` for new features.
- `Changed` for changes in existing functionality.
- `Deprecated` for soon-to-be removed features.
- `Removed` for now removed features.
- `Fixed` for any bug fixes.
- `Security` in case of vulnerabilities.

Changes that are not released yet are one file each in
[`changelog.d/`](https://github.com/earthobservations/wetterdienst/tree/main/changelog.d).

## [Unreleased]

## [0.73.0] - 2027-01-02

### Added

- Climate of a place (`/climate`), a new tool: the monthly climate chart of a weather station of DWD
  or, worldwide, of NOAA's GHCN daily, averaged over 1991–2020, 1961–1990 or the whole record, with
  the station's warmest, coldest and wettest years and months. **Threshold days** shows frost, ice,
  summer and hot days and tropical nights of each year, and **Show me how** is a guided tour. The
  Map's station panel (for DWD with the daily climate summary chosen, as it is by default) and the
  Climate stripes (for DWD those of temperature) link there (GH-4791)
- Forecast, Explorer, Climate stripes, Climate, Compare and Heavy rainfall offer "Try an example"
  links while nothing is chosen: one press fills the tool and shows the result. Readers with saved
  places do not see them (GH-4789)
- "My places" (`/places`) is a page for your saved places: add one by name, see them on a map, move,
  rename, remove (with Undo) or make one the default, and open each in the Forecast, the Map or its
  warnings. A star in the header leads to it on a phone, the "More" menu on a wide screen. Warnings
  are offered for places in and around Germany. Its map loads tiles from OpenStreetMap, which the
  privacy policy now says (GH-4793)
- The Forecast opens on your default saved place where its address names none, with the line "Your
  default place · My places". The address stays `/meteogram` until you pick something, Share and the
  forecast's picture still carry the place, and no map is loaded until you ask for the station
  picker (GH-4877)
- Compare is a tool like the others: in the header between Climate and History, on the home page, in
  the footer and in the phone's Menu, from where it can be moved into the tab bar. It has a
  documentation page of its own (GH-5366, GH-5032)
- Compare takes up to four stations or places (two before). Charts of totals use marks on stems with
  three or four; where one side's short record leaves no figure, a button compares without it; on a
  phone a chosen side folds to one line; and "Open in Compare" in the Explorer takes all chosen
  stations (GH-4871)
- Compare works worldwide: the switch "Germany (DWD) / Worldwide (NOAA)" puts stations of NOAA's
  GHCN side by side, with months made from their daily values by the rules of WMO-No. 1203; the
  Explorer and the Map lead there from GHCN stations (GH-5367)
- Compare can take a place in Germany by an estimate for the place (interpolated from DWD's stations
  up to 80 km around it) instead of by its closest station, which stays the default. The side is
  marked as an estimate, lists the stations used and warns where their heights differ (GH-5424)
- Explorer: in Interpolation and Summary, **Choose on a map** sets the point by a click (with no
  height), and **Show the stations used on a map** shows, for a time of the answer, the stations
  used with distance, height, reading and weight. The second asks the API once or twice for each
  time looked at. Both maps load tiles from OpenStreetMap once opened, which the privacy policy now
  says (GH-5204)
- A load in the Explorer, the Climate stripes or Compare that takes more than a few seconds says how
  long it has taken and can be cancelled. A slow load of several stations in the Explorer says how
  many are read, as "3 of 12 stations" (GH-5211, GH-5219)
- The API page's examples are questions, such as "How many frost days did each year have?". Each
  shows its request for REST, Python, the command line and MCP, and runs it on a button, with the
  answer as a table or chart, the raw JSON and the provider's credit. Its list of formats names
  `parquet`, and the table of common parameters is gone, as each example explains its own (GH-5368,
  GH-5398)
- The glossary says for each parameter which networks have it, and links into the Explorer with the
  parameter chosen (GH-4875)
- A provider's page starts with links to the tools that show its data (GH-4878)
- The documentation shows the charts that its code samples draw (GH-4873)

### Changed

- The app needs a backend of 0.212.0 or later (GH-4791, GH-5367)
- Compare: a comparison of two shows B − A now, not A − B, so every difference has the opposite sign
  to before, also behind links shared earlier. As with more sides, it is the difference from the
  reference side, A unless the link says `ref=b`, in the table and in the CSV (GH-4871)
- Saved places are managed on "My places" now: the "Manage" panel of the station searches and of Ask
  the weather is gone, and a link to the page is in its place. The place dialog of "Ask the weather"
  lists your saved places as it opens, the default one first, and it and the search of the header
  find them by name; the "Saved places" button beside the place is gone (GH-4793, GH-5325)
- On a phone the home page shows "Ask the weather" first, then the tools two per row with icon and
  name, then the numbers of the data. The tile of the climate stripes has the navigation's name,
  "Climate stripes", in every language (GH-4876)
- The Forecast folds its choice of the station into one line with the name, **Change** and **Save
  place** once a station is shown, so that on a phone the forecast is not a screen away. On a phone
  Save is a star alone (GH-4877, GH-4791)
- A day the Forecast reaches only part of says where it starts or ends ("from 05:00", "until 18:00",
  in the station's time) in place of "partial, 19 h", in the Compact cards and the Map's day rows
  (GH-4912)
- From 1440 px the header's tool tabs are narrower, so that more of them fit before **More**
  (GH-4791)
- The date range the Explorer fills in is no longer than the server reads in one request, for
  providers that publish many small files (such as hourly data of FMI and LHMT), and a range the
  server refuses for its number of files is explained in your language (GH-5316)
- The documentation pages of the tools show the app in pictures and numbered steps, with the details
  folded away, and the links to the previous and next page name the network ("POI, hourly")
  (GH-5032, GH-5029)

### Removed

- The river gauges are gone from the app with the backend's networks: the card "Water levels" on the
  home page, the entry "Water level and discharge" of "How weather is measured" and the unit
  settings for concentration, conductivity and flow rate. A link to one of the removed networks says
  so and points to RivRetrieve (GH-5282)

### Fixed

- A position or a saved place that arrives late no longer replaces what you have chosen since, on
  the Forecast, the Map, the start page, Heavy rainfall and Compare (GH-5200, GH-5202, GH-5229)
- The forecast widget and the Forecast's UV and pollen panel give up a request after 90 seconds
  instead of waiting for good; the widget offers a Retry (GH-5199, GH-5230)
- Reset on the Climate stripes, and a change of selection there or on Compare, stop the request
  still under way (GH-5213)
- The Query page and the Explorer's SQL panel say that DuckDB could not be started where it cannot
  be loaded, where Run kept loading. The Explorer's first visit no longer fetches its engine (5.6
  MB) ahead of use (GH-4869, GH-5254)
- The rows the Explorer and the Query tool estimate are no longer cut short by a station list that
  lags the data, or by a local day of an `eccc/observation` or `nrcs/snotel` station; the Explorer's
  suggested date range for a station that still reports ends today (GH-5149, GH-5259)
- Guided tours: a press on a hint's button is no longer lost while the page scrolls, and on a phone
  the hint stays at the foot of the window (GH-5306)
- Search: a marked row stays marked when results arrive late, and for a typed station id (WMO,
  WIGOS, or ICAO in capitals) the offer to search every network comes before a documentation page
  that only mentions the id, so Enter no longer opens that page. While the mouse pointer is over the
  list, new groups of results are listed below those already there (GH-5306, GH-5374)
- Radar: the panel no longer jumps while a new list of frames loads (GH-5306)
- A place saved, renamed or removed in another tab is no longer lost in a tab that had a page
  without the saved places open meanwhile (GH-5330)
- Compare: "Use my location" picks Germany's station by the same record length rule as a town, says
  why a closer one is passed over, and says where no record is long enough (GH-5415)
- The Climate stripes and the Map's card no longer offer a NOAA station whose record is one year
  short of the ten the chart needs (GH-5439)
- In the station picker, a marker near the edge of the map is picked by one press (GH-5443)
- Documentation: a wide table can be reached with the Tab key and scrolled with the arrow keys, long
  names and headings no longer break in odd places on narrow phones, and two "About" texts say where
  things are (GH-5037, GH-5058, GH-5104, GH-4878, GH-5032)

### Security

- The Docker image runs Node 26.15.1 (it was 26.13.1), with the fixes of Node's security release of
  December 2026 (GH-5334)

## [0.72.0] - 2026-12-28

### Added

- `[Docs]` the pages on interpolation and summary show a live example: a map of the point and the
  stations, a chart and a table. It opens with a recorded answer and asks the API only once the
  reader changes the point, the days (31 at most) or the quantity, with two requests per change (a
  third where a summary takes a station beyond the nearest five).
  Its map loads tiles from OpenStreetMap once it is scrolled to, which the privacy policy now says.
  It replaces the two pictures of the method page (GH-5175)
- `[Docs]` the live example of interpolation and summary has places to pick above its map
  (Frankfurt, Hamburg, Munich, Berlin and a point in the Harz at 800 m) and a button for a point of
  your own. Where there is no value it says why, and shows the stations within reach (GH-5191)
- `[Docs]` in the live example of interpolation, a click on a station, on the map or by its name
  in the table, compares its readings with an estimate made without it, with the mean absolute
  difference in words and the weights of the other stations. It asks the API once, for the readings
  of every station within 40 km (GH-5196)

### Changed

- The settings for skipping stations and the station distances of interpolation and summary are sent
  and read under their new names, so the app needs a backend of 0.211.0 or later. Saved links keep
  working. The radius labels say "smooth" and "patchy" (GH-5183)
- `[Explorer]` the explanation of the interpolation describes natural neighbour weights and three
  surrounding stations, as backend 0.211.0 computes it (GH-5191)
- `[Docs]` the search no longer lists the `Added`, `Changed`, `Fixed` and like headings of the
  changelog as results: each version is one result, which the words under those headings find, and
  it comes after the pages unless its number is searched for. An issue number (`GH-1234`) is found
  wherever the changelog cites it, not only near the start of a list (GH-5192)

### Removed

- `[Explorer]` the settings "Min gain of value pairs" and "Additional stations" of an estimate, which
  the backend no longer takes. Old links that hold them open without them (GH-5191)
- `[Docs]` the images the app served at `/_doc-assets/` are gone with `docs/assets`: their addresses, and
  Read the Docs' `/docs/_images/...`, redirect to the page or the file that replaced each (GH-5175)

### Fixed

- A lookup of a station on the start page that no answer comes to is given up after a while and
  told, with a Retry, instead of leaving the questions waiting until a reload (GH-5163)
- In the station search, a station or place chosen by hand is no longer replaced or added to by a
  "Use my location" or saved-place lookup that answers late, nor followed by its error. There and on
  the start page, a position the browser gives only after such a choice is not used (GH-5166)
- The map keeps a station opened while its list is still loading, instead of picking an earlier
  linked position or "Use my location" over it, and a position the browser gives after a click on
  the map or a newer link no longer picks a station over it (GH-5143)
- The station search no longer tells a screen reader the previous text's place-search failure, or
  "0 results" while the places of a first text are still searched (GH-5144)

## [0.71.0] - 2026-12-27

### Added

- `[Docs]` the pages show the output below their code examples: each app release records it from its
  own code and builds it into the image. An output is one box with its code, keeps its lines whole
  and scrolls sideways where it is wider than the text (it wraps in print). A long one is cut at 60
  lines or 8000 characters. An example that could not be recorded, because a weather service did not
  answer, shows its code alone (GH-5104, GH-5178)
- `[Map, Forecast, Explorer, History, Climate stripes, Compare]` the search of a station list finds
  a station by another name of its place too ("Munich" for München), where the text matches fewer
  than five stations itself: the backend is then asked for the text (backend 0.209.0 or later), and
  what it finds is listed behind the list's own matches (GH-5108)
- `[Docs]` the documentation of the command line, the MCP server, the Python API, the settings and
  interpolation is split: each is a start page with shorter pages under it (GH-5104)

### Changed

- `[Explorer]` `[Query]` the server's warnings about an answer are written for readers of the page,
  in its language, instead of the server's English text with option names (GH-5066)
- `[Share]` the Share button does the same in every tool: with a mouse one press copies the link, on
  a touch screen it opens the device's share sheet (or copies the link where there is none). Its list
  is gone. The picture's address is now copied beside the picture: by the icon next to the widget's
  on the Forecast, in the Download image menu of the Climate stripes, and under the warnings of a
  place on the Map (GH-5128)
- `[Explorer, History, Climate stripes]` the Python of "Get this data" names its
  parameters as strings (`parameters=["daily/climate_summary"]`), as the documentation does, instead
  of tuples of their parts (GH-5184)

### Fixed

- `[Explorer]` interpolation and summary at a chosen station no longer take a listed 0 m or a
  missing-value code such as -999 as its height, which corrected the readings to sea level or below
  (with backend 0.210.0 station pressure too). The elevation box then stays empty and says that the
  height is not given; a shared link holding such a height is read the same way. For a station that
  really stands at 0 m, type 0, which a reload of the link does not keep (GH-5158)
- `[Explorer]` the description of the interpolation says that it needs 4 stations around the point,
  not 3, and how it uses them (GH-5156)
- `[Map, Forecast, Explorer, History, Climate stripes, Compare]` lists of stations, lookups of a
  single station and the server's settings that no answer comes to are given up after 90 seconds (6
  minutes for the NOAA GHCN lists, which take longer to make) instead of loading for ever. Where the
  failure is shown, it can be retried (the station list of Climate stripes has a Retry for this now),
  and the server's settings are asked for again by whatever needs them next (GH-5094, GH-5137)
- `[Navigation]` the link to the tool that is open (its tab, the menu's, the footer's) leaves the
  view and its address as they are, on every tool. It emptied the address while the Forecast, the
  Explorer, the Climate stripes and the History kept their view, so that a reload or a shared link
  showed an empty tool; on the Map and Heavy rainfall it started the tool over. Back, Forward and a
  search result that leads to the open Explorer, Climate stripes or History now show what the address
  says (GH-4853)
- `[Map]` the text of the panel's search is in the address (`?q=`), so that a shared link lists the
  same stations, and it stays there when a station is picked (GH-4843)
- `[History, Stripes]` a History link with stations and no resolution keeps the stations, and a
  setting changed on the Climate stripes before the station list has arrived no longer drops the
  linked station from the address (GH-4909)
- `[Ask]` a saved station without the daily climate summary, such as a precipitation gauge, is now
  answered by the nearest station that has it, under its saved name. The questions stayed empty
  (GH-4881)
- `[Ask]` the search for a town or station waits longer for the server's first answer after a
  restart, instead of saying that places could not be searched (GH-4909)
- `[Ask]` an answer about a town that arrives while a picked language is still loading no longer
  cancels the change of language. A place chosen and left before its answer arrives is no longer
  kept (choose it again), and its answer no longer writes its address onto the page the reader has
  gone to (GH-5147)
- `[Providers]` a visitor who picked a language gets a provider's page in it also right after the
  server has started (GH-4909)
- `[Search]` a place or page typed with its umlaut written out (`zuerich`) ranks as its exact name,
  as `zurich` does (GH-5114)
- `[Docs]` text of the pages is laid out as written: a line break between two words no longer shows
  them run together, the paragraphs of a note or warning are shown apart, and a command in a shell
  sample that is too long for a narrow screen breaks between its words, not inside or after the `--`
  of an option (GH-5100, GH-5104, GH-5109)
- `[Docs]` a link to a section that a page folds away opens the fold and scrolls to it, the cards of
  the previous and next page show a whole first sentence or end with an ellipsis at a word, no
  "Previous" card leads into another part of the documentation, and a printed page no longer starts
  with the folded "On this page" bar (GH-5101, GH-5104, GH-5123)

## [0.70.0] - 2026-12-25

### Added

- `[Docs]` the rest of the REST API page is now pages of its own (stations and time, the answer,
  partial answers, errors, limits, streaming, caching, charts, SQL filters, versions, hosting); the
  old page is an index that keeps every old anchor. The API page's MCP link leads to the MCP server
  page, and the warnings and storm cell pages say to use DWD's own warnings for safety (GH-5030)
- `[Docs]` pages of their own for `/api/v1/interpolate`, `summarize` and `statistics`, and "Choose
  the rows"; the old sections of the REST API page are short summaries that link to them. A search
  for "interpolate" or "statistics" now leads to these pages (GH-5030)
- `[Docs]` pages of their own for `/api/v1/providers`, `coverage`, `glossary`, `issues`, `alerts`,
  `storm-cells`, `kostra`, the two radar routes and the server's routes (`version`, `settings`,
  `auth`, `/health`, `/ready`); the old sections of the REST API page are short summaries that link
  to them (GH-5030)
- `[Docs]` a page on the usage metrics of your own server, for Prometheus and Grafana; they come
  with backend 0.210.0 (GH-5103)

### Fixed

- `[Docs]` A page's description (in search results, `llms.txt` and the search of the header) keeps
  the underscores of names such as `station_id` and `quality_flags` (GH-5056)
- `[Explorer]` The station list of the forecast, compare, stripes, history and explorer pages and the map's
  search find a station name with or without umlauts and accents: `muenchen` finds `München`,
  `lodz` finds `Łódź` (GH-5105)
- `[Docs]` The text of a warning, tip or caution callout is now readable in the light theme (it was
  2.7 to 4.1:1 on its tint): callouts are written in the page's own text colour, and the tint, the
  edge and the icon say their kind (GH-5038)
- `[Docs]` A long name in inline code that does not fit its line, such as
  `daily/climate_summary/temperature_air_mean_2m` on a phone, breaks after a sign (`/`, `_`, `.`,
  `=`) instead of inside a part of it (GH-5054)
- `[Home]` The rain charts of the answers give drizzle short bars (the axis reaches at least 1 mm
  for an hour, 5 mm for a day); totals under 0.1, and the values of a chart whose highest is
  under 0.1, have two decimals instead of "0.0" (GH-4870)
- `[Home]` A shared answer link goes to its answer and puts the focus on its heading, and the
  question about one day names its year (GH-4870)
- `[Kostra]` The table of the heavy rainfall scrolls in a box of its own and keeps the heads of its
  columns in view (GH-4870)
- `[Providers]` A provider's page names its country in the page's language, and is headed by the
  provider's own name where the page is in that language (GH-4870)
- `[Stripes, Compare]` "Use my location" pressed while the stations are loading waits for them
  instead of saying none is near, and its "Nearest station" line goes when the list changes
  (GH-5078)
- A screen reader is no longer told to keep typing when places could not be searched: the list
  has a Retry (GH-5080)
- `[Query]` A read of the catalogue that never answers (the providers, a network's datasets or
  station list) is given up after 90 seconds, and the next Run or Retry asks again, where it held
  the page until a reload. The other pages give up the list of providers, which they share, the same
  way (GH-5050)
- A read that never answers is given up after 90 seconds in more places: the glossary (its page
  and the header search), the coverage on the map, on a provider's page and in the dataset choices,
  and the reads of the home page's answers (GH-5079)
- The place search lists large places first: German cities of the typed name (`Freiburg`, `Halle`),
  above the villages and places abroad that it listed before them. Where none has the name and the
  first find is no city, country or state, nor an island, water or mountain of that name, a city or
  town of that name leads; behind a namesake abroad, a German city found under another one does
  (`Köln` for `Cologne`) (GH-4867)
- `[Stripes, Compare]` "Use my location" no longer picks a station that stopped reporting or one
  farther than 50 km: it says so and names the nearest. On Stripes a saved place passes over stopped
  stations too (GH-4848)
- `[Compare]` The station search heads the stations "DWD stations", not "Forecast stations"
  (GH-4850)
- A place search that gets no answer gives up after 8 seconds instead of keeping greyed places
  listed and Enter blocked. Where places cannot be searched, the search and the place fields now have
  a "Retry" (and ask again when the connection returns) (GH-4829)
- In the search, results that arrive no longer move the highlight off "Search all networks" once it
  was chosen, so that a second Enter searches again (GH-4836)

### Security

- `[Dependencies]` `seroval` is at 1.9.5 (GHSA-973r-whhp-p5hg, high: slow deserialization of
  crafted input). It is build tooling that only serializes, nothing of it is in the built app.
  Further advisories published since 24 December (among them the high
  GHSA-jgwm-cpp6-57x3 and the medium GHSA-2fpr-qhh5-vhx3) are fixed only in 1.9.6 and later, which
  are still too new (GH-5084)
- `[Dependencies]` `srvx` is at 1.0.11 (GHSA-9wvx-gmp5-6r74 and GHSA-w2h4-3wg9-55gj, path guards
  bypassed). It is dev server and lint tooling, nothing of it is in the built app (GH-5084)

## [0.69.0] - 2026-12-24

Paired with backend 0.208.0. It needs no route or field that 0.207.0 or 0.206.0 lacks and runs with
them too.

### Added

- `[Docs]` Python, command line, REST and MCP of one example are tabs (the pages of one endpoint,
  the Quickstart and the start page). The chosen one holds on every page and is kept in the browser
  (localStorage `wd-docs-tab`, named on the privacy page). Without scripts and in print all are
  shown (GH-5029)
- `[Explorer]` The warnings of the backend are listed above the result, and an answer with no rows
  says so (GH-4908)
- `[Explorer]` The unit of the values in the table, on the chart's axis and readout, as a `# Units:`
  line of the CSV (worded in the page's language) and in the JSON and GeoJSON. Where the parameters
  differ in unit, the table has a column `unit` and the chart names each series' unit; in the wide
  shape each parameter's header has its own. Copied rows and the downloads made by the backend ("Get
  this data", the streamed CSV) have none, nor do rows the query panel has rewritten (GH-4868)
- `[Explorer]` "Show" brings the result into view, and a result that is of an earlier selection says
  so (GH-4868)

### Changed

- `[Docs]` A new, shorter start page: one request with its result, the four ways in and common
  tasks. It has no side menu (GH-5029)
- `[Docs]` On a wide screen (from 1280 px) the call and answer of an API page stand beside its
  parameters. "On this page" is then folded above the text (GH-5029)
- `[Explorer]` A select with one option is chosen, a required date range that no station bounds
  starts with the last days (of the record where the stations have all ended, ahead of today for a
  forecast; said under the fields), and a missing date is said only after "Show" is pressed
  (GH-4868)

### Fixed

- `[Explorer]` A link, and so a shared one, now keeps the skip threshold and criterion and the
  settings of an interpolation or summary (nearby station distance, search radii, also per
  parameter, minimum gain, additional stations). Before, the link showed other numbers than the
  screen it was copied from. A setting at the server's default is not in the link (GH-4842)

## [0.68.0] - 2026-12-24

Paired with backend 0.208.0. It needs no route or field that 0.207.0 or 0.206.0 lacks and runs with
them too.

### Added

- `[Query]` `[Map]` `[History]` `[Heavy rainfall]` `[Stripes]` `[Forecast]` `[Radar]` The guided
  tour, "Show me how", on seven more pages, each with the example of its "About"; on the map and
  the radar it is a chip over the map. What you had chosen is there again when a tour ends; on the
  radar, your own picture stops updating while its tour runs. All languages but `en` are
  machine-made (GH-5035)
- `[Docs]` Four endpoints of the REST API have pages of their own, listed under "REST API" in the
  side menu: "Find stations", "Get values", "Read a station's history" and "Look up station ids".
  Each has a real call with its answer, the parameters, what can go wrong and more examples. The
  REST API page keeps a short summary of each under the same heading (GH-5030)

### Changed

- `[Docs]` The documentation has a header of its own (Guides, Data, API reference, Web app, search,
  "Open the app"), a side menu of the part you are in, at most two levels deep, and the path above
  the title of deeper pages, which the structured data of the Data pages now includes too. "Previous"
  and "Next" follow the order of the header. On a phone or tablet the side menu opens from the
  header. A provider's pages are reached through its own menu. The app's tools and the support heart
  are no longer in the header of these pages. Addresses are unchanged (GH-5029)
- `[History]` "Device history", "Geography history" and "Missing data history" stay open, if you
  had opened them, when you clear the result and show the same station again (GH-5035)

### Fixed

- `[Docs]` The side menu no longer cuts off deep pages (GH-5039)
- `[Docs]` On a phone, "On this page" stands directly under the header, on the page's ground. On a
  screen narrower than 360 px a name in code of more than 30 characters may break at its signs,
  rather than inside a part of it (GH-5029)
- `[Docs]` A link in a note or warning is readable in light mode (GH-5038)
- `[Query]` Escape closes the chart's tooltip also while the pointer is in it (GH-5035)

## [0.67.0] - 2026-12-23

Paired with backend 0.208.0. It needs no route or field that 0.207.0 or 0.206.0 lacks and runs with
them too.

### Added

- `[Explorer]` A guided tour, "Show me how": six short hints lead through a real example, the rain
  of the August 2002 flood at Zinnwald-Georgenfeld. Your own selection, result and view are there
  again when it ends. It works on desktop and phone, in every language of the app; all but `en` are
  machine-made, none read by a native speaker (GH-5035)

### Changed

- `[Docs]` A new look: code blocks have colours of at least 4.5:1 (in light mode most were 2.1 to
  2.7:1), the page is white in light mode, the text column is narrower, a plain opening paragraph is
  set larger, and the current page is a filled row in the menu. Code within a line no longer breaks
  after a hyphen inside a short word, and the copy button of a code block shows on wide touch
  screens too. "Copy page" is one menu that copies the page as Markdown, shows it or edits it on
  GitHub (GH-5029)

### Fixed

- `[Radar]` The time of the thunderstorm cells' scan shows its weekday once the scan is from the day
  before, as the frames' times do; after midnight it could stay a plain time of day (GH-5010)
- `[Ask the weather]` Picking the link's own station in the place dialog, while it is still being
  looked up or after its lookup failed, now looks it up again. Before, the page showed the previous
  place and its answers under a link that named another (GH-5011)
- `[Query]` A network's datasets no longer stay at "Reading the datasets…" when the Query page is
  left and opened again (GH-5006)

## [0.66.0] - 2026-12-23

Paired with backend 0.207.0. It needs no route or field that 0.206.0 lacks and runs with it too, but
the app's limits are set for the backend's new cap of 20 requests at once, and HungaroMet and the
`wind_gust_max` of CHMI's daily data come with 0.207.0.

### Added

- `[Providers]` "Get this data" gives the Python request of `hungaromet/observation`, the new
  HungaroMet data (GH-4803)

### Security

- Dependencies named in December's security advisories are updated. In the page and the server that
  ships: vue-i18n 11.4.23 to 11.5.2 (a sanitizer gap in translated HTML, which the app does not
  render, and a denial of service in the locale fallback) and Nuxt UI 4.12.2 to 4.13.3 (the code
  tree of the markdown components could render untrusted components; the pages are the repository's
  own). The rest is build tooling the image does not contain: node-forge, tar, glob, minimatch,
  seroval, js-yaml, undici and others. Nuxt UI 4.13 words the Luxembourgish label of the number
  field's buttons differently (GH-4925).
- `[Server]` The server caps the requests one client has under way at once at 12
  (`NUXT_RATE_LIMIT_IN_FLIGHT`), so that one client cannot fill the backend's 20 places (32 in
  backend 0.206.0) with slow data requests: a request over the cap is answered with the 429
  `urn:wetterdienst:problem:rate-limited` of the rate limit, whose `detail` says so, and
  `Retry-After: 5`, which the requests of `API_FETCH` wait for before their one more try (so do the
  `values` of the Forecast, its snow, the map forecast, the widget, the UV index and the pollen,
  GH-4943). A refused request does not count against the window's 300. The app's own pages ask for
  at most 5 at once when they load (two tabs opened together 10). The radar's frame images, the
  search, the catalogue routes and `GET /mcp` are not counted. A request the client abandoned keeps
  its place in the backend until the backend has stopped working on it: with 0.207.0 at its next
  station, file or listing, with 0.206.0 once it has finished (GH-4901, GH-4936)

### Fixed

- `[Ask the weather, Forecast, Explorer, Query, widget]` A request that fails because the backend is
  busy or does not answer (a 503, 504, 429 or no connection) is no longer shown as "not found" or as
  an empty result. Ask the weather says "The place could not be looked up just now." for the station
  of a link, a town and the reader's position (not "not found"), the Forecast says "The station in
  the link could not be looked up just now." and keeps the link as it is instead of showing another
  station, the Explorer says "The data of this network could not be loaded." instead of an empty
  list, the download question adds "Not every network could be checked, so the list may be
  incomplete." (and asks again at the next question), and a run of the Query shows the backend's own
  words for a coverage or station list that failed, not a raw message. Each of these, except a run
  of the Query and the download question, has a **Retry** that repeats only what failed (the
  Forecast's and the widget's failures too), is pressed once at a time and keeps the keyboard's
  focus. While the place of a link or a town is not known, the questions, which are worded for the
  place before, cannot be picked. "Not found" stays for what is not there (GH-4964)
- `[All pages]` A notice "You are offline" is shown while the browser has no connection, and failed
  requests with a **Retry** run again when the connection returns (GH-4866)
- `[Explorer, History]` A station list that cannot be loaded now says "The stations could not be
  loaded." with a **Retry**, in the open search too, instead of "No matching data" (GH-4866)
- `[Query]` Tables or datasets that could not be read say so, with a **Retry**, instead of
  "Nothing matches." or a datasets line that stayed for ever (GH-4866)
- `[Radar, Heavy rainfall]` When the map itself cannot be loaded, the message now says so, instead
  of saying that the stations could not be shown (GH-4866)
- `[All pages]` Error messages on the pages no longer include the sentence "The cause is in the
  server log."; the API's answers still carry it (GH-4866)
- `[All pages]` The catalogue reads (providers, coverage, glossary, version) are no longer asked a
  second time at once after a 500 or a 504, or after a 503 or 429 that asks for more than 10
  seconds, as is now the case for the other reads (GH-4981)
- `[Ask the weather]` While the station or town of a link is looked up, nothing is answered for the
  place before, and the questions, worded for it, cannot be picked; a loading line stands where the
  answer comes (GH-4981)
- `[Forecast, widget, map, Query]` When a request for values gets no answer at all, the page says
  "Request failed" in its own language, instead of the browser's "Failed to fetch" (GH-4981)
- `[Forecast]` Picking a station while the previous one is still loading now cancels the previous
  one's requests (the forecast, its snow, the UV index and the pollen) instead of leaving them under
  way at the app's server, so quick changes on a cold backend are far less likely to reach the cap
  of 12 requests per client. The `values` of the Forecast, its snow, the map's forecast, the widget,
  the UV index and the pollen are now retried once, like the app's other requests (after a 429, 502,
  503 and others), waiting first where a 429 or 503 asks for up to 10 seconds, instead of failing
  (or, for the snow, UV and pollen, going missing) at once (GH-4943)
- `[All pages]` Requests for stations, values, history, statistics and the like that the server
  answers with a 504, or with a 503 or 429 that asks for more than 10 seconds in `Retry-After` (the
  backend's busy answer says 30), are not asked again: the page shows its error at once, with the
  answer's own text where it has a place for one. The second request used to be made at once, which
  added load to a busy backend and, for a slow source (a 504), doubled the wait before the error. A
  503 that asks for 1 to 10 seconds is waited for and asked once more, as a 429 was; a 502, and a
  503 or 429 without `Retry-After`, are asked once more at once, as before. The radar's frames keep
  their own tries (GH-4960)
- `[Query]` The editor asks for the coverages and station lists of the networks and datasets a
  query names 4 at a time instead of all at once, so that a query over many datasets is no longer
  partly refused by the server's cap of 12 requests per client (GH-4938)
- `[Server]` The `/api`, `/mcp` and `/openapi.json` proxies hand the backend's answer on no faster
  than the client reads it, and close the request to the backend when the client leaves. Three
  clients that asked for a 90 MB `values` and did not read it took the server from 101 MB to 452 MB;
  now it stays under 120 MB, and a client whose socket takes nothing for five minutes is let go.
  Status, headers and streams are as they were; a backend that fails before the first byte is a 502
  (on `/api` the `backend-unreachable` problem), after it a broken connection (GH-4900)

## [0.65.0] - 2026-12-21

Paired with backend 0.206.0, which it needs: it reads the envelope of `coverage` and `glossary` and
the `unit_symbol` of `metadata.parameters`, which no earlier backend answers, and it knows the new
`nrcs/snotel` network and the renamed `e_ppp` parameter. Release the two together.

### Added

- `[Providers]` The labels of the parameters `temperature_air_max`, `temperature_air_min`,
  `temperature_air_mean` and `precipitation_amount_water_year` and of the dataset `snowpack`, in
  all eleven languages, for the new NRCS SNOTEL data; "Get this data" gives the Python request of
  `nrcs/snotel`, and the details of a value show the water-year total as a window that overlaps
  the one asked for at every resolution (GH-4806)
- `[Share]` Forecast, Explorer, Climate stripes, History, Map, Heavy rainfall and Compare have a
  **Share** button in the head of the page, beside About where there is one (an icon in the row
  of the title on a phone): it copies the link of the view as the address holds it, opens the
  device's share sheet where there is one, and where the tool has a picture of the view
  (`/meteogram.svg`, `/stripes.svg`, `/warnings.svg`) copies its address once the picture is on
  the screen. It replaces "Copy link to this point" of the Heavy rainfall and "Copy link" of the
  Compare, and says when the link holds your own position. (GH-4786)
- `[Compare]` A page of its own, `/compare` (no header tab; found in the search, linked from the
  Explorer's "Open in Compare", the map's station panel and the stripes): two DWD stations, or two
  places that stand for the closest station within 50 km with 20 years of the chosen years. A
  table of A, B and A − B for temperature, precipitation, sunshine, frost and summer days over the
  years both have all twelve months (20 at least, else a dash and the count), a chart of the months
  for each with a legend of the stations, a table view, a CSV and a link that keeps the order. Two
  lines above the table say which stations and how many shared years; the rest opens with
  "Details" and is in the CSV; the method is on `/methods`. (GH-4826)
- `[Query]` The editor also offers the WMO, WIGOS and ICAO ids of the stations inside
  `wmo_id = '…'`, `wigos_id = '…'` and `icao_id = '…'` (and `<>`, `!=`, `LIKE`, `IN (…`, with a
  table alias), from the same station lists as the names, each with the station's name on the
  right. Only a station whose list fills the id has one to offer, and an id that two stations
  share is listed once, with both names. (GH-4711)
- `[Search engines]` The JSON-LD of the home page lists the earthobservations organisation's
  LinkedIn page as the `sameAs` of its `Organization` (GH-4667)
- `[Places]` A **Save place** button (a star with a word) stands beside the name of what a tool
  shows: Ask the weather's place, the forecast's place or station, the climate stripes' station,
  the comparison's sides, the map's station panel and Heavy rainfall's searched place or station.
  One press keeps it, the next takes it out, each with **Undo**, which puts the list back as it
  was (order and default too). A place you keep already (a saved town's nearest station, the same
  site under another network's number) says "Saved", not a second entry; a full list leads to
  "Manage". The app's start place (Kiel-Holtenau) and the station of your own position are never
  offered (GH-4793)
- `[Explorer, History, Climate stripes, Heavy rainfall]` **Get this data** beside what a tool
  shows (the Explorer's downloads, the history's results, the stripes of DWD's stations, the
  point of the Heavy rainfall): a dialog with the request as a link, `curl`, Python, a command of
  the command line and a citation (the provider's own credit line, the licence, the version of
  wetterdienst and the day, as text and BibTeX). The dialog is loaded when the button is first
  pressed and asks for nothing on a page's load. (GH-4801)

### Changed

- **Breaking**: `[Backend]` The app reads `GET /api/coverage` and `GET /api/glossary` as the
  envelope the backend now answers them in, `{"metadata": ..., "resolutions": ...}` and
  `{"metadata": ..., "parameters": [...]}` (the Explorer, Map, Provider, History and Query pages,
  "Ask the weather", the glossary, the search and the checks of the API page), and takes no other
  answer for them: it needs a backend of that release. Release the app with the backend, as a
  pair: an older backend answers the bare object and list, which the app reports as an answer
  that is not the endpoint's (GH-4890)
- **Breaking**: the app reads the unit of a parameter from `unit_symbol` of the backend's
  `metadata.parameters` (`unit` is now the unit's name, `unit_type` replaces `quantity`) and the
  radar legend's unit from `unit_symbol`, so it needs the backend of this release; the backend
  before it answers `unit` as the symbol and the app would show a name, or nothing, for it. Release
  the two together (GH-4893)
- `[Glossary]` The label of `error_absolute_pressure_air_sea_level` ("Air pressure (sea level),
  absolute error") replaces that of `error_absolute_pressure_air_site` (DWD MOSMIX `e_ppp`), in all
  eleven languages (GH-4772). Needs the backend that serves the new name: release the backend
  first. The Low German and Luxembourgish labels are not reviewed by a native speaker
- `[Places]` The dropdown of saved places only chooses and manages: it has no item to save a
  place (the explorer's and the history's station search, which show several stations, have no
  Save button yet) and is not there while nothing is saved. Removing a place in the manage panel
  offers **Undo** in place of deleting at once (GH-4793)
- `[Language]` Every language has its own address: English has none (`/about`), the other ten are
  prefixed (`/de/about`, `/fr/about`, `/de-hh/about`). Every page names its versions in the other
  languages (`hreflang`, English as `x-default`) and is its own canonical, and the sitemap lists
  each with its alternates. The server answers the language of the address, never one read from
  `Accept-Language` or a cookie, with no redirect. Only a language you picked in the menu moves
  you: a script of the page, before the app starts, replaces an address with no prefix with its
  own. The pick is remembered in a new cookie, `wd_lang_pick`; the old `wd_lang` is expired, so a
  language picked before is to be picked again. The browser's language (`Accept-Language`) is no
  longer read for a page of the app: a visitor who got German, or another language the app has,
  without picking it now gets English until they pick a language once in the menu (the widget
  alone still follows the browser's language, as long as nothing was picked). The documentation
  (English) and the widget have one address each, and the widget opens in English, not German, for
  a browser language the app lacks (GH-4669)
- `[Privacy]` The privacy policy names the language cookie by its new name, `wd_lang_pick`, says
  that the backend has no public address of its own and that the address in its log is that of
  the web app's server, and is dated 10 December 2026 (GH-4669)
- `[Pages]` The server sends the pages as finished HTML, not an empty shell, so a search engine
  or a link preview reads their text without running a script: the home page, About, Methods,
  Glossary, Measurement, Providers, the REST API, the legal pages and the documentation. A tool's
  page has its intro in the HTML, in the About panel that stays closed until you open it; the
  tool itself starts in the browser as before, and so does the settings page, with a loading note
  until then. The language is that of the address. The `<noscript>` text is the page's own
  summary now. The widget is still drawn by the browser alone. The Docker image needs no change
  except that the documentation's database is a file in `/tmp`, and a platform's health check
  should ask `/robots.txt`, not `/`, which waits for the backend (GH-4668)
- `[Providers]` A provider's page lists the resolutions, datasets and parameters of each network
  in the page itself (the "Show resolutions and datasets" button is gone), with a sentence about
  the provider, how to use the data and the REST API's answers for each network as links. An id
  the backend does not have is a 404, and a list that cannot be read a 503, and so is the
  glossary (GH-4668)
- `[REST API]` The page says how a request works and what an answer carries, in all 11 languages
  (GH-4668)
- `[Docs]` The picture on the documentation's home is the live climate stripes of Hohenpeißenberg
  (`/stripes.svg`, 1781 to the last complete year) instead of a copy that stopped at 2025, so it
  follows the data as the years end. The page draws it from the origin it is on, so a self-hosted
  instance shows its own; the Markdown of "Copy page" keeps the hosted address. The copy is gone:
  `/docs/_images/readme-stripes.png` leads to the documentation's home and
  `/_doc-assets/readme-stripes.png` is a 404 (GH-4586).

### Fixed

- `[Heavy rainfall, Forecast]` The highlight in the place field and the station search follows one
  rule while the places arrive after the stations: a row you moved to with the arrow keys or the
  pointer is kept (the places no longer take the highlight back, also where you arrowed away and
  returned to the first row), otherwise the first place is highlighted, however fast the text was
  typed. Enter pressed while the places of the text before are still listed greyed takes nothing,
  not the first station of the new text; press it again once the places are there.
  (GH-4815, GH-4821)
- `[Search]` The offer to search every network for an ICAO code (`eddh`) appears as
  soon as nothing answers the text, no longer waiting for the greyed results of the text before to
  go. (GH-4821)
- `[Ask the weather]` The search of a place by a station's name gives up after 4 seconds: with a
  backend that does not answer, the greyed results of the text before go and the failure is said,
  instead of "Looking for places …" for ever. (GH-4822)
- `[Search, Ask the weather, Forecast, Explorer, Heavy rainfall]` Enter pressed right after the text
  was typed over, before the new search had answered, no longer takes a place or station of the
  text before (typing `ark`, then `dresden` and Enter chose Arkona). The old results stay listed
  until the new ones arrive, greyed out, are not counted as results, and neither Enter nor a click
  takes them: press Enter again once the new ones are there. In Forecast's station list a station
  that matches the new text can still be chosen meanwhile. (GH-4775)
- `[Explorer, History]` The address keeps the stations of a shared link until the station list has
  arrived, so a reload or a copy of the address in that moment no longer loses them. Explorer
  writes the stations in every mode (Interpolation and Summary too), so a reload in another mode
  and a switch back to Station restores them. (GH-4790)
- `[Explorer]` Switching the mode (Station, Interpolation, Summary) now writes it to the address,
  so a reload or a shared link shows the mode on screen, not the one the page was opened at.
  (GH-4774)
- `[Explorer, History]` The stations of a shared link are restored once, when the station list
  first arrives: going from Station to Interpolation and back (Explorer), or changing the
  resolution and picking a dataset (History), no longer selects them again over the stations you
  chose. A pick made before the station list arrived is not overwritten by them either. (GH-4773)
- `[Meteogram]` The readout of an hour no longer reaches out of its box on a phone: a long label
  (`Wahrscheinlichkeit` in German, `Wahrscheinlechkeet` in Luxembourgish, `Gesamtbewölkung`)
  is hyphenated where the browser knows the language and broken within the word where it does
  not, and the value keeps its column on one line. (GH-4757)
- `[Meteogram]` The readout of an hour is no longer cut off at the bottom of a chart of few panels
  (the cloud panel alone lost its last rows): it moves up over the header as far as the chart is
  short, and where the chart is still too low for it (large text) its rows scroll under the time
  and the close button, which a key reaches. (GH-4761)
- `[Translations]` German words named in the issue are Luxembourgish now where the LOD has
  a word (`Esch`, `Lärch`, `Eberesch`, `Robinie`, `Forsythie`, `Silt` and
  `Kornelkiischt` stay loanwords): the 110 phenology datasets (`Järlech Observateuren: Rommel`,
  `Direkt Observateuren: Apel, spéit zeideg`, plants and ripening), `Dapunkt`,
  `Wollekebedeckung` (`Total Wolleken` in the meteogram), `Wandstouss`, `leemege Silt`,
  `Fraschtschichtdéckt`, `Äisdéckt`, `Waasserfilmdéckt`, `Fraschtdag`, `Sonnendauer`,
  `Riefstack` and `Viregt Bild`, the pollen names (`Hieselter`, `Eller`, `Kar`, `Bäifouss`), and every `selwecht` form is written apart.
  (GH-4751)
- `[Translations]` Luxembourgish phenology phases whose word the LOD spells otherwise, gives another
  meaning or does not list are corrected: the sowing is `Sot` (not `Aussoen`, "to state"), the
  sprouting and shooting are `Ausschéissen` and `Schéissen` (`Éieschéissen`, `Narbefiedemschéissen`,
  `Fändelschéissen`, `Rispeschéissen` for the heading, silk, tassel and panicle; `Meeschoss` and
  `Gehaansschoss` for the May and St John's shoot), the emergence `Opkommen`, `Längewuesstem`,
  `Knospeschwëllen`, `Éischt Bludde vum Riefstack`, `Gréng ginn`, `Blat-` for the leaf,
  `am Hierscht` for the autumn phases and `Bléi Enn am observéierte Gebitt`. (GH-4758, GH-4759)
- `[Translations]` The Luxembourgish phenology phases say `Recolte` for the harvest (`Kärerecolte`,
  `Silo-Recolte`, `Siloschnëtt` for the silage cut, `Drauwelies` for the grape harvest) and one
  word for ripe, `zeideg`, in place of `reif` and the `Rei` that meant "row"
  (`Mëllechzeidegkeet, Ufank`, `Drauwe pléckzeideg`, `Éischt zeideg Friichten`), and visibility
  and evaporation are written the same in the measurement topics and the glossary
  (`Siichtwäit`, also in the probability of visibility below 1000 m, and `Verdonstung`)
  (GH-4755)
- `[Translations]` Luxembourgish adjective and participle endings and genders corrected against
  the LOD (`de leschten Hierscht`, `Éischten Heeschnëtt`, `Gréisst Schnéihéicht`, `déi ausgewielt
  Statiounen`, `keng eegen Héicht`, `eng Zäitfënster`: `Fënster` is feminine, `Diagramm` and
  `Projet` masculine), German leftovers replaced (`Zeilen` by `Reien`, `Sorte` by `Zort`,
  `alle Arten` by `all Aarten`, `fehlend` by `feelend`), the plural `Quelle` before `hannert` by
  `Quellen`, `Bewuess` by `Vegetatioun` in the soil-temperature and thaw-depth labels and
  `verfügbar` made `disponibel` as elsewhere, in the catalogue, the parameter names and the
  tool intros. (GH-4744)
- `[Translations]` The Luxembourgish n-rule (the final n of an unstressed ending drops before a
  consonant other than d, h, n, t, z and stays before a vowel or a pause) is applied throughout
  the catalogue, the climate-parameter names and the eight tool intros, `ginn`, `sinn`, `wann`,
  `hunn`, `kann` and `dann` included (`gi`, `si`, `wa`, `hu`, `ka`, `da` before a consonant), as
  the official orthography has it. A few places wrote it the other way: `keen Datum`,
  `en Datumberäich`, `Statiounen:`. (GH-4736)
- `[Translations]` Leftovers of the translation review (GH-4697) settled: Luxembourgish n-rule
  endings in three intros and `Bemiessungsnidderschlag` for the KOSTRA term, Low German
  `Anhöchten` for hills, one Polish wording for the credit line and `REST API`, and Dutch and
  Italian strings that disagreed with the corrected intros. (GH-4734)
- `[Translations]` The texts the server renders for readers without script were reviewed in all
  ten non-English languages: the tools' "About" intros, the provider pages, the REST API page's
  introduction and the page descriptions. Wrong words (Low German "wedder ... noch", "Regen" for
  "rows", Luxembourgish "feelt" for "fails", Polish and Czech "reference") and mixed terms for
  the credit line, the Explorer and the data viewer are corrected. (GH-4697)
- `[Query]` The station names, ids and regions the editor offers inside `name = '…'`,
  `station_id = '…'` and `region = '…'` now come from the lists of exactly the datasets the query
  reads of each network, not from the network's default dataset or whatever list was read before:
  change the `FROM` to another dataset and the names follow it once its list has arrived, with no
  names of another dataset offered meanwhile. A query that reads only a network's `stations` table
  still gets its default dataset's list (GH-4702).
- `[Query]` A station list that cannot be read is no longer asked for again on every keystroke:
  the editor leaves it alone for 30 seconds (Ctrl+Space asks at once, and so does running the
  query), and a failing coverage of one network no longer keeps the station lists of the query's
  other networks from being read (GH-4703).
- `[Query]` A station that two lists of a query's datasets both hold keeps the ids, the name, the
  region and the position the first list leaves empty, from the next list that has them, so the
  `wmo_id`, `wigos_id` and `icao_id` suggestions and the merged stations table no longer lose
  them (GH-4713).
- `[Query]` The editor offers the stations' names, regions and ids (`name = '…'`, `region = '…'`,
  `wmo_id = '…'`, `wigos_id = '…'`, `icao_id = '…'`) only where a table of the query has that
  column, as `s.name` of a stations table: a query that reads only values tables is offered none,
  and `w.name` of a values table none either. A column in double quotes (`s."icao_id" = '…'`) is
  offered the same, and a value with an apostrophe (written `''`, as `Val d''Isère`) stays in the
  list as you type it (GH-4714).
- `[Query]` Running a query before the list of providers has arrived no longer refuses it with
  "dwd is not a provider. The providers are ." (a slow first request): the run waits for the list
  while the Run panel says it is reading the list of providers. Where the list cannot be read, the
  Run panel says so, with the server's reason, and running or planning again asks for it once
  more (GH-4721).
- `[Docs]` Choosing a page of the documentation in the sidebar by keyboard no longer drops the
  focus: the sidebar stays in place from page to page, with the groups you opened and where you
  scrolled it to, and the new page's heading takes the focus (the browser's back and forward
  buttons too, and a page you come to from another page of the app). A page you open from a link in
  the text still opens its group in the sidebar. Opening a page does not move the focus on a first
  load or for a link to a heading of the same page (GH-4653).
- `[Explorer, History]` The fields of the Data card (provider, network, resolution, dataset,
  parameters) now fill the card's width, as the fields of the Forecast and the Climate stripes do,
  not narrower on each side by the 16 to 32 px of a page container (GH-4698).
- `[Docs]` A screen reader now reads the text of the documentation in English when the page
  around it is in another language: the page with its table of contents and the sidebar are
  marked `lang="en"`, and the copy button of a code block says "Copy code to clipboard" in
  English, while the header, the footer and the language of the page (`<html lang>`) stay the one
  you picked (GH-4709, GH-4716).
- `[Docs]` The message that a page of the documentation could not be copied now comes in your
  language (all 11), not in English, and the announcement of a new page by a screen reader is in
  the language of its title: English on a page of the documentation, German or English on the
  privacy policy as its text is, and your language's tag on the others (`nds` for
  Hamburgisch, not `de-hh`). The page of a 404 also sets `<html lang>` to that tag (GH-4723,
  GH-4724).
- `[Accessibility]` A screen reader now announces the page of a provider in English once the
  provider is known (its title is the provider's English name) and in your language until then
  (GH-4729). The page of an error other than a 404 (a 500 or 503, which is Nuxt's page, in
  English) sets `<html lang="en">` instead of leaving none (GH-4730), and a 404 that you reach by
  a link inside the app is announced by a screen reader like any other page (GH-4731).
- `[Accessibility]` An error other than a 404 that the app shows (a 500 or 503, Nuxt's page, in
  English) is now announced by a screen reader too, in English, with its title
  `<status> - <status text> | Nuxt`, where it was announced to nobody (GH-4738).
- `[Accessibility]` The announcement of an error page (a 404, a 500, a 503) no longer holds the
  title of the page you left, such as the glossary's, in the language of the error page for a
  moment: the live region is drawn without it and says the error page's title once the head
  holds it (GH-4742).
- `[Maps]` The zoom buttons of the station picker (Explorer, History, Forecast, Stripes) are named
  in the language of the page ("Vergrößern", "Verkleinern"), not "Zoom in" and "Zoom out" in every
  language, and the buttons of the Map, Radar and Kostra maps follow a language you pick on the
  page, where they kept the one the page was opened in. (GH-4776)
- `[Search engines]` The HTML the server sends for `/settings` and the widget carries each page's
  own `<title>` (`Einstellungen - Wetterdienst` for `/de/settings`) and the same `og:title` and
  `twitter:title`, no longer the home page's sentence, which a visitor without script, a link
  preview and a screen reader saw before the script had run. (GH-4777)

## [0.64.0] - 2026-12-09

Paired with backend 0.205.0.

### Changed

- `[Tools]` The About of every tool is a panel under the header that spans the page, closed until
  you open it, and shows the tool's intro in your language (the lead, the example, the questions as
  a FAQ) with a link to its page in the documentation. What the old texts said and the intros did
  not (the Explorer's tips, the stripes' colours and views, the radar's limits, the map's keyboard,
  the rainfall's depth and intensity, the query plan) is in the intros now, in all 11 languages.
  The Explorer, Radar, Heavy rainfall and History show a picture from Wikimedia Commons (public
  domain or CC BY-SA), served by the app itself, with author, licence and source under it and
  listed on the About page, so no visitor's browser asks Wikimedia for anything (GH-4673)

### Fixed

- `[Providers]` A provider's page no longer offers "Open in the explorer" for a network that needs
  credentials this server does not have (AEMET, KNMI, met.no/frost, Met Office on an instance
  without keys), where the explorer cleared the network without a word and showed an empty page.
  The network says so instead, in all 11 languages; a network with its credentials configured, or
  one that needs none, links as before (GH-4647)
- `[Query]` A date or timestamp in a condition on `timestamp` that does not exist (`'2002-08-32'`,
  `'2023-02-29'`, month 13, hour 25, minute 61; also `'2002-8-32'` and with spaces in front) is
  named with the reason ("'2002-08-32' is not a date: August has 31 days."), in the page's
  language, where the query was told to have "no time window". Every failure that leaves no plan
  (unreadable SQL, an invalid query, the engine failing to start, a refusal before planning) now
  says "No plan was made for this query" in the plan area, not "Run or plan a query" (GH-4677)

## [0.63.0] - 2026-12-08

### Added

- `[Search engines]` The sitemap lists every page of the documentation (about 200 more URLs), each
  with a `lastmod` where a date can be backed. Documentation pages have their own title,
  description and canonical link. The shell carries JSON-LD (`WebSite`, `SoftwareApplication` and
  `Organization` on the home page, `BreadcrumbList` on the others), and link previews show a
  1200 x 630 image (GH-4667)
- `[Heavy rainfall]` The point can be found by the name of a DWD precipitation station too: the
  place field lists "Places" and "DWD stations" (`daily/more_precip`, closed stations included,
  since only the position counts). Where the search of places fails or is off, the stations still
  answer, with a note that places are unavailable, instead of only the failure. (GH-4663)

### Changed

- `[Query]` The chart draws every row it reads, up to a million, not the first 5,000 (a result of
  20,409 days stopped at 1984 and lost its 312 mm of 2002; the table and the CSV are as before).
  Lines with more rows than pixels show each pixel column's lowest and highest value, bars the one
  that stands out from 0, so no peak is left out, and the chart says so; points are all drawn, on
  canvas above a few thousand. A result over time or years is drawn as bars, on the same axis as
  lines (time to scale, a missing day a gap), where its columns are a sum parameter or an aggregate
  of one (precipitation, sunshine duration: the coverage's `aggregation`) and no text column splits
  it, as lines otherwise. Hovering the chart shows the values under the pointer with their units;
  Escape closes it. In the editor Tab accepts an open suggestion or indents (Shift+Tab outdents),
  and Escape, then Tab, leaves it (GH-4664)
- `[Documentation]` The documentation has two parts under their own headings in the sidebar:
  **Web app**, a page for each tool and one each for Ask the weather, Search and settings,
  Reference pages, Embedding and Run your own, and **Library & API**, the rest, with Data shared.
  The one page of the web app, `/docs/usage/app`, is divided among them; its address, its `.html`
  and every anchor it had lead to the page that has the heading now. Each tool's intro is written
  once, as `i18n/about/<tool>.<language>.md` in the 11 languages (the 10 besides English are
  machine translations), and the tool's page includes the English one. (GH-4672)
- `[Navigation]` The documentation is listed under Reference too (the header's list and the
  Menu's reference part), with an icon of its own, and still in the footer. Its line now says that
  it covers the web app as well. (GH-4672)

## [0.62.0] - 2026-12-08

Paired with backend 0.204.0, which it needs for the Heavy-rainfall tool's choice of KOSTRA version
(`version` of `/api/kostra`, new in 0.204.0); otherwise it needs no route newer than 0.195.0 (the
UV & pollen panel reads the `dwd/uvi` and `dwd/pollen` networks of 0.192.0). Its text on the
Measurement page about Geosphere's quality flag is true from backend 0.201.0. App 0.61.1 works
with backend 0.204.0 too, but has no choice of KOSTRA version.

### Added

- `[Documentation]` The documentation is read in the app: `/docs` is its home, every page is at
  `/docs/<page>` and as Markdown at `/docs/<page>.md`, with the API reference, the parameter
  glossary and the changelog. The menu, the footer, About, the API page's MCP link, the page for
  browsers without JavaScript and the links of the documentation's own pages to Read the Docs
  lead there instead, which stays online until the cut-over. The page of a provider's network
  has an "Open in explorer" button, and the explorer, the glossary and the providers each link to
  their page. The sidebar is grouped like the documentation's chapters (Get started, Guides,
  Reference, Data, Run and fix, Project) and opens only the group of the page you are on and the
  pages on the way to it, with that page in view; the previous and next links follow the same
  order. The home is the documentation's own page: install, a first request on every surface, and
  links grouped by what you want to do, no longer the README. The search (Ctrl/Cmd+K) has a
  "Documentation" group that finds a page or a section by its heading and opens it there; its
  index is loaded once, when the search first opens. The groups of the search are now ordered by
  their best match, with what the text names first (`dark`, `language`; the names the interface
  has for them work too); a place of OpenStreetMap ranks by its name and kind, so that a word that
  is no place does not put places on top. `/llms.txt` and `/llms-full.txt` list the pages and hold
  them all as Markdown (gzip or brotli where the client accepts it), with the instance's own
  address. The old Read the Docs addresses (`/docs/<page>.html`, `genindex.html`, `_sources/`,
  `_static/`, ...) answer a 301 to the page or to `/docs` (GH-3419)
- `[Places]` Up to ten saved places, which every station picker (forecast, explorer, station history,
  climate stripes) and "Ask the weather" offer as a dropdown: save the station or town shown, rename,
  reorder, choose the default and remove entries. A saved station of the tool's own network is picked
  as it is; any other entry has its position used for the tool's nearest station, which is named with
  its distance, and none is taken beyond 50 km. The list stays in this browser (`wd-places`) and in no
  link, which carries a town's own name and never the name given to it; the place `wd-place` kept is
  taken over and removed. The privacy policy names the new entry (GH-4618)
- `[Heavy rainfall]` A switch for the version of KOSTRA-DWD: 2020, the current one, or the older
  2010R, which has 18 durations (to 72 hours), the depth and an intensity derived from it, and no
  uncertainty, which the page leaves out and says so. The version is kept in the link
  (`?version=2010R`, the current one left out), the table names the version it is of, and the cell is
  outlined from the corners the backend gives, so a version DWD publishes next needs no change here.
  Needs the backend of this release (GH-4593)
- `[Forecast]` The forecast of a MOSMIX station as an SVG image at `/meteogram.svg?station=10147` (`theme`,
  `width`, `hours`, `language`, `panels`), for a README, a wiki or an e-mail, which show an image and no
  frame: the page's own chart, drawn on the server by ECharts' SVG renderer from the same model, frame
  and option as the page, with Yr's weather symbols inline, a heading with the station and the credits
  of DWD and Yr. It carries an `ETag` and a `Cache-Control` of what is left until the next run of
  MOSMIX-L is due, the server keeps the forecast and its images for the same time, and a station that is
  not found or a failed read is a small image that says so, with the status. The iframe `/widget`
  stays as it is (GH-4583).
- `[Weather warnings]` DWD's warnings for a place as a badge in the style of shields.io at
  `/warnings.svg?lat=53.55&lon=9.99` (or `name=` as the API's `alerts` takes it, `language`, `label`),
  for a README or any page that shows an image and no script: green for no warning (blue at sea while
  a warning for a sea area is in force), otherwise the warnings in force with the highest level in
  DWD's colour and in a word, and a higher level that is announced; "Germany only" outside Germany by
  its border; a grey badge where it could not be made or the answer was incomplete. It carries an
  `ETag` and a `Cache-Control` of what is left of the five minutes the server keeps the answer, and
  has its own small queue (GH-4582).
- `[Weather warnings]` The badge at `/warnings.svg` reads a point in one of DWD's eight coastal-water
  warn areas (Ostfriesische Küste, Nordfriesische Küste, Helgoland, Elbe-/Wesermündung, the Elbe to
  Cuxhaven, Flensburg to Fehmarn, east of Fehmarn to Rügen, east of Rügen) as at sea, by DWD's own
  outlines of them, and shows the warnings issued for that area, which have no polygon: before, such a
  point was green "no warnings" while a coastal-water warning was in force. Coastal towns and islands
  stay on the land rule (GH-4589).
- `[Climate stripes]` The stripes of a station as an SVG image at `/stripes.svg?station=02290` (`provider` and
  `network` for GHCN daily, `kind`, `start_year`, `end_year`, `width`, `height`, `label`), drawn by the app's server
  in the page's colours from the same years, for a README or any page that shows an image and not a page. It ends
  with the last complete year unless `end_year` says otherwise, carries a day's `Cache-Control` and an `ETag`,
  and a station that is not found or a failed read is a small image that says so, with the status (GH-4581).
- `[Query]` A new tool at `/query`: SQL over the tables of every provider, run in the browser with
  DuckDB. A table is `wetterdienst.dwd.observation.stations` or a dataset such as
  `wetterdienst.dwd.observation.daily.climate_summary`, with a column for each parameter (add `.long`
  for a row for each value, with its quality flags). The page reads from the query which stations,
  parameters and dates it names, and asks the REST API for exactly those: only the parameters the
  query names as columns, all of them where it takes whole rows (`*`, `COLUMNS(…)`) or names none.
  A plan under the editor shows the request, the parameters and its rows before it is made, and
  which conditions are sent and which only filter in the browser. A query that names no station or
  no time window is refused with what to add; the server is never asked for everything. The result
  is a table, a chart (lines, bars or points; the reader picks its type, the x and y columns and
  what splits it, starting on the automatic choice) or the statistics of its columns (different
  values counted, integers with no thousands separator), and downloads as CSV with the credit. Suggestions offer the names of the tables, their
  columns with units, and the names of the stations. DuckDB loads no extension, so there is no
  Parquet. (GH-4554)
- `[Icon]` PNG icons of 48, 96 and 192 px are linked beside the favicon, for search engines that
  skip an SVG or an icon that is too small, and `favicon.ico` holds 16, 32 and 48 px (GH-4619)

### Changed

- `[REST API]` Swagger UI is at `/docs/rest-api/reference`, which the home page's "REST API" link
  and a button on the documentation's home open. `/docs` no longer serves it: it is the
  documentation's home, so a link or bookmark to Swagger UI at `/docs` lands there (an operation's
  `#/...` link is forwarded to the reference); use the new address (GH-3419)
- `[Ask the weather]` The place chosen on the home page (in its place search or the command palette),
  or named by a link, is no longer kept in the browser by itself: the place the page starts at is the
  default of the saved places, and a place that is to stay is saved to the list with the dropdown.
  What `wd-place` held is taken over into the list, so a reader loses nothing. A place chosen there
  also takes the station of a remembered position out of the browser, so the next visit starts at the
  default; the position itself stays and "Use my location" still asks nothing again (GH-4618)
- `[Explorer]` The SQL panel is as shut and as quick as the Query page. DuckDB starts with no
  extension, no file or address it can read, and its settings locked, so a function that lives in an
  extension (JSON, time zones) now says so: under the error DuckDB gives, which advises installing
  one, a paragraph says "This page loads no DuckDB extensions" (the Query page shows it the same
  way, as a paragraph of its own and no longer run on from DuckDB's text). Rows are
  loaded as one Arrow table instead of one `INSERT` for each 100 rows, which takes a large answer
  seconds less to load, and a syntax check runs on a connection of its own that Cancel and a newer
  check stop. Queries and their results are the same. (GH-4560)

### Security

- `[Dependencies]` `cross-spawn` is 7.1.x for every path: an override floors it at 7.1.0, which
  fixes a command injection on Windows when a batch file that forwards its arguments is spawned
  (GHSA-ghv9-86vm-4v8m). It is build, lint and test tooling only (`execa` and others), nothing of
  it ships to the browser, and the app is not built on Windows in CI (GH-4573).
- `[Dependencies]` The build tooling's overrides are at their fixed versions: `cross-spawn` 7.1.1
  (GHSA-w3gc-668g-rf8f, high), `tar` 8.0.2 (23 advisories in extraction, 22 high; it comes in
  through `@mapbox/node-pre-gyp`, which `nitropack` uses at build time, and the 7.x line has no
  fix), `terser` 5.51.3 (GHSA-6jpm-p5cq-9q44) and `minimatch` 11.0.10 (GHSA-3924-r96c-gp9w).
  None of it ships to the browser. `pnpm audit --prod` reports no known vulnerabilities (GH-4659).

## [0.61.1] - 2026-11-28

Paired with backend 0.203.0; it needs no route newer than 0.195.0 (the Heavy-rainfall tool reads
`/api/kostra` of 0.194.0, the UV & pollen panel the `dwd/uvi` and `dwd/pollen` networks of 0.192.0).
Its text on the Measurement page about Geosphere's quality flag is true from backend 0.201.0.

### Fixed

- The header's "More" and "Reference" buttons now say to a screen reader (`aria-current="true"`) that
  the page is one of theirs, as the phone bar's Menu does; before, only the bar under the button
  showed it. (GH-4511)
- The map page on a phone ends exactly at the tab bar; a title of a fractional height left the map
  up to 1 px short of it. (GH-4514)

## [0.61.0] - 2026-11-28

Paired with backend 0.202.0; it needs no route newer than 0.195.0 (the Heavy-rainfall tool reads
`/api/kostra` of 0.194.0, the UV & pollen panel the `dwd/uvi` and `dwd/pollen` networks of 0.192.0).
Its text on the Measurement page about Geosphere's quality flag is true from backend 0.201.0.

### Added

- `[Heavy rainfall]` A new tool at `/kostra`: DWD's design rainfall (KOSTRA-DWD-2020) of a point in
  Germany, chosen by a place's name, "Use my location" or a click on the map. It shows 22 durations
  by 9 return periods as depth or intensity with DWD's uncertainty, a curve for each return period
  and the 5 km cell on the map; a point outside DWD's grid is told in words. A searched or clicked
  point is kept in the link (`?lat=&lon=`); a position is not, and "Copy link to this point" makes
  a link with it on a press. The privacy policy says what is sent where (GH-4500).
- `[Navigation]` The header of the wide layout measures its tool tabs in the reader's language at
  the width it has, and the tabs that do not fit go into a "More" menu, so that the seven tools
  fit at 1024, 1280 and 1440 px in every language (GH-4500).
- `[Forecast]` A "UV & pollen" panel below the chart of a station in Germany (by the country's
  border: a station in Strasbourg, Salzburg, Basel or Venlo has none), for today, tomorrow and the
  day after: DWD's UV index of the nearest of its 38 places within 100 km, with the WHO's class in
  words, and the pollen load of the part-regions of the station's state (chips, the one that names
  the state first, the reader's pick remembered per state), as a grid of the eight types with DWD's
  class names, or one line where no load is expected or DWD gives none. The state and the parts
  are named in the reader's language (the generic words translated, the place names as DWD writes
  them), with DWD's own name on each chip as a tooltip, and the class names break at a hyphen in
  a narrow cell. Each part is a request of its own that the forecast does not wait for; one that
  fails is left out (GH-4501, GH-4508).

### Changed

- `[API]` The API page no longer lists `html` among the response formats: a chart of the backend's
  is refused by a server that has not switched charts on, and the app draws its own (GH-4461).
- `[Measurement]` The paragraph on where providers differ no longer lists Geosphere among those
  whose `quality_flags` is null: it says that it starts with Geosphere's own code of the control
  (q21: 10 to 12 checked automatically, 20 to 22 by a person, 0 not checked). English and German;
  true of backend 0.201.0 and later (GH-4480).

### Fixed

- `[Stripes]` Where NOAA's NCEI does not give a station's file and the backend reads GHCN daily
  from the AWS mirror, the stripes page, the map's panel and the saved image and CSV now say so, in
  every language, with the last year of the record where it ends early, and a refusal for a record
  that is too short says it too; `/_ghcn/annual` passes the backend's `source-fallback` warning on
  in `metadata.warnings` and keeps such an answer 5 minutes, not 12 hours (GH-4390).
- `[Measurement]` The radar entry gives the range of DWD's precipitation scan as 180 km (extended
  from 150 km on 24 November 2026), with DWD's announcement as a source (GH-4404).

### Security

- `[Dependencies]` Packages with advisories are updated to fixed releases: `vue` and `@vue/shared`
  3.5.46 (a denial of service of Vue's server-side rendering, which the app does not use:
  `ssr: false`), `lib0` 0.2.120 (an out-of-bounds read in a Yjs decoder, from the editor of
  `@nuxt/ui`, which the app does not use and does not ship), `qs` 6.17.1 (never loaded by the app)
  and `unrouting` 0.3.2 (a slow route pattern for a catch-all in a page's file name, of which the
  app has none). No page changes (GH-4382).
- `[Dependencies]` `nuxt` 4.7.0 fixes three advisories of Nuxt's own (route rules bypassed by a
  repeated or encoded slash, rules not applied to `_payload.json`, a development server serving an
  earlier build's bundles); the app was not exploitable (no catch-all page, no `swr`, `isr` or
  `cache` rule, `ssr: false`, a development server on localhost). `unhead` 3.5.2 (seven
  advisories) and `node-forge` 1.4.4 (development server certificate) are floors; `swagger-ui-dist`
  5.36.0 carries DOMPurify 3.4.17, as 5.35.1 did. No page changes (GH-4420, GH-4382).

## [0.60.0] - 2026-11-24

Paired with backend 0.198.0, which is live; it needs no route newer than 0.195.0.

### Changed

- `[Build]` The app needs Node 26 (`engines.node` is now `>=26.13.1`; the image and the CI run on
  it) instead of Node 24. Run it from source with Node 26 (GH-4342).

### Fixed

- `[Stripes]` Emptying the start or the end year no longer leaves an empty `start_year=` or
  `end_year=` in the link of the page: the year is taken as none and the parameter is left out
  (GH-4381).
- `[Stripes]` A link whose `start_year` or `end_year` is no whole number (`abc`, `2000.5`) no longer
  gives `NaN` in the page and in the link it writes back: the year is taken as none, and a repeated
  one as its first value (GH-4388).

### Security

- `[Server]` No request body is read whole before a route runs. nuxt-security's XSS validator is off
  for the whole app: it read the body of any POST, on any path (one that does not exist included),
  into memory before a route was picked, and a chunked body was not limited. The app's server takes
  a body in one route only, `/mcp`, which caps what it reads; the `/api` proxy takes no body. A GET
  query is no longer filtered either: one with `<` was refused with a 400 and now reaches the
  backend. The page escapes what it shows and the CSP stays (GH-4364).
- `[Dependencies]` Packages with advisories are updated to fixed releases: `@nuxt/ui` 4.12.2,
  `vue-i18n` 11.4.23, `xss` 1.0.17, and `swagger-ui-dist` 5.35.1, so `/docs` runs DOMPurify 3.4.17
  instead of 3.4.16, besides the build and test tooling (`undici`, `ws`, `brace-expansion`,
  `my-bad`, `cac`, `powershell-utils`). `node-forge` 1.4.4 follows. No page changes (GH-4382).

## [0.59.0] - 2026-11-23

Paired with backend 0.196.0, which is live; it needs no route newer than 0.195.0.

### Added

- `[Places]` The Forecast, Ask the weather and the Explorer's interpolation and summary find places by
  name (GH-3791). A place is used for the closest station: the Forecast picks the closest forecast
  station and lists the others near it with distance and height, Ask the weather reads at the DWD
  station nearest to a town and names it and its distance, and the Explorer fills the point with
  the place and says the temperature is not corrected for height. Beyond 50 km no station is taken
  for the place: the tool says so, names the nearest and gives no answer. A link carries `lat`,
  `lon`, `placeName` and `placeRegion`, so a shared link shows the place without a search. What you
  type there goes to Photon through the app's server, as in the search.

### Changed

- `[Weather warnings]` The Forecast and the map's panel show no warnings box for a place outside
  Germany any more, where it said that no warnings source covers the place. Inside Germany nothing
  changes. The Forecast's credits say it in one plain line instead, in all eleven languages:
  "Weather warnings: Germany only, from DWD". The Ask the weather question "Are there warnings
  here?" still answers plainly for a place outside Germany (GH-4328).

### Fixed

- `[German]` The glossary names `precipitation_amount` and its maximum labels "Niederschlagshöhe",
  DWD's term, as the other precipitation labels, instead of "Niederschlagsmenge". In Low German
  (`de-hh`) snow is `Snee`, fresh snow `Niesnee`, snow depth `Sneehööchde`, a height in a compound
  `-hööchde`, a degree in a compound `graad` (`Köhlgraadstünn`, `Heizgraaddaag`) and humidity
  `Füchtigkeit`, in the interface and the glossary alike, where each had two or three spellings
  (Part of GH-2610).
- `[Credit lines]` A provider's credit line starts in the reader's language: "Source: Deutscher
  Wetterdienst" reads "Quelle: Deutscher Wetterdienst" on a German page and "Source : Deutscher
  Wetterdienst" on a French one, on every page that shows it (the forecast, the explorer, the
  radar, the warnings, the map's credits, the stripes' table and the CSV of the explorer). The app
  translates the label "Source:" and ECCC's "Data Source:" only and keeps the provider's own words
  after it; a credit line with no such label ("© SMHI", a text in Polish) is shown as written, as
  is the providers page's quotation to copy (GH-4333).
- `[Translations]` The fourth review of the translations corrects the texts added since the third
  in the Radar, the warnings, the Meteogram, the stripes and the day and season questions. The
  methods page and its search entry no longer name "Ask the weather" in English in any language;
  fresh snow, snow depth and values are one word within a language, and wrong sentences in ten
  languages are fixed. What only a native speaker can decide is listed in `app/i18n/TERMS.md`
  (GH-2610).

### Security

- `[Dependencies]` Nuxt is 4.6.4, with `@nuxt/nitro-server`, `@nuxt/vite-server`,
  `@nuxt/vite-builder` and `@nuxt/schema`, which fixes the open Nuxt advisories. Overrides in
  `pnpm-workspace.yaml` floor `node-forge` at 1.4.3, `minimatch` at 11.0.1 and `glob` at 14.0.2
  (build and lint tooling only, no copy ships in the app). The search index is written as JSON
  with `<`, `>`, `&`, `/`, U+2028 and U+2029 escaped instead of text built by hand. The app looks
  and works the same (GH-4340).
- `[MCP]` The `/mcp` proxy refuses a request body over 4 MiB, the backend's own limit, with a 413
  problem: a declared `Content-Length` before any of the body is read, a chunked body (best effort,
  the connection is closed) as soon as it passes the limit. It held a body of any size in memory
  first, and nuxt-security's request size limit answered 413 from 2 MB, with an h3 error. Both of
  its request checks (the XSS filter and the size limit) are off for `/mcp`, and a body that
  something has read before the proxy is answered 500, never forwarded empty (GH-4362).

## [0.58.0] - 2026-11-22

Paired with backend 0.195.0, which it needs: the search asks the `station-ids` route of 0.195.0 for a WMO
number, WIGOS identifier or ICAO code.

### Added

- `[Weather warnings]` DWD's official warnings in the app (GH-4295). On the map a chip "Warnings"
  over the map draws the outlines of the warnings in force or announced (`/map?warnings=1`), the
  level told by an edge as well as a colour (dotted, dashed, solid, a double line; the legend is in the
  layers panel), and lists them in the panel, each opening to DWD's own type, level, times,
  headline, description and instruction; a warning DWD gives by area name alone (the sea, a coast)
  has no polygon and is listed apart, never drawn. The station or place picked on the map and the
  Forecast show a banner of the warnings whose polygon contains the position, with the issue time
  (a polite status; the widget has none), in one line on a quiet day so that the chart does not
  move. Outside Germany they say plainly that no warnings source covers the place, and ask for
  nothing. A new question "Are there warnings here?" in Ask the weather quotes the
  warnings for the place in DWD's words, never rating them; its rules are marked as DWD's CAP
  profile or as wetterdienst's own in "How was this worked out?" and on `/methods`. The texts are
  DWD's, in your language where DWD writes in it (German, English, Spanish, French, Polish), else
  its German, which the page says. The warnings are asked for again every 5 minutes while a page
  that shows them is open.

- `[Ask the weather]` The summer question is now a season question with two labelled choices
  under it: the season (spring, summer, autumn, winter; the winter takes the December before it)
  and the reference period, every complete WMO 30-year normal from 1961-1990 on (1961-1990 to
  1991-2020 today, with 2001-2030 added by itself on 1 January 2031). The question opens on the
  season completed most recently that the station has enough data for (the summer until 30
  November, the autumn from 1 December) and on the newest normal with enough seasons. A season or
  normal the station has too little of is greyed out with the reason in its text, and a line under
  the choices says why; a link that names one gets the default and the line says so. The answer
  names the normal asked for and the seasons the station has of it (summers 1994-2020 now read
  "the summers from 1991 to 2020", count 27, where they read 1994 to 2020); a winter normal is
  written by its winters (1960/61 to 1989/90). The link carries `&season=winter&ref=1961-1990`;
  `?ask=summer` (summer, while it has enough data) and `/methods#summer` keep working (GH-3764).
- `[Ask the weather]` The wind question is now a day question with a choice of what to ask
  about: wind, sunshine, rain, heat and cold, or snow, as a labelled select beside the day. The
  question and verdict follow it ("How sunny was it on 26 December?" "Dull."), in all eleven
  languages, and a change of the measure asks the backend nothing. Each scale is named in "How was
  this worked out?" with its source or marked as wetterdienst's own (sun as the share of the
  possible sunshine, rain, the days DWD names, snow above 0 cm). A measure the station has no
  reading of for the day is greyed out with the reason. The question opens on the same date last
  year instead of the last 26 December; `?ask=wind&day=...` and `/methods#wind` keep working
  (GH-3764).

- `[Radar]` "Use my location", as on the map: the radar marks your position (a white disc with a
  navy edge, over the picture and the thunderstorm cells), centres on it and zooms to about 9, and a
  button hides and shows the marker. Marking and centring wait until the radar picture is in, so
  that a position outside the picture is told and the map stays where it was (the picture's corners
  hold no data). The position is asked only on a press, rounded to about 1 km in the browser, kept
  only with "Remember my position" (`wd-location`) and sent to no request: the radar is the same for
  everyone. The privacy policy lists the radar among the places and for the map tiles, and says so
  (GH-4287).
- `[Search]` The search (Ctrl/⌘ K) finds the app's own words, in your language and in English, with
  case and accents ignored: the entries of "How weather is measured", the sections and works of
  the methods, the glossary, the cards of About and Support, each setting (the units, plain-language
  labels, the tab bar) and the questions of Ask the weather, each at its page and anchor
  (`/measurement#wind`, `/glossary#temperature_air_mean_2m`, `/settings#settings-friendly-labels`),
  in groups of a few results with a last option that opens the page that has more. A position typed
  in (`52.52, 13.40`, `52°31'N 13°24'E`) is a place that opens the map at that point (GH-3790).
- `[Map]` `/map?lat=&lon=` without a station picks the station for that place as a click would and
  moves the map to the position, also where no station is within reach or the list fails, and the
  address keeps it; the Glossary starts its field with `?q=` (following it while open), filters by
  the rule of the search (every word, any order, accents ignored; the unit's symbol too) and goes
  to an entry by its name (`/glossary#wind_speed`) (GH-3790).
- `[Measurement]` Four more entries on the "How weather is measured" page: evaporation
  (`/measurement#evaporation`), soil moisture (`#soil-moisture`), present weather and the state of
  the ground (`#present-weather`) and clouds (`#clouds`), each with the sources it rests on (the
  WMO Guide, WMO-No. 8, Volume I, Chapters 10, 11, 14 and 15, and the providers' own files). They
  are written in German and English, like the first ones; the Glossary links the evaporation,
  soil moisture, weather and cloud parameters to them (GH-3787).
- `[Measurement]` Four more entries on the "How weather is measured" page: automatic weather
  stations (`/measurement#automatic-stations`), urban stations (`#urban-stations`), road weather
  stations (`#road-stations`) and how a value is formed, as a mean, a sum, a maximum or a minimum
  (`#from-measurement-to-value`). They rest on WMO-No. 8, Volume III, Chapters 1, 9 and 10 (a new
  volume on the page, in its 2024 edition), Volume V, Chapters 2 and 3, and DWD's own files and
  notices. The Glossary links `road_surface_condition`, `water_film_thickness` and
  `temperature_surface` to the road weather stations (GH-3787).
- `[Measurement]` The last three entries of the "How weather is measured" page: radar
  (`/measurement#radar`, with a link to the Radar tool), water level and discharge
  (`#water-level`, from WMO's Guide to Hydrological Practices, WMO-No. 168, Volume I, and the pages
  of WSV, the Environment Agency, Hub'Eau and IMGW) and data quality (`#data-quality`, in the new
  section "Reading the data": the flags of the sources and wetterdienst's plausibility checks).
  Radar rests on WMO-No. 8, Volume III, Chapter 7, and DWD's pages on its radar network, its
  composites with their forecast by displacement (the principle from RADVOR, its nowcasting system
  until February 2026) and RADOLAN. The Glossary links `stage_*`, `discharge_*` and `groundwater_level` to water
  level and discharge. The search index may be 55 kB gzipped for a language (it was 50), since the
  largest, Luxembourgish, is 50.7 kB with them (GH-3787).
- `[Search]` The search finds stations by name (from three letters) in the lists you choose in the
  settings, "Stations in the search": the forecast's points (DWD MOSMIX, the backend's best five
  for the name, names only) and NOAA GHCN daily on, DWD's measuring stations off until turned on
  (the server reads that list the first time anyone asks). A group for each, provider and network
  on every result; GHCN and DWD show three and a last option ("11 more on the map") that opens the
  map's panel search, which now starts on `?q=`. Umlauts match in either spelling there and in the
  map's panel, which finds WMO numbers too and says "first 20 of N". A WMO number, WIGOS id or ICAO
  code offers "Search all networks for …" on Enter, whatever the settings say (`/api/station-ids`),
  leading to the map or the Explorer. The server matches GHCN on the map's list (GH-3790).
- `[Search]` The search finds places by name (from three letters, 400 ms after the last key) in
  OpenStreetMap's data through Photon (photon.komoot.io), asked by the app's server so that your
  address never reaches komoot (`GET /_search/places`): a group "Places" after a typed position,
  each place leading to the map at its point, with the credit "© OpenStreetMap contributors
  (ODbL), via Photon". A text under three letters or like a position, whole or partial, is never
  sent. The server keeps answers for 24 h and asks Photon at most 3 times a second in all, 3 and then
  1 a second for a client, resting after a refusal; `NUXT_PLACES_SEARCH=off` switches it off. The
  privacy policy has a section on it (GH-3791, GH-3790).

### Changed

- `[Search]` The groups "Forecast for a station" and "Station on the map" are replaced by one group
  for each network (the forecast's points, DWD measurements, NOAA GHCN daily); a station leads to
  the map, where its forecast is one click away (GH-3790).
- `[Explorer]` The value details are split by station, always: a row for each station of each
  parameter, named by its name and id, and the unit of the parameter in a column. The sum is shown
  only for a parameter whose aggregation in the answer is `sum`, `count` or `occurrence` (rain,
  sunshine duration, days with an event) and is a dash for a temperature or a mean, which it used to
  add up, and for a window longer than the rows (`_last_6h` in hourly rows), whose windows overlap.
  Rows a query has rewritten get no unit and no sum. Interpolation and Summary stay one series.
  Stations restored from a shared link keep the link's order instead of being sorted by id. The
  fetch asks for `with_metadata` to read the units and aggregations; downloads are unchanged
  (GH-4296).

### Fixed

- `[Radar]` The About text no longer names RADVOR as the system behind the forecast, which DWD
  stopped operating at the end of February 2026. It says what DWD's radar products page says: a
  forecast for 2 hours, calculated by displacement, in all eleven languages; the source line and
  its link go to that page (GH-4309).
- `[Explorer]` The values table is a named region that takes the keyboard's focus, so that on a
  phone, where it is wider than the screen, the arrow keys scroll it (it was a scrolling area no
  key reached, WCAG 2.1.1). Nothing else of it changes (GH-4312).

## [0.57.0] - 2026-11-21

Paired with backend 0.194.0, which it needs: the Radar tool asks the radar routes of 0.194.0, and the
stripes' NOAA GHCN years and station list are made of the per-element lists of 0.194.0.

### Added

- `[Ask the weather]` Every answer says how it was worked out: under it, "How was this worked out?"
  opens the numbers used (station and its distance, period, how many years or days, thresholds),
  every rule with the work it comes from or the mark that it is wetterdienst's own choice, the
  data (provider, dataset, licence, a link that opens it in the Explorer), the terms (linked to
  "How weather is measured") and the limits. A new page in the Reference group, **Methods**
  (`/methods`), has the full method of each question step by step with its formula, sources and
  limits, and the list of the works cited (WMO-No. 8 Volume I, WMO-No. 1203, DWD's own pages);
  written in German and English, as "How weather is measured" is (GH-3764).
- `[Measurement]` Four more entries on the "How weather is measured" page: pressure and its
  reduction to sea level (`/measurement#pressure`), humidity and dew point (`#humidity`),
  radiation (`#radiation`) and visibility (`#visibility`), each with the sources it rests on (the
  WMO Guide, WMO-No. 8, Volume I, Chapters 3, 4, 7 and 9, and Volume V, Chapter 3, and the
  providers' own files). They are written in German and English, like the first ones; the Glossary
  links the pressure, humidity, dew point, radiation and visibility parameters to them
  (GH-3787).
- `[Radar]` A tool of its own, the sixth: DWD's precipitation radar over Germany on the map, a loop
  of the last two hours and DWD's forecast of the next two (marked observed or forecast in words
  and by an icon), with a player (play and pause, a step each way, a slider; the loop starts by
  itself unless the system asks for less motion), the time in your own zone, the legend in mm/h
  with numbers, a short text on what a radar measures and where it errs, and DWD's thunderstorm
  cells on top with their list (shown on the frames within 15 minutes of their scan, faded out on
  older frames and on the forecast). It needs backend 0.194.0 (GH-3788).
- `[Navigation]` The Radar takes History's place in the default tab bar of a phone: Forecast,
  Explorer, Stripes and the Radar, with History and the Map in the Menu's sheet. A bar you arranged
  yourself is kept, and the Radar is below its line (GH-3788).

### Changed

- `[Navigation]` With the Radar the header holds six tools, and to fit them in the longer languages
  the tools' tiles are left out of its tabs below 80 rem (the names stay), and the search's word and
  the support heart appear from 90 rem instead of 80 rem (GH-3788).
- `[Map]` The NOAA GHCN daily layer shows its 133,000 stations at every zoom, loaded once as the DWD
  layers' are, and no longer by the part of the map in view: there is no "zoom in" hint, choosing
  the layer does not zoom the map in, and the search and the list near the centre cover all of
  them. The app's server makes one compact list of them from the backend's answer
  (`/_ghcn/map-stations`: 2 MB gzipped, where the backend's list is 44 MB of JSON, kept for a day;
  a backend that is down is a failure with Retry, never an empty layer). The list carries each
  station's name, years and WMO number; its elevation and region are asked for when it is picked
  (GH-4267).
- `[Stripes]` The app makes the climate stripes itself and no longer asks the backend's stripes
  routes, which the backend drops later. Stations and annual values come from `/api/stations` and
  `/api/values`, the reference, anomalies and classes are calculated in the browser by the
  backend's rules, and NOAA's GHCN years are calculated from the daily values by the app's own
  server (`/_ghcn/*`, rate-limited, kept for twelve hours); its list of stations is made of the
  backend's lists of each element, so it needs backend 0.194.0 (GH-4258, GH-4270).
- `[Stripes]` A station with no record long enough for stripes is told in a sentence of the
  page's own (all eleven languages) and not as a failed fetch with the backend's English sentence
  (GH-4258).
- `[API]` The API page no longer lists the stripes' routes (GH-4258).
- `[Credit]` Wherever the app shows provider data it now says whose it is, as Ask the weather and the
  stripes did: the provider's credit line and its licence (a link to its terms), with what
  wetterdienst did to the data directly under it. New in the Explorer (table and chart; for an
  interpolation or a summary the note says the values were calculated), the forecast in every view,
  the map's forecast and stripes cards, the widget (compactly, inside the forecast above the
  unchanged "Powered by" footer; the frame needs about 55 px more, so the embed example now says
  `height="1050"`), the history and the stripes' table. The texts come from the API's provider list,
  none are written in the app. The Explorer's CSV file starts with up to three lines beginning `#`
  (credit, licence, note; fewer where the provider states none): skip the leading lines that start
  with `#`. Its JSON file has a `metadata` member (`provider` where the terms are known,
  `processing_note`) before `values`, which is unchanged (GH-4255).

### Fixed

- `[Stripes]` A link with a `kind` that is neither `temperature` nor `precipitation` opens the
  temperature, where the page failed with an error (GH-4258).

## [0.56.0] - 2026-11-20

Paired with backend 0.193.0. It needs backend 0.192.0 (the stripes' `provider` and `network`, for the GHCN
daily layer) and otherwise no more of the backend than 0.191.0 gave it; 0.193.0 adds nothing it reads.

### Added

- `[Measurement]` A "How weather is measured" page in the Reference group beside the Glossary
  (`/measurement`): one entry for air and soil temperature, wind, precipitation, sunshine
  duration, snow, climate normals, time, and observation, forecast and derived data, each with an
  anchor (`/measurement#wind`), a table of contents and the sources it rests on, the WMO Guide to
  Instruments and Methods of Observation (WMO-No. 8; Volumes I and II of 2024, Volume V of 2023)
  and the providers' own files. It is written in German and English; in another language an entry
  is shown in English (in German for Low German and Luxembourgish), with a note. The Glossary
  links each parameter it can to its entry, and an entry's link to its fields opens the Glossary
  on them (`/glossary?topic=wind`) (GH-3787).
- `[Map]` A NOAA GHCN daily layer, the third in the layers panel: stations from all over the world,
  loaded for the part of the map in view as it moves (debounced; a request the map has moved past
  is cancelled) and grouped like any large layer. Zoomed out so far that the view holds more than
  200 square degrees, it asks for none and says to zoom in; choosing the layer from such a view
  zooms the map in until it fits, on the place picked or the centre, and shows stations at once. A
  station's panel offers its own climate stripes and its daily values in the Explorer, and the
  nearest forecast; a place picked in another layer is kept when the layer is changed, wherever the
  map has been moved to. It needs backend 0.192.0 (GH-4078).
- `[Stripes]` The page takes a source, DWD's annual values or NOAA GHCN daily (`provider` and
  `network` in the link). The title of a GHCN station's stripes names its country, from its id.
  Where GHCN temperature stripes are shown, the page, the map's panel and the saved image say that
  they are built from the midrange of the daily maximum and minimum, not a 24-hour mean, and why
  (GH-4078).
- `[Home, Stripes]` One muted line under the credit line where the app shows a provider's data
  says what wetterdienst did to it: the data was reshaped into a uniform table and its units
  converted where they differ. It is written in the language of the page, in all eleven languages,
  and stands under the credit of the home page's answers and under the stripes (not where the
  source line is switched off). The stripes' saved images and the CSV of their table carry it
  after the source (GH-3799).

## [0.55.0] - 2026-11-19

Paired with backend 0.192.0. It needs no more of the backend than 0.191.0 gave it (the stripes' classes
and the stations' WMO numbers).

### Changed

- `[Map]` Stations are grouped by distance, not on a grid: a town's stations are one group at
  the town, where a grid square's corner used to spread them over several bubbles (Hamburg at
  zoom 7 had none). The radius is 60 px instead of 80, and every station is its own dot from zoom
  9 instead of 10. The station pickers' maps group with the same radius and separate at the same
  zoom. The groups still depend on the zoom only (GH-4241).

### Fixed

- `[Map]` The layers panel closes with one tap on its button. In Safari on a phone the first tap
  left it open (the panel closed as the focus moved, and the tap's click opened it again); the
  second closed it. A tap on the map still closes it without picking a station (GH-4242).

## [0.54.0] - 2026-11-19

Paired with backend 0.192.0. It needs no more of the backend than 0.191.0 gave it (the stripes' classes
and the stations' WMO numbers).

### Added

- `[Map]` A full-screen button with the zoom buttons, on every screen size: the browser's Fullscreen
  API where it has one (desktop, Android, iPad), the map covering the whole page, bars included,
  where it has none (iPhone Safari). Escape leaves; the view, layer and station picked are kept. A
  sheet under the map stands in for the panel, with "Show details" to leave full screen for it. The
  page's `Permissions-Policy` now allows `fullscreen` for itself (GH-4227).
- `[Forecast]` The forecast chart shows MOSMIX's thunderstorm probability: a thin panel under the
  precipitation (it goes with the Precipitation switch) draws each hour with a probability of 10 %
  or more as a bar, as high as the probability and in one of three shades (from 10, 30 and 60 %),
  so that colour is not the only cue. Hours under 10 %, which MOSMIX gives on calm days, are not
  drawn, and a forecast with none has no panel. Where the panel is drawn, the readout says the
  probability of every hour; a line under the chart says what the bars are, the table has a
  column for it and the chart's description names the likeliest hour. It is the hourly
  probability (`wwt`), which MOSMIX gives for every hour of the run; the 6, 12 and 24 hour ones
  are not used. The compact day cards are unchanged (GH-4090).

### Changed

- `[All]` On a phone (below 40 rem) a card that is a child of the page, a chart, a table and the map
  run edge to edge: no side margins, rounded corners or side hairlines, text keeps its 16 px gutter.
  The "About" row of a tool is a small ⓘ beside the page title, with the same text; Escape closes it.
  The map fills the window between the header and the tab bar. Tablets and desktop are unchanged
  (GH-4227).
- `[Stripes]` The table of the years is a fourth view, "Table", beside stripes, bars and bars with
  a scale (`variant=table` in the link), full width as the forecast's table is; the "Show as table"
  disclosure under the image is gone. In the table view the download is a CSV (with a UTF-8 mark for
  Excel, the unit in the header, the reference, credit and licence as `#` lines); the image views
  keep PNG, JPG and SVG, and print follows the view shown. The line under the chart is short, what
  this station's colours are measured against ("Relative to the mean of 1971–2000 (spread from
  1901–2000)", or the whole record for the number that has too few years); the method is in the
  About text, with what the table's class and anomaly are; the whole sentence is in the CSV. The
  widget's and the forecast's tables print whole too (GH-4233).
- `[Navigation]` On a phone (below 40 rem) the top bar and the tab bar slide away while you scroll
  down and come back when you scroll up or reach the top, so a page has the whole screen; a small
  scroll does nothing, a focus in either bar brings both back, and with reduced motion they appear
  and disappear without animation. They stay while the search, the Menu or a popover is open and on
  the map. The top bar is 44 px, not 64: a smaller logo and name, and the search and settings as
  44 px icon buttons. The search opens as a bar over the top bar. Wider screens are unchanged
  (GH-4226).
- `[Map]` The legend (what a filled and a hollow dot and a numbered disc are) is in the layers panel,
  under the grouping switch, no longer a box at the map's foot; the map's description says it too for
  a screen reader (GH-4227).
- `[Forecast, Map, Widget]` The forecast's day cards (the compact view, the map panel's rows, the
  widget's narrow frame) draw Yr's weather symbols, as the chart does, in the light or dark set of
  the page, not Phosphor line icons. Their strength is that of the day's wettest hour, as the
  chart's hours are (the rate of the block for a late day of 6, 12 or 24 hour totals), not of its
  total. Yr has no symbol for wind, a dust or sand storm or a funnel cloud: the card draws the sky
  of the day with a small wind or tornado badge. The CC BY 4.0 credit is under the cards wherever
  the chart is not (GH-4193).
- `[Map]` The layer switch and the grouping control, two rows over the map, are one round layers
  button in the map's top right corner. It opens a small panel with the layers, the resolution and
  dataset of the measurements, and a "Group stations" switch (disabled and on above 10,000
  stations, with its note). Escape or a press outside closes it. Grouping is on or off, on by
  default: the fine step is gone and the coarse one (radius 80, groups to zoom 9) is the one
  grouping, so the zoom a click on a group goes to is 10 at most, not 8. The station pickers of
  the Explorer, History, Forecast and Stripes, whose maps split their groups at the same zoom,
  keep them to zoom 9 now, not 7 (GH-4209).

### Fixed

- `[Forecast]` The wind barbs of the chart stand on the side of the station's hemisphere, as on a
  weather map: for a wind from the west north of the equator they are above the shaft (they were
  below it), south of the equator below it. A station without a position has the northern side
  (GH-4063).
- `[SEO]` The HTML the server sends for a page is in the language the page then shows: its
  `<html lang>`, title, description, `og:` tags and `<noscript>` text follow the visitor's
  language cookie, else the first language of the browser's `Accept-Language` that the app has
  (any of its 11, no longer only German and English), else German, as the app picks it at
  startup. A request with no `Accept-Language` at all, which a crawler sends and a browser never
  does, gets English, the language of the page a crawler renders. Before, a request in French or
  with a cookie for it got German, and the page then showed another language than the HTML under
  the same URL (GH-4106).
- `[Forecast]` Under the fraction unit `0–1`, the cloud and snow-chance panels' middle tick is
  written 0.5 and no longer as 1, which read as the top of the axis; `%` and oktas are unchanged
  (GH-4197).
- `[Widget]` Docs: the embedded widget's chart is 674 px high, 744 px with the thunderstorm panel,
  not 540 px, and the frame needs about 850 to 950 px, so the example iframe is 1000 px high where
  it was 700 and had a scroll bar; the day cards of a frame 40 rem wide or less are about 350 px
  (GH-4197).
- `[Forecast, Map, Widget]` A day's icon takes its sky from the day's mean cloud cover (cloudy
  from 70 %, partly cloudy from 30 %, as the chart's hours do), no longer from MOSMIX's weather
  codes 0 to 3. DWD defines those as how the clouds change (none, dissolving, unchanged, forming),
  not how much sky is covered, so a day with code 3 at 62 to 74 % (the day as a whole at 56 to
  74 %) showed a plain cloud over a chart of partly cloudy hours. On any day whose codes name no
  weather, 0.5 mm of rain or more now decides rain, sleet or snow; an hour or a day with no cloud
  cover is partly cloudy (GH-4190).
- `[Map]` A click on a group of stations centres the map on the group. It centred on the middle of
  the stations' box, which is far from the disc where they are not spread evenly (a town with
  outliers to one side); it now centres on the disc, with the box grown round it so that all of the
  stations are in view (GH-4209).
- `[Map]` The OpenStreetMap credit is at the very bottom of the map, under the zoom buttons, not
  above them (GH-4209).
- `[Forecast]` Under the pressure unit kPa, the pressure panel's ticks are written with a decimal:
  the middle tick of 100.9 to 101.9 reads 101.5, no longer 102, and the two ticks of a narrower
  axis (a step of 0.3) no longer both read 101. hPa and Pa are unchanged, whole numbers (GH-4212).

## [0.53.0] - 2026-11-17

Paired with backend 0.191.0, which it needs for the stripes' classes and the stations' WMO numbers.

### Added

- `[Map]` The stations of the map are grouped at the outer zooms: stations that lie close together
  are one disc with their number, which a click or tap zooms in on; a station that is alone stays a
  dot, and the one picked stays in view above its group. A switch over the map sets how much is
  grouped (None, Fine, Coarse: the radius of a group and the zoom from which every station is its
  own dot; Fine by default); a layer of more than 10,000 stations is always grouped, cannot be set
  to None, and says so. The groups are drawn on the map's canvas, so they are no stops of the
  keyboard: the map's keys and buttons zoom in on them. On the measurements a place is one group
  of the stations that report and those that have stopped, a ring filled for the share that
  reports. The station pickers split their groups at the same zoom (GH-4079).
- `[Map]` A change of layer keeps the station picked where it has a WMO number and one station of
  the other layer has the same: that station is picked (the forecast point and the measuring
  station of one place, which are up to some kilometres apart and number their stations
  differently), the panel says it is the same station and why, and its other cards take the same
  station of their kind instead of the nearest; between DWD's observations the station's id comes
  first. A number that a station that has stopped keeps is not taken for the station that reports.
  Where either has no number, or the number is on several stations, the station is picked again by
  the place as before. Needs a backend that answers `wmo_id` for the stations (GH-4077).
- `[Stripes]` The climate stripes can be drawn as bars, and as bars with a scale, with a switch
  above the chart (kept in the link as `variant`). A bar is the year's anomaly from the mean the
  colours are centred on (1971–2000, or the station's whole record), up for warm or wet, in the
  colour of its class; with a scale it has a y axis in the unit, round years along the x axis and a
  line saying what the bars are relative to. Window, title, availability line, source, camera,
  downloads and print follow the variant shown (GH-4156).

### Changed

- `[Stripes]` The stripes' colours follow Ed Hawkins' method, as the backend classes them: 16
  discrete colours from the mean of 1971–2000 in steps of 0.325 standard deviations of 1901–2000, no
  longer a point between the coolest and the warmest year shown, so a year keeps its colour whatever
  years the form asks for. A line under the chart says what the colours are relative to (the
  station's whole record where it has too few years in a period); the table has an anomaly column;
  the readout and the map panel's band follow. Needs the backend that answers `reference` (GH-4157).

### Removed

- `[Stripes]` The two options that drew a time series line and a trend line over the stripes and
  the bars are gone, with their settings and the `show_timeseries` and `show_trendline` link
  parameters (old links and stored settings still load; the lines are not drawn, and the readout no
  longer has a trend row). As in Ed Hawkins' design: "All other superfluous information is removed
  so that the changes in temperature are seen simply and undeniably" (Climate Lab Book, 2018). The
  image of the backend already had none (GH-4170).

### Fixed

- `[Forecast, Map, Home]` The late days of a forecast no longer look dry. MOSMIX's hourly rain
  amount is 0.0 from about +100 h at most lowland stations, while its 6, 12 and 24 h totals still
  carry rain, so days 6 to 10 showed none where DWD's own total has 1 to 2 mm. Each 24 h window
  now takes the finest series that adds up to DWD's total (hourly, then 6 or 12 h, never finer
  again), drawn as blocks with a label where they change. A day's rain is its share of each block
  (`≈`; `≥` where hours have no total), a day of 0.5 mm or more from the totals gets a rain icon,
  "Will it rain tomorrow?" uses the same rain, and a day is partial only under 20 hours. (GH-4175)
- `[Explorer, Forecast]` A chart's line breaks where rows are missing, not only where a row has an
  empty value: a step of more than 1.5 times the usual one there (the resolution's interval, a
  calendar month or year, or the series' own cadence, also by time of day for readings at fixed
  hours; an irregular series is left whole) draws nothing across the gap. Before, the default
  settings (no row for a missing value) joined the points on either side of hours or days with no
  data. The forecast breaks at a fixed step of more than 3 h. The readout, the table and the
  downloads are unchanged (GH-4100).
- `[Forecast, Stripes]` A single selected station is named once by the station picker: the search
  shows it, and the "Selected station" chip block under it is gone. On the map, which has no search,
  one line names it, and a screen reader gets the station as the search's description. A single
  station is replaced by another pick, no longer cleared by its chip. Several stations (Explorer,
  History) keep their chips (GH-4151).
- `[Stripes]` The gold data-availability line spans exactly the stripes that have a value: each run
  of years from the left edge of its first stripe to the right edge of its last, and a year between
  two gaps gets a bar as wide as its stripe. It stopped half a stripe short at each end of a run
  and was missing under a lone year, in the chart, the camera and the downloaded images
  (GH-4153).

## [0.52.0] - 2026-11-16

### Fixed

- `[Explorer, Stripes, Forecast]` A chart's toolbar button that becomes unavailable while it has the
  keyboard focus (Space on Reset zoom, Enter on Zoom in at its limit, Earlier or Later at an edge)
  keeps the focus instead of dropping it to the top of the page. It is `aria-disabled`, looks as
  before, and does nothing when pressed (GH-4101).
- `[Forecast]` The chart's axis titles stand next to the tick labels of their own panel, and the
  labels are measured by the ticks they draw and by the width of each character, so the plot
  gets 12 px more width (240 px instead of 228 on a 390 px phone, in German). The bottom label of
  an axis that lies closer to the first tick than a line of labels is high is left out, so the
  pressure's 1.008 is no longer drawn over its 1.010 (GH-4132).
- `[Forecast]` The panels and the horizon stay at the top of the toolbar, beside the view
  switcher, in every view, and on a phone the pan and zoom buttons come last, so nothing above
  them moves. In the compact view the day cards are one height with the weekday, icon, date,
  temperatures and rain level across the strip; a dry day keeps the rain line's room (GH-4138).
- `[Stripes]` The climate stripes keep their shape on every screen: their height follows their
  width at 16:9 (kept between 160 and 480 px), with the title, years and availability line
  on top, so a phone no longer gets a tall narrow block and a wide screen no flat band. The
  camera's image has the same ratio, and the menu's image the chart's size on the page (GH-4133).

## [0.51.1] - 2026-11-16

### Changed

- `[Forecast, Map]` The forecast's compact view and the map panel's day list show every day the
  forecast has (10 for MOSMIX-L), not the first 7. The strip of cards scrolls sideways, and the
  keyboard can scroll it: it is a region named after the station that takes the focus (GH-4127).

### Fixed

- `[Forecast]` The view switcher (chart, compact, table) keeps its place at the top of the toolbar
  when the view changes, so it can be clicked again and again without moving the pointer. The
  chart's pan and zoom buttons moved to a row of their own under it (GH-4124).

## [0.51.0] - 2026-11-15

### Added

- `[Forecast]` For the stations of DWD's snow forecast MOSMIX-SNOW (15 in the Bavarian Alps today, Zugspitzplatt
  among them), the chart has a snow panel with its own switch: the new snow of each 3 hours as bars,
  the snow depth as a line, and the chance of more than 10 cm of new snow within 24 hours, with the
  source named under the chart and the values in the readout and the table. Every other station
  looks as before. From May to October DWD publishes no snow forecast, and then no station has the
  panel (and none says why). Needs a backend with the dataset `hourly/snow`. (GH-4091)
- `[Server]` With `NUXT_GOOGLE_SITE_VERIFICATION` set to the name Google Search Console gives
  (`google54ae9a07758f51bd`), the server answers `/<name>.html` with the line Google looks for, to
  verify the site by its HTML file. Empty by default, nothing changes; a value that is no such name
  is ignored with a warning at start. See docs/usage/app.md (GH-4108).
- `[Server]` Each provider's page (`/providers/dwd`, ...) has a title, description, canonical link
  and `og:*` tags of its own (German and English in the server's head, every language of the app
  once the script has run), and is in `sitemap.xml`; before, a crawler saw the home page's head on
  all 22 and none in the sitemap. The list comes from the backend's `/api/providers`, kept for an
  hour: a provider the backend gains is in within the hour or at the next restart, and an id it does
  not have is as before. If the backend is down, the list read last is used; only a server that has
  read none since it started writes the generic head and lists the fixed pages. The `<noscript>`
  text of these pages names the provider (GH-4119).

### Changed

- `[Explorer]` The Explorer's chart is drawn with Apache ECharts instead of Plotly, which the
  Explorer route no longer loads (159 KB less JavaScript, gzip). Its toolbar (earlier, later, zoom
  out, zoom in, reset, camera) sits above the chart, and the legend turns a series off and on, also
  from the keyboard (one series at a time: Plotly's double-click to isolate one is gone). The arrow
  keys step through the values, `+`, `-` and `0` zoom, and the values at a moment are in a box that
  the pointer can move onto and that Escape closes. The y axis follows the zoom, a missing value
  breaks the line, and ten years of hourly values draw in about 60 % of the time with every peak
  kept. Saved images keep their size and names; on the light page green, amber, cyan, lime and
  orange are a step darker, so every line reads on white (GH-4096).

## [0.50.0] - 2026-11-14

### Changed

- `[Forecast, Widget]` The forecast chart is drawn with Apache ECharts instead of Plotly, which the
  forecast routes no longer load (160 KB less JavaScript, gzip). Every panel has a fixed height
  and every hour a fixed width, so on a phone the chart scrolls sideways with its axes in view and
  a rotation changes how much is seen, not its shape. All panels zoom together (a dragged box, a
  pinch, the new buttons, `+`, `-` and `0`), the arrow keys step through the hours, and the values
  of an hour are a readout the pointer can move onto and Escape closes. The weather symbols are
  Yr's (CC BY 4.0, credited under the chart). The wind arrows above the wind panel are gone; the
  barbs show the direction. (GH-4059)
- `[Climate stripes]` The stripes are drawn with Apache ECharts instead of Plotly, which this page
  no longer loads (161 KB less JavaScript, gzip). They look the same, and the image saved from the
  menu or the camera has the size and the file name it had. The chart's buttons are a toolbar above
  it (zoom, move, reset, camera); a box dragged with a mouse, a pinch and Ctrl with the wheel zoom,
  and a double click resets. The arrow keys step through the years, Page Up and Page Down by ten,
  and `+`, `-` and `0` zoom; a year's value is a readout the pointer can move onto and Escape
  closes. Zoomed, the years at the ends are those of the stripes in view. (GH-4068)

### Fixed

- `[Forecast, Widget]` The precipitation bars of the forecast chart are drawn over the hour they
  cover, not centred on the hour that ends it, which put each half an hour late against the hour
  labels. The plots that carry bars also no longer start up to 5 px off the other plots' hours (the
  day bands, the midnight lines and the line of now moved with them), so the same hour is at the
  same place in every plot. The values in the readout and the table are unchanged. (GH-4091)
- `[All pages]` On iPhone, while the search, the place dialog of "Ask the weather" or the menu sheet
  is open, the page behind is held fixed where it stood (it aims for no bounce and no
  pull-to-refresh) and gets its scroll position back when the dialog closes; a back swipe with the
  search open closes it and leaves each page at its own position. The search and the place dialog
  fit the part of the screen the keyboard leaves, so the field is not panned away and the list's
  last entry stays above the keyboard (GH-3761)

## [0.49.0] - 2026-11-13

### Fixed

- `[Forecast, Explorer, Climate stripes, History, Map, Home]` "Use my location" no longer uses a
  stored position once the browser reports the location permission as blocked (denied): a press,
  and the load of the home page with a station that the position made, delete the position and
  that station and say so; the home page asks nothing about the station until it is checked. A
  query that never answers counts as "cannot tell" after 1.5 s. A station stored without its
  position is deleted too. Forgetting the position in one tab reaches the other open tabs, also
  those with no control open or restored from the browser's cache, and a press no longer uses a
  position forgotten elsewhere or leaves the button busy. The privacy policy (en, de) says so
  (GH-4014)
- `[All pages]` On iPhone, a drag in an open dialog (the search, the place dialog of "Ask the
  weather", the menu sheet) no longer scrolls the page behind it when the list is at its top or its
  end, such as the search's list right after it opens. A list still scrolls inside, and a pinch or
  a pan of a zoomed-in page is left alone (GH-3761)
- `[All pages]` On iPhone the page now fills the whole screen: the tab bar reaches the bottom edge
  (before, a strip of the page showed through under it, above Safari's address bar), and the
  header, the tab bar, the page's margins, the footer, the notifications and the menu sheet keep
  clear of a notch, the status bar and the home indicator (GH-3761)

## [0.48.0] - 2026-11-13

### Changed

- `[Forecast, Explorer, Climate stripes, History, Map, Home]` "Use my location" shows only its
  button at first. After a press, with a position found, the box "Remember my position in this
  browser" and its note appear under it; once a position is stored, a compact "Stored" control
  beside the button replaces them, and opens the position and "Forget my position". On the map the
  option is also on the station card that a press picked. Nothing new is kept in the browser, and
  the note's text is unchanged; the privacy policy (en, de) says where the box and "Forget my
  position" are now, and no longer offers to untick the box (GH-4011)
- `[Translations]` French calls the app's settings "Réglages" (it was "Paramètres", the word for the
  measured parameters on the same pages), and Dutch calls the legal notice "Juridische informatie"
  instead of "Colofon" (GH-2610)

### Fixed

- `[Explorer, History, Translations]` When the backend cannot be reached or answers a 5xx, the
  provider selection says so ("The backend could not be reached, so the providers cannot be
  listed.") with a Retry button, in all languages, instead of "The configured provider is not
  available from this backend", which blamed a provider that may well exist. That text stays for an
  answer that arrived without the provider. While the backend is down the page keeps the selection
  of its link (and the address it is in); Retry asks again and, once the backend answers, restores
  that selection (GH-4042)
- `[History]` The banner "The configured provider is not available from this backend",
  which also shows when the backend cannot be reached, no longer runs 8 px past the window at
  320 px (all languages): it stands within the same edges as the fields below it at every width
  (GH-4037)
- `[Translations, Explorer]` In Luxembourgish, the Explorer's number fields (threshold, distances,
  number of stations) no longer use the system's language in Chrome, which has no data for it: a
  typed "1,5" was read as 15 and numbers were written "1,234.5". They take German's separators,
  "1,5" and "1.234,5" (GH-4037)
- `[Translations, Forecast, Map, Explorer, Home, Glossary, Providers]` Luxembourgish no longer
  falls back to the system's language in Chrome, which has no data for it: the sorting of the
  providers, glossary and answers, the numbers of the date range and the map, and the percentages
  and distances are written with German's order and separators. The Meteogram's time axis writes
  the hour the way the language does (Danish "04.00", where it was "04:00"), and a station whose
  time zone the browser does not know is drawn in UTC instead of with invalid dates (GH-4007)
- `[Forecast, Explorer, Climate stripes, History, Map, Home]` After "Forget my position", ticking
  "Remember my position in this browser" again showed the box ticked while nothing was stored, and
  "Forget my position" did not come back. The box is now offered only while a position is in hand,
  so ticking it always stores that position, and "Forget" puts the focus back on the button
  (GH-4010)
- `[Forecast, Explorer, Climate stripes, History, Map, Home]` "Use my location": where the browser
  refuses to keep the position (blocked site data, a full quota), the "Stored" control no longer
  shows; an alert, announced each time, says the position is used for this visit only, and the box
  stays. "Forget my position" now also drops a position request and a nearest-station lookup that
  are still on their way, so a late answer no longer brings the position or the place back
  (Part of GH-4014)
- `[Forecast]` The run picker writes a run's date and time as the page's language does
  ("15.10.2026, 04:00 UTC", "15/10/2026, 04:00 UTC"), where it was the German order in every
  language (GH-2610)
- `[Translations]` French sets its no-break space before the colon that follows a label, in the
  chart hover texts, the Explorer, the data viewer, the interpolation panel, the history page, the
  climate stripes and the legal page; the station map's screen-reader description says "map" in
  the page's language, not in English (GH-2610)
- `[Translations]` Review of the strings added since the second pass and of the glossary labels:
  typos, wrong prepositions and cases, texts that dropped what English says, and words spelt two
  ways in one catalog are corrected in French ("De 1950 à 2020" for the stripes' range), Italian,
  Spanish, Polish, Czech, Danish, German, Luxembourgish and Low German; what needs a native
  speaker is listed in `app/i18n/TERMS.md` (GH-2610)

## [0.47.0] - 2026-11-11

### Added

- `[Forecast, Explorer, Climate stripes, History, Map, Home]` "Use my location" in the four station
  pickers, the map's panel and Ask the weather: on a press only, never on load, it takes your
  position, rounds it to about 1 km and picks the nearest station with its distance (the `stations`
  request ranked by it; the stripes use the list at hand). The map centres on and marks the
  position; "here" in the questions becomes that station. The position stays in the page's memory,
  and in this browser (`wd-location`) only if you tick "Remember my position in this browser". A
  refusal, also one the browser already holds, says how to allow it in a live region; the search
  stays the way in. The page's `Permissions-Policy` now allows geolocation for itself (the
  module's default blocked it) (GH-3651)

### Changed

- `[Providers, Explorer, History, API]` The page of a provider lists the resolutions and datasets
  of a network when its "Show resolutions and datasets" button is opened, asking the backend for
  that network alone (its list of providers no longer carries them). The Explorer and History read
  the providers and networks from that list, and the API page names `providers` beside `coverage`.
  The question "Where can I download hourly temperatures?" asks for the coverage of the
  measurement networks four at a time, once for the visit, not again for each place tried. The
  button of each network names it for a screen reader. Needs the backend of the same release
  (GH-3996)
- `[Climate stripes, Map]` The numbers of the stripes follow the unit settings: the page and the map's
  panel ask for the unit the Settings page chooses for temperature or precipitation, and the sentence,
  the table and now the hover texts say the unit the answer names (`°F`, `K`, `l/m²`); the colours
  are relative and do not change with it. Needs a backend that takes `unit_targets` on
  `/api/stripes/values`; an older one refuses it with a 422 (GH-3980)
- `[Forecast, Widget, Map, Home]` The forecast, its widget, the forecast in the map's panel and the
  questions of the home page follow the unit settings, where they asked in fixed units: they ask for
  the units the Settings page chooses (and for the values as the source has them if conversion is
  off) and write the unit the answer reports for each parameter (`with_metadata`) in the axes, hover
  texts, tables, day rows and sentences, in all eleven languages. Rain or snow, the weather of a
  day, the wind barbs and the verdicts of the questions are judged in millimetres, degrees Celsius
  and metres per second, so they are the same in every unit; the temperature panel marks the
  freezing point in °F and K, and the maximum gust is no longer also given in km/h. A change of a
  unit it shows fetches the forecast again. The widget takes the units from the settings of the
  browser it runs in (the server's on a first visit), not from its address (GH-3980)
- `[Explorer/History/Stripes/Meteogram]` The four tools pick a station the same way: a toggle
  "List | Map" (the search field, or the map in the same place, with "Center on selected stations"
  next to its zoom buttons) and the picked stations as chips under it in both modes; a station
  picked in one shows in the other. Each tool remembers its mode in this browser
  (`wd-station-picker`, named in the privacy policy), the chips are buttons that remove a station by
  keyboard too, and a map marker that Tab reaches is scrolled into the window (GH-3877)
- `[Explorer, Forecast, Climate stripes, History, Map]` On a wide window the "About" panel of a tool
  opens under its button, right-aligned and at the width of text, so that the two read as one
  control (it opened at the left edge, up to 750 px from the button at 2,450 px). On a phone it is
  still the full width under the title (GH-3872)
- `[Forecast, Explorer, Climate stripes, Station history]` Before there is a result, all four tools
  show the same placeholder: a dashed frame with the tool's own mark and one sentence that names
  both ways in, searching for a station or picking one on the map, and no longer says "above".
  Climate stripes and Station history show their result card only once there is something in it;
  a Station history query that finds nothing says "No history was found for the selected stations."
  The setup cards are titled by what they hold: "Data" (was "Select parameters"), "Station" (was
  "Data source") on Forecast and History, "Station and period" on Climate stripes and "Place and
  period" on Explorer, in all eleven languages (GH-3850)
- `[Explorer, Settings]` The Explorer's own "General settings" (readable names, convert to SI, unit
  targets) are gone: its requests send the plain-language labels, the conversion and the units of
  the Settings page, which were stored there and used by nothing, so a change there reaches the next
  request. The Explorer shows them in one line with a link to the page. A first visit starts the
  settings from the server's (`GET /api/settings`, tried again at the next load if it failed), kept
  from then on; Reset goes back to them. The defaults for power per area (W/m²), conductivity
  (µS/cm), fraction (percent) and energy per area (MJ/m²) are the backend's: a stored W/cm², S/m,
  decimal or J/cm² is read as the default. A link copied now carries no names or units (the
  recipient's settings apply); one of an earlier version keeps its choice only where it differs from
  the recipient's, until "Use my app settings" (GH-3878)
- `[App]` Nuxt UI's own texts (the table pager's "First page", "Last page" and so on, the label of
  the notifications, the number fields' description for a screen reader) are in the language of
  the page in all eleven languages (they were English in all but German; Hamburg German uses the
  German ones, Luxembourgish its own) (GH-3955)
- `[Forecast, Explorer, Climate stripes]` The charts are at most 820 px wide and centred in their
  column (the Explorer's faceted ones 760 px, the widget's not capped). The Forecast's tick labels
  (were 9 px, 7 px in the compact view), axis titles (9 px) and day names (10 px, 8 px) and the
  stripes' "Data availability" (11 px) are 12 px (the day names 10 px where days are narrow, the
  titles 10 px in the compact view; a long title is broken in two lines, and the time labels are
  spaced out on a phone), so that they print legibly: on A4 with 1 in margins the smallest text of
  each chart is 6.2 pt (from a 1100 px window it was 5.2 pt for the Explorer, 4.8 pt for the
  stripes and 3.9 pt for the Forecast) (GH-3558)
- `[App]` The weather of the forecast's day cards and of the map panel's day rows is drawn as an
  icon in the app's icon set (sun, cloud, rain, snow, fog, wind, thunderstorm, and so on), in the
  text colour of the card, where an emoji of the system's font was drawn, which looked different on
  every system. The words a screen reader reads are the same (GH-3527)
- `[Glossary]` The labels of the means of DWD POI and NWS follow the renamed parameters, in all
  eleven languages: `radiation_sky_short_wave_direct_perpendicular_intensity_mean` replaces
  `radiation_sky_short_wave_direct_perpendicular_intensity`, `visibility_mean_last_10min` is new,
  and the plain `radiation_global_intensity` and `radiation_sky_short_wave_diffuse_intensity` are
  gone (GH-3134). Needs the backend that serves the new names: release the backend first. The Low
  German and Luxembourgish labels are not reviewed by a native speaker
- `[App]` Nuxt UI is 4.12.0 (Reka UI 2.11.0). The station picker's list is announced by a screen
  reader as a list of options, with the search field outside it, where it held a non-option child;
  the error toasts no longer leave two hidden but focusable proxies in the page. The buttons of
  the table's pager are labelled in German ("Letzte Seite") and English ("Last page") as the page
  is, where they were English in every language; the other languages follow in GH-3955 (GH-3950)

### Fixed

- `[Map]` On the measuring layer the stations that have stopped are drawn as hollow dots, with a
  legend, and when the station picked is not the nearest the panel says why (the nearest that
  still reports, and the closer one that has stopped, with its distance and last year) and offers
  the closer one; it also says whether the place is a click, the centre of the map or a station's
  position, and the screen-reader announcement carries the reason (GH-3875)
- `[Layout]` At 320 px the Italian and French stripes and history pages, and the Spanish settings
  page, no longer scroll sideways: the "About" and "Reset to defaults" buttons wrap their label,
  and the unit selects of the settings fill the card, in every language, with the full unit name
  shown in the field and in its list. The theme buttons share the row and show no icon below 384 px
  (GH-3845, GH-3858)
- `[Explorer]` At 320 px the page no longer scrolls sideways once parameters and a station are
  chosen: the start and end dates stack, the columns, copy and download controls wrap, below 640 px
  the pager keeps the current page between the first and the last and wraps, and the mode and
  lead-time buttons stack where their row does not fit the card (also beside the result on a wide
  window), in every language (GH-3985)
- `[Explorer, Settings menu]` The Explorer's mode (Station, Interpolation, Summary), forecast-run
  and source buttons, the shape and skip-criterion buttons of its settings, and the theme buttons
  of the settings menu in the header tell a screen reader which one is chosen (pressed), each in a
  group with a name, where the chosen one was shown by the fill alone (GH-3989)
- `[Home]` The bar charts of the answers (summers, hours, days) write their lowest value beside
  the lowest bar and not beside the year labels, and a 0 at the line the bars hang from. The labels
  under the bars are by year (1970, 1980, 1990, not every n-th bar of a series with gaps), the one
  asked about is always written and none touches another, on a phone included (GH-3893)
- `[Settings]` The theme buttons (System, Light, Dark) tell a screen reader which one is chosen
  (pressed), in a group named "Appearance", where the chosen theme was shown by the fill alone
  (GH-3969)
- `[Climate stripes]` In a narrow window (a phone) the stripes' title is broken into lines (a long
  station name after its hyphens) instead of being cut off at the edges, and the source line is on a
  row of its own below the years instead of over them (GH-3961)
- `[All pages]` An answer of the API that is a web page (a `NUXT_API_BASE` that points at another
  site, a proxy's error page) or JSON without the list the page reads is a failure shown in the
  page's error card, where it read as no data ("no stations" on the map, an empty table or
  forecast). The app's own `/api` proxy answers such a page with a 502 problem (GH-3841)
- `[Print]` Printed with Chrome's default, without "Background graphics", the pages keep their
  icons, the white labels of solid buttons, selected chips and map layers, the tool tiles and the
  on/off state of the settings' switches, which came out blank or white on white. The start page's
  navy band is white with an outline and black text on paper (GH-3960)
- `[Print]` A page printed from the dark theme comes out as the light page: text in the pale greys
  and blue of the night on white paper (the muted text, links and buttons, the tiles of the start
  page and the glossary) is dark now, as in light mode (GH-3558)
- `[Forecast]` A panel toggle of the Meteogram that is on draws the filled icon and one that is off
  the outline, so the state does not rest on colour alone, and each toggle has an accessible name,
  not only a tooltip (GH-3951)
- `[All pages]` The icons and spinners in the primary colour (page headings, loading spinners,
  hints) are the logo's blue (shade 600, 4.9:1 on white) by day, where they were the lighter shade
  500 (3.5:1); at night they are unchanged (GH-3952)
- `[Forecast]` The day cards and the day rows of the map's panel start at today: a stub of
  yesterday, with the minimum and maximum of its last hours, is no longer listed above it. A last
  day is marked "partial" with the hours it has where a run ends within the days shown (a run of
  240 hours runs past the seven rows, and then none is marked), so that its minimum and maximum are
  not read as a whole day's. A page that stays open moves its Today on at the station's midnight,
  and a forecast with no day from today on says there is no data (GH-3840)
- `[Forecast]` Picking another station while a run is selected asks for the values once, not
  twice, and the answer of an earlier request no longer replaces that of a later pick: the chart
  and the run list show what was picked last. A link to `/meteogram` without a station, such as
  the tab bar's, ends a station lookup of the header's search that is still under way (GH-3732)
- `[Navigation]` On a phone, the dialogs (the search, the place dialog of "Ask the weather", the
  Menu's sheet) hold the page behind them themselves: a finger dragged on the backdrop, on a part
  of the dialog that does not scroll, or on past the end of its list does not move the page, where
  that rested on the body's `overflow: hidden` alone. Pinch zoom stays (GH-3761)
- `[Explorer]` The window offered for a refused date range that reaches past today ends today at
  the latest: "Show only the newest data (...)" no longer fills in dates that have no readings yet
  and answers empty. The rows it names are those of the part up to today, and where that part fits
  the limit by itself it is the window. A range with no readings up to today says so.
  Forecasts are unchanged: their range is not ended at today (GH-3740)

- `[Forecast]` The icons of the Meteogram's panel toggles and of its summary line (wind, cloud
  cover and pressure were 2.4:1, 2.6:1 and 2.0:1 on white, and the pressure toggle that is on 2.7:1)
  take the label colours of the charts: 4.6:1 or more on the toolbar, light and dark, and 3.9:1 at
  the least on a toggle that is on. A toggle tells a screen reader whether it is on
  (`aria-pressed`). The edge of the card of today is blue-600 by day (blue-400 before, 2.6:1) and
  blue-400 at night (blue-800 before, 1.8:1; now 6.0:1) (GH-3642)
- `[Explorer]` The warning icon beside a parameter that is not selected is red-600 by day and
  red-400 at night, where it was red-500 (3.8:1) (GH-3642)
- `[History]` The error text is red-400 at night, where it was red-600 (3.3:1) (GH-3642)
- `[Widget]` The widget page has a main landmark around its content, where it had none: a screen
  reader can jump to it, and Lighthouse's accessibility score of the page is 100, not 98
  (GH-2559)
- `[Navigation]` The Menu's sheet on a phone and the tabs of the header from 64 rem follow the order
  you chose in the settings, where both kept the fixed order of the tools. The sheet lists the four
  tools of the bar first, each with a short line in the bar's blue, then the tools that are only in
  the Menu with a shorter, fainter one, and says "in the bar" or "only in the Menu" to a screen
  reader; the chooser's dashed line has the bar's blue. The settings card is titled "Arrange tools"
  at every width, and from 64 rem it is one list in the order of the header, with no preview of a bar
  and no Menu. The start page, the footer and the search keep the fixed order. All eleven locales; all
  but `en` and `de` not read by a native speaker (GH-3934, GH-3936)
- `[Glossary]` The soil temperatures of a surface cover are labelled "Maximum soil temperature, bare
  ground (5 cm)", "..., grass", "..., sod" and so on, in all eleven languages, where they said
  "under bare ground" (de "unter unbewachsenem Boden") (GH-3614)
- `[Glossary]` The soil temperatures of loamy sand and loamy silt are labelled "Soil temperature,
  loamy sand (5 cm)" and "..., loamy silt (5 cm)" in all eleven languages, where they said "under
  loamy sand" (GH-3899)

## [0.46.0] - 2026-11-08

### Added

- `[Navigation]` On a phone you choose which four tools are in the tab bar, and in which order:
  "Customise the bar", a link in the Menu's sheet and a card of the Settings, a list with a line
  between the four of the bar and the tools that are only in the Menu, and a preview of the bar that
  follows it. Drag a tool by its handle, or press the arrow buttons of its row, which do the same by
  keyboard and screen reader and say what moved. Forecast, Explorer, Stripes and History stay the
  default. The choice stays in the browser with the settings, and the privacy policy says so; a
  stored one that names a tool that is gone, or too few, is repaired. All eleven locales; all but
  `en` machine-made, none read by a native speaker (GH-3846)

### Changed

- `[Navigation]` On a phone the Menu's tab is marked as the page you are on for every page that is
  in its sheet and has no tab of its own: a tool that is not in your bar, Providers, Glossary, API,
  About, Support and Settings, where it was the Map only. A tool in your bar marks its own tab; the
  home page and the legal notices mark nothing (GH-3851)

### Fixed

- `[Settings]` In a browser that refuses access to its storage (the setting that blocks it) the
  Explorer, Stripes, History, Map, Glossary and Settings pages showed an error page. They open now;
  the settings hold for the visit and are the defaults at the next (GH-3846)

## [0.45.0] - 2026-11-07

### Added

- `[Map]` A fifth tool, the station map (`/map`, violet tile): DWD's forecast stations or measuring
  stations (by resolution and dataset) as dots, with a panel (a sheet under the map on a phone) that
  finds a station by name or number. Pick a station or any point for its forecast, its climate
  stripes, and links to its measurements in the Explorer and its history, chosen already. The
  station offered is the nearest within 100 km, one that still reports (its end within 90 days of
  its list's newest) before a closed one (shown with its years); a click on a dot is that station.
  Layers keep the place, not the number. The address holds the map; the search (Ctrl/Cmd K) opens
  it on a station, not yet a town (GH-3650, GH-3791). All eleven locales; all but `en`
  machine-made, none read by a native speaker. The app of this release is paired with the backend
  0.184.0, which it was run against, so release the backend first

### Changed

- `[Navigation]` On a phone the tab bar stays as it was, four tools and the Menu, and the map is in
  the Menu's sheet (which lists all five tools); the Menu's tab is marked while you are on the map.
  The header of a wide screen shows all five tools (GH-3650)

## [0.44.0] - 2026-11-03

### Added

- `[Glossary]` The new unit types `duration` (how long sunshine, precipitation or a wet leaf
  lasted), `length_day` (the sum of daily snow depths, in cm·d) and `length_tiny` (a film of water
  on a road) have their labels in the unit filter, in all eleven languages. The type `time`, which
  is now the wave period and the offset of solar time only, is labelled "Time" where it was
  "Duration". Needs the backend that serves them: the app of this release is paired with the
  backend 0.183.0, the least it is run with, so release the backend first. The Low German and
  Luxembourgish labels are not reviewed by a native speaker (GH-3702, GH-3747)

### Changed

- `[Glossary]`, `[Explorer]` The numbers the backend returns change with its new default units
  (GH-3702): sunshine, the duration of precipitation and of a wet leaf in hours (not seconds), a
  sum of radiation in MJ/m² (not J/cm²), a humidity, a cloud cover or a probability in percent
  (87 for 87 %, not 0.87), water levels and wave heights in metres (not centimetres) and a film of
  water on a road in millimetres. The Explorer's "Length (medium)" unit target now moves the water
  levels; "Length (short)" is snow, ice and frozen ground only. The forecast keeps the cloud cover
  it asks for as a decimal, so it reads as before. Needs the backend that serves them
- `[Settings]` A first visit shows the backend's new defaults in the unit choices: "Fraction /
  coverage" is percent, "Energy per area" MJ/m² (a new choice), and "Duration" is a row of its own
  in hours; "Time" keeps seconds. What the page stored on an earlier visit is kept, and none of
  these choices is applied to a request yet (GH-3702)

## [0.43.0] - 2026-11-02

### Added

- `[Explorer]` A request the server refuses over its limits (`limit-exceeded`: too many rows for
  one answer, too many stations) is a state of the table in the page's language, with the numbers
  as the language writes them and what the selection holds, in place of the server's English
  text and a red error. For the rows it offers the newest window that fits (about 90 % of the
  limit, rounded down to days, months or years for the resolution) as one button that fills the
  date range and asks again, and the whole request as a streamed CSV download (`format=csv`,
  for which the server allows more rows). All eleven locales; pl, cs, lb and de-hh are not natively
  reviewed. The table area that takes the focus after "Show only the newest data" is a group named
  "Data". The app of this release is paired with the backend 0.182.0, the least it is run with:
  release the backend first (GH-3457, GH-3722)
- `[Explorer]` A station selection whose whole record is over about 90 % of what the server
  sends as one answer starts with the newest window that fits in the date range, with a note
  under the fields that says so, where the range was empty (the server's limits come from
  `GET /api/version`). "Clear date range" empties it and keeps it empty (`range=all` in the link)
  and moves the focus to the date fields as a group; the note is announced when the first
  station is chosen. Dates you type, apply or share in a link are never replaced (GH-3457,
  GH-3722)
- `[Home]` "Ask the weather": four suggestions under the tools ("Will it rain in Kiel tomorrow?",
  "Was last summer hotter than usual here?", "How windy was it on 26 December?", "Where can I
  download hourly temperatures?") that are answered on the page from live data (the MOSMIX
  forecast, DWD's monthly means and daily readings, the providers' coverage), each with the
  verdict, the numbers, the chart that backs it and a link into the tool that holds the data,
  already filled in. The place is a DWD station the reader can change; the open question and the
  place are in the link. Nothing is fetched until a question is picked, but for the look-up of a
  place a link names. The privacy notice lists the station kept in the browser (`wd-place`)
  (GH-3518)

### Changed

- `[Explorer]` For the values of stations, a date range that is required (1, 5 and 10 minute data)
  is started with the newest window of at most 100,000 values, which the form accepts, where it
  used to be the whole span of the stations' records, which it refused. Dates you have edited are
  no longer replaced when you choose other stations (GH-3457)
- `[Design]` A new look: the four tools (forecast, explorer, climate stripes, station history)
  are tabs in the header and, on a phone, in a tab bar at the foot of the screen; providers,
  glossary and API are under "Reference", and a search on every page (Ctrl+K) goes to any page,
  a station's forecast or a provider, or sets the theme or the language. Every page has the same
  margins and a left-aligned title, the tools put their settings beside the result on wide
  screens, and the app has its own fonts (Atkinson Hyperlegible) and icons (Phosphor), in the
  logo's colours. Charts print at paper width (GH-3518)

## [0.42.0] - 2026-11-01

### Added

- `[Glossary]` Five parameters of `dmi/observation` have labels in all eleven languages (Part of
  GH-3622): snow cover, leaf wetness duration, air temperature at grass height, mean vapour
  pressure deficit and the soil temperature at 30 cm. Needs the backend that serves them (0.181.0):
  release the backend first. The Low German and Luxembourgish labels are not reviewed by a native
  speaker
- `[Glossary]` The new unit type `temperature_difference` (the expected errors of `dwd/mosmix`
  temperatures, in K) has its label in the unit filter, in all eleven languages ("Temperature
  difference"). Needs the backend that serves it (0.181.0): release the backend first. The
  Low German and Luxembourgish labels are not reviewed by a native speaker (GH-3688)

## [0.41.0] - 2026-11-01

### Added

- `[Glossary]` Ten parameters of `dmi/observation` have labels in all eleven languages (GH-3622):
  the days with a mean cloud cover above 80 % or below 20 %, with snow cover, with a minimum below
  -10 degrees C and with a strong wind (four thresholds), and the highest and lowest air pressure at
  sea level. Needs the backend that serves them (0.180.0): release the backend first. The Low
  German and Luxembourgish labels are not reviewed by a native speaker

## [0.40.0] - 2026-10-31

### Changed

- `[Meteogram]` The forecast's table of values is a view of its own, no longer a "Show as table"
  button below the chart: one control in the toolbar chooses Chart, Compact or Table (it replaces
  the Compact button; the arrow keys move along it). The table is as wide as the page, keeps its
  header and time column in view while it scrolls, and is not cut at a short height. The view is
  in the URL as `?view=chart|compact|table` and remembered in the browser as `meteogram.view`;
  `compact=true` links still open the compact view, and an old `meteogram.compact` is taken over
  once. The widget is unchanged (GH-3406)

### Security

- `[Dependencies]` `vue-i18n` and `@intlify/*` are 11.4.16, out of the range of
  GHSA-83rm-6c8r-g728 (`escapeParameter` and `srcdoc`) and its low sibling. The app does not
  set `escapeParameter`, so the shipped app was not affected (GH-3636)

### Fixed

- `[Explorer/Stripes/Meteogram]` The charts follow the colour scheme: in dark mode the paper, text,
  grid, zero line and hover label are the page's dark (the Explorer's and the stripes' were white,
  the Forecast's a grey of its own), and they change with the scheme without a reload; a zoomed
  chart stays zoomed. The series and the stripes' own colours are the data and do not change. A
  chart that is saved (download menu or the modebar's camera) or printed is always the light one.
  The focus ring of a chart's buttons is the page's own, as Plotly's black one is 1.2:1 on the dark
  chart (GH-3528)
- `[Meteogram/Stripes]` The text that names a series reads on the page: the Forecast's y-axis titles
  and tick labels (cyan, blue, red and lime were 2.0:1 to 3.8:1 on white), its weekend day labels,
  and the stripes' "data availability" label are darker steps of the same hue in the light mode, 4.5:1
  or more in both. The Forecast's temperature zero line is the muted text colour, no longer a wash
  of 1.4:1 (GH-3618)
- `[Widget]` A widget opened with `?theme=dark` (or `light`) no longer changes the scheme the app
  shows afterwards: the scheme is the widget's alone, and the app's saved choice is left as it was
  (GH-3619)
- `[Explorer/Stripes/Meteogram]` The charts no longer stay in memory after they are gone: the
  Explorer and the stripes purge their Plotly charts where the page is left, and the Explorer also
  where a chart is replaced by the table or by the facets (the Meteogram's purge never ran). Each
  kept a window listener (GH-3619)
- `[Explorer/Stripes/Meteogram]` The charts speak the language of the page: the modebar's buttons
  ("Zoom", "Pan", "Reset axes") and the months of the Explorer's date axis were English on a German
  page. French, Spanish, Italian, Czech and German (also for Luxembourgish and Hamburg's) have
  Plotly's own button names, Dutch some; Polish and Danish have none and stay English. A switch of
  the language redraws the charts, and a saved image has the page's month and weekday names. The
  stripes keep showing the chart while a language loads. New dependency `plotly.js-locales`
  (GH-3625)
- `[Meteogram]` The compact view no longer makes the page scroll sideways on a narrow screen
  (320 px), where the weather words of its day cards lay outside the box that scrolls (GH-3406)
- `[Translations]` Parameter labels now say what the English ones say: the maximum wind gust was
  just "a gust" in six languages, the fresh snow depth lost "depth" in nine, cooling degree days
  and hours were "cooling days and hours" in Dutch and Danish, Italian loamy sand was "sabbia
  limosa" (silty sand), soil temperatures under bare ground dropped "of the soil" in French,
  Spanish and Italian, the Spanish minimum temperature 5 cm above the ground read as a soil
  temperature, and Spanish and Italian had two words for the sunshine duration. Open terms:
  `app/i18n/TERMS.md` (GH-2610)
- `[Accessibility]` A toast, an error of the Explorer for one, no longer hides the link of the
  footer that the Tab key has reached ("Third-party licences" under it at 1280x720): while a toast
  is shown the page has room for it at its foot and scrolls a focused element clear of it
  (WCAG 2.4.11) (GH-3575)

## [0.39.0] - 2026-10-28

### Security

- `[Dependencies]` The lock file no longer holds `qs` 6.16.0 (GHSA-6pq8-jhm2-2vcw): it is
  floored at 6.16.1 by an override. The app never loads it (DuckDB-WASM declares it and its
  files do not use it), so the shipped app was not affected. The `happy-dom` of the test
  environment is 21.0.4 (GHSA-834v-8h66-3h79); it is a dev dependency and not in the app.
  The CSP end-to-end test now reads script tags in any letter case (GH-3515)

## [0.38.0] - 2026-10-27

### Added

- `[Licences]` The app serves the licence notices of the packages in the browser bundle (Leaflet,
  Vue, Plotly, DuckDB-WASM, Swagger UI, ...) at `/third-party-licenses.txt`, linked from the
  footer as "Third-party licences". The production build writes it from the packages' own licence
  files, so it is also in the Docker image and the release tarball. It adds the licences of the
  code inside the DuckDB-WASM, Plotly and marker cluster files, and names the one library whose
  package and repository ship none. It lists what was found and is no guarantee of completeness
  (GH-3469)
- `[Search]` The app can be found by a search engine: every public page has a descriptive title
  and description, a canonical link and `og:`/`twitter:` tags (the widget, the settings, a
  provider's page and unknown paths have no canonical link), and the server writes them, with a
  `<noscript>` text that links the pages, into the HTML it sends, for a crawler or link preview
  that runs no script. `/sitemap.xml` lists the public pages and `/robots.txt` names it; both take
  their addresses from the new setting `NUXT_PUBLIC_SITE_URL` (default
  `https://wetterdienst.eobs.org`, read when the server starts): set it to the address of your own
  instance. `/robots.txt` is a server route now, not a file, with the same rules as before
  (everything allowed). `/widget` and `/settings` ask not to be indexed (GH-3497)

### Changed

- `[Map]` The station map loads no image from Cloudflare or GitHub any more: its markers are
  Leaflet's own images, served by the app, and the selected marker is the same image tinted green
  and drawn larger. The Content Security Policy's `img-src` drops `cdnjs.cloudflare.com` and
  `raw.githubusercontent.com`, and the privacy policy no longer names them (GH-3420)

### Fixed

- `[Search]` An unknown path that ends in `.xml` or `.txt` (`/sitemap_index.xml`, `/ads.txt`) is a
  404 and no longer the app's page with a 200, which a crawler read as the file (GH-3497)
- `[Layout]` The page for an unknown address has its back button again: Nuxt's own page drew it
  with an inline script, which the Content Security Policy refuses. The app draws the page itself
  now, in the app's language (it was English, with no `lang` on the document), with a link to the
  home page and a back button where there is a page to go back to (GH-3453)

### Security

- `[Build]` `serialize-javascript`, which the bundler uses at build time and which is not in the
  app's output, is held to 7.1.3 or later through a `pnpm-workspace.yaml` override (the lockfile
  has 7.1.4), which resolves its Dependabot alert (GH-3096)
- `[Proxy]` The `/mcp` proxy sends a request on only to the backend's `/mcp` and below: a path that
  resolves elsewhere (such as `/mcp/../health`) is answered a 404 problem, as the `/api` proxy
  answers one, and is not asked of the backend (GH-2607)

## [0.37.0] - 2026-10-26

### Changed

- The app has a new icon: four weather tiles (sun, rain, wind, temperature). It is the tab icon
  (`/icon.svg`, with a 32 px `/favicon.ico` for browsers that ask for that), the iOS home-screen
  icon (`/apple-touch-icon.png`) and the logo in the header and the widget. `/favicon.ico` is a
  real ICO now, no PNG under that name. The 0.36.0 image was built before the icon was merged and
  has none of these files (GH-3431)

### Security

- `[Security headers]` The Content Security Policy lists only the hosts the app loads from: it no
  longer allows images from `unpkg.com`, which nothing loads, nor fonts from any `https:` host, as
  the app uses no web font (GH-2607)
- `[Widget]` `/widget` can be put in a frame of another site, as its documentation says it can:
  the server sends it `frame-ancestors *` and no `X-Frame-Options` when the request line is
  `/widget` or `/widget/`, the one page that is. Every other page, and `/widget` written another
  way (`/Widget`, `/%77idget`, `/widget//`), answers only to the app's own origin. Behind a proxy
  that rewrites the path, the server cannot see the spelling, so the page itself draws nothing
  outside `/widget` while it is framed by another site. A self-hosted app gets the
  same, there is no setting. The docs have an `<iframe>` to copy (GH-2607)

## [0.36.0] - 2026-10-25

### Added

- `[Docker]` The app image has a `HEALTHCHECK`: it asks the page at `/` on the server's own port
  every 30 s, which does not ask the backend and is outside the rate limit, so `docker ps` shows
  `healthy` or `unhealthy` for the app alone. A platform without a health check of its own routes
  through a proxy such as Traefik on this one. `docker run --no-healthcheck` switches it off
  (GH-3346)
- `[Legal]` A privacy policy (Datenschutzerklärung) at `/datenschutz`, also served at `/privacy`
  and linked in the footer next to the legal notice. It is in German, the binding text, for the
  German locales and in English for every other language, and names the logs, the cookie and
  local storage, and the third parties the map and the About page load images from (GH-3402)

### Changed

- The backend URL is private runtime config now, so no page carries it any more. Set it with
  `NUXT_API_BASE` (the compose file and the docs do); the old `NUXT_PUBLIC_API_BASE` is read
  while `NUXT_API_BASE` is not set, so a deployment keeps working until it is renamed (GH-3096)
- `[Build]` `compose.yml` publishes the app on `127.0.0.1:4000`, no longer on every interface; set
  `WETTERDIENST_BIND_HOST=0.0.0.0` to open it to the network (GH-3096)
- `[Build]` `pnpm dev` listens on `localhost`, no longer on every interface, so Nuxt DevTools is
  reachable from this machine only; `HOST=0.0.0.0 pnpm dev` opens it to the network. The dev
  container sets `HOST=0.0.0.0` itself (GH-3096)

### Deprecated

- `NUXT_PUBLIC_API_BASE`: the server logs one warning when it starts with it set, and a future
  release stops reading it. Rename it to `NUXT_API_BASE`, the value stays the same (GH-3096)

### Security

- `[Docker]` The app image carries a build provenance signed with the GitHub Actions identity of
  the workflow through Sigstore, from this release on: `gh attestation verify
  oci://ghcr.io/earthobservations/wetterdienst-app:<version> --repo earthobservations/wetterdienst`
  checks it. An unsigned BuildKit provenance and an SBOM per platform come with it (GH-3346)

## [0.35.0] - 2026-10-24

### Fixed

- `[Explorer]` Clearing the distance input of a parameter under "Station distance by parameter"
  (interpolation and summary) no longer makes the request fail with a 422. The parameter is left
  out of the request and the general (homogeneous or heterogeneous) radius applies to it until a
  distance is typed again (GH-3356)

### Security

- `[Build]` No install script of a dependency runs any more (`allowBuilds` in
  `pnpm-workspace.yaml`, replacing `dangerouslyAllowAllBuilds`): a new dependency that has one fails
  `pnpm install` until it is listed there. pnpm is pinned to 11.22.0 with its hash
  (`packageManager`), the image gets it from the Node image's corepack and installs with
  `--frozen-lockfile`, and the accessibility job's Playwright image is pinned by digest (GH-3345)

## [0.34.0] - 2026-10-24

### Changed

- `[Glossary]` The label of `radiation_sky_short_wave_direct_perpendicular` replaces that of
  `radiation_sky_short_wave_direct` (Met Office), in all eleven languages (GH-3316). Needs the
  backend that serves the new name: release the backend first. The Low German and Luxembourgish
  labels are not reviewed by a native speaker
- `[Glossary]` `volume_reservoir` (the volume of a reservoir, `wsv/pegel`) has a label in all
  eleven languages, and the new unit type `volume` has its label in the unit filter ("Volume").
  Needs the backend that serves them (0.173.0): release the backend first. The Low German and
  Luxembourgish labels are not reviewed by a native speaker (GH-3242)

### Security

- `zod` is 4.6.7 (range `^4.6.6`), which fixes the memory exhaustion on a large array that
  fails an array schema (GHSA-mrhx-c7xc-m3w5). `zod` is in the app's browser bundle, where it
  validates the settings kept in `localStorage`; those schemas use no array, so the app did not
  reach the flaw (GH-3368)

## [0.33.0] - 2026-10-23

### Changed

- `[Explorer]` The inputs of the interpolation and summary settings hold the bounds the REST API
  now enforces on `interpolate` and `summarize`: a station radius of at most 200 km, at most 20
  additional stations and a minimum gain above 0 (the input offers 0.01 as its smallest). A value
  the host's settings (`GET /api/settings`) name beyond them is clamped: a radius above 200 km is
  left to the server, as an infinite one is, a count above 20 becomes 20, and a gain of 0 is not
  taken, the explorer keeping its own. Release it with backend 0.172.0, which refuses a request
  past the bounds (GH-2606)

## [0.32.0] - 2026-10-23

### Changed

- `[Glossary]` The label of `radiation_sky_short_wave_direct_perpendicular_intensity` replaces that
  of `radiation_sky_short_wave_direct_intensity` (DWD POI), in all eleven languages (GH-3263).
  Needs the backend that serves the new name: release the backend first. The Low German and
  Luxembourgish labels are not reviewed by a native speaker

### Security

- `[Build]` `nuxt` and `@nuxt/nitro-server` are 4.6.2, which fixes the case-variant paths that
  skipped the server's route rules (GHSA-vjh5-4x84-xrqp; the app's `routeRules` set a response
  header), the unsanitised `useHeadSafe` input of server islands (GHSA-xfq5-w38q-pc2x) and the
  `javascript:` link of `<NuxtLink>` (GHSA-jjm6-p2m9-9w4x). `vue` is 3.5.44, which Nuxt 4.6 needs
  (GH-3280)

## [0.31.0] - 2026-10-22

### Security

- `[Build]` The advisories of `vite` and `launch-editor` (six, three of them shared),
  `@vitest/mocker` and the MCP SDK are resolved with `vite` 8.3.4, `launch-editor` 2.14.2, `vitest`
  4.1.12 and `@modelcontextprotocol/*` 2.3.1, and the four of `simple-git` and
  `@simple-git/argv-parser` with `@nuxt/devtools` 3.4.4, which no longer depends on them. All of
  these are build, lint and test tooling the built app does not ship. `braces` and `node-forge`
  have no fixed release and stay open (GH-3280)

## [0.30.0] - 2026-10-22

### Changed

- `[Glossary]` The labels of `soil_moisture_winter_cereals_*`, `soil_moisture_mean_winter_cereals_*`
  and `evaporation_amount_winter_cereals_*` replace those of the winter wheat names, and
  `road_surface_condition_forecast` and `wind_speed_max` have labels, in all eleven languages
  (GH-3263, GH-3264). Needs the backend that serves them: release the backend first. The Low German
  and Luxembourgish labels are not reviewed by a native speaker

### Fixed

- `[Meteogram]` The wind barbs were missing when the chart was first drawn and showed only once
  something made Plotly draw again, such as a resize of the browser window. They are drawn with the
  chart now, in the meteogram page and in the embeddable widget (GH-3240)

## [0.29.0] - 2026-10-21

### Changed

- `[Accessibility]` The weather symbols of the forecast's compact day cards have a text alternative:
  the symbol is hidden from a screen reader and the card says "Rain", "Thunderstorm", "Sunny" and so
  on, in the language of the page, as it does "Precipitation:" before the rain's amount. The words are
  in all eleven languages; Polish, Czech, Luxembourgish and Hamburg German are not reviewed by a native
  speaker (WCAG 1.1.1; GH-3186)
- `[Accessibility]` Escape dismisses the hover label of the charts (forecast, explorer, climate
  stripes) and the names of the toolbar buttons that show on hover, while the pointer is over the
  chart, until the pointer moves on. The label itself still cannot be moved onto, which Plotly does
  not allow; its values are in "Show as table" (WCAG 1.4.13, partly; GH-3186)
- `[Glossary]` Two parameters have labels in all eleven languages (GH-2614): `temperature_air` and
  `temperature_dew_point`. Needs the backend that serves them: release the backend first. The Low
  German and Luxembourgish labels are not reviewed by a native speaker

### Fixed

- `[Forecast]` The compact day cards drew a wrong symbol for some WMO weather codes: dust and sand
  storms and drifting or blowing snow (30-39) as a thunderstorm, the phenomena of the hour before
  (20-29: drizzle, rain, snow, fog, thunderstorm) as wind, and mist, lightning, precipitation in sight
  and a funnel cloud (10-19) as clouds. They show 🌪 for a dust or sand storm, 🌨 for blowing snow and
  for rain and snow, the phenomenon of the code otherwise, and, where a code names none the card can
  (haze, hail, a funnel cloud), the symbol the day's cloud cover and rain give (GH-3186)

## [0.28.0] - 2026-10-20

### Changed

- `[Glossary]` Five parameters have labels in all eleven languages (GH-2614):
  `radiation_short_wave_net_last_3h`, `radiation_long_wave_net_last_3h`, `snow_depth_sum`,
  `temperature_air_min_0_05m_night`, `precipitation_amount_max_30min`. Needs the backend that
  serves them: release the backend first. The Low German and Luxembourgish labels are not reviewed
  by a native speaker
- `[Glossary]` The labels of the 19 parameter names that no dataset of any provider declares are
  gone from all eleven languages, among them the two renamed DMO radiation names,
  `cloud_base_convective`, `temperature_radiant_mean_2m` and eleven `quality_*` flags, so the
  glossary no longer lists names the backend does not serve (GH-2614). Goes with the backend that
  removed them: release the backend first

## [0.27.0] - 2026-10-20

### Changed

- `[Accessibility]` The climate stripes and the forecast chart (also the embeddable widget) have a
  text alternative: the chart is described by a sentence, and "Show as table" below it lists what it
  draws, every year with its value and class for the stripes, every time with the values of the
  shown panels for the forecast, so a screen reader or a keyboard reads the data that colour and
  shape carry. The strings are in all eleven languages; Polish, Czech, Luxembourgish and Hamburg
  German are not reviewed by a native speaker (WCAG 1.1.1, 1.3.1; GH-3145)

## [0.26.0] - 2026-10-19

### Changed

- `[Translations]` German, French, Czech and Luxembourgish address you informally, as the other
  languages already do (GH-3157): `du`, `tu`, `ty` (singular) and `du` instead of `Sie`, `vous`, `vy`
  and `Dir`, with `Wähle`, `Choisis`, `Vyber` and `Wiel`. The text is not reviewed by a native speaker
- `[Navigation]` The Providers tab sits right of API, so the tabs read History, API, Providers,
  Glossary, in the header and in the narrow menu (GH-3164)

## [0.25.0] - 2026-10-18

### Changed

- `[Glossary]` The means of the irradiances, the soil moisture (twelve names), the snow depth, the
  precipitation intensity and the Beaufort wind force have labels in all eleven languages (GH-3151):
  `radiation_global_intensity_mean`, `radiation_sky_long_wave_intensity_mean` (which replaces the
  plain key), `radiation_sky_short_wave_diffuse_intensity_mean`, `precipitation_intensity_mean`,
  `snow_depth_mean`, `wind_force_beaufort_mean`, `soil_moisture_mean_*`. Needs the backend that
  serves them: release the backend first
- `[Glossary]` The means of humidity, pressure, cloud cover and visibility have labels in all eleven
  languages (GH-3151): `humidity_relative_mean`, `pressure_air_site_mean`,
  `pressure_air_sea_level_mean`, `pressure_vapor_mean`, `cloud_cover_total_mean`, `visibility_mean`, and
  `cloud_cover_total_mean_midnight_to_midnight` and its three siblings, which replace the old ones.
  Needs the backend that serves them: release the backend first
- `[Glossary]` The mean wind has labels in all eleven languages for the backend names that carry the
  statistic (GH-3151): `wind_speed_mean`, `wind_direction_mean` and the `_mean_last_10min` /
  `_mean_last_2min` ones, which replace the `_last_10min` / `_last_2min` ones. Needs the backend
  that serves them: release the backend first, as this renames the parameters it lists
- `[Home]` The home page no longer says "no rate limit", which the app's rate limit made untrue
  (GH-3093): its data section promises "No key, no account." in all eleven languages (GH-2610)
- `[Translations]` Review of the eleven catalogs: Spanish speaks to the reader as "tú" throughout
  (`Qué datos obtienes`, `Convierte esa columna`); the history page is "Stationsverlauf" in German
  where it was "Chronik" and "Verlauf"; Spanish and Italian call a station's elevation "Altitud" and
  "Altitudine" on the history page as on the interpolation panel; the API page's endpoints are
  "Puntos de acceso", "Eindpunten", "Endepunkter" and "Points d'accès" like the MCP texts around
  them; Danish "Vejvejr" for road weather; Polish, Italian and German sentences made grammatical
  (GH-2610)
- `[Translations]` Quotation marks and apostrophes follow each language (“…” in English, Danish
  and Dutch, «…» in Italian, „…“ in Luxembourgish) where the newest texts had a straight `"` or
  `’`, and French sets a no-break space before `: ; ? !` and inside « » (GH-2610)

### Fixed

- `[Accessibility]` The keyboard focus is shown by a solid 2 px outline in the primary colour
  (4.9:1 on light, 10:1 on dark; the map keeps the light one), where Nuxt UI's own halo was 1.2:1
  to 2.2:1 on white and the search fields of the menus showed none (WCAG 2.4.7, 1.4.11; GH-2559)
- `[Accessibility]` Every page has a title of its own (`Explorer - Wetterdienst`; the tab, the
  history and a screen reader's page list all said just `Wetterdienst`), and a screen reader is
  told which page a navigation within the app has arrived at (WCAG 2.4.2, 4.1.3; GH-2559)
- `[Accessibility]` The menu of the narrow layout is a dialog: the focus stays in it, Escape
  closes it and gives the focus back to the menu button, which says whether the menu is open, and
  the page behind is hidden from a screen reader while it is. Tab used to walk on into the page
  behind the overlay. Its top bar shows "Menu" and a close button, no longer the logo (WCAG 2.1.2,
  2.4.3, 4.1.2; GH-2976)
- `[Accessibility]` Text that changes colour under the pointer stays readable: the chips of the home
  page (2.2:1 hovered in light mode, now 4.9:1), every link button (3.4:1, now 7.1:1) and the
  day cards of the compact forecast (4.4:1, now 6.9:1) (GH-2991)
- `[Accessibility]` A station marker of the map that takes the focus by Tab is brought into the
  map's view, and is named by its station, not "Marker", for a screen reader (WCAG 2.4.11;
  GH-2559)
- `[Accessibility]` The weather emoji of the compact forecast cards bounce once, and only for a
  visitor who has not asked for reduced motion, not for ever (WCAG 2.2.2; GH-2559)
- `[Accessibility]` The list of selected stations has a heading of the level below its section's
  (`h3`, was `h4`) (GH-2559)

### Security

- The page's Content Security Policy names the nonce its inline scripts carry
  (`script-src 'self' 'nonce-...' 'wasm-unsafe-eval'`) and no longer allows `'unsafe-inline'` for
  scripts, which the nonces never switched off: an inline script that gets into the page, or an
  event handler attribute, is refused now (GH-3112)

## [0.24.0] - 2026-10-18


### Changed

- **Breaking**: the app looks for the backend at `http://localhost:7890/api` by default, where
  `wetterdienst restapi` listens, not 3000; the Docker image of the backend and `compose.yml` use
  7890 too. A deployment that runs the backend on another port sets `NUXT_PUBLIC_API_BASE` (the
  compose file does for its own network), as before (GH-3106)
- The home page states the number of parameters the backend counts (`/api/providers`,
  `metadata.counts.parameters`), not a number it was written with, which no longer held: it shows
  a placeholder until the backend has answered and a dash where it did not (GH-3105)
- **Breaking for deployments that relied on the old limit** `[Rate limit]` The rate limit counts
  what costs something, 300 requests per client in 5 minutes for `/api/values`, `stations`,
  `interpolate`, `summarize`, `stripes`, `history` and the rest of `/api` but the catalogue, and
  `/mcp`, and leaves the pages, `/docs` and the catalogue routes (`version`, `settings`,
  `providers`, `coverage`, `glossary`, `auth`, `health`) out. It was one bucket of 150 requests
  in 5 minutes for every page and call. A 429 is a problem
  (`urn:wetterdienst:problem:rate-limited`) with `Retry-After`, and counted answers carry
  `X-RateLimit-*`. Set `NUXT_RATE_LIMIT_TOKENS`, `NUXT_RATE_LIMIT_WINDOW_SECONDS` or
  `NUXT_RATE_LIMIT_ENABLED=false` at run time (GH-3093)
- **Breaking behind a reverse proxy** `[Rate limit]` The client is the address of the connection,
  not the leftmost `X-Forwarded-For`, which any client could write: behind a proxy all users share
  one count until `NUXT_RATE_LIMIT_CLIENT_IP_HEADER` names the header the proxy sets (read from
  its end). See `docs/usage/app.md` (GH-3093)
- `[Build]` The install drops `@scarf/scarf` (`.pnpmfile.cjs`), the analytics package that
  `swagger-ui-dist` depends on, whose postinstall reported every install (GH-3094)

### Security

- The icons are served by the app itself (`/_nuxt_icon`, from the installed `@iconify-json` sets)
  and no longer fetched from api.iconify.design, so a visitor's address and the icons of a page
  go to no third party and the icons are there with that host unreachable. The Content Security
  Policy drops `api.iconify.design` and `code.iconify.design` (GH-3111)

- A `..` in the path of a request to `/api` no longer leaves the backend's `/api`: the proxy
  resolves the URL before it fetches it and answers a 404 problem for one that is not under
  `apiBase`, where `/api/../health` reached the backend's `/health` (GH-3092)
- The production image runs the server as the unprivileged `node` user instead of root, as the
  backend image does. A volume or file the server writes to has to be writable by uid 1000, but
  the server writes nothing (GH-3091)
- **Breaking for a page of another origin that reads the app** `[CORS]` The app no longer answers
  `access-control-allow-origin: *` on every response, so only its own pages can read it. Set
  `NUXT_CORS_ALLOWED_ORIGINS` to the origins that may (comma separated; `*` is the old behaviour),
  at run time. Without it, such a page gets a CORS error (GH-3095)
- `[Proxy]` The `/mcp` proxy no longer sends the client's `cookie`, `authorization` or any other
  header to the backend but the session, protocol version, resumption point, content type, accept
  and request id of the transport, and drops the backend's `server`, `set-cookie` and `alt-svc`
  as `/api` does (GH-3095)
- `[CSP]` DuckDB-wasm (the SQL panel, about 35 MB, 5 MB over the wire) and Swagger UI (`/docs`) are
  served by the app, not loaded from jsdelivr without a hash, and the Content Security Policy
  allows no CDN and no `'unsafe-eval'` any more (`'wasm-unsafe-eval'` stays, for DuckDB's module).
  The browser calls only its own origin: `connect-src` no longer holds the backend's address
  that the build read. `/docs` is the app's own page of Swagger UI (it was the backend's, proxied)
  with a policy of its own. The SQL panel needs a browser with WebAssembly exception handling
  (every one since 2022), and the build is about a minute longer for the compression of the
  module (GH-3094)

## [0.23.0] - 2026-10-17

### Added

- `[Providers]` A Providers page, in the navigation and linked from the home page, says what each
  of the backend's providers is: name in English and in its own language, country with its flag,
  the licence (linked, with its SPDX identifier) and the credit line to give, with a button to copy
  it, and for each network its kind, source, whether it needs credentials, and its resolutions and
  datasets. The list filters by name, country or code and by kind of data, and a provider's page
  opens the explorer on one of its networks. It reads `GET /api/providers`, so it needs backend
  0.158.0 or newer (GH-2565). The Providers texts are in all eleven languages; the Polish, Czech,
  Luxembourgish and Low German ones are not natively reviewed

### Changed

- `[API page/Home]` The MCP client configuration and the home link name the pinned endpoint
  `/mcp/v1`, as the backend reports it in `/api/version` (`mcp_path`), so a client set up from here
  does not move with the next version. A backend that does not report it is still given `/mcp`
  (GH-3074)
- `[Home]` The weather services on the home page, and their number, are the backend's providers
  (`GET /api/providers`), not a list written in the app: a provider added upstream is on the page
  without a release. Each chip, by the provider's short name and the flag of its country, links to
  its Providers page; until the backend has answered there are placeholders of the same size, and
  where it does not answer or lists none the block says so, with a Retry. It needs backend 0.158.0
  or newer (GH-2565)
- **Breaking**: `[Stripes]` The stripes page reads the station, parameter and unit of the values
  from the `series` member of `stripes/values`, where the backend 0.157.0 had them in `metadata`;
  it needs backend 0.158.0 or newer, and against an older one the page cannot draw (GH-3076)
- `[Proxy]` Where the app's `/api` cannot reach the backend, the problem it answers is of the type
  `urn:wetterdienst:problem:backend-unreachable` (it was `about:blank`) and carries `request_id`,
  `instance`, `X-Request-ID` and `Retry-After` like the backend's own. The proxy sends the client's
  `X-Request-ID` on to the backend, which answers with it (GH-3080)

### Fixed

- `[Meteogram]` A navigation that fails after the forecast horizon, the panels or the compact view
  is changed is no longer an unhandled promise rejection (GH-3081)
- `[Meteogram]` The weekday and the date of the hover heading, and the weekday of the day labels
  and day cards, are written in the language of the page (`Do 15.10.`, `jeu. 15/10`), where the
  hover said "Thu" and `dd.mm` in every language, and Luxembourgish labels fell back to the
  system's language in Chrome (GH-3051)
- `[Meteogram/Widget]` A failure shown while the language is switched is written in the new
  language at once, where it kept the language it was made in. The status text after "Backend
  error 502" is the server's own and stays English (GH-3052)

## [0.22.0] - 2026-10-17

### Changed

- `[Languages]` Hamburgisch (`de-hh`) is Low German (Plattdüütsch) throughout, where its menus and
  texts were German and only the glossary was Low German; the glossary's quality flags say
  `Göödkennen`, as its `quality` says `Gööd`, where they said `Gütenkennen` (GH-2969)
- `[Languages]` Luxembourgish shows the explorer mode descriptions, the SQL panel and "Methode" in
  Luxembourgish, where they were English, and says `Datesaz` where it said "Dataset" (GH-2970).
  The Polish, Czech, Luxembourgish and Low German text is not natively reviewed; a native
  speaker's review is welcome (`app/i18n/TERMS.md`)
- `[Meteogram/Widget/Interpolation]` The English fallbacks "Request failed" and "Backend error 502"
  and the placeholders "e.g. 52.5200", "e.g. 13.4050" and "e.g. 34" are translated in all 11
  languages (GH-2971). The Polish, Czech, Luxembourgish and Low German text is not natively
  reviewed; a native speaker's review is welcome (`app/i18n/TERMS.md`)

### Fixed

- `[DataViewer/Glossary]` Counts take their plural form: "1 value", "1 row copied to clipboard" and
  "1 of 1 parameter", where they read "1 values" and the like, in all 11 languages. Polish and Czech
  write three forms ("1 wartość", "2 wartości", "5 wartości") and French counts 0 as singular
  (GH-2968)
- `[Meteogram/DataViewer/Stripes]` The charts write the language's decimal separator in their hover
  texts and axes ("9,5" in German, French and Polish), where Plotly wrote a point in every
  language, and draw again when the language is switched. The stripes' bar hover shows the value to
  two places, as its line and trend do, where it showed the number as it came (GH-2971)
- `[Meteogram]` The day labels of the chart and of the compact view's cards write the date as the
  language does ("15.10." in German, "15/10" in English and French, "15-10" in Dutch), where every
  language read "15.10". Luxembourgish, which Chrome has no data for, is written as German is
  (GH-2971)

## [0.21.0] - 2026-10-16

### Changed

- `[API errors]` The app reads the backend's errors as RFC 9457 problems: a refused request shows
  `errors`, one line for each invalid parameter, and else `detail`, which is text. The proxy answers
  a backend it cannot reach as a problem too (`type`, `title`, `status`, `detail`). It still reads
  the list a backend from before the change put under `detail` (GH-2634)
- `[Meteogram]` The pressure panel reads MOSMIX `pressure_air_sea_level`, the name the backend gives
  `pppp` in the release following 0.154.0, and keeps `pressure_air_site_reduced` as a fallback:
  against an older backend it works as before, but an app older than this one against the new
  backend draws no pressure panel (GH-2842)
- `[Glossary]` The new parameters `wind_gust_max_last_10min`, `wind_speed_last_2min`,
  `wind_direction_last_2min`, `radiation_global_relative_last_1h`, `weather_past`,
  `weather_secondary_past` and `precipitation_amount_liquid_last_6h` have a label in all 11
  languages, `pressure_air_site_reduced` says sea level with the standard atmosphere and
  `temperature_surface_mean` a surface, ground or grass, where it said the ground. The
  labels of `probability_radiation_global_last_1h`, `weather_last_3h` and
  `weather_secondary_last_3h` are gone with those names: against an older backend the prettified id
  shows (GH-2836, GH-2837, GH-2840, GH-2843, GH-2844, GH-2845)
- `[Glossary]` The new parameter `temperature_air_mean_minmax_2m`, the mean computed from the
  day's maximum and minimum (ECCC, Geosphere daily), has a label in all 11 languages (GH-2839)
- **Breaking** `[API requests]` The app asks `stations`, `values` and `history` for `stations`, the
  plural the backend takes a list by, where it sent `station`, and the API page lists it so. A
  backend from before the change refuses the plural as an input it does not know: use an app and a
  backend from the same release. The pages' own links, `/meteogram?station=` and
  `/widget?station=`, are unchanged (GH-2561)
- `[Glossary]` The new parameter `precipitation_amount_since_last_routine_report`, the METAR
  precipitation of `noaa/ghcn` hourly and `nws/observation`, has a label in all 11 languages;
  against an older backend those two datasets still show `precipitation_amount` (GH-2841)
- **Breaking** `[Glossary]` The labels of `count_days_valid_temperature_air_mean_2m` and
  `temperature_air_mean_2m_normal` are now keyed by `count_days_valid_temperature_air_mean_minmax_2m`
  and `temperature_air_mean_minmax_2m_normal`, the names the backend gives ECCC's monthly counts and
  normals of the mean of the daily maximum and minimum: against an older backend the prettified id
  shows (GH-3017)

### Fixed

- `[Explorer]` The descriptions of the three modes and "How it works" are in Czech, Danish,
  Spanish, French, Italian, Dutch and Polish, where they were the English text. Luxembourgish
  still shows English there until a native speaker writes it (GH-2610)
- `[QueryPanel]` The SQL panel's buttons, hint, example queries and failure messages follow the
  language, where they were English in all of them. Luxembourgish still shows English (GH-2610)
- `[Stripes]` The chart's hover text says "Value" and "Trend" in the active language (GH-2610)
- `[DataViewer/Meteogram]` The statistics table and the Meteogram's gust, precipitation and day
  totals write their numbers as the language does: "2,50" and "1.234,50", no longer "2.50" and
  "1234.50" in German, French or Polish (GH-2610)
- `[Glossary]` Spanish writes "Periodo de la ola", as its other "periodo" is spelled (GH-2610)
- `[Layout]` A page title that is one long word, "Stationsgeschiedenis" on a 320 px phone in
  Dutch, breaks inside the word where it could run past its box (GH-2610)
- `[Home]` Spanish says "Qué puedes hacer con ellos", as the rest of its text addresses the
  reader (GH-2610)
- `[Map]` The German map hints say "Tippen Sie auf ...", as the rest of the German text addresses
  the reader, where they said "Tippe" (GH-2610)
- `[Accessibility]` The table/chart toggle, the copy, download, clear-station and remove-distance
  buttons, the settings page's and popover's selects and switches, the data viewer's column,
  rows-per-page and label selects, the forecast model run and the glossary's quantity filter have
  a name a screen reader announces, in every language, where they had none (GH-2975)
- `[DataViewer]` The SQL panel no longer claims to be an expandable control, which it is not, and
  the download menus of the data viewer and of the stripes do not hide the page from assistive
  technology while open (GH-2976)
- `[Layout]` Grey, green and red text, and placeholders, reach the 4.5:1 contrast of WCAG 2.2 AA
  on the light and the dark background: slightly darker in light mode, slightly lighter in dark
  mode (GH-2974)
- `[Layout]` Links inside running text are underlined, so they stand out without their colour
  (GH-2977)
- `[Layout]` The label of the solid green buttons ("Show", the table/chart toggle, the current
  page, the Meteogram's Compact) is dark (`#0f172b`) in light mode too, 8.0:1 on the brand green
  where white was 2.2:1; dark mode had it already and the green itself is unchanged. Outline, soft
  and ghost buttons keep their colours (GH-2974)

## [0.20.0] - 2026-10-15

### Changed

- `[Meteogram]` The temperature and dew point panels read MOSMIX `temperature_air_2m` and
  `temperature_dew_point_2m`, the names the backend gives `ttt` and `td` after the release following
  0.144.0, and keep `temperature_air_mean_2m` and `temperature_dew_point_mean_2m` as a fallback:
  against an older backend it works as before, but an app older than this one against the new
  backend draws neither panel (GH-2657)
- `[Meteogram]` The Tx/Tn band reads `temperature_air_max_2m_last_12h` and
  `temperature_air_min_2m_last_12h`, the names the backend gives MOSMIX `tx` and `tn` after the
  release following 0.144.0, and keeps the old names as a fallback: against an older backend it
  works as before, but an app older than this one against the new backend draws no band (GH-2614)
- `[DataViewer]` The table shows the one string column `quality_flags` the backend gives a values
  row in the release following 0.146.0 in place of `quality`: against an older backend the numeric
  `quality` column moves to the end of the table (GH-2758)
- `[Glossary]` MOSMIX `error_absolute_temperature_air_2m` and
  `error_absolute_temperature_dew_point_2m` have a label in all 11 languages: the names the
  backend gives `e_ttt` and `e_td` in the release following 0.151.0, in place of the `_mean_`
  ones. Against an older backend the labels of the old names are gone and the prettified id shows
  (GH-2659)

### Fixed

- `[DataViewer]` The chart names its series, facets and their axes by the plain-language label of
  the active language, as the table of statistics already did, where it showed the raw id (or the
  prettified id for an unlabelled one): "Mittlere Windrichtung (letzte 10 min)", no longer
  `wind_direction_last_10min`. The label format choice joins resolution, dataset and parameter
  labels with " / ". The raw ids stay with "Plain-language labels" off (GH-2865)
- `[Glossary]` `6_minutes` (Météo-France) and the datasets `core`, `others`, `rain`, `radiation`,
  `weather`, `temperature`, `soil_temperature`, `urban_solar`, `urban_temperature_extreme` and
  `urban_wind_extreme` have a label in all 11 languages, where the select showed their prettified
  ids (GH-2865)
- `[Glossary]` The 110 `dwd/phenology` datasets have a label in all 11 languages, plant and
  reporter group, where the select showed "Annual Winter Rye": "Annual reporters: Winter rye",
  "Jahresmelder: Winterroggen". Low German and Luxembourgish give the plant's own word only where
  it is well attested and the German one otherwise (GH-2866)
- `[DataViewer]` The trendlines of the chart are named for their series in the active language,
  "... (Trendlinie)", where every language read "... (trend)" (GH-2869)
- `[DataViewer]` The hover label of the chart shows a series' name whole, where Plotly cut it after
  15 characters (GH-2870)
- `[DataViewer]` A Fetch shows its table sooner: the chart's rows, series and facets are made when
  the chart is opened, not for every answer. Measured on `dwd/observation` `daily/climate_summary`,
  14 parameters, 3 stations (1.1 million rows), the table came up after 5.4 s, where it takes 3.8 s
  now; the server's part (2.7 s) did not change. Opening the chart takes about 1.6 s longer
  (GH-2560)
- `[Meteogram]` The Tx/Tn band holds each value across the 12 hours before its stamp, as DWD gives
  it, in steps, where a line between the two daily stamps let the temperature curve out of the
  band for a tenth to a sixth of the hours (GH-2647)
- `[Explorer]` A link with `stations=` restores its stations whichever of the station list and the
  parameter selection answers first, where it lost them (and the `stations=` of the address) when
  the list came first, which it usually does. Choosing other parameters of the same dataset no
  longer clears stations restored from a link either (GH-2959)
- `[DataViewer]` The query panel no longer reads every field of every row at each answer: about
  0.2 s less main-thread time on 1.1 million rows (GH-2958)

### Security

- `[Build]` The `katex` advisory (low: prototype pollution) is resolved with 0.19.0 through a
  `pnpm-workspace.yaml` override; `katex` is lint tooling the built app does not ship.
  `simple-git` and its `@simple-git/argv-parser` (fixed only in 4.x, which `nuxt`'s devtools
  cannot load), `braces` and `node-forge` (no fixed release) stay open in Dependabot (GH-2605)
- `[Server]` The `/api` proxy answers a backend it cannot reach with a fixed text, "The backend
  could not be reached. The cause is in the server log.", with the status it had (502), where the
  detail was the connection error, which names the backend's host and port. The error is now in
  the app server's log (GH-2936)

## [0.19.0] - 2026-10-08

### Changed

- `[History]` The page reads each record's span from `valid_from` and `valid_to`, as the backend now
  returns it, where it read `start_date` and `end_date`, so it needs a backend that sends the new
  names: against an older one the start and end columns show "-", and a card can be named by a
  station name that is no longer the current one (GH-2440)
- `[Explorer/API]` The explorer sends its date range to the backend as `timestamp`, the new name
  of the backend's `date` parameter, and the API page's examples and parameter table name it so.
  It needs a backend that takes `timestamp`, the release after 0.141.0: 0.141.0 and older refuse a
  request with a date range. The explorer's own links keep `startDate`/`endDate`, and open as
  before (GH-2438)
- `[Explorer/Stripes]` The span a station has records for is read from `start_timestamp` and
  `end_timestamp`, the backend's new names for `start_date` and `end_date`, so the app needs a
  backend that sends them, the release after 0.141.0: against 0.141.0 or older the station table's
  start and end show "-", the stripes page's available years are blank, and a required date range
  is filled from the selected stations with today as its end but no start. Links open as before
  (GH-2439)

## [0.18.1] - 2026-10-06

### Fixed

- `[Explorer]` The Unit Targets hint no longer says to leave a select empty, which none of them
  can be: it names the "Default" choice each select shows, which converts to the unit named in its
  parentheses, in all eleven languages (GH-2395)
- `[Explorer]` A link whose interpolation or summary point is a station opens with that station
  chosen as the point, with the elevation the link names, once the station list has loaded. Until
  then, and when the list fails, the link keeps the station; it used to drop it as the page loaded.
  A station the list does not have, or has without a position, is left for the user to choose, and
  leaves the link (GH-2392)
- `[Explorer/Stripes/Meteogram/Widget]` A screen reader announces each chart as a figure with a
  name: the data viewer's chart, or each facet by its parameter, the meteogram (also in the widget)
  by its station and the stripes by their kind and station. The charts were unnamed, so reaching
  one announced nothing useful (GH-2376)

## [0.18.0] - 2026-10-05

### Added

- `[Explorer]` The settings start from the backend's, as its `GET /api/settings` reports them: its
  `WD_TS_*` variables over wetterdienst's defaults, and each "Default (...)" unit choice names the
  backend's unit. A request names every setting, now the two search radii too, so it asks for the
  same on any backend. The page's link names its five settings at any value; an older link that
  leaves one out takes the backend's. A backend without the endpoint, or one that fails, leaves
  wetterdienst's defaults, which are then sent (GH-2359)

### Changed

- `[Explorer]` The nearby station distance is offered, and sent, for an interpolation only. It had
  no effect on a summary, and the backend deprecates it there (GH-2333)

### Fixed

- `[Explorer]` Switching the shape takes the backend's Drop nulls for the new shape. On a backend
  with `WD_TS_SHAPE=wide`, switching to long left Drop nulls unchecked, so the long result kept its
  null rows. A Drop nulls the page link names applies on load, and a switch replaces it too.
  A Drop nulls the user changed stays, as does the current one on a backend
  that can't report the new shape's (GH-2398, GH-2400)
- `[Explorer]` Each Unit Targets select left at its default shows "Default (...)" with the unit,
  and the choice is offered again. Opening Unit Targets raised an error per unit type, every select
  showed nothing, and a type moved to another unit could not be put back to Default (GH-2391)
- `[Explorer]` `[Meteogram]` `[Widget]` `[Stripes]` A Retry that works moves the keyboard focus to
  what it brought back: the station select of the interpolation/summary picker, or the chart.
  The focus fell to the top of the page, sending a keyboard or screen reader user to find their
  place again. Focus moved elsewhere meanwhile stays where it is (GH-2357)
- `[Explorer]` Each unit type the Unit Targets setting lists is asked for in the unit its choice
  names, "Default (°C)" in °C. On a backend whose `WD_TS_UNIT_TARGETS` sets another unit, such as
  `{"temperature": "degree_fahrenheit"}`, a type left at "Default" came in that unit instead. A
  backend without `WD_TS_UNIT_TARGETS` answers as before (GH-2358)
- `[Meteogram]` `[Widget]` The forecast is asked for in °C, m/s, mm, hPa and degrees, the units
  the charts label it in. On a backend whose `WD_TS_UNIT_TARGETS` sets another unit, such as
  `{"temperature": "degree_fahrenheit"}`, the charts drew those values under the labels of the
  defaults. The request also names the long, humanized layout the charts read (GH-2350)
- `[Widget]` A failed station lookup is told by the backend's status and reason, as a failed
  forecast is, where it read "Station not found" for any failure, such as the MOSMIX station list
  failing to download. "Station not found" is kept for a station id the backend does not know,
  which left the widget blank before (GH-2311)
- `[History]` A station's card names its id whatever sections are fetched, where it read
  "Station ID:" with nothing after it when the sections fetched held no records, as the missing
  data of a station without gaps. The id is the one the backend now sends with each history,
  spelt as in the stations list (GH-2215)
- `[Explorer]` DWD DMO's `icon` offers a choice of forecast run: short (to 78 h, hourly, the
  default) or long (78 to 168 h, 3-hourly). The 3-hourly parameters, such as
  `precipitation_amount_last_3h`, are carried only by the long run, which the explorer could not
  ask for, so they answered with no data or an error. The run chosen is kept in a shared link and
  goes back to short when the provider, network, resolution or dataset changes (GH-2227)
- `[Explorer]` DWD DMO's `icon` offers only the parameters the chosen forecast run carries, and
  switching runs drops the others from the selection; a selection of all of them becomes all the
  new run carries. A selection mixing 1-hourly and 3-hourly parameters, as unticking one of the
  default selection left, was refused under either run until those were unticked by hand. Needs a
  backend whose `/api/coverage` gives each parameter its `lead_times` (GH-2256)
- `[Stripes]` `[Meteogram]` Where the chart's code could not be loaded, as after a new version of
  the app was deployed under an open tab, the chart area says that reloading the page helps where
  Retry does not, and offers a Reload page button, as the explorer's chart does. Retry asked for the
  replaced code again and failed every time, with no word that only a reload would help (GH-2200)
- `[Stripes]` A station's values that fail to load are told in the chart area, with the backend's
  reason or the answer's status, where nothing was said. Another station's stripes go as Show
  fetches the chosen one's, where they stayed. A fetch under way when Reset is clicked, the kind
  changes or another station is chosen draws nothing and tells no failure, where it drew its
  stripes into the cleared area or under the newly chosen station (GH-2195)
- `[Stripes]` Ticking "Show title", "Show years" or "Show data availability" redraws the stripes
  from the values already loaded, where it also fetched them again and drew them twice (GH-2199)
- `[Explorer]` `[History]` `[Meteogram]` Where the station map's code could not be loaded, as
  after a new version of the app was deployed under an open tab, the map area says the stations
  could not be shown and offers a Reload page button. It stayed empty, with no word why (GH-2194)
- `[Explorer]` The station map's "Center on all stations" fits the map to a network of any number of
  stations, where it did nothing past about 120,000 stations (65,536 in Safari), as NOAA GHCN daily
  lists (GH-2189)
- `[Explorer]` The chart's trendline is drawn for a series of any number of points, where the chart
  was not drawn once the trendline was ticked past about 120,000 points (65,536 in Safari), as three
  years of one station's 10-minute data (GH-2189)
- `[Explorer]` Where the chart's code could not be loaded, as after a new version of the app was
  deployed under an open tab, the chart area says that reloading the page helps where Retry does
  not, and offers a Reload page button. Retry asked for the replaced code again and failed every
  time, with no word that only a reload would help (GH-2183)
- `[Explorer]` The SQL query panel runs the string function `replace()` and
  `SELECT * REPLACE (...)`, and takes a refused keyword after `AS` or a `.` for a name, as in
  `1 AS update` or `t.delete`, where it refused each as a disallowed operation. A query that writes
  is still refused (GH-2181)
- `[Explorer]` The chart faceted by parameter gives each station one colour in every facet, where a
  station took another colour in a facet that lacked a station before it or listed the stations in
  another order (GH-2178)
- `[Explorer]` The parameter statistics show for a parameter of any number of values, where they
  failed to show past about 120,000 values (65,536 in Safari), as three years of one station's
  10-minute data or a year of daily data for 400 stations (GH-2179)
- `[Explorer]` The query panel loads an interpolation's `taken_station_ids` as a list, which
  `list_contains` and `unnest` take, where it loaded them as text joined by commas and refused both;
  a query's result hands the column on as a list (GH-2162)
- `[Explorer]` A query that returns no rows shows an empty table and "0 row(s) returned", where the
  table went on showing every fetched row with no word, as if the query had filtered nothing. Cancel
  brings the fetched rows back (GH-2163)
- `[Explorer]` The SQL query panel reads comments and strings as DuckDB does when it checks for a
  SELECT and for a refused keyword such as INSERT: a comment that nests, or a `--` inside a string,
  no longer hides an INSERT, COPY or SET that DuckDB then ran. A keyword inside a string, quoted
  name or comment is let through, and a `LIMIT` there no longer silences the no-LIMIT warning
  (GH-2166)
- `[Explorer]` A refused request is told in the error toast by each parameter and what is wrong
  with it -- "station: Cannot be combined with name" -- where a 422 showed `[object Object]`. A
  GeoJSON download the backend refuses shows that toast instead of saving the error as the file and
  reporting it downloaded (GH-2056)
- `[Explorer]` Downloads save what the table holds, where they fetched the current selection again,
  which could be another station or unit than the table's: they are offered once Fetch has filled
  the table, GeoJSON not while the query panel has rewritten it. CSV and JSON carry the table's rows
  after the query panel and sorting, with every column the rows carry, whatever the column picker
  shows. GeoJSON is fetched with the table's request. The copy buttons quote a field holding a
  comma, and copy nothing from an empty table (GH-2065)
- `[Explorer]` Show is offered again after a fetch fails, so the same selection can be retried, and
  after the station is removed and chosen again, which empties the table; it stayed disabled until a
  setting changed or Reset was pressed (GH-2073)
- `[History]` Show is offered again after a fetch fails, so the same selection can be retried; it
  stayed disabled until a setting changed or Reset was pressed. Show no longer reorders the chosen
  sections, and a fetch under way still shows its answer when the selection changes (GH-2077)
- `[History]` A failed fetch's error goes once Show is pressed again, where it stayed beside the
  loading indicator until the retry answered (GH-2078)
- `[History]` A failed fetch is told by the backend's reason, or by its status when the backend
  gave none, as the explorer already does; the message no longer begins with the request URL
  (GH-2082)
- `[Meteogram]` `[Widget]` A failed forecast is told by its status and the backend's reason,
  `Backend error 422: station: ...`, or by its status alone, with its status text where the
  connection carries one, when the backend gave none. The meteogram showed the error body as raw
  JSON, or a proxy's HTML page, and the widget left the reason out (GH-2084)
- `[History]` The Selected stations overview lists the stations the histories shown were fetched
  for. It listed the current selection, so after choosing other stations it named them above the
  histories of the ones fetched before (GH-2080)
- `[Explorer]` The table starts again at its first page when a Fetch answers, a query's result comes
  in or query mode is left. The page chosen in the rows shown before was kept against the new ones,
  and where they had fewer pages the table showed empty until the pager was used (GH-2075)
- `[Stations]` A station without a region, such as every DWD MOSMIX station, is labelled by its
  name and id in the station picker and on the map, as `JAN MAYEN (ID: 01001)`, where it read
  `JAN MAYEN (ID: 01001, null)` (GH-2046)
- `[Stations]` A station without a name or position, such as the postcodes dwd/derived
  `climate_correction_factor` has for stations, is labelled by its id, `ID: 01067` in the station
  picker and `01067` on its chip, where it read `null`, and left off the map, where it was drawn at
  0°N 0°E. Choosing one no longer fails the explorer's station details table, or the point an
  interpolation takes from its station (GH-2098)
- `[Explorer]` A query still running when a Fetch answers no longer replaces the new rows with its
  result: the table showed the query result of the rows fetched before under the new request, and
  CSV and JSON downloads saved it (GH-2072)
- `[Explorer]` A query's timestamps and dates read as the REST API writes them, times and intervals
  as text, integers and decimals as numbers -- an integer or a DECIMAL(p,0) past 2^53 as its digits
  -- in lists, structs and maps too. They came as epoch milliseconds, which failed the table's
  timestamp cell, BigInts, microsecond counts, unscaled integers or Arrow objects (GH-2068, GH-2071)
- `[Explorer]` The column picker and the query panel describe the rows the table shows, and follow
  the selected mode only while it is empty. Selecting another mode without fetching reset the picker
  to that mode's columns, hiding the `taken_station_ids` of interpolated rows, or the
  `taken_station_id` of summarized rows, still shown (GH-2069)
- `[Explorer]` The column picker offers every column the rows carry, a wide table's parameters, an
  interpolation's `distance_mean` or a query's `avg_value`, and the table and copies show them
  unless unticked. Only the nine fixed columns were known: a wide table showed empty `parameter`,
  `value` and `quality` columns and no measurement, and a query's own columns never showed (GH-2074)
- `[Explorer]` The chart's PNG, JPEG and SVG downloads save the facets, stacked into one image, when
  the graph is faceted by parameter, and are offered only while a chart is shown. Faceted, or with
  no chart shown, they saved nothing, without a word (GH-2067)
- `[Explorer]` A query's NaN and infinities, `'nan'::DOUBLE` or `value / 0.0`, are missing values,
  as the REST API has none: the table and copies show them empty, a CSV download writes nothing
  and a JSON download null. The CSV wrote `NaN`, `Infinity` or `-Infinity` where the JSON wrote
  null (GH-2111)
- `[History]` A number of 0 shows as 0 in the device, geography and missing data tables, where it
  showed as `-`: a station or sensor at 0 m, a latitude or longitude of 0, a missing count of 0.
  `-` is kept for a value the backend has none for (GH-2100)
- `[History]` A station's card is named by the name the station holds now, as its name history
  gives it, where it showed no name whenever the name section was fetched, which it is by default.
  The name is shown once, beside the station id, and no longer repeated in a row of its own below
  (GH-2092)
- `[Explorer]` The query panel's "Available columns" lists the columns of the rows it queries, in a
  download's order: a wide table's parameters, and an interpolation's `distance_mean` or a summary's
  `distance`. It listed the mode's fixed columns, among them a `quality` that interpolated and
  summarized rows lack, and a wide table's `parameter` and `value`, which a query written from the
  hint then failed on (GH-2109)
- `[Explorer]` Sorting the table keeps rows without a value in the order they came, last in either
  direction, in every browser. Firefox reversed them, and the copies and downloads wrote that order
  (GH-2112)
- `[Explorer]` A query's row without a timestamp shows an empty timestamp cell and is left out of
  the chart. The table failed to draw, and the chart placed the row at 1970-01-01 (GH-2103)
- `[Explorer]` A query's struct under one of the table's own column names, such as `value`, shows as
  the JSON text the copies and downloads write, as it does under a name of the query's own, where
  it showed `[object Object]` (GH-2110)
- `[Explorer]` The chart draws a series per station for the rows of stations fetched, whatever mode
  is selected since. Selecting interpolation or summary without fetching again merged the stations
  into one series per parameter, zig-zagging between their values, labelled `interpolated` when
  faceted (GH-2097)
- `[Explorer]` A chart image chosen while the chart is still being drawn is saved once it is drawn.
  It saved an empty chart, or a stacked facet image with an empty panel, and reported it
  downloaded (GH-2106)
- `[Explorer]` Run Query is unavailable from the moment a query is run, and runs the query as it
  read when pressed. A run and the syntax check share one start of DuckDB and one load of the
  table: pressed twice, or with the query edited while DuckDB started, the table could be loaded
  twice at once and the query run on rows held twice or on none (GH-2104)
- `[Explorer]` A query left by Cancel, or by a Fetch, changes nothing when it answers: its result
  replaced the rows Cancel had handed back, its error showed the next time query mode was entered,
  and Run Query stayed disabled and loading until it answered, or turned idle under a newer run.
  DuckDB failing to start is told by the run, with its reason (GH-2096)
- `[Explorer]` Leaving the Explorer within half a second of editing a query no longer starts a
  DuckDB database for its syntax check, which stayed running in the browser until the page was
  reloaded; a database still starting as the panel goes is ended once it has started (GH-2108)
- `[Explorer]` A query's VARINT reads as its integer, where it came as DuckDB's bytes, but for
  one that is a MAP's own key or value. The query panel notes that the browser's DuckDB misreads
  BIT, TIME WITH TIME ZONE (dropping the offset) and UHUGEINT values of 2^127 or more (turning
  them negative), and that `CAST(column AS VARCHAR)` reads them as text (GH-2102)
- `[Explorer]` A query's row whose timestamp is not text beginning with an ISO date, such as
  `2020-01-01`, is left out of the chart: a time of day or `'n/a'` stopped the chart from being
  drawn, text such as `'1'` was drawn at a date the browser made of it, and a number, read as
  milliseconds whatever it counts, drew `epoch(timestamp)` in January 1970 (GH-2124)
- `[Explorer]` The chart draws no series or facet for rows it cannot plot, those without a value or
  a date, where each was an empty trace with a legend entry, or an empty panel; with no row to plot
  it says there is no chart data and offers no image. A large result counts only the points drawn,
  so a few among many such rows are drawn with markers (GH-2125)
- `[Explorer]` A query's MAP with DOUBLE or FLOAT keys of NaN, infinity and negative infinity keeps
  each of them, as `NaN`, `Infinity` and `-Infinity`. All three were keyed `null`, so only the
  last one's value was shown and downloaded (GH-2116)
- `[Explorer]` A query's MAP with DATE or TIMESTAMP keys of infinity and negative infinity keeps
  both, as `infinity` and `-infinity`, as DuckDB writes them. Both were keyed `null`, so only the
  last one's value was shown and downloaded (GH-2148)
- `[Explorer]` The query panel's note on the types the browser's DuckDB misreads names GEOMETRY,
  which comes as its WKB bytes, and `CAST(column AS VARCHAR)` reads it as text (GH-2134)
- `[Explorer]` The query panel's table has every column any row carries, each numeric when all
  its values are numbers. A column null in the first row, such as `value` or `quality`, was text,
  so `avg(value)` failed, and a column the first row lacked was missing from the table (GH-2136)
- `[Explorer]` The query panel runs a query whatever columns it returns, and notes those it lacks
  against the rows queried. It refused every query without `parameter`, `value` and `quality`, so
  none could run on wide, interpolated or summarized rows, nor an aggregate on any. Example queries
  are offered only where the rows carry the columns they read (GH-2122)
- `[Explorer]` A query that fails or is refused hands the table back to the fetched rows, where the
  table went on showing the previous query's rows under the new query's error, as if they were its
  output (GH-2138)
- `[Explorer]` Cancel, or a Fetch, stops the query under way in the query panel, where DuckDB ran it
  on to its end and the next run, and the syntax check, waited behind it. The syntax check no longer
  waits for a run's query either (GH-2143)
- `[Explorer]` A chart changed while its facets are still being drawn shows the last change in
  every facet. The drawing under way went on to the facets it had left with what it read at its
  start, such as a trendline unticked since, over the newer drawing (GH-2131)
- `[Explorer]` A chart image chosen after the chart failed to draw, as when Plotly failed to load,
  draws the chart again and saves it, or says the chart could not be drawn. It saved an empty
  figure and reported it downloaded (GH-2140)
- `[Explorer/History/Stripes/Meteogram]` The station map shows the markers of the current station
  list only. A list that changed while the markers were still being built could leave the previous
  list's markers on the map, and clicking one selected a station of that list (GH-2132)
- `[Explorer]` A station without a position, such as a postcode of dwd/derived
  climate_correction_factor, is no longer offered as the point to interpolate or summarize for,
  where choosing it left Fetch disabled with nothing saying why (GH-2133)
- `[Explorer/History/Stripes/Meteogram]` The station map's centre button counts only the selected
  stations it can show. Choosing only stations without a position no longer switches it to "Center
  on all stations" with nothing to centre on: it stays disabled until a chosen station has a
  position (GH-2133)
- `[Explorer]` Sorting a query's column that holds both numbers and text keeps them apart, the
  numbers before the text in ascending order and after it in descending. The rows, copies and
  downloads came in an order each browser's sort made up (GH-2126)
- `[Explorer]` The column picker is disabled and offers no columns while the table is empty, where
  it offered `parameter`, `value` and `quality` whatever the shape setting (GH-2115)
- `[Explorer]` A query's integers past ±2^53, which come as their digits, sort by their value among
  the column's numbers, where they sorted as text: `10000000000000000000` before
  `9007199254740993` (GH-2153)
- `[Explorer]` The query panel refuses a query of more than one statement, in the syntax check and
  in Run Query, before any of it runs. DuckDB ran each statement, so one after the SELECT, such as
  `SET` or `COPY`, ran unchecked (GH-2139)
- `[Explorer]` A query ending in a `;` or a `--` comment passes the syntax check. Its check failed
  with a syntax error, which kept Run Query disabled for a query DuckDB runs as typed (GH-2165)
- `[Explorer]` Entering query mode after a Fetch checks the query again against the new rows. The
  syntax error shown, or its absence, was the answer for the rows fetched before, which could keep
  Run Query disabled for a query that was fine for the new rows (GH-2142)
- `[Explorer]` Faceted, each parameter's chart counts its own points towards the 500 above which a
  chart is drawn without markers and hovered point by point. All facets' points were counted
  together, so six facets of 100 points each lost their markers (GH-2158)
- `[Explorer]` The chart's series keep their colours and legend places when the table is sorted.
  They followed the table's sort, so sorting by value could swap two stations' colours (GH-2159)
- `[Explorer]` The chart places a query's timestamp text without an offset, as `2020-01-01 00:00`,
  at that time in UTC, as the fetched rows are. The browser read it as its own local time, an hour
  or more away from the row it came from. Text with a space before the time or an offset of hours
  alone is placed the same in every browser, and a date or time that does not exist, as
  `2020-02-30`, is left out where it was drawn in the next month (GH-2157)
- `[Explorer]` The chart plots only a query's values that are numbers, and integers past ±2^53,
  which come as their digits. Other text under `value`, as from `CAST(value AS VARCHAR)`, is left
  out: the trendline added it up as text and drew nothing but its legend entry, and text that is no
  number, as `'n/a'`, turned the y axis into categories (GH-2156)
- `[Explorer]` The parameter statistics take only rows that carry a `parameter` and a `value` that
  is a number or missing. A wide table, or a query result with its own columns such as `avg_value`,
  shows no statistics, where it showed a row for an undefined parameter, or for an empty dataset,
  counting nothing (GH-2161)
- `[Explorer]` A chart that fails to draw, as when Plotly fails to load, says so in the chart area,
  with a Retry button that tries to draw it again. The chart area stayed empty without a word
  (GH-2169)
- `[Explorer]` A chart image whose export fails, such as a stack of many facets past the browser's
  canvas size, says the image could not be saved. Nothing was saved and nothing said so, or for
  such a stack, an empty PNG or JPEG was saved and reported downloaded (GH-2170)
- `[Explorer/History/Stripes/Meteogram]` Collapsing the station map, or leaving the page, while its
  markers are still being built no longer adds them to the removed map, which could throw an error
  into the browser console (GH-2155)
- `[Stripes]` The station map stays centred on all stations once "Center on all stations" is
  pressed, where it could move back to the chosen station by itself and undo the user's pan and
  zoom (GH-2164)
- `[Explorer/History/Stripes/Meteogram]` The station map no longer writes a warning holding the
  whole selection to the browser console each time the selection changes (GH-2168)
- `[Explorer/History/Stripes/Meteogram]` A station map whose markers cannot be built, as when the
  app was redeployed under an open tab, says so above the map and asks for a reload. The map stayed
  empty without a word (GH-2185)
- `[Stripes]` The stripes are labelled with the years the backend gives in a browser west of UTC,
  where every stripe's year, as its hover and the first and last years shown give it, was one year
  early (GH-2184)
- `[Stripes/Meteogram]` Stripes or a meteogram that fail to draw, as when Plotly fails to load,
  say so in the chart area, with a Retry button that tries to draw them again, and a stripes image
  whose export fails says the image could not be saved. The chart area stayed empty, and a failed
  image saved nothing, without a word (GH-2186)
- `[Explorer]` A Fetch of values, interpolated or summarized data that fails with the 500 the
  backend now gives where it or the source failed is asked for once, and its error is told at once,
  where the app asked a second time. So is one the browser's connection drops before any answer.
  A 502, as the app's server gives where the backend cannot be reached, a 503 or 504 from a proxy,
  or a 408, 409, 425 or 429 is still asked for once more (GH-2278, GH-2315)
- `[Explorer/History/Stripes/Meteogram/Widget]` A request for stations, a station history,
  stripes or forecast runs that fails with the 500 the backend now gives where it or the source
  failed is asked for once, where the app asked a second time and doubled the work behind it. So is
  one the browser's connection drops before any answer. A 502, 503 or 504, or a 408, 409, 425 or
  429 is still asked for once more, which fills a station list such a passing failure hit
  (GH-2298, GH-2315)
- `[Explorer]` The interpolation and summary's station picker asks for the station list once on a
  change of dataset, and not again for a parameter ticked or unticked while another stays ticked,
  where it asked more than once and the backend built the whole list for each (GH-2314)
- `[Explorer]` The skip threshold goes down to 0.05, where it went down to 0, which the backend
  now refuses (GH-2334)
- `[Explorer]` Where the station list of the interpolation and summary's station picker could not
  be loaded, the picker says so and offers Retry, where it stayed empty without a word (GH-2332)
- `[Explorer]` Where the station list of the interpolation and summary's station picker holds no
  station with a position, as for DWD derived's `climate_correction_factor`, whose stations are
  postcodes, or holds none at all, the picker says so, where it stayed empty without a word
  (GH-2356)

### Security

- `[Build]` The three `brace-expansion` advisories (2 high, 1 moderate: denial of service through
  recursion and quadratic expansion) are resolved with 5.0.12. `braces` and `node-forge` stay in
  `pnpm audit`: neither has a fixed release yet, and both are build and dev-server tooling that
  the built app does not ship (GH-2405)

## [0.17.0] - 2026-09-29

### Changed

- `[Stations]` Stations carry `elevation` where they carried `height`, as the backend now returns
  them; the history page labels it "Elevation (m)" and "Station elevation" in English (GH-2024)
- `[Stations]` Stations carry `region` where they carried `state`. English labelled the field
  "State" and every other locale a federal state -- "Bundesland", "Kraj związkowy", "Land" -- which
  most providers' regions are not; each now uses its own word for region (GH-2026)
- `[Explorer]` Values carry `timestamp` where they carried `date`: the column is headed
  `timestamp`, and the example queries group and order by it (GH-2028)
- `[Explorer]` A saved or shared link naming a parameter renamed for 1.0 -- `wave_height_sign`,
  say -- drops it, and with no parameter left the page selects the whole dataset; link the new
  name instead (GH-2032)

### Fixed

- `[Glossary]` `count_weather_type_hoar_frost` -- DWD's *Reif* -- was labelled as rime, a different
  deposit, in English ("rime"), German (*Raureif*), Low German (*Ruhreep*), Czech (*námraza*),
  Polish (*szadź*) and Italian (*galaverna*), and ambiguously in French (*givre*). Each now names
  hoar frost: *Reif*, *Riep*, *jíní*, *szron*, *brina*, *gelée blanche* (GH-2032)
- `[Glossary]` DWD's sampled snow depth and its water equivalent were labelled in every language as
  snow beyond the measuring range. They are the snow cut out as a sample to measure its water
  equivalent, and now read as such -- "Snow depth (sample)", German *Ausgestochene Schneehöhe*
  (GH-2034)
- `[Glossary]` The German, Low German and Luxembourgish labels for `precipitation_type_flags`
  borrowed the English "Flags" -- *Niederschlagsart-Flags* -- where each catalog calls a flag
  *Kennung* or *Kennen* in its quality entries. They now use that word (GH-1919)

### Security

- `[Build]` The 11 `pnpm audit` advisories (3 high, 8 moderate) are resolved: ReDoS and prototype
  pollution in Tiptap, script bypasses in `svgo`, and denial of service in `js-yaml`, `qs`,
  `devalue` and `undici`, plus a file read in the dev-only `vitest`. Dependencies are refreshed
  within their ranges -- `@nuxt/ui` 4.11, `vue` 3.5.43, `zod` 4.6 -- and `pnpm audit` is clean
  (GH-2049)

## [0.16.0] - 2026-09-18

### Added

- `[Tests]` The catalogs are checked against the backend the app runs on, rather than from the
  Python suite by reading `app/`. Every canonical parameter, every unit type and every provider has
  to be nameable here in eleven languages, and the app's own unit tests cannot notice one being
  added upstream: they read the catalogs and hold the locales to each other, so a new name in the
  backend leaves every catalog untouched and the parity green while the name falls back to a
  prettified English id in all eleven. `tests/e2e/i18n-coverage.spec.ts` asks `/api/glossary` for
  the names and the quantities and `/api/coverage` for the providers, which loses nothing -- the
  glossary serves the same 23 unit types the converter knows -- and the E2E workflow already runs
  on a change to `src/wetterdienst/**`, so an addition there still trips it
- `[Explorer]` An elevation for the point an interpolation or summary answers for, in metres above
  sea level, beside the coordinates. Air temperature falls about 0.65 K per 100 m, so a point in a
  valley and one on the ridge above it get different answers from the same stations; left empty,
  the readings are used as they come. Choosing the point by station fills it with that station's
  own height, a station naming its altitude as well as its position, and the field is shown either
  way so that a height is never carried without being seen

### Fixed

- `[Meteogram]` Wind barbs convert metres per second to knots the way the API does, a knot being a
  nautical mile -- 1852 m exactly -- per hour. Rounded to `1.944`, a speed sitting within 0.008% of
  a barb boundary or of the 2.5 kt calm threshold could be drawn as the next barb up from the one
  the value warrants

## [0.15.0] - 2026-09-04

### Added

- `[Glossary]` Names in all eleven languages for the twelve parameters the backend adds with the
  new DWD POI network -- the previous-day extremes (`temperature_air_max_2m_yesterday`,
  `wind_gust_max_yesterday`, `wind_speed_rolling_mean_max_yesterday` and their siblings), the
  12-hour extremes, the two past-weather codes and `radiation_sky_short_wave_direct_intensity`.
  The previous-day ones follow the phrasing `sunshine_duration_yesterday` already set in each
  locale -- "Vortag", "veille", "giorno precedente" -- rather than the "(last 24 h)" wording,
  since the value covers the previous calendar day and not a rolling window. The measured
  `evapotranspiration_last_24h` is labelled apart from the potential evapotranspiration it sits
  next to, which is what the two names mean

## [0.14.1] - 2026-08-31

### Fixed

- `[App]` Every page rendered nothing at all -- not even its own headings -- until the backend
  answered, most visibly on the Explorer. `useFetch` was awaited at the top level of `app.vue`,
  of the parameter selection and of the glossary page; with server-side rendering off, an async
  `setup()` suspends the surrounding boundary, so the version request blanked the whole app and
  the coverage request blanked whichever page asked for it. None of the three is awaited now: the
  page renders immediately, the provider and network selects show as loading while coverage is in
  flight, and the glossary's own loading state -- which the await had made unreachable -- appears
  again. The Explorer only showed this on a cold load, since a coverage answer already in the
  cache resolved the await at once
- `[Build]` The Coolify deploy step has failed on every run since 2026-08-17, so no release or
  nightly has reached the live app since -- which is why a published version could sit in GHCR
  while the running site stayed on the one before it. Coolify moved `/api/v1/deploy` from GET to
  POST and left the GET route answering `405 This endpoint has changed to a POST request.`, which
  `curl --fail` turned into an exit 22 after the image had already been built and pushed. The
  deploy call now uses POST

## [0.14.0] - 2026-08-31

### Added

- `[Glossary]` Names in all eleven languages for the twelve climate-index parameters the backend
  now serves, and for the two datasets carrying them. The threshold indices keep the term each
  language actually uses -- `Eistage`, `IJsdagen`, `Jours sans dégel`, `Dni mroźne` for the same
  quantity -- while the counted-threshold ones follow the phrasing already there for
  `count_days_precipitation_height_ge_1mm`, down to the decimal comma every locale but English
  writes
- `[Glossary]` Names in all eleven languages for the fifty phenological phases the backend serves
  with the new DWD phenology network -- `phenology_flowering_beginning`,
  `phenology_leaf_unfolding_beginning`, `phenology_harvest` and the rest. A phase is a day of the
  year on which something happened rather than a measured quantity, so the labels name the event
  and which end of it the day marks ("Flowering, start", "Blühbeginn", "Floraison, début") instead
  of the quantity-and-interval phrasing the rest of the catalog uses. The plant a phase was
  observed on is the dataset rather than the parameter, and those 110 names are not translated
  yet: they fall back to the prettified id, so "Annual Common Hazel" reads the same in all eleven
  languages until someone with the botanical vocabulary fills them in
- `[Explorer]` The interpolation settings show one field per search radius -- one for the
  parameters that vary slowly across a region, one for those that decorrelate faster -- where a
  single "Default (all)" box stood before. That box wrote a `default` key the backend has stopped
  accepting, and which never meant what it looked like: it replaced the shorter radius of every
  heterogeneous parameter along with the fallback, so setting 30 km there gave precipitation, fresh
  snow and visibility 30 km too. A radius left untouched is not sent at all, so a self-hosted
  instance configured through `WD_TS_GEO_STATION_DISTANCE_*` keeps its own. The hint below the
  fields says what the heterogeneous number means now that the backend scales it with the
  resolution: the value applies at hourly resolution and is scaled from there, times 0.75 at the
  minute resolutions and times 2 from daily upwards

### Fixed

- `[Explorer]` The CSV, Excel and JSON download in summary mode requested `/api/summary`, which is
  not a route -- nothing came back. The endpoint is `/api/summarize`, as the data view itself
  already used
- `[Explorer]` "Add parameter" no longer sends a row before it has a name. It seeded the row with
  the literal name `new_parameter`, which the backend used to ignore silently and now rejects, so
  clicking the button and requesting data without typing a name failed the whole request

## [0.13.0] - 2026-08-19

### Added

- `[API]` The API page documents the MCP endpoint the app has been serving unannounced: what it is,
  the URL, a ready-to-paste client configuration, and that it needs no key or account. The URL is
  built from the origin the page is served from rather than hard-coded, so a self-hosted or local
  instance shows its own address and the snippet can be copied as-is. The card appears only when
  the backend reports `mcp_enabled`: the endpoint is behind an optional extra, and an instance
  installed without it would otherwise hand every visitor a client configuration pointing at a 404
- `[About]` A page at `/about` carrying what the home page used to say about the project, plus a
  proper introduction to the maintainer -- what he works on, where he is, how to reach him -- and
  the same for the co-author, with a pointer to the full contributor list. Both cards render from
  one shape under a single "the people behind it" heading, so neither is a lesser layout than the
  other and no card header repeats the role beneath it. Nothing about a person is stated that
  they have not published themselves: the co-author's card carries no employer, location or age,
  because his GitHub profile gives none. Reachable from the footer and from the bottom of the home
  page
- `[About]` LinkedIn and Mastodon next to the GitHub and email buttons in the maintainer card. The
  Mastodon link carries `rel="me"`, so the profile there can verify the link back to this site, and
  wears the real Mastodon logo from simple-icons -- Lucide has no such glyph, and icons resolve
  through Iconify either way, so it adds no dependency
- `[Home]` A "what data you get" section, which is what a first-time visitor actually needs: the
  headline numbers, all 22 weather services named with their flags, and the six kinds of data
  behind them -- measurements, forecasts, water levels, radar, warnings and road weather. The
  provider list is pinned to the backend registry by
  `tests/test_app_i18n.py::test_app_home_lists_every_provider`, so a provider added
  upstream fails a test rather than quietly going unmentioned
- `[App]` `/docs` and `/openapi.json` are proxied onto this origin, so the hosted app serves the
  backend's Swagger UI as its own API reference. Only `/api/**` and `/mcp` were proxied before, and
  `/docs` on the app origin answered with the SPA shell
- `[Home]` A row pointing developers at the same data without clicking: the Python package on PyPI,
  the REST API at `/docs`, and the MCP endpoint at `/mcp`. The MCP chip says on hover that it is an
  endpoint rather than a page, because a browser GET to it answers 400 by design. The "514
  parameters" tile also leads to the glossary now, which is where each of them is explained
- `[Home]` The two open-source programmes the project runs on, as badges in a band of their own:
  JetBrains for a PyCharm licence and Anthropic for a Claude Max subscription, each linking to the
  programme and naming what it gives on hover
- `[Home]` A third line in the values statement: "Erderwärmung ist keine Meinung" / "Global warming
  is not an opinion". It is the one stance this project backs up by existing -- it serves the
  measurements, and the warming stripes are two clicks away. The solidarity line also reads LGBTQI+
  rather than LGBTQ+, in all eleven locales
- `[Glossary]` A page at `/glossary` listing every canonical parameter with what it measures and the
  unit its values come back in, searchable by name or description and filterable by quantity. It
  reads `GET /api/glossary`, which the backend has served all along without anything using it
- Curated labels for the nine locales that had none. `cs`, `da`, `de-hh`, `es`, `fr`, `it`, `lb`,
  `nl` and `pl` fell back to English before, since only `en.ts` and `de.ts` existed
- Labels for the parameters the backend has since introduced: the cloud cover and visibility
  measurement methods, the visibility class, the ground state, ice on the wet bulb, and the true
  solar time offset
- `[All pages]` Glossary labels for the new `radiation_global_intensity`,
  `radiation_sky_long_wave_intensity` and `radiation_sky_short_wave_diffuse_intensity` parameters,
  which the backend introduced for sources reporting irradiance (W/m²) rather than irradiation
  accumulated over the interval (J/cm²). Affects KNMI (10 minutes), MeteoSwiss, met.no, RMI and
  Geosphere (10 minutes and hourly), whose radiation parameters are served under the new names.

### Changed

- `[Build]` The Coolify deploy secret is `COOLIFY_APP_UUID`, not `COOLIFY_FRONTEND_UUID`, closing
  the last reference the rename had to leave behind: the name lived in GitHub settings rather than
  in this repo, so it could only follow once the secret itself had been re-created. The value is
  unchanged -- the same Coolify resource, under the name everything else already uses
- `[Build]` Dependabot watches the app's dependencies. There was no `npm` entry at all, so the
  ~50 packages under `app/` had never been offered an update by it -- only the Python side and the
  GitHub Actions were covered. Grouped into one weekly pull request, the way the Python group
  already is
- `[Footer]` The version line says `App` rather than `Frontend`. The rename below moved the
  directory, the image and the release tags, but left the one place a visitor actually reads the
  name -- so the footer went on calling the app by a name nothing else in the project uses. The
  backend half is untouched; `frontendVersion` is `appVersion`, and its counterpart is
  `backendVersion` rather than a bare `version`, since the two sit side by side
- `[Build]` The word "frontend" is gone from the rest of the app too -- the proxy and route
  comments, the parameter-label lookup chain, and the E2E guide, which told the reader to start a
  "frontend dev server" that no longer goes by that name. Two references stay on purpose: the
  `COOLIFY_FRONTEND_UUID` deploy secret, whose name lives in GitHub settings rather than in this
  repo, and the release-strategy note recording what the tags and image used to be called
- `[Build]` **Breaking for anyone pulling the image or tagging a release.** `frontend/` is now
  `app/`, and every artifact named after it followed: the image is
  `ghcr.io/earthobservations/wetterdienst-app`, releases are tagged `app-v*` rather than
  `frontend-v*`, and the workflows, Dockerfile and changelog were renamed to match. The 13
  historical tags were renamed on the remote and their GitHub Releases repointed, so the compare
  links below still resolve; the old image tags were copied to the new package, so nothing
  published becomes unpullable. A deployment pulling `wetterdienst-frontend` must be repointed --
  that package receives no further pushes
- `[Build]` `docker compose --profile app` now starts the app alone. The combined
  backend-plus-app profile is `--profile full`, because a service named `app` and a profile named
  `app` meaning something else could not both stand
- `[Build]` Node 24 (Krypton, the active LTS) everywhere. The image was on Node 25, which stopped
  at 25.9.0 and is end-of-life, and the release workflow was still on Node 20; the test workflow
  was already on 24. `engines.node` is `>=24.15.0` -- not a round number, but the floor the
  strictest dependency in the lockfile actually asks for
- `[Build]` pnpm pinned to 11.22.0 in the image, up from 11.9.0, which is what CI's `version: 11`
  already resolved to
- `[Build]` pnpm refuses dependency versions published less than three days ago
  (`minimumReleaseAge: 4320`), matching the cooldown Dependabot already applies by default to the
  other ecosystems in this repo. pnpm 11 defaults to one day
- `[Home]` The project description and the author avatars are gone from the home page, which is
  about the data now; both live on `/about`
- `[Home]` The features section is two cards rather than four, and titled for what it actually
  lists: what you can do with the data. "Multiple data sources" repeated the 22-service card, the
  `0 €` tile and the intro line; "geospatial queries" repeated the Explorer card's own pitch. What
  is left is export formats and interpolation/summarization, neither of which the page says
  anywhere else
- `[Home]` The end of the page has a structure. "What you can do with it" is a subsection of the
  data block, where it belongs, instead of a peer heading over two cards; the
  supporters are a band of their own in the same gradient as the stance above them, separated by a
  gap rather than a rule inside one box. Badges floating in bare whitespace between two structured
  blocks were what made the end of the page read as unstructured
- `[Home]` The values statement closes the page instead of sitting between the task cards and the
  data, where it interrupted the path from "what would you like to do" to "what data you get". The
  footer carries the same stance on every page regardless
- `[All pages]` Support leaves the main navigation, which is now seven entries with one rule
  between them: they are all things you do with weather data. Support is about the project, like
  About and the legal notice, so it joins them -- as a heart in the header's project links, where
  "sponsor this" is conventionally found, and as a footer link. It is in the mobile menu's bottom
  bar for the same reason it is in the desktop header
- `[Home]` Only the cards that go somewhere answer the pointer. The two feature cards lifted and
  ringed on hover exactly like the task cards above them, but nothing happens when you click one --
  a hover state is how a card promises it is a link, and those two were promising nothing
- `[All pages]` The footer carries all four statements as icons, with the full wording on hover and
  as the accessible name, rather than two of them in short form. The four now live in one `values`
  section shared with the home page, so the two places cannot drift apart
- `[All pages]` The footer is two rows split by kind -- copyright and links on one, the stance on
  its own line -- rather than one list of six items where "Love who you want" sat in the same
  register as "About", separated by the same pipe. The separators were flex siblings that cannot
  see where a line breaks, so a wrapped row ended on a dangling one; each row owns its separators
  now, and below the `sm` breakpoint the links row drops them for wider gaps instead
- `[Explorer]` The settings drawer held the app's only raw form controls -- seven `<input>` and one
  `<select>` with hand-maintained borders, padding and `dark:` variants, and none of the focus or
  accessibility behaviour the rest of the app gets from the design system. They are `UInputNumber`,
  `UInput` and `USelect` now, with min/max/step as real props, and the parameter-name field marks
  an unknown parameter with `highlight` rather than open-coded red border classes
- `[Glossary/Forecast/Widget]` Empty and no-data states use `UEmpty` instead of three differently
  styled paragraphs of muted text; the glossary shows a real loading state while fetching
- `[Parameter selection]` Follow the nested shape `GET /api/coverage` now returns. Datasets were
  listed with `Object.keys()` over the resolution, which answers `["description", "datasets"]`
  under the new shape, and the dataset was indexed as a list of parameters. Both now read through
  `datasets` and `parameters`, and the types gain `CoverageResolution` and `CoverageDataset` plus a
  `description` on `CoverageParameter`
- `[Parameter selection]` Show what the shape change makes reachable: the resolution and dataset
  selects carry the source's own description as help text, and each parameter in the menu shows its
  description beneath the label

### Fixed

- `[Tests]` The two E2E tests that reach for the API nav link match it exactly. `/api/i` had begun
  matching the home page's "REST API" link to the backend's Swagger UI as well, and Playwright's
  strict mode fails on an ambiguous locator rather than picking one
- `[de-hh]` The Hamburg locale spoke three languages at once. Sixteen strings were full Hamburger
  Platt -- "Wat jeder Parameter misst un in welke Eenheit de Weerten torüchkaamt", "Datenanfraag is
  fehlslaan" -- sitting between High German ones, and Platt is a separate language that the
  [Wikipedia article](https://de.wikipedia.org/wiki/Hamburger_Dialekt) describes as rarely spoken
  today; the living register is Hamburgisch, High German carrying the Low German layer. Fourteen
  further strings still addressed the reader as "Sie", inherited unchanged from `de`, so a reader
  met both forms. One register now: High German, "du" throughout, and the Hamburg vocabulary where
  a Hamburger would actually use it -- including the tagline, which read "för de Lüüd": the noun is
  Hamburg, the preposition and article were Low German, and the same page says "die Lüüd dahinter"
  a screen further down
- `[Explorer]` Plotly, at 1.0 MB the largest chunk in the build, was fetched and parsed as soon as
  the data viewer mounted -- before any chart existed, and regardless of the view mode, which
  defaults to the table. It is fetched the first time a chart is actually rendered now, so opening
  Explorer and reading the table no longer pays for it. Explorer is the only page that mounts the
  data viewer. This is not an initial-page-load fix: the viewer mounts after a query is run, and
  Explorer measures the same as the other pages on first load
- `[Explorer/History]` The station list was fetched twice, 332 KB each time for DWD daily climate
  summary. `useFetch` refetches on its own when its reactive query changes, and `fetchStations()`
  also calls `refresh()`; the request is driven explicitly here, so the automatic watch is off now.
  Measured in a browser against a local build: one request where there were two. Changing
  parameters with a picker open refetches explicitly, which the automatic watch used to cover --
  without it an expanded map lost its markers and stayed empty until it was reopened
- `[Explorer]` The parameter `<datalist>` was rendered inside the `v-for` over distance rows, so
  every row repeated the same element id. It is emitted once for all of them now
- `[All pages]` `cloud_cover_total_index` and `cloud_height` were labelled but no longer exist: the
  first was renamed `cloud_cover_total_measurement_method` upstream, the second has always been
  per-layer. Both labels silently stopped applying; they now name the parameters that exist
- The i18n guard covered German and English only, while nine further catalogs went unchecked --
  which is how `dataViewer.fetchError` and `dataViewer.fetchErrorToastTitle` came to be missing from
  all nine. It now checks every locale, and the glossary catalogs too
- `[All pages]` 464 of the 514 parameters the backend serves had no label and fell back to the
  prettified raw id -- "Chlorid Concentration", "Soil Moisture Winterwheat Loamysilt 00cm 60cm" --
  which reads as English whichever language was selected. All eleven catalogs now cover every
  parameter, including the agrometeorological long tail
- `[Glossary]` Parameters were listed in the order the API returns them, which is by raw id and
  bears no relation to the order of the labels on screen once those are translated. They are sorted
  by their label in the active language now, with the quantity filter's options likewise. The
  comparison is a locale collator, not the default one: Czech treats "ch" as a letter sorting after
  "h", German ignores the umlaut, and a code-point sort gets both wrong
- `[Glossary]` The quantity filter listed the backend's own ids ("energy per area", "wind scale")
  in every language, though translations existed for most of them. Six quantities had no label in
  any language at all: degree hours, dimensionless, mass per volume, significant weather, turbidity
  and wind scale. All twenty-three are named in all eleven languages now
- `[Explorer/Glossary]` Four pairs of distinct parameters shared one label in all eleven languages,
  so the picker showed two identical rows and one of each pair was labelled with the other's
  meaning: `count_days_heating_degree` is a count of days, `heating_degree_day` the summed
  temperature shortfall, and both read "Heating degree days". Same for the cooling day and cooling
  hour pairs, which `dwd/derived` serves together, and for `temperature_air_2m` against
  `temperature_air_mean_2m`, which `noaa/ghcn` serves together. The counts are named as counts now,
  and the mean temperature as a mean
- `[Glossary]` French, Spanish and Italian dropped the "soil" head noun from every covered soil
  temperature, leaving "Température maximale sous gazon (20 cm)" indistinguishable in kind from an
  air temperature. The head noun was dropped to avoid "Température du sol sous sol nu", but that
  only repeats where the cover names the soil itself, so it is kept everywhere else now
- The production image never copied `frontend/shared`, though seven components import types from
  it. Every one of those is an `import type`, which the transpiler strips before
  resolving, so the image built regardless -- and would have kept building until the first value
  exported from `shared/` turned one of those into a real import and broke the deploy instead. The
  `dev` target copies the whole of `frontend/`, so only production was ever a step away from this

## [0.12.1] - 2026-08-02

### Security

- `[Build]` Resolve all 15 `pnpm audit` advisories (1 critical, 10 high, 3 moderate, 1 low) in the
  frontend dependency tree. Refreshed transitive dependencies within their existing ranges via
  `pnpm update`, and added two scoped `pnpm` overrides for advisories that intermediate packages
  pinned below the fix: `brace-expansion` (ReDoS) to `^5.0.8` and `esbuild` (dev-server file read,
  GHSA-g7r4-m6w7-qqqr) to `^0.28.1`. `pnpm audit` now reports no known vulnerabilities.

## [0.12.0] - 2026-07-28

### Fixed

- `[API]` Return `404` for `/.well-known/oauth-*` on the app origin instead of letting the SPA
  catch-all serve a `200` HTML page there, so MCP clients such as Claude Desktop treat the proxied
  `/mcp` server as no-auth and connect without failing OAuth Dynamic Client Registration.

## [0.11.0] - 2026-07-27

### Added

- `[API]` Proxy the backend's `/mcp` (Model Context Protocol) endpoint through the frontend so it is
  reachable on the app origin (e.g. `wetterdienst.eobs.org/mcp`), preserving the streamable-HTTP
  transport (POST + SSE + the `mcp-session-id` header).

### Changed

- `[Build]` Bumped frontend dependencies within their existing ranges (nuxt 4.5, vue 3.5.40,
  tailwindcss 4.3.3, plotly 3.7, luxon 3.7.2, playwright 1.62, vitest 4.1.10, oxlint/eslint,
  and others). Bumped `@nuxt/test-utils` to 4.1.0, whose nuxt vitest environment drops the
  `vitest/environments` import and `transformMode` option deprecated in Vitest 4 (now using
  `vitest/runtime` and `viteEnvironment`), removing the deprecation warnings from the test run.
  TypeScript is held at 5.x: the current vue-tsc cannot load TypeScript 7's native compiler,
  which breaks `nuxt typecheck`.

## [0.10.0] - 2026-07-10

### Fixed

- `[Build]` Silenced the `@tailwindcss/vite` "Sourcemap is likely to be incorrect"
  warning that flooded the production build log on every CSS chunk; the plugin doesn't
  emit sourcemaps for its transform yet (upstream limitation), so the warning was
  purely cosmetic.
- `[Explorer]` Failed value requests (e.g. auth misconfiguration or upstream provider
  errors) were silently swallowed: the data viewer never inspected the fetch `error`,
  so any failure looked identical to "no query run yet", showing the generic
  "select parameters and stations" hint with no indication anything went wrong.
  The actual error message is now shown in the data viewer and as a toast.
- `[History]` Provider and network were freely selectable from all 10 supported
  providers, even though History is DWD-observation-only. The selects are now
  disabled and locked to `dwd`/`observation`; Explorer is unaffected and keeps full
  provider/network choice.
- `[Explorer]` Opening Explorer with no existing selection auto-selected daily
  climate-summary data and every one of its parameters, which made the page feel
  like it hung for a couple of seconds before becoming interactive. Provider,
  network, resolution, dataset, and parameters are now all left unset for the
  user to pick explicitly.
- `[Explorer/History]` Station map rendered as blank white space: the
  "removed the global Leaflet plugin" change below assumed `<LMap
  use-global-leaflet>` sets `window.L` itself, but it only reads it -- nothing
  ever set it, so the map's `mounted` hook threw before rendering any tiles.
  `window.L` is now set from within the map component itself (still
  lazy-loaded, so the fix doesn't reintroduce the bundle-size regression the
  removal fixed).
- `[Explorer/History]` The station picker (select menu or map) fetched the full
  station list as soon as a dataset's parameters were chosen, even before the
  user opened it. It's now fetched lazily on first open of either the select
  menu or the map, except when restoring a station preselected via a shared URL.
- `[Explorer/History]` A failed station list fetch (e.g. transient network/
  backend error) was still marked as "loaded", so reopening the picker never
  retried and the empty result looked like a confirmed "no stations found"
  instead of a failed request. A failed fetch now resets the loaded state
  (retried on next open) and shows a distinct error message.
- `[History]` `ParameterSelection`'s provider/network restriction (used by
  History to lock to DWD/observation) silently fell back to showing every
  provider/network, unrestricted, if the restricted value wasn't actually
  offered by the backend (e.g. a stale restriction or missing auth config).
  A mismatch now shows a clear error instead of a confusingly half-locked form.
- `[Explorer/History/Stripes/Meteogram]` Each page's URL-sync watcher fired
  `router.replace()` without handling a rejected navigation (e.g. one
  superseded by a subsequent `replace()` before it resolves), an unhandled
  promise rejection Vue Router is known to produce. Each call now has a
  no-op `.catch()`.

### Changed

- `[Performance]` Switched from `plotly.js-dist-min` to `plotly.js-basic-dist-min`
  (only `scatter` and `bar` traces are used across Meteogram, Explorer, and Stripes),
  cutting the lazily-loaded Plotly chunk from ~4.8 MB to ~1.1 MB (~1.45 MB to ~0.37 MB
  gzipped).
- `[Performance]` Removed the eager global Leaflet plugin: `leaflet` and
  `leaflet.markercluster` (~450 KB) were being bundled into every page's initial load,
  even pages with no map. The map components already lazy-load Leaflet themselves via
  `@vue-leaflet`'s `use-global-leaflet` mechanism, so pages without a station map (API
  docs, Impressum, etc.) no longer pay for it.
- `[Performance]` Replaced the 400×400 `favicon.ico` (actually a mislabeled PNG, 160 KB)
  with a properly-sized 128×128 version (~19 KB), used both as the browser tab icon and
  the in-page logo (rendered at 20-28px in the header and widget pages).

## [0.9.0] - 2026-07-07

### Fixed

- `[Explorer]` Parameters selector was invisible due to Vue 3 boolean prop casting:
  `showParameters?: boolean` was silently cast to `false` when not passed by the parent,
  making the field hidden in the Explorer. Fixed with `withDefaults({ showParameters: true })`.
- `[Explorer]` All parameters for the selected dataset are now auto-selected when a
  dataset is chosen (initial load and on dataset change). URL-specified parameters are
  preserved if still valid; otherwise all parameters are selected as the default.

### Added

- `[Explorer]` The date range selector is now marked required for providers that need a
  date range for value queries (e.g. MET Norway Frost), reflecting the backend's
  `date_required` coverage flag instead of always showing "optional".
- `[Explorer]` When a date range is required and stations are selected, the date range
  auto-fills from the min start date / max end date across the selected stations
  (stations still collecting data are treated as ending today).

## [0.8.0] - 2026-07-06

### Added

- `[Meteogram]` Forecast model run (`issue`), horizon filter (`horizon`), visible panels
  (`panels`), and compact mode (`compact`) are now synced to the URL. Sharing or
  bookmarking the page restores the full view state.
- `[Stripes]` `show_timeseries`, `show_trendline`, and `show_source` toggles are now
  persisted in the URL, consistent with the other `show_*` parameters already synced.
- `[Explorer]` Data-settings toggles (`shape`, `humanize`, `convertUnits`, `dropNulls`,
  `skipEmpty`) are now persisted in the URL so the selected data view is shareable.

### Changed

- `[Explorer]` Provider/network combinations that require authentication are now hidden
  from the parameter selector unless credentials are both present (`configured`) and
  verified (`valid`) by the backend. This prevents selecting a provider that cannot be
  used without a working API key.

## [0.7.0] - 2026-07-02

### Added

- `[i18n]` Full internationalisation foundation: 11 locales (de, de-hh, en, fr, es, it, pl,
  nl, cs, da, lb) covering every page and component. Language switcher in the settings panel
  with flag icons. i18n key linting added to CI.
- `[i18n]` Hamburg-slang German locale (Hamburgisch / `de-hh`) with regional idioms.
- `[i18n]` Luxembourgish (`lb`), Danish (`da`), Dutch (`nl`), Czech (`cs`), Polish (`pl`),
  Italian (`it`), Spanish (`es`), and French (`fr`) translations.
- `[Settings]` Persistent settings store (Pinia, Zod-validated) for unit system, theme,
  language, and climate-stripes display toggles — survives page reloads via localStorage.
- `[Home]` Friendly task-oriented home page replacing the generic landing screen.
- `[Explorer]` Beginner-friendly preselection flow replaces the previous Simple/Expert mode
  toggle; the next required field is highlighted to guide users through the selection.
- `[Explorer]` Friendly parameter glossary so users can identify what each dataset parameter
  means without domain knowledge.
- `[Meteogram]` Optional map-based station picker on the meteogram page (lazy-loaded station
  list, single-select, collapsible). Visual "or choose on map" divider makes the option
  discoverable.
- `[Meteogram]` MOSMIX model run selector: available runs are fetched live from the
  `/api/issues` endpoint and presented in a dropdown; defaults to the latest run.
- `[Meteogram]` Forecast horizon selector (`24h | 3d | 7d | All`) in the chart toolbar.
  Clips the x-axis, tick labels, day annotations, midnight separators, and the "now" marker
  to the chosen window. Resetting zoom also clears the horizon to All. Translated across
  all 11 locales.
- `[Legal]` Legally-structured Impressum page with operator address and inclusive/
  anti-fascist values statement.
- `[Explorer]` Interpolation and summary modes now display a one-liner description beneath
  the mode selector and a collapsible "How it works" panel. Interpolation explains the
  Delaunay triangulation approach (synthetic estimate at exact coordinates); summary explains
  the nearest-neighbour lookup (real measurement from the closest station with data). The
  contrast between estimated and measured values is explicit. DE/EN translated; other locales
  fall back to EN.

### Changed

- `[Meteogram]` Replace the custom debounced-API station search (with 2-character minimum
  and manual portal/positioning code) with a `USelectMenu` that loads all MOSMIX stations
  once and filters client-side. All station dropdowns (Meteogram, Explorer, Climate Stripes,
  Interpolation/Summary) now use `virtualize` for virtual-scrolled rendering so only visible
  rows are in the DOM regardless of list size.
- `[History]` History page now uses the shared `ParameterSelection` component (with
  `:show-parameters="false"`) instead of inline provider/network/resolution/dataset
  dropdowns, ensuring consistent behaviour and styling with the Explorer.
- `[All pages]` Unified page header structure: centred `h1` title with a gray subtitle
  paragraph across all pages. Station selection cards renamed to "Data Source" /
  "Datenquelle". Stripes and Support pages restructured for consistency.
- `[All pages]` Lucide icons added to all card headers, action buttons, empty states, and
  status elements throughout the app (including the `ParameterSelection` component).

### Fixed

- `[Meteogram]` Fix x-axis tick labels overlapping on narrow mobile screens. Tick interval
  is now chosen based on actual chart pixel width; day-name annotations shorten to
  weekday-only when a day occupies fewer than 44 px.
- `[Meteogram]` Fix wind barb artefacts appearing when zooming the chart.
- `[Meteogram]` Replace overflowing summary metrics cards with a compact single-row stat
  strip that works at all viewport widths.
- `[Meteogram]` Fix OpenStreetMap tiles not loading due to a missing `Referer` header.
- `[Meteogram]` Fix map centre-toggle button label not updating after the first click.
- `[Meteogram]` Fix toolbar overflow on narrow screens: panel toggles and horizon selector
  are grouped as a wrapping left block; right-side controls gain `shrink-0`. Timezone label
  and compact toggle text hide below the `sm` breakpoint.
- `[Meteogram]` Fix poor touch experience on mobile: Plotly defaults to pan mode on touch
  devices, preventing pinch gestures from conflicting with page scroll.
- `[i18n]` Tag English locale as `en-GB` to match British copy and flag.
- `[Meteogram]` Fix `selectedIssue` not resetting when switching stations — stale run from
  the previous station no longer bleeds into the next fetch.
- `[Stripes]` Fix display toggles (title, years, source, data availability, timeseries,
  trendline) not persisting across page reloads; they are now written back to the settings
  store on every change.
- `[E2E]` Fix strict mode violation in Playwright navigation test — stripes link selector
  now scoped to the navigation element to avoid matching the home page card.
- `[Mobile]` Fix settings inaccessible on mobile — replace non-functional `UPopover` inside
  the fullscreen overlay with a direct link to `/settings`.
- `[Explorer]` Fix mode/station/data-source cards collapsing when switching dataset or
  provider/network — show them as soon as a dataset is selected instead of requiring
  parameters to be chosen first. Also prevent stale coverage data from blocking the
  resolution and dataset dropdowns during a network-coverage reload.
- `[Explorer]` Add friendly EN/DE labels for all missing dataset names across every
  provider: `weather_phenomena_more`, `water_equivalent`, MOSMIX-S/L, ICON, ICON-EU,
  urban-climate datasets, DWD derived products, IMGW datasets, and the generic
  `data` dataset used by NOAA, Geosphere, ECCC, and others.
- `[Footer]` Move FE/BE version display from the header to the footer; show as a
  two-row layout with coloured "Frontend" / "Backend" labels and muted version numbers.

## [0.6.0] - 2026-06-18

### Added

- Add Meteogram page with DWD MOSMIX hourly forecast visualization (temperature & dew point, wind speed & gusts with meteorological wind barbs, precipitation by phase, cloud cover by altitude, atmospheric pressure)
- Timezone-aware day/night bands derived from station coordinates via SunCalc and tz-lookup
- Compact overview mode with emoji weather icons, min/max temperature and precipitation per day
- Summary metrics cards (min/max temp, total precip, max gust, avg cloud cover, pressure range)
- Interactive panel visibility toggles for each chart panel
- Embeddable widget page at `/widget?station=XXXXX` with minimal chrome for iframe embedding; supports `?theme=dark|light`
- Widget link button in meteogram chart header to open the current station as a widget in a new tab

## [0.5.0] - 2026-06-09

### Added

- Sync history page form state (resolution, dataset, stations, sections) with URL query parameters for shareable links
- Add collapsible about section to history page explaining available history sections and DWD-only availability
- Add history endpoint and usage example to the API reference page
- Add full-screen overlay mobile navigation with fade and slide transition, including nav items, external links and theme toggle
- Set green as fixed primary color via `app.config.ts`
- Chore: update @duckdb/duckdb-wasm and @vitest/expect versions

### Removed

- Remove primary color picker from header
- Remove `ColorModeSelect` and `PrimaryColorSelect` components, inline color mode toggle directly in header
- Remove separate `frontend.dev.Dockerfile`; merged into a single `frontend.Dockerfile` with named `base`, `deps`, `dev`, `build`, and `prod` targets

### Changed

- `compose.yml` updated to use `docker/frontend.Dockerfile` with `target: dev`
- CI workflow updated to build with `target: prod`

### Fixed

- Add `confirmModulesPurge: false` to `pnpm-workspace.yaml` to prevent pnpm aborting with no-TTY error when restarting the dev container
- Replace `0.0.0.0` with `localhost` as default API base URL to fix Chrome blocking connections to `0.0.0.0` (Private Network Access)
- Delete `ColorModeSelect` component tests that referenced the removed component, fixing typecheck failure
- Override `semver@6` → `^7` and `apache-arrow>@types/node` → `^25` in `pnpm-workspace.yaml` to remove packages flagged by `trustPolicy: no-downgrade`, fixing `pnpm typecheck`

## [0.4.0] - 2026-02-17

### Added

- Add timeseries and trendline overlays to stripes visualization
- Add image download in PNG, JPG, and SVG formats for stripes
- Add collapsible settings with toggleable display options (title, years, source, data availability)
- Add DuckDB query component for direct SQL querying on data

### Changed

- Use new backend API endpoint for climate stripes data
- Reorganize stripes UI with collapsible settings section
- Match layout of API page with other pages for consistency
- Stripes: Fix dimensions for image download

### Remove

- Remove image response handling and related query interface

## [0.3.0] - 2026-02-05

### Added

- Add station history page

### Changed

- Fix setting interpolation and summary settings
- Unify data fetching logic across all pages

## [0.2.0] - 2026-01-22

### Added

- Add header version badge showing frontend (FE) and backend (BE) versions
- Add parameter label format selector to `DataViewer` with support for dataset and resolution prefixes

### Changed

- Sync stripes page state with URL (station, kind, options) to keep selection in address bar and enable direct linking
- Replace Getting Started card with a collapsible section in the explorer view for a cleaner UI
- Make backend API base URL configurable via `NUXT_PUBLIC_API_BASE` / `API_BASE` and include its origin in CSP
  `connect-src`
- Minor refactoring across app, explorer, and config files

## [0.1.0] - 2026-01-04

### Added

- Initial release: Modern Nuxt.js-based web application providing interactive data exploration, comprehensive settings
  interface for all API parameters, climate stripes visualization, theme customization, and enhanced user experience
- Add Andreas Motl to authors list
-

[Unreleased]: https://github.com/earthobservations/wetterdienst/compare/app-v0.73.0...HEAD
[0.73.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.72.0...app-v0.73.0
[0.72.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.71.0...app-v0.72.0
[0.71.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.70.0...app-v0.71.0
[0.70.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.69.0...app-v0.70.0
[0.69.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.68.0...app-v0.69.0
[0.68.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.67.0...app-v0.68.0
[0.67.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.66.0...app-v0.67.0
[0.66.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.65.0...app-v0.66.0
[0.65.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.64.0...app-v0.65.0
[0.64.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.63.0...app-v0.64.0
[0.63.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.62.0...app-v0.63.0
[0.62.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.61.1...app-v0.62.0
[0.61.1]: https://github.com/earthobservations/wetterdienst/compare/app-v0.61.0...app-v0.61.1
[0.61.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.60.0...app-v0.61.0
[0.60.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.59.0...app-v0.60.0
[0.59.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.58.0...app-v0.59.0
[0.58.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.57.0...app-v0.58.0
[0.57.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.56.0...app-v0.57.0
[0.56.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.55.0...app-v0.56.0
[0.55.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.54.0...app-v0.55.0
[0.54.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.53.0...app-v0.54.0
[0.53.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.52.0...app-v0.53.0
[0.52.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.51.1...app-v0.52.0
[0.51.1]: https://github.com/earthobservations/wetterdienst/compare/app-v0.51.0...app-v0.51.1
[0.51.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.50.0...app-v0.51.0
[0.50.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.49.0...app-v0.50.0
[0.49.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.48.0...app-v0.49.0
[0.48.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.47.0...app-v0.48.0
[0.47.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.46.0...app-v0.47.0
[0.46.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.45.0...app-v0.46.0
[0.45.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.44.0...app-v0.45.0
[0.44.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.43.0...app-v0.44.0
[0.43.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.42.0...app-v0.43.0
[0.42.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.41.0...app-v0.42.0
[0.41.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.40.0...app-v0.41.0
[0.40.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.39.0...app-v0.40.0
[0.39.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.38.0...app-v0.39.0
[0.38.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.37.0...app-v0.38.0
[0.37.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.36.0...app-v0.37.0
[0.36.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.35.0...app-v0.36.0
[0.35.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.34.0...app-v0.35.0
[0.34.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.33.0...app-v0.34.0
[0.33.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.32.0...app-v0.33.0
[0.32.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.31.0...app-v0.32.0
[0.31.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.30.0...app-v0.31.0
[0.30.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.29.0...app-v0.30.0
[0.29.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.28.0...app-v0.29.0
[0.28.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.27.0...app-v0.28.0
[0.27.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.26.0...app-v0.27.0
[0.26.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.25.0...app-v0.26.0
[0.25.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.24.0...app-v0.25.0
[0.24.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.23.0...app-v0.24.0
[0.23.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.22.0...app-v0.23.0
[0.22.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.21.0...app-v0.22.0
[0.21.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.20.0...app-v0.21.0
[0.20.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.19.0...app-v0.20.0
[0.19.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.18.1...app-v0.19.0
[0.18.1]: https://github.com/earthobservations/wetterdienst/compare/app-v0.18.0...app-v0.18.1
[0.18.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.17.0...app-v0.18.0
[0.17.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.16.0...app-v0.17.0
[0.16.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.15.0...app-v0.16.0
[0.15.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.14.1...app-v0.15.0
[0.14.1]: https://github.com/earthobservations/wetterdienst/compare/app-v0.14.0...app-v0.14.1
[0.14.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.13.0...app-v0.14.0
[0.13.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.12.1...app-v0.13.0
[0.12.1]: https://github.com/earthobservations/wetterdienst/compare/app-v0.12.0...app-v0.12.1
[0.12.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.11.0...app-v0.12.0
[0.11.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.10.0...app-v0.11.0
[0.10.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.9.0...app-v0.10.0
[0.9.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.8.0...app-v0.9.0
[0.8.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.7.0...app-v0.8.0
[0.7.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.6.0...app-v0.7.0
[0.6.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.5.0...app-v0.6.0
[0.5.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.4.0...app-v0.5.0
[0.4.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.3.0...app-v0.4.0
[0.3.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.2.0...app-v0.3.0
[0.2.0]: https://github.com/earthobservations/wetterdienst/compare/app-v0.1.0...app-v0.2.0
[0.1.0]: https://github.com/earthobservations/wetterdienst/releases/tag/app-v0.1.0
