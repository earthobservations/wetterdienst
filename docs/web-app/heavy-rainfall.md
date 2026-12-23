# Heavy rainfall

```{include} ../../app/i18n/about/kostra.en.md
```

## The page

Choose the point by the name of a place or of a DWD precipitation station (the field lists two groups, **Places** and **DWD stations**), by **Use my location** (rounded to about 1 km in the browser) or by a click on the small map. A point you searched for or clicked is kept in the address of the page (`?lat=&lon=`), so that the page can be shared. Your own position is the exception: it is kept in the memory of the page and never in the address, which has it only from **Share**, on your press (the notice says that the link holds your position).

The page shows the table of the cell of DWD's grid that holds the point: the durations (5 minutes to 7 days) by 9 return periods (1 to 100 years), as the depth in mm or the intensity in l/(s·ha), with DWD's uncertainty of each value, one depth-duration curve for each return period, and the cell outlined on the map. The values are DWD's estimates for the cell, not measurements at the point. A point outside DWD's grid (outside Germany and a border of about 10 km, or in the sea) is told in words, not as a failure.

## The tour

**Show me how** leads you through the page in four steps with a point in Berlin: the point, the grid cell, the table and the uncertainty.

The button stands in the empty area, and on a phone under the head of the page. Once you chose a point, it is in the head of the page.

Your own point is kept and comes back when the tour ends. End it at any time with the X or the Escape key. If the data cannot be loaded, the tour says so and offers **Retry**.

## The versions

The version of KOSTRA-DWD is chosen with a switch and kept in the address (`?version=2010R`; the current one, 2020, is the default and is left out of it). 2020 has 22 durations, the depth, the intensity and the uncertainty. Its predecessor 2010R has 18 durations on a coarser grid, the depth, an intensity that the backend derives from it, and no uncertainty, which the page says in words. One version is shown at a time.

## The data

The values are read from the DWD tables by the backend (`GET /api/kostra`); see [KOSTRA heavy rainfall](../data/provider/dwd/kostra/index.md) for the grids, the durations and the return periods of both versions.
