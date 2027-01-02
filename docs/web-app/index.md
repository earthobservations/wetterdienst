# Web app

The web app is the way into the data for anyone who would rather click than write code: pick a station on a map,
choose what to read, look at the numbers and download them.

<p><a class="docs-open-tool" href="/">Open the app</a></p>

<figure class="docs-figure">
<picture class="docs-shot docs-shot-light">
<source media="(max-width: 640px)" srcset="/shots/index/result-narrow-light.webp" width="780" height="1408">
<img src="/shots/index/result-wide-light.webp" alt="The home page of the app: its introduction, with the tools in the header and on cards, or on a phone in the tab bar at the foot" width="1100" height="720" loading="lazy" :zoom="false">
</picture>
<picture class="docs-shot docs-shot-dark">
<source media="(max-width: 640px)" srcset="/shots/index/result-narrow-dark.webp" width="780" height="1408">
<img src="/shots/index/result-wide-dark.webp" alt="The home page of the app: its introduction, with the tools in the header and on cards, or on a phone in the tab bar at the foot" width="1100" height="720" loading="lazy" :zoom="false">
</picture>
<figcaption>The home page of the hosted app.</figcaption>
</figure>

## What you can do

Three steps take you from the home page to data you can pass on.

### 1. Pick a tool

The tools are tabs in the header. On a narrow screen four of them are a tab bar at the foot, and **Menu** opens the rest. The home page answers five questions from live data, see [Ask the weather](ask-the-weather.md).

