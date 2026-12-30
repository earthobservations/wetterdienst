# Run your own

The app needs a backend. The simplest is the Docker image of each, from the registry of the project, on a network
of their own so that the app can reach the backend by its name.

<p><a class="docs-open-tool" href="/docs/usage/docker">Read about the Docker images</a></p>

<figure class="docs-figure">
<picture class="docs-shot docs-shot-light">
<source media="(max-width: 640px)" srcset="/shots/run-your-own/result-narrow-light.webp" width="780" height="1408">
<img src="/shots/run-your-own/result-wide-light.webp" alt="The top of the API page of an instance: its title and how a request works" width="1100" height="720" loading="lazy" :zoom="false">
</picture>
<picture class="docs-shot docs-shot-dark">
<source media="(max-width: 640px)" srcset="/shots/run-your-own/result-narrow-dark.webp" width="780" height="1408">
<img src="/shots/run-your-own/result-wide-dark.webp" alt="The top of the API page of an instance: its title and how a request works" width="1100" height="720" loading="lazy" :zoom="false">
</picture>
<figcaption>The API page, which every instance serves for itself.</figcaption>
</figure>

## What you can do

Three steps bring the app and its backend up on your own machine.

### 1. Start both

```bash
docker network create wetterdienst
docker run -d --network wetterdienst --name backend ghcr.io/earthobservations/wetterdienst
docker run -d --network wetterdienst --name app --publish=4000:4000 \
    --env NUXT_API_BASE=http://backend:7890/api \
    ghcr.io/earthobservations/wetterdienst-app
```

### 2. Open the app

The app is then at <http://localhost:4000>. `NUXT_API_BASE` is the backend's `/api` (or `/api/v1`) URL, as the
app's server reaches it: only the server reads it (no page carries it), the browser only talks to the app, which
proxies `/api`, `/openapi.json` and the [MCP endpoint](../usage/mcp.md) `/mcp/v1` to the backend (the interactive API reference,
at `/docs/rest-api/reference`, is a page of the app that reads the `/openapi.json`).
The image of the backend listens on port 7890, see [Docker](../usage/docker.md). Every other option below is an environment
variable too, read when the server starts: no rebuild.

### 3. Fit it to your host

