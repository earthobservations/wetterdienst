# Embedding

Three things of the app can be put on another page: the forecast of a station, as a frame or as an image, the climate stripes of a station, as an image, and the DWD weather warnings of a place, as a badge. An image needs no script and no frame, so it works in a README, a wiki, an e-mail or a chat message.

<p><a class="docs-open-tool" href="/meteogram?station=10147">Open the Forecast of Hamburg</a></p>

<figure class="docs-figure">
<picture class="docs-shot docs-shot-light">
<source media="(max-width: 640px)" srcset="/shots/embedding/result-narrow-light.webp" width="780" height="968">
<img src="/shots/embedding/result-wide-light.webp" alt="The widget: the forecast of Hamburg-Fuhlsbüttel as another site shows it in a frame" width="1100" height="903" loading="lazy" :zoom="false">
</picture>
<picture class="docs-shot docs-shot-dark">
<source media="(max-width: 640px)" srcset="/shots/embedding/result-narrow-dark.webp" width="780" height="968">
<img src="/shots/embedding/result-wide-dark.webp" alt="The widget: the forecast of Hamburg-Fuhlsbüttel as another site shows it in a frame" width="1100" height="903" loading="lazy" :zoom="false">
</picture>
<figcaption>The frame with the forecast of Hamburg-Fuhlsbüttel. Data: Deutscher Wetterdienst.</figcaption>
</figure>

## What you can do

Three steps put the weather of a station on your page.

### 1. Choose what to put there

The forecast of a station can be put on another page in two ways: as a **frame** (`/widget`) on a website, and as an
**image** (`/meteogram.svg`) everywhere else.

The stripes and the warnings are images too.

### 2. Copy its address

The app hands you the address of each image, for what is on your screen:

| Image | Where the button is |
|---|---|
| Forecast, `/meteogram.svg` | on the Forecast page, the icon **Copy address of the forecast image** beside the station's name, next to the one that opens the frame. It has the station, and the hours and panels the address names, once the forecast is loaded; not for an earlier run chosen from the list, or with the snow panel alone |
| Climate stripes, `/stripes.svg` | on the Climate stripes page, **Copy image address** in the **Download image** menu under the stripes (**Copy address of the stripes image** in the views with bars), once they are drawn, with their kind and window (not in the table view) |
| Weather warnings, `/warnings.svg` | on the Map, **Copy address of the warnings image** under the warnings of the place, while **Warnings** is on and the address names a place (`lat` and `lon`) in the area the Map shows warnings for (Germany and its surroundings): a point clicked on the map away from its station, or one a link names. A station clicked on the map has no place in the address, and your own position is never in it |

### 3. Put it on your page

Paste the frame, or the image, with the snippet of its section below.

## Embed the forecast on another site

