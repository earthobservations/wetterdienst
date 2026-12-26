# Forecast

```{include} ../../app/i18n/about/forecast.en.md
```

## The page

The MOSMIX forecast of a DWD station as a meteogram: temperature and dew point, wind with barbs, precipitation by phase, cloud cover and pressure, with Yr's weather symbols over the hours.

Each panel has a fixed height and each hour a fixed width, so on a phone the chart scrolls sideways with its axes in view; a dragged box, a pinch or the buttons zoom all panels at once, and the arrow keys step through the hours (`+`, `-` and `0` zoom and reset).

`/widget?station=<id>` is the same chart without the page around it, for embedding (`&theme=dark` or `&theme=light` sets the colours), and `/meteogram.svg?station=<id>` is it as an image for a README or an e-mail (see [Embedding](embedding.md#embed-the-forecast-on-another-site)).

## Places

The station search also finds **places** by name: the closest forecast station within 50 km is picked, with the stations near it listed by distance and height, and where none is within 50 km the page says so and shows no forecast as the place's (see [Places in the tools](search-and-settings.md#places-in-the-tools)); the link carries `lat`, `lon`, `placeName` and `placeRegion` beside `station`.

The station search of the list also finds a station by [another name of its place](search-and-settings.md#other-names-of-a-place). It also finds places, in a group "Places" before the stations (a place chosen is handed over; no station is picked by it). A place chosen shows its name and where it lies, then its closest forecast stations (MOSMIX, up to five within 50 km) each with its distance and its height, and the height of each against the closest one's, since a place has no height of its own; the closest one is picked and its forecast shown, and another of them on a press (the place stays). Where none is within 50 km the page says so, names the nearest with its distance, shows no forecast as the place's, and offers that station as a station on a press ("Show anyway": the box then says "Shown: the forecast of X, 681 km from Paris. It is not the forecast of Paris."). A station picked by name, on the map or by position takes the place away. The link: `/meteogram?station=…&lat=…&lon=…&placeName=…&placeRegion=…`; a link with a place and no station picks the closest, and a link whose station is not found (the backend answers that there is none) shows the place's closest station and says that the station of the link was not found. A lookup that no answer came to (the backend is busy, or does not answer) is no such answer: the page says "The station in the link could not be looked up just now.", leaves the address as it is, shows no other station in its place, and **Retry** asks again and then loads the forecast. A forecast whose values could not be read shows the backend's words, or "Request failed" where nothing answered, with a **Retry** that asks for them again; the widget does the same, and its notice wraps to the width of the frame (320 px). The search's list has two groups, "Places" and "Forecast stations", each a named group of its own while it is short (up to 300 stations; a longer one is one virtualised list without headings).

## Warnings and units

A banner over the chart lists the DWD warnings for the forecast point: see [Weather warnings](map.md#weather-warnings). The forecast asks for the units that the Settings page chooses: see [Units in the tools](search-and-settings.md#units-in-the-tools).

## On another site

The chart can be framed on a website or drawn as an image: see [Embedding](embedding.md). The two icons beside the station's name open the frame and copy the image's address (**Copy address of the forecast image**).

## The tour

**Show me how** leads you through the page in three steps with the forecast of Hamburg-Fuhlsbüttel: the place, the curves and which forecast run is shown, with its age.

The button stands in the empty area. Once a station is chosen it is in the head of the page, on a phone at the end of the line above the title, so that the forecast does not move down.

Your own station and view are kept and come back when the tour ends. The tour always shows the chart. End it at any time with the X or the Escape key. If the data cannot be loaded, the tour says so and offers **Retry**.
