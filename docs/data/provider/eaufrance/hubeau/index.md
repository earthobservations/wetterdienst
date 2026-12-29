# Hubeau

## Overview

Hubeau is the open API platform of Eaufrance, the French public water-information service.
Wetterdienst uses its hydrometry API to provide real-time river observations for the French
river network, covering roughly the last 30 days. The network includes the overseas departments —
Guadeloupe, Martinique, Guyane, La Réunion and Mayotte — whose station codes begin with a digit
where metropolitan ones begin with the letter of their hydrographic basin.

Two parameters are available — water level (`stage`) and discharge (`discharge`) — served from the
`hydrometrie/observations_tr` ("temps réel") endpoint as JSON, with station metadata coming
from the `hydrometrie/referentiel/stations` endpoint and each station's elevation, the altitude of
its hydrometric site, from `hydrometrie/referentiel/sites`. The API is key-less; no authentication
is required.

A station's `end_timestamp` is the closing date the referential gives it, and null where it gives
none. Only stations in service are listed, and none of them had a closing date on 2026-10-07.

The referential writes the position of some stations wrongly: on 2026-10-28, 54 metropolitan
stations with latitude and longitude swapped (Anor at latitude 4.10 and longitude 49.99, a point
near Somalia) and the Blavet (`J543211003`) at 35.1 N, 0.84 E, in Algeria. A position that lies in
none of metropolitan France, Guadeloupe and Martinique, Guyane, Reunion and Mayotte is swapped
back when the swapped one lies in one of them, so that Anor is at 50.0 N, 4.1 E; no station
overseas is moved. One that no swap puts right is listed with a null `latitude` and `longitude`,
and the answer carries the warning `position-unplaced`, which names the station and the position
the referential wrote as `raw:<latitude>,<longitude>`. It is there when the station is in the answer
(selected by id, name or SQL, or the whole list) and when a search by place (a rank, a distance, a
bounding box) had to leave it out, which every search by place of a
resolution that lists the station does, whether or not the place is near where the source put it;
a request for other stations, or for a resolution that does not list it, does not carry it. An
answer for a window (`timestamp`), whether a stations listing or the values of stations, tells it for the whole list and for a search by place only if the
station has a record in the window, as it would otherwise not be in the answer; a station named
by id or SQL is told whatever the window does to it, and a name is matched among the stations with
a record in the window like any other. In the Python library `all()` and the filters by id, SQL,
rank, distance and bounding box tell it whatever the `start` and `end` of the request, as they cut
nothing to them; a name is matched among the stations with a record in the window there too, and
The warning is also a log line there, once for the process. An `interpolate` or `summarize` of its
parameters (a stage and a discharge, which no estimate covers) answers empty with `parameter-not-estimated` before
the station list is read, and tells neither this nor the stations left out of it; one by `station` reads the list
for the station's position and does not tell them either.