**Tip:** [Arrange tools](#arrange-tools) chooses which four the tab bar holds, and the order.

### 2. Search for a station or a place

Press **Search** in the header, or Ctrl+K or ⌘K, and type: a page, a station, a place or a section of these pages, see [Search and settings](search-and-settings.md).

### 3. Share what you see

**Share**, in the head of a tool's page, hands on the address of the view. Which tools have it is under [Share a view](#share-a-view).

## The tools

The ten tools are tabs in the header. Each has a page here: a button that opens the tool, a picture of it, the steps and an example, and then, folded, the details and the answers to a few questions.

| Tool | What it does |
| --- | --- |
| [Forecast](forecast.md) | See a multi-day forecast for your location. |
| [Explorer](explorer.md) | Find stations on the map and fetch measurements. |
| [Climate stripes](climate-stripes.md) | Your region's warming shown as colourful stripes. |
| [Radar](radar.md) | DWD's rain radar over Germany: the last two hours and the forecast for the next two. |
| [Climate of a place](climate.md) | Temperature and precipitation over the months of the year, at a station in Germany or anywhere else. |
| [Compare](compare.md) | Up to four stations or places side by side: a climate summary over the years all have. |
| [History](history.md) | Retrieve station history like name, operator, devices and parameters. |
| [Map](map.md) | Pick a station or any point on the map for its forecast, climate stripes and measurements. |
| [Heavy rainfall](heavy-rainfall.md) | DWD's design rainfall (KOSTRA) for a point in Germany: how much rain falls in a given time, and how often. |
| [Query](query.md) | SQL over the data of every provider. The query runs in your browser; the server sends only the rows it names. |

## The other pages

- [Ask the weather](ask-the-weather.md): the home page, which answers five questions from live data.
- [Search and settings](search-and-settings.md): the search of the header, the places and stations it finds, and the Settings page.
- [Reference pages](reference-pages.md): Providers, Glossary, Measurement, Methods and API.
- [Embedding](embedding.md): the forecast as a frame or an image, the climate stripes as an image and the weather warnings as a badge, for another site.
- [Run your own](run-your-own.md): the Docker images, the settings of the server, search engines, the rate limit, CORS and what the app serves itself.

## More details

<details>
<summary>

### How the app is built

</summary>

It is a Nuxt (Vue 3) app that calls the
[REST API](../usage/restapi.md) and nothing else, so everything it shows is what the API answers, with the same
[licence and credit line](../usage/restapi/answers.md) for the data. The server sends the pages that are text
(the home page, the providers, the glossary, the methods, the documentation and the like) as finished HTML, so that
a search engine or a link preview reads them without running a script; the tools (the Explorer, the Forecast, the
climate stripes, the map and the rest) are drawn by the browser, and their pages have the introduction of the tool in the
HTML. Its server serves the
pages, the documentation (`/docs`), Swagger UI (`/docs/rest-api/reference`) and proxies `/api`, `/mcp` and
`/openapi.json` to the backend, so a browser only ever calls the origin it loaded the page from.

</details>

<details>
<summary>

### The hosted instance and the languages

</summary>

The hosted instance, with the app and the backend, is at [wetterdienst.eobs.org](https://wetterdienst.eobs.org).

Every page has an address in each language (English, German, French, Spanish, Italian, Polish, Dutch, Czech, Danish,
Luxembourgish and Hamburgisch): English has none, the others are prefixed (`/de/about`); the documentation, which is
English, and the widget have one address each. The language you pick in the menu is remembered and takes you to its
address; the browser's language does not choose one (the widget falls back to it).

</details>

<details>
<summary>

### Offline

</summary>

While the browser has no connection, a notice "You are offline" stands over the page. What failed to load and has a **Retry** is asked for again when the connection returns. The browser says only that there is a network, not that the server can be reached.

</details>

<details>
<summary>

### Share a view

</summary>

Every tool whose view is kept in its address (Forecast, Explorer, Climate stripes, History, Map, Heavy rainfall, Climate and Compare) has a **Share** button in the head of its page, beside **About** where it has one (on a narrow screen an icon in the row of the title, beside the ⓘ). One press hands on what is on the screen, the same in every tool:

- **With a mouse** it puts the address of the page on the clipboard, as the address holds the view at that moment, and says "Link copied".
- **On a touch screen** it opens the share sheet of your device; where the browser has none, it copies the link.

The Heavy rainfall adds the point to the link when it is your own position, which the address never holds, and says so. The Radar and the Query keep nothing in their address, so they have no Share button.

The address of a picture of the view, for a README, a wiki or a page, is not the Share button's: it is copied where the tool shows the picture, on the Forecast, the Climate stripes and the Map (see [Embedding](embedding.md)).

</details>

<details>
<summary>

### What is in it

</summary>

The ten tools, Forecast, Explorer, Climate stripes, Radar, Climate, Compare, History, Map, Heavy rainfall and Query, are tabs in the header (the ones that do not fit are under **More**, where [My places](search-and-settings.md#my-places) is too); Providers, Glossary, Measurement, Methods, API and the Documentation are under **Reference**; the project's pages (about, support, the legal notices, the documentation) are in the footer, the same on every page.

</details>

<details>
<summary>

### On a narrow screen

</summary>

On a narrow screen (below 64 rem, 1024 px at the default text size) four of the tools are a tab bar at the foot of the screen (under the header in a window lower than 30 rem, such as a phone on its side) and its **Menu** opens the rest: a bar holds four tools and the Menu. Until you choose, the four are Forecast, Explorer, Climate stripes and Radar, and Climate, Compare, History, the Map, Heavy rainfall and Query are in the Menu's sheet.

The Menu's tab is marked, as the page you are on, on every page that is in its sheet and has no tab: a tool that is not in your bar, Providers, Glossary, Measurement, Methods and API, About, Support, the Settings and the Documentation. The home page and the legal notices mark nothing, and a tool that is in the bar marks its own tab.

</details>

<details>
<summary>

### Arrange tools

</summary>

**Arrange tools** (a link in the Menu, and a card of the Settings) lets you choose which four, and in which order: a list of all the tools, the four of the bar above a line and the ones that are only in the Menu below it, with a preview of the bar that follows the list.

The Menu lists the tools in that order, the four of the bar first, each with a short line in the bar's blue, then the ones that are only in the Menu, each with a shorter, fainter line.

Drag a tool by its handle, or press the arrow buttons on its row (they do the same, by keyboard, screen reader or single tap, and say what moved); a tool moved into the bar pushes the one at the line out of it, so the bar always has four. The choice stays in the browser.

The header of a wide screen shows the tools as tabs in the same order (the ones that do not fit are under **More**), and there the list is one list of ten, with no bar and no Menu.

</details>

<details>
<summary>

### Search

</summary>

**Search** (the button in the header, or Ctrl+K or ⌘K) goes to any page, to a station by its name or number or to a provider, and sets the theme or the language. See [Search and settings](search-and-settings.md#search).

</details>
