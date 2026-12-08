The Explorer finds weather stations on a map and reads their observations, without writing code. Choose a provider and a network, then a resolution, a dataset and parameters, then pick stations on the map. A data viewer shows the result as a table and a chart and downloads it as CSV, JSON or GeoJSON. Under it, the values details give the count, minimum, maximum, mean and sum of each parameter for each station you chose.

It has three modes. **Station** reads the measurements of the stations you pick. **Interpolation** estimates the values of a point from the stations around it. **Summary** takes, at each timestamp, the nearest station that has a value.

## Example

Zinnwald-Georgenfeld (station 05779) measured the rain of the flood of August 2002. [Open its daily precipitation from 11 to 13 August 2002](/explorer?provider=dwd&network=observation&resolution=daily&dataset=climate_summary&parameters=precipitation_amount&mode=station&stations=05779&startDate=2002-08-11&endDate=2002-08-13): 67.9 mm, 312.0 mm and 26.3 mm.

## Questions

### What is the difference between Interpolation and Summary?

Interpolation estimates the values of a point from the stations around it. Summary takes the nearest station that has a value at each timestamp. Each gives one series for the point, not one for each station. See [Interpolation & Summary](/docs/usage/interpolation).

### Is there a limit on what I can read?

The Explorer is held to the limits of the REST API: an answer is at most 500,000 rows by default, and a CSV download streams up to 10,000,000. Where a selection is larger, the Explorer starts with the newest window that fits and says so; dates you type are kept. See [Large selections](/docs/web-app/explorer#large-selections).

### Does it convert units?

It follows the units you set in the [Settings](/docs/web-app/search-and-settings#settings-and-units).

### Are there tips for using it?

Switch between modes and select stations on the map or enter a manual location for interpolation/summary. Provide a Date Range when required (interpolation, summary or high-resolution data). High-frequency resolutions (1/5/10 minutes) produce many values — restrict the date range to keep requests reasonable. If you plan to export, preview the result size in the Data Viewer and reduce stations/parameters or range if needed. Use Settings to control unit conversion, result shape (long/wide), and interpolation/summary options. Interpolation and summary both respect nearby station distance and per-parameter distance overrides — adjust them under Advanced Settings for better estimates. For detailed examples and API equivalents, see the documentation or the REST API page.
