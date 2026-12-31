# What wetterdienst does with the data

Wetterdienst does not own the data it hands out. The providers' terms, which are on
[licences and credit lines](licenses.md) and in the License section of each provider's page, decide what you may do.

This page is the maintainers' reading of what the providers state and of what that means for you. **It is not legal
advice**: where it says "our reading" it is a reading, and where a provider's text could be read two ways, the page says
which and does not settle it.

Everything below was read at the providers' own pages on 2026-11-06 unless a date says otherwise, with no key and no
personal data sent.

| You want to know | Section |
| --- | --- |
| what the library sends to a provider, and how often | [How it asks the provider](#how-it-asks-the-provider) |
| what stays on your disk | [What it keeps](#what-it-keeps) |
| what is changed in the data | [What it changes](#what-it-changes) |
| what wetterdienst.eobs.org passes on | [The hosted instance](#the-hosted-instance) |
| whether one key may serve others | [Keys and credentials](#keys-and-credentials) |
| what data the repository itself holds | [The repository's own files](#the-repositorys-own-files) |

## How it asks the provider

What the requests of the library do, whichever provider they go to:

| It | In short |
| --- | --- |
| names itself, and nothing about you | the `User-Agent` is `wetterdienst/<version> (<system>)` |
| sends no `Cache-Control: no-cache` and no `Pragma` header | ECCC's usage policy asks callers not to send them |
| retries a failure that may pass, and not an answer | a `429 Too Many Requests` is not asked again, except by AEMET |
| fetches ahead for six networks | the files of the next four stations; `WD_FETCH_AHEAD=0` switches it off |
| keeps what it downloaded | for a lifetime of its own ([what it keeps](#what-it-keeps)) |
| waits to stay under three limits | LHMT's, FMI's and GeoSphere Austria's ([which](#the-three-limits-it-waits-for)); it counts no other limit |

The providers whose terms give a number or a rule about use are in this table; each row links the License section of
the provider, which quotes the terms.

| Provider | What the terms ask of a caller, beyond the licence |
| --- | --- |
| [AEMET](aemet/index.md#license) | cite AEMET, do not distort the data, give the date of the last update where the original has one; a `429` exists, no number is stated |
| [DMI](dmi/index.md#license) | "fair use": filter, do not poll needlessly, cache; may throttle an address that strains the services |
| [DWD](dwd/index.md#license) | credit "immediately next to the information"; a changed warning loses the source line; no guaranteed service level |
| [ECCC](eccc/index.md#license) | contact them at 86,400 requests a day or more; no local archive from GeoMet (use Datamart); a meaningful `User-Agent` |
| [FMI](fmi/index.md#license) | 20,000 requests a day, 600 per 5 minutes (Download Service) |
| [GeoSphere Austria](geosphere/index.md#license) | 5 requests a second, 240 an hour; at most 1,000,000 values a request |
| [HungaroMet](hungaromet/index.md#license) | cite the source accurately and say where the data was changed; the data is raw, may be late or missing, and is used at your own risk; no limit on requests stated |
| [IMGW](imgw/index.md#license) | credit sentences in Polish, business use needs an agreement (see the page) |
| [IPMA](ipma/index.md#license) | asks for an e-mail to `webmaster@ipma.pt` about your use; its conditions allow copying and use where no profit-making or offensive purpose results |
| [KNMI](knmi/index.md#license) | personal keys, a key is not to be shared; 200 requests a second and 1,000 an hour per registered key; no polling |
| [LHMT](lhmt/index.md#license) | 180 requests a minute and 20,000 a day per IP address; the source must be named or access may end |
| [MET Norway](metno/index.md#license) | a client ID tied to an e-mail address; more than 1 request a second on average is "heavy traffic": contact them if the requests cannot be reduced by their guidelines |
| [Met Office](metoffice/index.md#license) | CEDA account terms: no letting others use your account, use for the purpose you were given access for |
| [MeteoSwiss](meteoswiss/index.md#license) | no "high-frequency downloading of the same content", use the infrastructure only as needed |
| [NRCS](nrcs/index.md#license) | data "subject to revision regardless of indicated Quality Assurance level", released without liability; no limit on requests stated |
| [NWS](nws/index.md#license) | a `User-Agent` is required; an unpublished rate limit |
| [RMI](rmi/index.md#license) | credit RMI "immediately next to the information", a central list of sources for processed data |
| [SMHI](smhi/index.md#license) | documented APIs only, no needless or mass downloads, use time-limited caching, may block an address |
| [Météo-France](meteofrance/index.md#license), [NOAA](noaa/index.md#license), [CHMI](chmi/index.md#license) | nothing beyond the licence on the pages read |

Our reading is that a server that answers many callers is one user to each of these limits, so the hosted instance and any
instance you run for others share them among everyone who asks it (see [the hosted instance](#the-hosted-instance)).

The library keeps three of them by waiting, with one count for each server process, so one caller's long request can
make others wait. It counts none of the other limits.

<details>
<summary>

### Whether a limit counts callers or addresses

</summary>

Whether a limit counts callers or addresses is mostly not said. LHMT counts "from one IP address". ECCC speaks of "you
or your application", FMI of "user specific request limitations", GeoSphere of "A users requests", and NWS only says
that "Proxies are more likely to reach the limit".

</details>

<details>
<summary>

### The User-Agent and how to add a contact

</summary>

The `User-Agent` is the name and version of the library and the name of the operating system. It names the application
and carries no contact and no address.

KNMI asks for a descriptive `User-Agent` "that identifies your application, and, if possible, how to reach you", ECCC
for "a meaningful HTTP User-Agent", NWS requires one and invites a contact in it, and MET Norway's weather API (not
read by the library) wants a contact too.

To add a contact, give a `User-Agent` in the `headers` of `fsspec_client_kwargs` (`WD_FSSPEC_CLIENT_KWARGS`, see
[settings](../../usage/settings.md)); it replaces the default.

</details>

<details>
<summary>

### What is retried

</summary>

For every provider a download is attempted twice and a listing three times, after:

- a reset, a timeout, a `5xx` or a handshake the server fumbled;
- and a download also once more after a `404` (a file index can be read before the file it names is published).

A certificate that does not verify and a `429 Too Many Requests` are not asked again, and the answer comes back to you
as it is (a 429 as a `ProviderRateLimitError` with the wait the provider sent).

Two providers add a loop of their own: AEMET and KNMI ask up to three times in all, waiting 2 seconds to start with and
15 at most.

- AEMET retries a `429` (and any status but `400`, `401`, `403` and `404`).
- KNMI's EDR API is asked once for a `404` (no data, a request of its quota) and retries a reset or a `5xx`, not a
  `400`, `401`, `403`, `404`, `413`, `422` or `429`.

</details>

<details>
<summary>

### Fetching ahead

</summary>

The six networks are `dwd/observation`, `dwd/derived`, `chmi`, `hungaromet`, `imgw/meteorology` and `smhi` (of five
providers), where one station is one set of files. While it parses one station it downloads the files of the next four
(`fetch_ahead`, at most eight, and no more than eight connections to one host for all the reads of a process).

0 switches it off; `summarize` does not fetch ahead. A 429 met ahead ends the walk with the `ProviderRateLimitError` at
the next station at the latest, and is not asked again.

</details>

<details>
<summary>

### Cache headers and rate-limit headers

</summary>

The lifetime of a download is wetterdienst's own, which it does not take from the provider's cache headers
(`Cache-Control`, `Expires`). It uses `ETag` and `Last-Modified` to ask whether an expired file has changed.

It reads a provider's wait from the headers of a 429 (`Retry-After`, `RateLimit-Reset`, `X-RateLimit-Reset`) to tell
you.

</details>

<details>
<summary>

### The three limits it waits for

</summary>

For `api.meteo.lt` (180 requests a minute), FMI (600 in 5 minutes) and GeoSphere Austria (5 a second), a process holds
back a request that would be one too many in the window, and logs a warning where that is 2 seconds or more. Every
attempt counts, a copy from the cache does not.

It counts no other limit, of these providers (none per hour or day) or of others. A request for many stations over a long
window is many requests, and nothing in the library asks whether the provider allows that many.

</details>

## What it keeps

The library keeps what it downloaded in a cache directory on the machine it runs on: the files the providers sent, as
they sent them, and the directory listings it read, as JSON in a SQLite file. Nothing is sent anywhere else by the
cache.

| What | Kept |
| --- | --- |
| the values of most networks | five minutes |
| catalogues (station lists, file indexes, metadata) | twelve hours, some longer or shorter |
| the exceptions | see the fold below |

`wetterdienst cache` prints the directory, `WD_CACHE_DIR` moves it and `WD_CACHE_DISABLE=true` keeps nothing.

Keeping a copy of the files for your own use falls under the licences listed on
[licences and credit lines](licenses.md), which let you copy the data (IMGW's for non-commercial use only). Where they
ask for a credit or a note of changes, it is due when you pass something on, not when you cache it. That is our reading.

<details>
<summary>

### Where the cache is, how long files stay and when they go

</summary>

**Where.** The platform's cache directory for `wetterdienst`, or `WD_CACHE_DIR`. A directory the library makes is
private to its user (mode `0o700`). In the Docker image it is `/home/wetterdienst/.cache/wetterdienst`. Where none can
be written, it keeps a cache in a temporary directory that is removed when the process exits.

**How long.** Each download names its own lifetime, in the provider's module. The values of most networks are kept five
minutes, so a second question within that time is not a second download. The exceptions:

| Kept | What |
| --- | --- |
| for good | LHMT's days with observations, from six hours after the day (UTC) has ended; Météo-France's files of the years before last, and of its synop the years that ended over seven days ago |
| one day | LHMT's days the API answers without observations, from six hours after the day (UTC) has ended |
| one week | DWD's `historical` files (observation, derived, phenology), KOSTRA tables and station register; MeteoSwiss' `_historical` files, except in the month they are rewritten; SMHI's `corrected-archive`; the Met Office's station-year files; FMI's answers with observations for windows that ended over 30 days ago; HungaroMet's historical archives; KNMI's station closing dates; MET Norway's list of time series; the WMO OSCAR station register |
| twelve hours | CHMI's files; DWD's road files and dated road reports, RADOLAN files of the climate archive, storm cells, past alert snapshots, forecast runs named by their time and recent phenology; NOAA's daily station files; IMGW's archives of periods that have ended; KNMI data that ended over six hours ago; NRCS windows that ended over 60 days ago; the Met Office's other files; HungaroMet's listing of historical archives |
| one hour | HungaroMet's `recent` archives and its listings of `recent` and `now`; NRCS windows that ended 3 to 60 days ago |
| one minute | DWD's listing of storm cell files; the checks of an AEMET, KNMI or MET Norway key |
| not kept | FMI's answers without observations for windows that ended over 30 days ago; NRCS' empty answers for windows that ended over 3 days ago; KNMI's answers without any data for data that ended over six hours ago; DWD's radar files named `latest`, the RV files the radar map's frames are drawn from (the drawn frames are held in memory), and most listings of its radar files and forecast runs |
| five minutes | the rest, among it the newer files of those above |

**What goes.** An entry past its lifetime is asked for again, and only downloaded where the source says it has changed
or cannot say, or where the download is more than a day old (twice the lifetime, where that is longer).

It is removed from the disk by the first download of a process that uses the directory, or where the source can still be
asked about it, once it has been expired for as long as its lifetime and at least an hour. Those with no expiry stay
until you delete the directory.

</details>

## What it changes

- Files are reshaped into one table, parameters get one name whichever provider reports them, and values are converted
  to common units.
- A value the source documents as missing (`-999`, `---`) is null, with the text the source wrote in `quality_flags`.
- **Plausibility checks** set a value that is physically impossible to null by default and keep the number the source
  wrote in `quality_flags` as `rejected:<check>,raw:<number>`; they can be switched to flag it only. See
  [plausibility checks](../plausibility.md). Whichever the mode, the answer shows what was done.
- **`interpolate` and `summarize`** calculate or select values from the readings of several stations; they add a
  sentence to the answer's `processing_note`.

Every answer says in its `processing_note` that the data was reshaped and its units converted (the
[wording is on the licences page](licenses.md#what-wetterdienst-does-to-the-data)). A CSV or a spreadsheet written
without `with_metadata=True` does not carry the note.

<details>
<summary>

### What the licences ask about changes

</summary>

CC BY asks to "indicate if changes were made"; the note in the answer says what was done (see
[licences and credit lines](licenses.md#what-wetterdienst-does-to-the-data) for where it goes). Whether the note is
enough for a licence is for you and the licence to say; our reading is that it says what the licence asks to be said,
where the answer carries it.

Etalab 2.0 (Météo-France) asks for the source and the date of the last update of the information, and that the reuse
does not mislead about them; the answers carry the date as `data_updated_at` where the provider states one.

IMGW (CC BY-NC-ND 4.0) and LHMT (CC BY-SA 4.0) are the two networks whose licence also concerns derivatives, which each
provider's page says what we know of.

</details>

## The hosted instance

[wetterdienst.eobs.org](https://wetterdienst.eobs.org) runs the REST API, the MCP endpoint and the web app, for anyone,
without an account. What that means for the data:

- **It passes the data on.** Every answer is the provider's data, reshaped as above, handed to whoever asked, with the
  licence, the credit line and the processing note.
- **It caches for everyone.** One cache serves all callers, so where a network keeps its values (above), a file is
  downloaded once per lifetime however many ask.
- **It limits what costs something.** The web app counts requests per client; of a provider's own limits it keeps
  [the three above](#the-three-limits-it-waits-for), one count for each server process.
- **It holds the keys of the four providers that need one**, and keeps serving them
  ([keys and credentials](#keys-and-credentials)).
- **Its logs and the data protection of its users** are in the privacy policy of the app, not here.

<details>
<summary>

### What it passes on, its limits and its keys in detail

</summary>

**Passing on.** Most providers' terms let the data be copied or reused with the source named. Three need a look: IMGW
(CC BY-NC-ND 4.0, see its page), LHMT (CC BY-SA 4.0, share-alike) and IPMA, whose conditions cover copying and use and
not passing on, and exclude profit-making ends.

Each answer carries the licence, the credit line and the processing note in its `metadata` block and in
`X-Wetterdienst-*` headers; the web app writes the note under the credit line, in the language of the page. The server
sends no `Cache-Control` for values and stations; see [Caching](../../usage/restapi/caching.md).

**Limits.** 300 requests in 300 seconds for each client by default, see
[Rate limit](../../web-app/run-your-own.md#rate-limit).

**Keys.** Read from its public `/api/coverage` on 2026-11-06 (that list is `/api/providers` now), `aemet`, `knmi`,
`metoffice` and `metno` report `configured: true` there. Whether that is within their terms was put to KNMI and CEDA in
November 2026: KNMI answered on 2026-11-09 that the instance's use falls mostly within its fair use limits and asked for
a longer cache (GH-3927); CEDA was asked on 2026-11-06 and has not answered (2026-11-22; see the next section). Until
it does, the instance keeps serving the Met Office's MIDAS Open.

</details>

## Keys and credentials

Four providers need a key or an account. None of the four says in its terms that serving others from one key is allowed
or forbidden; KNMI's answer is the only statement so far. We have not used any key to read what a key's response says.

| Provider | What the library needs | Does a server that answers others with one key fit? |
| --- | --- | --- |
| [AEMET](aemet/index.md#license) | an API key | Not addressed by the pages read. |
| [KNMI](knmi/index.md#license) | an EDR API key | KNMI answered on 2026-11-09 that the hosted instance's use falls mostly within its fair use limits, and asked for a longer cache. |
| [Met Office](metoffice/index.md#license) (CEDA) | a CEDA account, from which the library mints a token valid for three days | Not settled: asked on 2026-11-06, CEDA has not answered (2026-11-22). |
| [MET Norway](metno/index.md#license) (Frost) | a client ID | A proxy with a cache is asked for; what counts is the rate on average, which is not measured here. |

What each states about sharing the key and about serving others with it, quoted at the License section of the provider:

<details>
<summary>

### AEMET: what its terms say about the key

</summary>

The key "identifies" the user; as many may be created as needed; an e-mail address is asked. Nothing on sharing, nothing
on serving others.

</details>

<details>
<summary>

### KNMI: what its terms say, and its answer

</summary>

"Accounts and keys are personal. They are meant to be used by you or by your organisation for your own applications, and
should not be shared with, resold to, or distributed to third parties." And: "If you want to serve KDP data to your own
users, proxy the requests through your own backend, keep the key there, and add caching in your backend."

Asked in November 2026, KNMI answered on 2026-11-09 that the hosted instance's use falls mostly within its fair use
limits, and asked for files to be cached longer, so that they are not downloaded again and again (GH-3927).

</details>

<details>
<summary>

### Met Office: what CEDA's terms say, and what is open

</summary>

"Not to use another person's account, nor to let other people use your accounts, except by agreement with us"; "Only to
use the service/resource for the purposes for which you were given access".

The question was put to CEDA on 2026-11-06 and it has not answered (2026-11-22). The hosted instance keeps serving MIDAS
Open meanwhile, on our reading: others use the server, not the account. An answer that comes later is a new issue, and
one that forbids this changes what the instance serves.

</details>

<details>
<summary>

### MET Norway: what the Frost terms say

</summary>

"Each client ID must be associated with a valid email address"; "Use a proxy if possible"; "Heavy traffic means on
average more than 1 requests to the API per second": then "save the information on your own server", and contact them
if you "have not been able to reduced the amount of requests by taking into account our guidelines".

The weather API's terms (a different service) call "trying to circumvent traffic rate limiting measures and/or
impersonating traffic from other clients" abuse.

</details>

## The repository's own files

The repository holds real provider data of three kinds: excerpts in the tests, recorded answers and tables in the
documentation and its live example, and lists shipped in the package. **The MIT licence (`LICENSE.md`) covers the code
and what the project wrote, and does not cover this data.**

The data keeps the licence and the credit line of its provider, which MIT neither replaces nor lifts, and which the
repository did not say until this page. This section is the notice. Anyone who takes the repository, or a package built
from it, takes the data with the terms of its provider.

| Provider | Where | Terms and credit |
| --- | --- | --- |
| DWD | test files under `tests/provider/dwd/`, the live example, the outputs in the docs and the README, the station names in the package | CC BY 4.0, "Source: Deutscher Wetterdienst" or "Based on data from Deutscher Wetterdienst" |
| DMI | `tests/provider/dmi/observation/` | CC BY 4.0, "© DMI (Danish Meteorological Institute)" |
| KNMI | `tests/provider/knmi/observation/files/` | CC BY 4.0, "© KNMI" |
| HungaroMet | `tests/provider/hungaromet/observation/files/` and `tests/provider/hungaromet/observation/fixtures.py` | terms of the Meteorological Data Repository, "Database: Meteorological Data Repository, HungaroMet Nonprofit Zrt."; the files are unchanged |
| NOAA NCEI | `tests/provider/noaa/ghcn/` | CC0 1.0 |
| IMGW | rows of the stubs and of `tests/provider/imgw/` | CC BY-NC-ND 4.0, credit in Polish (below) |
| LHMT | rows of `tests/provider/lhmt/` | CC BY-SA 4.0, "Lietuvos hidrometeorologijos tarnyba (LHMT)" |
| EUMETNET OPERA | `src/wetterdienst/provider/eumetnet/opera/sites.json.gz` | no licence stated; used by permission, "EUMETNET OPERA" |
| GeoNames | `src/wetterdienst/util/place_names.csv.gz`, and the accents in `src/wetterdienst/provider/dwd/station_names.csv` and `station_name_words.txt` | [GeoNames](https://www.geonames.org), CC BY 4.0 |
| every provider | rows in the test stubs | that provider's, on [licences and credit lines](licenses.md) |

`place_names.csv.gz`, shipped in the package, holds other names of places with 1,000 people or more, taken from
GeoNames for the search by station name (`scripts/build_place_names.py`).

<details>
<summary>

### DWD: the files

</summary>

All CC BY 4.0, "Source: Deutscher Wetterdienst" unless said otherwise.

| Where | What |
| --- | --- |
| `tests/provider/dwd/radar/files/` | ten real radar files of 2026-10-20 to 22 and 2026-11-19 (composites and a volume scan as HDF5, two `meso` and one `KONRAD3D` XML), 868,375 bytes |
| `tests/provider/dwd/alerts/files/` | two DWD warnings in eight languages in CAP form, their polygons cut, 16 kB and 43 kB, and seven of 2026-11-12 in English, whole, 113 kB; the wording is DWD's |
| `tests/provider/dwd/road/files/` | two real latest reports of road weather station groups (`HJ`, 8 stations, and `LH`, 18 stations, of 2026-12-06), whole, as DWD published them, 2.8 kB |
| `tests/provider/dwd/storm_cells/files/` | three real KONRAD3D scans of 2026-11-15 to 17: an empty one, one with two cells, and one with three of its ten cells (the others cut), 96 kB |
| `tests/provider/dwd/kostra/files/` | the KOSTRA-DWD-2020 and 2010R tables, cut to a few rows each |
| `tests/provider/dwd/mosmix/` | one real MOSMIX-SNOW run (the run of 2026-11-14 19 UTC, 15 stations, 48 hourly steps), as DWD published it, 9.7 kB |
| `tests/provider/dwd/pollen/` | one real `s31fg.json`, the pollen forecast of 27 regions as DWD published it on 2026-11-17, 16 kB |
| `tests/provider/dwd/uvi/` | one real `uvi.json`, the UV index forecast of 38 places as DWD published it on 2026-11-17, 3 kB |
| `app/app/data/live-estimate-example.json`, the tables of the live example in the documentation, and the output cells of the docs and the README | recorded answers and tables of DWD values; credit "Based on data from Deutscher Wetterdienst" |
| `src/wetterdienst/provider/dwd/station_names.csv` and `station_name_words.txt` (shipped in the package) | names from DWD's station lists, with accents from GeoNames (below) |

The radar files are the smallest of their product, but the RV composite's, which is the whole analysis of 2026-11-19
21:10 UTC.

The warnings are a fog warning for Kreis Wittenberg, 2026-11-05, with the polygon of its one area cut to 5 of its 124
points, and a thunderstorm warning of 2026-12-31 with each polygon cut to 5 points.

Of the KOSTRA tables there are the 22 of KOSTRA-DWD-2020 (December 2022), each cut to five of its 90,000 rows (the header
and the lines of the cells `000000`, `083144`, `105190`, `160126` and `203167`, byte for byte), 19,128 bytes, and the 18
of KOSTRA-DWD-2010R (March 2020), each cut to six of its 8,453 rows (the header and the lines of the cells `0`, `22035`,
`35062`, `67025`, `68024` and `93049`), 7,057 bytes.

The station names are those of DWD's observation station lists and words of them, and the accents of place names from
GeoNames ([geonames.org](https://www.geonames.org), CC BY 4.0), matched to DWD's forecast stations and put into their
names (`scripts/build_station_names.py`).

</details>

<details>
<summary>

### DMI, KNMI, HungaroMet and NOAA: the files

</summary>

- **DMI:** four JSON files of readings and parameter lists (hourly, daily, monthly and annual values), 85 kB.
- **KNMI:** five real answers of KNMI's EDR API (De Bilt and Schiphol, a day to a year of each resolution) cut to the
  variables the provider maps, and the rows the Open Data files route made of them before GH-3928, 10 CSV files, 247 kB.
- **HungaroMet:** eleven CSV files of the archives of four stations (13711 and 36100 in 2026, 13704 in 2002 to 2025, the
  rain gauge 13600 in 2008 to 2025): the header and a few rows of each, byte for byte, with the rows of the station lists
  in the fixtures, 20 kB.
- **NOAA:** two CSV files of GHCN-Daily elements (rows of the per-station files), 0.9 kB.

</details>

<details>
<summary>

### Rows in the test stubs, and the edited ones

</summary>

`tests/provider/station_catalogue_stubs.py`, `tests/provider/value_stubs.py`,
`tests/provider/dwd/road/stub_workbook.py` and the inline text of the tests of each provider hold rows of the real
station lists and of real values, a few per network, in the provider's own format.

Our reading: most rows are real ones copied as they are; some are not.

- A test of `imgw/meteorology` serves a real station-list row with the river left blank, an elevation written `brak` or
  `1 987`, to see what the reader makes of them.
- An LHMT row (vilniaus-ams, 2020-07-01 12:00, compared with the feed on 2026-11-06) has `precipitation` `null` where
  the feed has 0, and `cloudy` where it has `cloudy-with-sunny-intervals`.

These are adaptations, which bears on the NoDerivatives condition of IMGW's licence and the share-alike one of LHMT's:
we do not claim that they are within either. The tests need the edits.

</details>

<details>
<summary>

### IMGW and LHMT: the rows and their credit

</summary>

- **IMGW:** a few dozen rows of station lists and daily values, some of them edited. Credit, in the two sentences below.
  - „Źródłem pochodzenia danych jest Instytut Meteorologii i Gospodarki Wodnej – Państwowy Instytut Badawczy”
  - „Dane Instytutu Meteorologii i Gospodarki Wodnej – Państwowego Instytutu Badawczego zostały przetworzone”
- **LHMT:** a few rows of observations, some of them edited.

The two IMGW sentences are IMGW's own (§ 5 ust. 3 and 4 of its terms, in Polish); the first names the source, the second
says the data were processed, which they are. The same two sentences stand beside the IMGW rows in the code.

</details>

<details>
<summary>

### EUMETNET OPERA: the list and its terms

</summary>

The file (shipped in the package) is the 205 OPERA radar sites of EUMETNET's database, those with a location and a
position, with their numbers converted from text; the positions of Flechtdorf and Eisberg are Deutscher Wetterdienst's
([coordinates of the radar network](https://www.dwd.de/DE/derdwd/messnetz/atmosphaerenbeobachtung/_functions/HaeufigGesucht/koordinaten-radarverbund.pdf?__blob=publicationFile)).

The source page is EUMETNET's
[OPERA database](https://www.eumetnet.eu/wp-content/themes/aeron-child/observations-programme/current-activities/opera/database/OPERA_Database/index.html).
OPERA gave its permission in November 2026 to use the list and pass it on; the page states no licence and OPERA has not
decided one yet. Its support answered that wetterdienst may use the database and pass it on, credited to EUMETNET OPERA,
and that the licence is still under discussion at OPERA.

The page of the database has a disclaimer about its map and links EUMETNET's general
[website terms](https://www.eumetnet.eu/legal-information-2/), whose § 3.4 to 3.6 allow private, research and
educational use and ask that the source page be named on each copy and publication; OPERA's answer is the permission for
the list. We name the page: here, in the docstrings of `OperaRadarSites`, and on stderr of the `radar` command.

</details>

<details>
<summary>

### Why the rows stay, and what our reading is

</summary>

- **Credit and licence** are what most providers ask for (CC BY, OGL, ECCC's licence, AEMET's notice: the source, a note
  of changes; DL-DE-Zero and CC0 ask for neither), and the data are facts in a few rows of a list or a series. This
  section gives the credit; the files themselves cannot carry it.
- **The DWD warning** is a real message with the polygon of its area cut. DWD's rule is that "If any of the official
  weather warnings issued by the DWD is changed, the source details provided with the data/services have to be deleted"
  ([rules](https://www.dwd.de/EN/service/legal_notice/templates_dwd_as_source.html)); a test file that is published as no
  warning is not what the rule is about, in our reading, which is not DWD's.

The rows stay, named and credited here; replacing the IMGW and LHMT ones with invented rows of the same shape would be
the other way. The OPERA list is not settled: its licence is still being decided at OPERA, which will say when it is, and
until then we state none for it.

A test (`tests/test_provider_terms.py`) holds the table of the providers' terms in
[How it asks the provider](#how-it-asks-the-provider) to the registry, so that a provider added without a row fails it,
and this section to the data files that are in the tests.

</details>

## Our reading

- The credit line and the licence of every answer are the providers'. Wetterdienst reports them, and passes them on in
  every answer that holds data; it cannot make a user publish them.
- The data is changed, as above, and every answer says it; a CSV written without `with_metadata=True` does not. Where
  you publish data or a chart of it, give the credit line and say that it was processed.
- Caching a provider's files for your own use needs nothing beyond its licence. Serving them to others is
  redistribution: the credit line, the licence and the note of changes must go with the data, and the provider's terms on
  use of its service must be kept.
- Where a provider's text can be read two ways, the page says so and leaves it.

<details>
<summary>

### Redistribution, shared limits and the providers' own confirmations

</summary>

The hosted instance's answers carry the credit line, the licence and the note of changes, and the provider's terms on use
of its service are listed in the table of the providers' terms in
[How it asks the provider](#how-it-asks-the-provider). Where a limit is shared by everyone a server answers (LHMT's, at
least), that is a limit on the server. For KNMI, the Met Office, MET Norway and AEMET it is a key whose sharing is not
settled above.

Of the providers' own confirmations there is one: IMGW-PIB told the maintainers in November 2026 that the data it classes
as high-value are free for any use under CC BY 4.0 and that all its other data are public-sector information under CC
BY-NC-ND 4.0. It did not say which of the two the files read here are, nor how the licence's NoDerivatives condition
applies to wetterdienst's reshaping; the page of IMGW has what follows from that.

ECCC's API names its licence, which is a statement of ECCC's and no confirmation of our reading of it.

</details>
