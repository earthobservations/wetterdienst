# Radar

```{include} ../../app/i18n/about/radar.en.md
```

## The page

DWD's precipitation radar over Germany on the map: a loop of the last two hours and DWD's forecast of the next two, with a player, the legend in mm/h and DWD's thunderstorm cells on top.

"Use my location" marks your position on the map and centres it there (rounded to about 1 km in the browser, kept only if you tick "Remember my position", sent to no request) and the marker can be hidden.

## The frames

The frames are PNG images that the backend draws: `GET /api/radar/frames` lists them and `GET /api/radar/frame` is one. The player loads them 5 at a time into the browser's cache, drops a frame that fails, and the loop starts by itself once they are all in hand, unless the system asks for less motion. The list is asked for again every 5 minutes, and so are the cells while they are on. A radar that is more than 20 minutes behind is told stale, and cells of a scan over 20 minutes old are not drawn. The images of the frames are counted by the [rate limit](run-your-own.md#rate-limit) in a bucket of their own.

## The tour

**Show me how** leads you through the page in four steps with the radar of now: playing the loop, what is measured and what is forecast, the colours and your position.

The button is a chip over the map. The tour never asks for your position.

Your own picture stops updating while the tour runs and goes on when it ends. End it at any time with the X or the Escape key. If the data cannot be loaded, the tour says so and offers **Retry**.