A site publishes no altitude for about a quarter of the stations, and a few publish 0 or a value
no ground in France lies at (-999 m, or 12 km and more); their `elevation` is null. The altitude
of the gauge's zero, the datum a stage is read from, is listed separately as `gauge_zero`, and the
vertical reference system it is given in as `gauge_zero_datum`: the Sandre label of the station's
`code_systeme_alti_site` (nomenclature 76), such as `IGN 1969` or
`Nivellement Général de la France 1884`, or the code itself for one without a label. Stations
differ in it, mainland ones too, so compare two gauge zeros only where their datums agree and name
a datum: two stations labelled `Système altimétrique inconnu` (unknown) or
`Système local - hauteur relative` (each a gauge's own local reference) share no datum.

A station's `station_id` is its `code_station`, ten characters (`1011000101`). `site_id` is the `code_site` of the
referential, the eight characters of the hydrometric site the station is one of (`10110001`): a station's code is its
site's and two digits, and a site can have more than one station (the Seine at Austerlitz, `F7000001`, has two), so
it names a place and no single station. All 6,543 stations of the referential have one (read 2026-11-14). Find the
stations of a site with `filter_by_sql("site_id = 'F7000001'")`. The referential has no WMO, WIGOS or ICAO id:
those columns are null.

The recording interval is a property of the station rather than of the network, and unlike most
services Hubeau publishes it nowhere: neither the station referential nor the observations carry
it. It is therefore measured from the timestamps a station has just published — the network does
transmit on a grid — and each station is listed under the interval it was measured at. Roughly
five in eight French gauges transmit every five minutes, most of the rest every ten or fifteen,
and about a hundred hourly.

The stage of every station over the last two hours is read in one go; a station quiet in them is
asked for by name over the last 24 hours, and one that has published only discharge is measured on
that. Its interval is the commonest spacing of its records (the shorter on a tie), but only if
its records settle on it: at least 90 % of the spacings must be multiples of that interval (a
missed transmission leaves twice the interval, which counts for it), and that interval must be at
least 50 % of the spacings, from at least three spacings. A station that fails the test in the two
hours is measured again over 24 hours under the same test. A sparse gauge that sends in bursts
has a commonest spacing that means nothing, and listing it at that spacing put it under a
different resolution from one lookup to the next (H502301401 was listed at 5, 10, 15 and 60
minutes by turns over 30 days, measured on 2026-11-17).

Three consequences are worth knowing. A station that has published nothing recent cannot be
measured and is listed under no resolution until it transmits again, which is the state of most
of the thousand-odd gauges the referential still marks as in service. A station whose steps don't
settle is served under no resolution until they do: it is not listed at its commonest spacing,
and the log says once per process how many there are. Of the 267 stations listed at 15 minutes
on 2026-11-17, 7 did not keep that cadence; three of them are 60 to 80 % regular, so their steps
settle in some windows and not in others. And a station transmitting
on its own phase rather than on the wall clock — hourly at seven minutes past, say — is described
correctly by its interval even though its timestamps do not land on the wall-clock hour.
A station whose cadence changes (one was half-hourly until 2026-10-22 and quarter-hourly since)
is listed under the new one once its recent records settle on it. A station that settles on a
step no resolution covers, such as a half-hourly one, is served under no resolution; see below.

## The first lookup is slow

Hub'Eau publishes no recording interval, so wetterdienst measures it for every station before it can list them. The
answers it measures from are cached, and it measures again every 6 hours.

With nothing cached, a lookup can take longer than the 60 seconds the REST API and the MCP tools give a request. The
answer is then a 504 `request-timeout`. Ask again: what was downloaded is in the cache.

## Stations at a step no resolution has

Hub'Eau has resolutions of 5, 6, 10, 15 and 60 minutes. A station that settles on any other step
(20 or 30 minutes, say) is left out of the list, under every resolution, rather than filed under
a neighbour: under `hourly` it would give two readings an hour, under `15_minutes` half the
readings its coverage is judged by. Measured on 2026-11-17 (all 4,213 stations in service, read
over 28 days in windows of 2 hours, and 30 days of stage by name for the slower ones), 3,247 of
them reported at all in the last 30 days, and 27 of those, 0.8 %, were left out for an unmapped
step: 25 at 30 minutes and 2 at 20 minutes. None was steady at 45, 90, 120 or 180 minutes. Only 10
of the 27 (all at 30 minutes) kept their step all month; the other 17 had settled on it only in the last
days or moved in and out of it (two of them are on 20 minutes), and cadences change within days
(A201010001 and H216301001 went from 30 minutes to 10 or 15, Y553571701 from 5 or 15 to 30). A
`30_minutes` resolution is not planned, and would be reconsidered only if the count grows: a resolution
cannot be taken back once 1.0 is out, and it would serve a few dozen stations of one provider.

The answers of `eaufrance/hubeau` say so. Every answer that selects stations carries the warning
`step-without-resolution` in its `metadata` when stations were left out: the whole list, a search by
place (a rank, a distance, a bounding box), by name or by SQL and the values of those. It gives how many stations were left out, at which steps, and names the first ten by id
(`stations` carries them too), for example `27 stations were left out of the list because they report at a
step that no resolution of Hub'Eau has (the resolutions are 5, 6, 10, 15 and 60 minutes): 25 at 30
minutes and 2 at 20 minutes, among them ...`. It is the same whatever the resolution asked for, since
the stations are in none, and absent where no station is left out. A selection by station id is told
only of the ids it asked for that were left out, with their steps, beside the `unknown-station` the id
gets: `O619461001 (30 minutes) was left out of the list because it reports at a step that no resolution
of Hub'Eau has ...`. In the Python library the warning is also a log line, at INFO once for each
distinct text in a process.

A station's listing describes its last hours, not the 30 days `values` reads. A `values` request
spans the whole window at the cadences the station had in it, so a station listed at 15 minutes that
was on 30 minutes for half of it comes back with both cadences, and with `min_coverage` it may be
dropped, as it covers about three quarters of the slots of its resolution, below the default 95 %.

## The source's own verdict (`source`)

Every observation carries a `code_qualification_obs`, the plain flag of `quality_flags`. The
[API documentation](https://hubeau.eaufrance.fr/api/v2/hydrometrie/api-docs) (read 2026-11-02) words it as
"Qualification de la donnée d'observation hydrométrique. 7 valeurs possibles : 0, 4, 8, 12, 16, 20, 30 (Neutre, Faible,
Forte, Douteuse, Non qualifiée, Bonne, Estimée)" and points to the Sandre nomenclature 515, which words `12` as
"Valeur douteuse". The check `source` reads `12` "Douteuse". Not read: `0` "Neutre", `4` "Faible" and `8` "Forte" (the
Sandre's "Valeur inconnue" with its direction, no verdict on a measured value), `16` "Non qualifiée" (no control),
`20` "Bonne" and `30` "Valeur estimée". The code is the only one that says a value is doubtful, and it is common: of the
first 20,000 rows of the real time observations of 2026-11-02 (the last day, all stations) 17,830 were `16` and 2,170 `12`,
so in `hard` mode a doubtful value of the rolling 30 days is null.

With `plausibility={"source": "hard"}` the value is null and the token is `rejected:source,raw:<text>`; the default is
`soft`, which keeps the value and writes `12,suspect:source`, so interpolation and summaries leave it
out. See [the check `source`](../../../plausibility/judging.md#the-sources-own-verdict-source).

```{toctree}
:hidden:

5_minutes.md
6_minutes.md
10_minutes.md
15_minutes.md
hourly.md
```
