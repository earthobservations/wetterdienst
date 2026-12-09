The Query page runs SQL over the data of every provider, in your browser, with DuckDB. Write a `SELECT` over tables named `wetterdienst`, then the provider, the network and the table: `wetterdienst.dwd.observation.stations` are the stations of a network, and `wetterdienst.dwd.observation.daily.climate_summary` is a dataset with a column for each parameter. Add `.long` for a row for each value, with its quality flags. Times are in UTC.

The page reads from the query which stations, parameters and dates it names, asks the server for exactly those with the same requests the Explorer makes, and runs the rest (joins, groups, calculations) in the browser. The result is a table, a chart or the statistics of its columns, and downloads as CSV.

## Example

The mean temperature of each year from 1995 to 2024 at Hamburg-Fuhlsbüttel and Potsdam (the first of the page's examples, which you can [open on the page](/query)):

```sql
SELECT year(w.timestamp) AS year, s.name,
       round(avg(w.temperature_air_mean_2m), 2) AS mean_temp
FROM wetterdienst.dwd.observation.daily.climate_summary w
JOIN wetterdienst.dwd.observation.stations s USING (station_id)
WHERE s.name IN ('Hamburg-Fuhlsbüttel', 'Potsdam')
  AND w.timestamp BETWEEN '1995-01-01' AND '2024-12-31'
GROUP BY ALL
ORDER BY year, s.name
```

## Questions

### Why is my query refused?

A query has to say which stations it wants, by their id, name, region or a box of positions, and, for observations, a time window. The server is never asked for everything, and nothing is cut silently.

### Is my SQL sent to the server?

No. Only the requests of the plan are sent: which stations, parameters and dates the query names.

### What can the query not do?

DuckDB loads no extension and reads no file or address, so there is no Parquet and no time zone.

### What does the plan under the editor show?

The plan under the editor shows what is asked of the server and what the browser does by itself. Only the parameters the query names as columns are asked for.
