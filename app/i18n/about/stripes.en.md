Climate stripes, also called warming stripes, show how the climate of one station has changed. Each stripe is one year: for temperature, blue for a year cooler than the reference and red for a warmer one; for precipitation, brown for a drier year and teal for a wetter one. The tool draws them for the temperature or for the precipitation of the years of a station of the German Weather Service (DWD), and worldwide for the stations of NOAA's GHCN daily, whose years it builds from the daily values by the WMO rules.

The colours follow Ed Hawkins' method: the mean of 1971 to 2000 is the centre of the scale, which spans 2.6 standard deviations (calculated from 1901 to 2000) either way in 16 colours. They are calculated from the station's whole record, so a year keeps its colour whatever years are shown. Besides the stripes, the page draws bars and a table of every year with its value, anomaly and class.

## Example

The record of Hohenpeißenberg (DWD station 02290) reaches back to 1781: [its stripes from 1781](/stripes?station=02290&start_year=1781) run to the last complete year.

## Questions

### Why is a year blank?

A year with no value is left blank. For a station of GHCN daily a month counts with at most 10 days missing, a year needs all 12 months, and a year that fails the rules is a gap.

### Which temperature do the stripes of GHCN daily use?

The midrange of each day's maximum and minimum, for every day of the record, so that the anomalies do not change with the method. A station with no day that has both values uses the daily mean (TAVG).

### Can I show the stripes of a station in a README or on a web page?

Yes, as an image: `/stripes.svg?station=02290`. See [Embedding](/docs/web-app/embedding#climate-stripes-as-an-image).