| | The frame, `/widget` | The image, `/meteogram.svg` |
|---|---|---|
| For | a website that may put another page in a frame | everything that shows an image and nothing else: the README of a repository, a wiki, an e-mail, a chat message, a status page |
| Shows | the live chart of the Forecast page, which a visitor can zoom, scroll and read the values of; the day cards in a narrow frame | the same chart drawn once, as it is at the next run: it does not move and has no zoom or hover, and its texts and credits are in the image |
| Needs | the frame allowed by the site (its Content Security Policy's `frame-src`) and scripts in the frame | an `<img>`, or `![]()` in Markdown |
| Brings it up to date | the page asks the backend when it opens | the server draws the newest run, and a browser or proxy keeps it until the next run is due |
| Looks | the app's own fonts, and the visitor's setting (`theme` forces one) | a fixed `theme`, `light` or `dark`, drawn on its own paper, in the face of the system |

[The frame](#the-forecast-in-a-frame) is described first, [the image](#the-forecast-as-an-image) after it.

### The forecast in a frame

`/widget` shows the MOSMIX forecast of one station, for a website that may put another page in a frame. Pick the
station on the Forecast page, whose address ends in `?station=<station-id>`, and put this on your page, with the
address of your instance in place of the hosted one if you run your own:

```html
<iframe
  src="https://wetterdienst.eobs.org/widget?station=<station-id>&theme=light"
  title="Weather forecast"
  width="100%" height="1050"
  style="border: 0"
  loading="lazy"
  referrerpolicy="strict-origin-when-cross-origin"></iframe>
```

| Parameter | |
|---|---|
| `station` | The id of the station. Required. |
| `theme` | `light` or `dark`; leave it out to follow the visitor's setting. |

<details>
<summary>

#### What the frame holds

</summary>

`/widget` is the one page of the app that another site may put in a frame; every other page answers
`frame-ancestors 'self'`. It shows the forecast of one station and nothing else: it reads the data. Its links
(the full forecast, the project, and the credits of the data and of the weather symbols) open in a new tab, and its
buttons show the chart as a table, repeat a request that failed, draw the chart again or reload the frame.
`/widget` is open to every site on any instance, there is no setting for it.

</details>

<details>
<summary>

#### Height, theme and the site's policies

</summary>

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
  answer with a CORS header (see [Other origins (CORS)](run-your-own.md#other-origins-cors)), so nothing is drawn; the two popup tokens let its links open.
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

</details>

### The forecast as an image

`GET /meteogram.svg?station=10147` answers the chart of the Forecast page for a station of MOSMIX-L as an SVG image,
for a place that can show an image and not a page or a frame. To show it in Markdown (the README of a repository, a
wiki) or in HTML, and in the dark theme for a reader whose setting is dark (GitHub's READMEs follow
`prefers-color-scheme` in a `<picture>`):

```markdown
![Weather forecast for Hamburg-Fuhlsbüttel](https://wetterdienst.eobs.org/meteogram.svg?station=10147)
```

```html
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://wetterdienst.eobs.org/meteogram.svg?station=10147&amp;theme=dark">
  <img src="https://wetterdienst.eobs.org/meteogram.svg?station=10147" alt="Weather forecast for Hamburg-Fuhlsbüttel" width="800"/>
</picture>
```

| Parameter | |
|---|---|
| `station` | The id of the station. Required. |
| `theme` | `light` (the default) or `dark`. |
| `width` | The most the image may be wide, in px: 800 by default, 320 to 2,400. |
| `hours` | How many hours of the run it shows: 48 by default, 6 to 264. |
| `language` | `en` (the default), `de`, `fr`, `es`, `it`, `pl`, `nl`, `cs`, `da`, `lb` or `de-hh`. |
| `panels` | A list of `temp`, `wind`, `precip`, `cloud` and `pressure`; all of them by default. |

<details>
<summary>

#### The parameters in detail

</summary>

| Parameter | |
|---|---|
| `station` | The id of the station, as the Forecast page's address ends in it (`?station=10147`). Required. |
| `theme` | `light` (the default) or `dark`: the colours of the page's own chart in that scheme, on the paper of it. An image has no page behind it that is known to be light or dark, so the paper is part of it. |
| `width` | The most the image may be wide, in px: 800 by default, 320 to 2,400. The panels have a fixed height and each hour a width of 10 to 22 px, as on the page, so the chart is as wide as its hours need up to this: 48 hours fill 800 px and are no wider than 1,130 px (22 px for each hour) in a larger image. |
| `hours` | How many hours of the run, from its start, the chart shows: 48 by default, 6 to 264 (a run is 247 hours long). The page's `horizon`. All of them are in the image, however narrow it is: the page opens on as many hours as its plot holds at its spacing and scrolls to the rest, an image cannot scroll, so more hours than `width` holds at 10 px each are drawn closer, as on the page zoomed right out, and their labels, symbols and wind barbs thin out. |
| `language` | `en` (the default) or another language of the app (`de`, `fr`, `es`, `it`, `pl`, `nl`, `cs`, `da`, `lb`, `de-hh`): the words of the chart and its credits, and how days, hours and numbers are written. |
| `panels` | The panels shown, a list of `temp`, `wind`, `precip`, `cloud` and `pressure`; all of them by default. The thunderstorm band is drawn with the precipitation where a thunderstorm has a probability of 10 % or more. The snow forecast (MOSMIX-SNOW) is not drawn: it is a request of its own for a few stations in the Alps, which the widget does not make either. |

</details>

<details>
<summary>

#### Drawing, freshness and failures

</summary>

It is the page's chart, drawn once by the app's server, with no browser. The weather symbols of Yr are inline SVG
(each is defined once and placed where it is used), so the image loads nothing, and a heading with the station, the
provider's credit line, the model run and the credit that Yr's licence asks for are in the image.

The height is that of the panels, as on the page: 674 px for the five panels with the symbols (744 px with the thunderstorm
band), and a heading above and two lines of credit below. The chart starts at the run's first hour and has no line for
the moment it is, so the image is the same until the next run, and shows the hours that have passed since the run was issued, as the page's chart does.
The default image is about 70 kB of SVG, and the whole run (240 hours) at 1,400 px about 200 kB.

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
image with a `Retry-After` of 10 seconds. A page that shows up to 17 different stations at once is thus drawn whole on a cold server (a cold image is two reads), and any number of sizes of one station is one read. A read whose client has closed the connection is given up, unless another client waits for the same station. The drawing has a queue of its own as well, one image at a time (it is synchronous work, some 20 ms, and holds the chart's model and option while it runs) with 32 waiting for 10 seconds at the most, and the model and option are built inside its place, after a turn of the event loop that lets what arrived meanwhile in (the cheap requests, and the refusals of a full queue): a client that asks for many distinct images (a width, hours, language and panels each) of a station that is kept gets the `503` image with a `Retry-After` of 10 seconds for what does not fit, while an image that is kept, and every other route, is answered at once. The route is not counted by the limit per client
(a refusal would be a `429` with a JSON body where an image stands). Every answer, a failure and a `304` too, carries
`Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'`, `X-Content-Type-Options: nosniff` and the `X-Request-ID` of the request.

Where the image cannot be made the answer is a small SVG that says so (in English), in the theme and at the width asked for where they are valid, with the status of the failure:
`404` for a station that is not there (or one that has no series of the panels asked for), `422` for a parameter that is not valid (the image names it, not its value),
and `502`, `503`, `504` or `429` for a backend that failed, answered something that is no answer, said that it left a part out, or is busy
(`Cache-Control: no-store` and a `Retry-After`; a `404` and a `422` are kept for five minutes). The first image after the server starts loads ECharts (about 100 MB more resident
memory than a server that has drawn none, measured; it is not loaded before), and an image of 800 px is drawn in some 20 ms. Like the other routes of the app's server it is not part of the backend's API.

</details>

## Climate stripes as an image

`GET /stripes.svg?station=02290` answers the stripes of a station as SVG, for a page that can show an image and not a
page of the app (a README, a blog, a chat). To show it in Markdown or in HTML:

```markdown
![Warming stripes for Hohenpeißenberg, 1781 to the last complete year](https://wetterdienst.eobs.org/stripes.svg?station=02290&start_year=1781)
```

```html
<img src="https://wetterdienst.eobs.org/stripes.svg?station=02290&amp;start_year=1781" alt="Warming stripes for Hohenpeißenberg" width="640" height="80"/>
```

| Parameter | |
|---|---|
| `station` | DWD's station number, or the id of a station of GHCN daily with `provider=noaa&network=ghcn`. Required. |
| `kind` | `temperature` (the default) or `precipitation`. |
| `start_year`, `end_year` | The window of years. |
| `width`, `height` | In px: 1600 by 200 by default, 100 to 4000 by 20 to 2000. |
| `label` | A line of up to 120 characters under the stripes. |

<details>
<summary>

### Drawing, freshness and failures of the stripes

</summary>

The stripes are drawn from the same years, the same colours (the palette of the page, whole-pixel edges, a year with
no value left blank) and the same reference as the Climate stripes page, made by the app's server and nothing else
(no browser, no chart library). The query names what the page's link does. The colours are the whole record's
whatever the window is. Without an `end_year` the stripes end with the last complete year (the year before the
current one), so a picture follows the data as the years end and never shows a running year; an `end_year` that is
asked for is taken as it is. The image names the station, the years, what the colours are relative to and the
provider's credit in its title and description.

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

</details>

## Weather warnings as a badge

`GET /warnings.svg?lat=53.55&lon=9.99` answers DWD's weather warnings for a place as a small SVG badge, 20 px high in
the style of shields.io, for a page that can show an image and no script (a README, a wiki, a status page, an e-mail).
To show it in Markdown or in HTML:

```markdown
![DWD weather warnings for Hamburg](https://wetterdienst.eobs.org/warnings.svg?lat=53.55&lon=9.99&label=Hamburg)
```

```html
<img src="https://wetterdienst.eobs.org/warnings.svg?lat=53.55&amp;lon=9.99&amp;label=Hamburg" alt="DWD weather warnings for Hamburg" height="20"/>
```

| Parameter | |
|---|---|
| `lat`, `lon` | The point; both or none, rounded to four decimals (11 m). |
| `name` | A name as `alerts` takes it (DWD's German names, or a warn cell id); with or instead of the point. |
| `language` | `en` (the default), `de`, `es`, `fr` or `mul`: the language of DWD's names of the events in the description. |
| `label` | Replaces the left part, up to 32 characters. |

<details>
<summary>

### What the badge says, and when

</summary>

The label is on the left and the answer on the right. The badge asks the backend's `GET /api/alerts` (the community
product, as the [Weather warnings](map.md#weather-warnings) of the app do) with the rules of the API: a `lat` and
`lon` are rounded from any decimal, and a `name` is matched as words in the areas of the warnings in force. The words
of the badge are English. The left part is "DWD" and the name (or the point) where no `label` is given.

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
(`https://maps.dwd.de/geoserver/dwd/ows`, WFS, GeoJSON), 8 areas and about 1,300 points (24 kB) as DWD serves them. DWD's open data are CC BY 4.0
(<https://www.dwd.de/copyright>), and the outlines' own credit is "© Deutscher Wetterdienst, GeoBasis-DE / BKG 2021 (data modified)". DWD's outlines of small islands are coarse: a point on a dune or a
sandbank that the outline does not cut out reads as in the water, and so do island towns inside the outlines (Baltrum, Vitte on Hiddensee, the island of Scharhörn),
which errs towards more warnings, and the outlines end at the shore line, so a point within a kilometre of it is in or out as DWD's
outline says (Norddeich's centre, `53.6247, 7.1608`, is land; the same place rounded to `53.63, 7.16` is in the Ostfriesische Küste: give four decimals).

</details>

<details>
<summary>

### Freshness and failures of the badge

</summary>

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

</details>
