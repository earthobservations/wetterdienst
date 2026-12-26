# Climate stripes

```{include} ../../app/i18n/about/stripes.en.md
```

## The page

The warming stripes of a DWD station or of a station of NOAA's GHCN daily, for temperature or precipitation, which the app makes itself of the annual values of the API (see [How the app makes the stripes](#how-the-app-makes-the-stripes)).

The stripes ask for the unit that the Settings page chooses for their kind; see [Units in the tools](search-and-settings.md#units-in-the-tools). The stripes of a station are also an image for another site: see [Climate stripes as an image](embedding.md#climate-stripes-as-an-image). Its address is in the **Download image** menu under the stripes (**Copy image address**; **Copy address of the stripes image** in the views with bars).

## How the app makes the stripes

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

## The tour

**Show me how** leads you through the page in four steps with the temperature of Hohenpeißenberg: the station, what the colours mean, the years and the picture to take with you.

The button stands in the empty area, and on a phone under the head of the page. Once you have a result, it is in the head of the page.

Your own choice and result are kept and come back when the tour ends. End it at any time with the X or the Escape key. If the data cannot be loaded, the tour says so and offers **Retry**.
