Climate stripes, also called warming stripes, show how the climate of one station has changed. Each stripe is one year: for temperature, blue for a year cooler than the reference and red for a warmer one; for precipitation, brown for a drier year and teal for a wetter one. The tool draws them for the temperature or for the precipitation of the years of a station of the German Weather Service (DWD), and worldwide for the stations of NOAA's GHCN daily, whose years it builds from the daily values by the WMO rules.

The colours follow Ed Hawkins' method: the mean of 1971 to 2000 is the centre of the scale, which spans 2.6 standard deviations (calculated from 1901 to 2000) either way in 16 colours. They are calculated from the station's whole record, so a year keeps its colour whatever years are shown. Besides the stripes, the page draws bars and a table of every year with its value, anomaly and class.

## Example

The record of Hohenpeißenberg (DWD station 02290) reaches back to 1781: [its stripes from 1781](/stripes?station=02290&start_year=1781) run to the last complete year.

## Questions

### Why is a year blank?

A year with no value is left blank. For a station of GHCN daily a month counts with at most 10 days missing, a year needs all 12 months, and a year that fails the rules is a gap.

### Which temperature do the stripes of GHCN daily use?

The temperature of a day is the midrange of its maximum and minimum, which is not a 24-hour mean, and it is used for every day of the record: for the anomalies a steady method matters more than the accuracy of each day, since a constant bias cancels against the station's own reference, where a change of method would show as a false step. Only a station with no day that has both values uses the daily mean (TAVG).

### Can I show the stripes of a station in a README or on a web page?

Yes, as an image: `/stripes.svg?station=02290`. See [Embedding](/docs/web-app/embedding#climate-stripes-as-an-image). On the page, “Copy image address” in the “Download image” menu under the stripes copies the image’s address.

### How are the colours chosen?

The mean of 1971–2000 is the centre of the scale, which spans ±2.6 standard deviations (calculated from 1901–2000) in 16 colours, one for each 0.325 standard deviations (Ed Hawkins' method). Where a station has too few years in one of these periods, its mean or its spread is taken from its whole record instead, which the line under the chart says. The colours are calculated from the station's whole record, not from the years shown, so a year keeps its colour whatever years are shown. In the table, the class names the 16 colours of the scale, one for each 0.325 standard deviations, in five groups, from much cooler to much warmer (for precipitation, from much drier to much wetter). The anomaly is the distance from the mean, in the unit of the value.

### What do the bars and the table show?

Bars draw the same years as bars: the height of each is the year's difference from the mean of the reference, in the colour of its stripe. Bars with scale adds an axis for that difference, in the unit of the values, and a year axis. Table lists every year with its value, anomaly and class and saves them as a CSV file.