Before others use it, give it the memory of [Sizing the backend](#sizing-the-backend), set its address for [search engines](#search-engines) and check the [rate limit](#rate-limit) behind a proxy.

## Other ways to run it

<details>
<summary>

### Docker Compose, without Docker, and versions

</summary>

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
opens them to the network, see [Docker](../usage/docker.md#docker-compose).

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

</details>

## More details

<details>
<summary>

### Sizing the backend

</summary>

The backend holds an answer in memory while it builds it, and what a host can take is set by five settings of the
backend (`WD_RESTAPI_*`, see [Settings](../usage/settings.md)). Measured on a local server with the answer of one
station (446,824 rows of `daily/kl`, cached, so that the provider was asked once):

| Answer | Body | Memory while it is built | Per row |
| --- | --- | --- | --- |
| `format=json` | 89.6 MB | 434 MB | 1,018 bytes |
| `format=csv` | 39.6 MB | 110 MB | 258 bytes |

`ndjson` is written a long station 2,000 rows at a time and holds about what `csv` does: a station of 390,000 rows,
read from a local stand-in for the source, peaked 240 MB over an idle server as `ndjson` and 250 MB as `csv` (macOS;
about 0.7 GB as `ndjson` when the whole station was written at once). These figures include reading and parsing what
the source sent, unlike the table's.

So **a row takes about 1 KB** (a row of the JSON body is 200 bytes), a quarter of it as `csv`. A server with no other
bound takes, at its peak, the cap times the rows of an answer times 1 KB: the old defaults, 32 requests of 500,000
rows, were 16 GB of rows asked for at once, and a dozen of them took about 3.4 GB. Five settings bound it now:

| Setting | Default | What it bounds | At 1 KB a row |
| --- | --- | --- | --- |
| `WD_RESTAPI_MAX_ROWS` | 500,000 | the rows of one answer sent as one body | about 0.5 GB for one |
| `WD_RESTAPI_MAX_ROWS_IN_FLIGHT` | 500,000 | the rows the answers being built hold together; the others wait their turn, see [Rows in flight](../usage/restapi/running.md#rows-in-flight) | about 0.5 GB at the peak for the answers; a request larger than the budget is served alone and can hold more: 1.2 GB over idle was measured for DWD's 1 minute data |
| `WD_RESTAPI_MAX_CONCURRENT` | 20 | the requests worked on at once (and up to 12 more wait for rows), so the threads | the files the budget does not count, those under about 100 MB (see [Rows in flight](../usage/restapi/running.md#rows-in-flight)) |
| `WD_RESTAPI_TIMEOUT` | 60 | the seconds a request may take, and, a half of it, the wait for the budget | |
| `WD_RESTAPI_STALL_TIMEOUT` | 600 | how long a stream, or an answer of more than 256 KiB, holds its place and rows for a client that takes nothing of it, see [A client that stops reading](../usage/restapi/limits.md#a-client-that-stops-reading); the app's proxy lets its own clients go after 300 | |

**What the defaults need: a backend of about 2.5 GB.** The budget serves an answer larger than itself alone and the
others in turn, so large answers do not add up, but the process keeps part of what each of them gave back. Measured
with the answer of one station (446,824 rows, 434 MB while it is built, 1.05 GB of the process): four of them at once
peaked at 1.4 GB, twelve at once at **2.3 GB** (all answered, one after the other, in 13 s). Twelve answers of 89,000
rows at once, with small requests sent meanwhile, peaked at 1.0 GB, twenty-four at 1.2 GB. A host that cannot give the
backend 2.5 GB sets the limits lower, as below. An answer larger than the budget is served alone, when nothing else
holds rows, not refused: the limit of its rows is `WD_RESTAPI_MAX_ROWS`; the budget is as large as one answer may be, so
the largest answer fits an idle server.

**For a host of 2 GB** (the backend can have about 1 GB, beside the app and the system), set:

```bash
WD_RESTAPI_MAX_ROWS=40000 WD_RESTAPI_MAX_ROWS_IN_FLIGHT=160000 WD_RESTAPI_MAX_CONCURRENT=8
```

Twelve and twenty-four answers of 36,000 rows at once peaked at 0.76 and 0.80 GB of the process (0.38 GB idle), with
seven served and the others a 503 `server-busy` at the cap of 8, and `/health` still answered in 54 ms (p95). A request
of more rows is a 400 `limit-exceeded` that says what to narrow; `format=ndjson` and `csv` still stream (a stream holds
its largest station: one of 446,824 rows is served alone and takes about 0.3 GB). No value of these settings bounds one
request alone: a week of the current 1 minute data of DWD takes about 1.2 GB, more than its backend has.

These values cost parts of the web app: a station list or a record above 40,000 rows is a 400 `limit-exceeded`, so the
list of `noaa/ghcn` (133,000 stations) as one JSON body in the Explorer and the GHCN climate stripes of a station with
more than about 36 years of record (three daily parameters from 1700 on) fail; and a cap of 8 is below the 10 requests
of two visitors opening the Forecast at once, so one of them can meet a 503 `server-busy`. Set the app's
`NUXT_RATE_LIMIT_IN_FLIGHT` to at most the cap (for example 6), so that one client cannot fill the backend alone.

To size another host, take the memory the backend may have, subtract the server itself (about 0.5 GB with the lists of
stations in its cache) and, for the files the budget does not count (those under about 100 MB each), the requests at
work, `restapi_max_concurrent` times about 35 MB (measured for long DWD stations; more where the requests are of files
nearer 100 MB), and take three quarters of
the rest as rows at 1 KB: a quarter is for the memory that the allocator keeps after large answers (measured on a Mac:
half to four fifths of the peak stayed in the process, and a following round of the same load reused it, the memory did not grow; the
answers' own Python objects were all freed, so it is not held by a reference). That is `restapi_max_rows_in_flight`,
and `restapi_max_rows` a quarter of it or less, so that four large answers can be built together. For the 1 GB of a
host of 2 GB and a cap of 8 (0.28 GB) that is 165,000 rows in flight and 40,000 of one answer, for 4 GB and the default
cap 2,100,000 and 500,000.

The budget counts the files a request reads where they hold much more than its answer, for DWD observation and the
networks listed under [Rows in flight](../usage/restapi/running.md#rows-in-flight), and for `interpolate` and
`summarize`. DWD observation downloads and decompresses the archives of its station whole for the periods read, whatever
the window, and each file counts whole though only the rows of the calendar years the window needs are kept. Before
it did, 32 requests for a week of one parameter of a station of 446,824 rows (a few hundred bytes of answer) took 1.1 GB
over an idle server, about 35 MB each, and 20 requests for a week of the 10 minute data took 5.2 GB, a decade file of
about 260 MB each. Now each cell of a file counts 0.12 of a row: at the default cap, 40 of the first peaked at 0.48 GB
over idle instead of 0.76 GB, 20 of the second at 0.33 GB, and 20 for a week of the hourly data at 0.9 GB instead of
4.2 GB, some served in turn and some a 503 `server-busy`. More than the cores that can build answers (one at a time, as the interpreter lock
lets one thread work) does not make the answers faster, it makes more of them wait. A request that is refused for its
rows is a 400 `limit-exceeded` that says what to narrow, and one that waited too long for the rows of others is a 503
`server-busy` with `Retry-After`.

</details>

<details>
<summary>

### What the cache needs on disk

</summary>

The backend keeps what it downloads from the weather services in its cache directory
(`/home/wetterdienst/.cache/wetterdienst` in the image, a volume if you mount one, see [Docker](../usage/docker.md#user-and-cache)),
so that the next request for it is answered without asking the service. The image holds the cache to **5 GiB**
(`WD_CACHE_MAX_BYTES`): over it, the files used least recently are removed, down to about 90 %, and downloaded again when
they are needed. A file is removed only when it was last used more than about 5 minutes ago, so the cache can pass the limit
while a request is under way, by what that request downloads, and by up to a tenth of the limit between two passes.
Plan the disk as the limit plus the largest request you expect, plus about 1 GB of room (the listings database, and files
that are not counted).

What a request leaves in the cache, from the sizes the services list (2026-12-21, a few listings and `HEAD` requests, the
rest extrapolated):

| Request | Left in the cache |
| --- | --- |
| 100 stations of `dwd/observation` `10_minutes/air_temperature` (the largest of the 10-minute datasets), all years | 1.1 GB for an average station, 1.7 GB for the 100 with the longest records (10.5 MB each on average, 18.1 MB at most) |
| 100 stations of `10_minutes/precipitation` | 0.26 GB on average, 0.48 GB for the longest records |
| 100 stations of `daily/kl` or `hourly/air_temperature` | 0.03 and 0.13 GB on average |
| the station lists and inventories of `noaa/ghcn` | 143 MB (`ghcnd-stations` 11.4, `ghcnd-inventory` 36.4, `ghcnh-station-list` 2.2, `ghcnh-inventory` 93.4) |
| one MOSMIX-L run (`dwd/mosmix`) | 83 MB; 4 runs a day, 0.33 GB for a day of them |
| a month of the 5-minute RADOLAN grids (`dwd/radar`) | 0.65 GB (a month of the daily ones 0.27 GB) |
| 100 stations of the hourly files of `noaa/ghcn` | about 8 GB: the whole record of each station, 84 MB on average (20 stations drawn at random from the list: 12 kB to 585 MB; 1.4 GB at most, for the longest records) |

5 GiB holds three of the largest ordinary requests (the DWD ones) together. A request that downloads more than the limit
is answered whole, as the files it needs are taken only about 5 minutes after their last use, and the next request for them
downloads them again: if hundreds of stations of NOAA's hourly files are your normal load, raise the limit. Change it
with the environment of the container, `-e WD_CACHE_MAX_BYTES=20GiB` (a number of bytes, or a size with `KB`, `MB`, `GB`
or `KiB`, `MiB`, `GiB`), and `0` removes it. Without a limit the cache grows until the disk is full, which no request
fails for (the server answers from the services without keeping the files and `GET /ready` says `cache-full`, see
[Health and readiness](../usage/restapi/server.md#health-and-readiness)), but it is slower. The sizes of the cache in use:
`du -sh` of the cache directory.

</details>

<details>
<summary>

### What the server draws

</summary>

The server sends the pages as finished HTML, not an empty shell: the home page, About, Methods, Glossary,
Measurement, Providers, the REST API, the legal pages and the documentation hold their text in what it sends, and a
tool's page its intro (in the About panel, which stays closed until it is opened), so a crawler or a link preview that
runs no script reads them. The tool itself starts in the browser, and so does the settings page; the widget is drawn by
the browser alone. Two things follow for a deployment:

- **A health check should ask `/robots.txt`.** The page at `/` waits for the backend's catalogue (up to 8 seconds), so a
  check of `/` reports the app unhealthy while the backend restarts or hangs. `/robots.txt` is the app's own answer,
  asks no backend and is outside the [rate limit](#rate-limit). The image's own `HEALTHCHECK` asks it; a platform that
  defines a check of its own replaces that one, so point it at `/robots.txt`.
- **The documentation's database needs a writable file.** The documentation is drawn by the server from a SQLite
  database that it makes at its first query. `NUXT_CONTENT_DATABASE_FILENAME` names the file (read when the server
  starts, no rebuild): the image sets it to `/tmp/contents.sqlite` because it runs as an unprivileged user that cannot
  write beside the server. Where you run the built server yourself, or the container with a read-only root file system,
  make the file's directory writable (a `tmpfs` at `/tmp`, say) or point the variable at a path that is.

</details>

<details>
<summary>

### Search engines

</summary>

The server writes what a crawler or a link preview needs into the HTML it sends: the title, the description, the
canonical link and the `og:` and `twitter:` tags of the path, a `<noscript>` text that is the page's own summary,
`<html lang>`, and structured data (JSON-LD: `WebSite`, `SoftwareApplication` and
`Organization` on the home page, a `BreadcrumbList` on every other page that is in the index). Every page of the
documentation has its own title, description and canonical link, with no query string, and `og:image` is a
1200 x 630 picture of the app's icon and name (`pnpm gen:og-image` draws it). Every language has a URL of its own: English has none
(`/about`), the other ten languages are prefixed (`/de/about`, `/fr/about`, ..., `/de-hh/about` for Hamburgisch). The server writes the head and the
page in the language of the URL, whatever `Accept-Language` or cookie the request carries, so a crawler is always given the page it asked for, with
no redirect and no `Vary`. Each page is its own canonical, names its versions in every language (`hreflang`, which Hamburgisch has as `nds`) and the
English one as `x-default`, and has the `lang` of `<html>` and the `og:locale` of its language. Only a language a visitor picked in the
language menu, remembered in the `wd_lang_pick` cookie, moves them: a script that goes first in the head of a page with no prefix (given the nonce of the response, so the content security policy is as it was) replaces the address with the language's own, before the app starts, and it does nothing for a crawler, which has no cookie. The documentation
(`/docs`), which is English, and the widget have one URL each and no alternates. `/sitemap.xml` lists
the pages worth finding, each page in every language with its alternates (`xhtml:link`) (the explorer, the forecast, the climate stripes, the API, the providers, the glossary, the measurement page, the
project and legal pages, the page of each provider and every page of the documentation) and `/robots.txt` names it. A
`<lastmod>` is written only where a date can be backed: the app's pages have the day of the release the build is of (from
`CHANGELOG_APP.md`, and none for a build with unreleased entries; `NUXT_APP_LASTMOD` sets it at run time), a page of the documentation
the day of the last commit of the page's source and of the files it includes (from git where the build has the whole history, else from
the `.docs-dates.json` that the image's workflow writes; none for a page whose text the code generates, and the recorded outputs of its
code cells, which the release records into the image, do not move it), a page of a provider none. `pnpm check:seo <url>` fetches every URL of a server's sitemap as Googlebot and reports the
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

</details>

<details>
<summary>

### Rate limit

</summary>

The server limits what costs something, per client. It counts the requests to

- `/api/values`, `/api/stations`, `/api/interpolate`, `/api/summarize` and `/api/history`,
  and any other route under `/api` that is not one of the catalogue routes below,
- `/mcp` (a session is many small calls), and
- `/_ghcn/*`, the app's own routes for NOAA's GHCN daily (the list of its stations for the map, which costs the
  backend a 44 MB answer the first time, and the climate stripes' annual values and station lists, see [How the app makes the stripes](climate-stripes.md#how-the-app-makes-the-stripes)),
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
| `NUXT_RATE_LIMIT_IN_FLIGHT` | `12` | Requests per client under way at once, see [Requests under way at once](#requests-under-way-at-once) |
| `NUXT_RATE_LIMIT_ENABLED` | `true` | `false` switches the limit off, the cap on requests under way included |
| `NUXT_RATE_LIMIT_CLIENT_IP_HEADER` | empty | See below |

The count is kept in the memory of the server process: a restart resets it, and several instances count
separately.

</details>

<details>
<summary>

### Requests under way at once

</summary>

The backend serves a limited number of requests at the same time for everyone (`WD_RESTAPI_MAX_CONCURRENT`, 20 by default), and a
request that is slow by nature (a hundred stations on a cold cache, a provider that is slow that day) holds one of those places
for as long as it is under way, a minute or more. A client within its 300 requests could take them all with slow data requests (the Radar's frame images are not counted below). So the server also caps
the requests of one client that are under way at once, and answers the one past the cap with the same `429 Too Many Requests`
and the same problem kind, `urn:wetterdienst:problem:rate-limited`, whose `detail` says that the client has as many requests
under way as it may, and with `Retry-After: 5`. A request that is refused for it is not counted against the 300. A place is given back when the answer is done, when the backend fails, or when the
client goes away, and the app then closes its request to the backend. The backend, for its part, hears the client go and
tells the work of the request to stop; it ends at the next station, file or listing it would begin and gives its place
back then, not at once (a download or a station in hand is finished first, so up to the time of one of them: seconds for
a cold listing, longer for a very large station). The cap bounds the threads of the backend, so what a client can abandon
and ask again holds a place only until the work has stopped (GH-4936).

The pages of the app ask a failed read of stations, values, history and the like once more where the failure may pass, and say so where it will not (GH-4960): a `429` or a
`503` that asks for 1 to 10 seconds in `Retry-After` is waited for, and asked once more; one that asks for more (this limit's
window, the backend's `server-busy`, which says 30) and a `504` (the source was too slow, and a second request is as slow) are
shown at once, with the `detail` of the answer and without a second request, which would only add load to what is busy. A `502`,
and a `503` or `429` without `Retry-After`, are asked once more at once. The catalogue reads (providers, coverage, glossary, version) follow the same rule, and the radar's frames have a loop of their own (2 s and 6 s).

What counts is what waits for the backend: the routes under `/api` that are counted above but for the radar's frame images, the
`/_ghcn/*` routes, and the `POST` and `DELETE` requests of `/mcp` (they are answered and end). Not counted are the `GET` of
`/mcp`, which opens the stream the server writes to for as long as the client stays and would use up a place for good, the frame
images of the Radar (a bucket of their own, small pictures that the backend keeps), `/_search/*` (it asks the backend for nothing)
and the catalogue routes. The default is 12: no page of the app has more than 5 requests of this kind under way at once (the
Forecast, with its station lists and values), two tabs opened at the same moment have 10, so a reader who loads the pages meets the cap only with a third tab opened in the same moment
(its 429 is waited for and asked once more), and a client that holds all of its own leaves the backend 8 of its 20 places to the others. Where a whole network reaches the
app as one address (see [Who the client is](#who-the-client-is)), those readers share one cap, and a number that fits the size
of that group is the operator's to choose.

A client whose socket takes nothing of the answer for five minutes is let go: its request to the backend is closed, so that it
does not hold the place for ever. Node hands the socket the answer in steps of up to about 1.8 MB, so a client that reads
less than about 6 KB/s can look like one that reads nothing.

</details>

<details>
<summary>

### Who the client is

</summary>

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

</details>

<details>
<summary>

### Compression

</summary>

The app's server compresses the files of its build, and not its pages or what it passes on from the backend, so have the proxy in front compress HTML, JSON
and the API's answers (`text/html`, `application/json`, `application/problem+json`, `text/csv`, `text/plain` and `text/vnd.wetterdienst.compact`). Leave `application/x-ndjson` and
`text/event-stream` out, or make sure your proxy passes them on piece by piece: a compressor that waits for more holds back the progress of a load.

</details>

<details>
<summary>

### Other origins (CORS)

</summary>

The app answers **no** `Access-Control-Allow-Origin` unless told to: only its own pages can read it. The app used to
answer `*` on everything, which let any web page read the API through the app, and a local instance be read by every
page its user visited.

`NUXT_CORS_ALLOWED_ORIGINS` lists the origins whose pages may read the app, separated by commas
(`https://dashboard.example,https://other.example`), and the app then answers them and their preflights. `*` is the
old behaviour. **If a page of another origin reads your instance, set it, or that page gets a CORS error after the
update.**

</details>

<details>
<summary>

### What the app serves itself

</summary>

Nothing the browser runs comes from a CDN. The query panel's DuckDB-wasm (about 35 MB, about 5 MB over the wire)
and Swagger UI (about 1.6 MB) at `/docs/rest-api/reference` are files of the app (`/_nuxt/` and `/_swagger-ui/`), so the Content
Security Policy allows no script or worker from any other origin, and no `'unsafe-eval'`. The icons are the app's
own too (`/_nuxt_icon`), and so are the map's marker images (Leaflet's own). The app calls OpenStreetMap for map tiles
and GitHub for the avatars on the About page, nothing else.

The other routes of the app's own server have moved to the pages of what they serve: `/_ghcn/annual` and `/_ghcn/stations`, the stations and years behind the climate stripes, are described in [How the app makes the stripes](climate-stripes.md#how-the-app-makes-the-stripes), and the images `/stripes.svg`, `/warnings.svg` and `/meteogram.svg` in [Embedding](embedding.md) ([the stripes](embedding.md#climate-stripes-as-an-image), [the warnings badge](embedding.md#weather-warnings-as-a-badge) and [the forecast](embedding.md#the-forecast-as-an-image)).

The licences of the packages the browser is served (the copyright notices their MIT, BSD, ISC and Apache terms ask to
go with the code) are one file, `/third-party-licenses.txt`, linked from the footer. The production build writes it
from the packages the bundle holds, so it is in the Docker image and in the release tarball, and the development server
answers a note in its place.

The app does not forward the cookies or the `Authorization` of a client to the backend, on `/api` or on `/mcp`.
The `/api` and `/mcp` proxies are for their own path of the backend and nothing else: a request whose path resolves
to somewhere else (`/api/../health`, `/mcp/../health`) is a `404`, and the backend is not asked.

</details>
