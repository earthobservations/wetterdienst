import type { Value } from '#shared/types/api'
import type { ValuesRequest } from '../../app/utils/query-planner'
import { afterAll, beforeAll, describe, expect, it } from 'vitest'
import { engineTable, STATIONS_COLUMNS, VALUES_COLUMNS, wideColumns } from '../../app/utils/query-catalog'
import { QueryEngine } from '../../app/utils/query-engine'
import { rewriteNames } from '../../app/utils/query-names'
import { analyse, resolve } from '../../app/utils/query-planner'
import { readSql } from '../../app/utils/query-sql'
import { stationsColumns, valuesColumns, wideRows } from '../../app/utils/query-tables'
import { CATALOG, DWD_STATIONS, LIMITS, NOW } from '../helpers/query-fixtures'
import { nodeBackend } from '../helpers/query-node-backend'

// The plans held to DuckDB-wasm itself (GH-4554): a query is run twice, once on all the rows of the tables and once on only the rows the
// plan would ask the server for, and the two results must be the same. A condition that is sent must never leave out a row the query
// needed. The tables are small and made to have what the conditions can tell apart: six stations (one of them closed), two parameters,
// 53 days, nulls among the values, and the stations table in full on both sides, as the page loads it. The dataset tables are held in
// both shapes, as the page makes them: the long rows as the API answers, and the wide table laid out from the rows that were asked for
// (the parameters a query names as columns, or all of them). Every parameter has a row, a null value or not, at every timestamp it has one
// for another, except that the second parameter (rain) has no row at all on some days (as DWD's answers have none for a day nothing was
// measured), so that the rows of a wide table, which are the stations and times at which a parameter asked for has a row, are told apart:
// what must give the same on the table of the parameters asked for and of all of them, and what is documented not to (`DIVERGING`).

const D = 'wetterdienst.dwd.observation.daily.climate_summary.long'
const H = 'wetterdienst.dwd.observation.hourly.temperature_air.long'
const W = 'wetterdienst.dwd.observation.daily.climate_summary'
/** The window of one station that the refused queries narrow their other reference to, and read the whole table in another way */
const F = `v.station_id = '01975' AND v.timestamp BETWEEN '2020-01-01' AND '2020-01-02'`
const HW = 'wetterdienst.dwd.observation.hourly.temperature_air'
const S = 'wetterdienst.dwd.observation.stations'

const PARAMETERS = ['temperature_air_mean_2m', 'precipitation_height']
const values: Value[] = []
for (const [stationIndex, station] of DWD_STATIONS.entries()) {
  for (const [parameterIndex, parameter] of PARAMETERS.entries()) {
    for (let day = 0; day < 53; day++) {
      // no row of rain on one day in four, differently for each station
      if (parameterIndex === 1 && (day + stationIndex) % 4 === 0)
        continue
      const at = new Date(Date.UTC(2019, 11, 20 + day))
      values.push({
        station_id: station.station_id,
        resolution: 'daily',
        dataset: 'climate_summary',
        parameter,
        timestamp: at.toISOString().replace('.000Z', '.000000+00:00'),
        value: (day + stationIndex * 7 + parameterIndex * 3) % 11 === 0 ? null : stationIndex * 10 + parameterIndex * 100 + (day % 9),
        quality_flags: null,
      })
    }
  }
}

// hourly rows round midnight (UTC) of the days the windows end on: a window is sent in whole days, so a bound that lands on the day
// before or after (an offset applied) shows as a row too many or too few
const hourly: Value[] = []
for (const [stationIndex, id] of ['01975', '03987'].entries()) {
  for (const [parameterIndex, parameter] of ['temperature_air_mean_2m', 'humidity'].entries()) {
    for (let hour = 0; hour < 78; hour++) {
      const at = new Date(Date.UTC(2020, 0, 30, 12 + hour))
      hourly.push({
        station_id: id,
        resolution: 'hourly',
        dataset: 'temperature_air',
        parameter,
        timestamp: at.toISOString().replace('.000Z', '.000000+00:00'),
        value: stationIndex * 10 + parameterIndex * 50 + (hour % 7),
        quality_flags: null,
      })
    }
  }
}

const ROWS: Record<string, Value[]> = { 'daily/climate_summary': values, 'hourly/temperature_air': hourly }
const DATASETS = Object.fromEntries(CATALOG['dwd.observation']!.datasets!.filter(dataset => dataset.key in ROWS).map(dataset => [dataset.key, dataset]))
const T = 'temperature_air_mean_2m'
const R = 'precipitation_height'

const CASES: Record<string, string> = {
  'a bare JOIN ( is no function: the tables of the bracketed join are read': `SELECT count(*) AS n FROM ${D} a JOIN ${S} s ON a.station_id = s.station_id JOIN (${D} b JOIN ${S} t ON b.station_id = t.station_id) ON b.timestamp = a.timestamp AND b.parameter = a.parameter WHERE a.station_id = '01975' AND a.timestamp BETWEEN '2020-01-01' AND '2020-01-05' AND b.station_id = '03987' AND b.timestamp BETWEEN '2020-01-02' AND '2020-01-09'`,
  'an OR that says something of the stations and of the parameters': `SELECT v.station_id, v.parameter, count(*) AS n FROM ${D} v WHERE ((v.parameter = 'temperature_air_mean_2m' AND v.station_id = '01975') OR (v.station_id = '03987' AND v.parameter = 'precipitation_height')) AND v.timestamp BETWEEN '2020-01-01' AND '2020-01-31' GROUP BY ALL ORDER BY 1, 2`,
  'a TIMESTAMPTZ bound that the offset takes to the next day': `SELECT count(*) AS n, max(v.timestamp) AS last FROM ${D} v WHERE v.station_id = '01975' AND v.timestamp BETWEEN '2020-01-01' AND TIMESTAMPTZ '2020-01-31 22:00:00-05:00'`,
  'a TIMESTAMPTZ lower bound that the offset takes to the day before': `SELECT count(*) AS n, min(v.timestamp) AS first FROM ${D} v WHERE v.station_id = '01975' AND v.timestamp >= CAST('2020-01-10 01:00:00+05:00' AS TIMESTAMPTZ) AND v.timestamp < '2020-01-20'`,
  'a TIMESTAMP_NS bound that the offset takes to the next day': `SELECT count(*) AS n, max(v.timestamp) AS last FROM ${D} v WHERE v.station_id = '03987' AND v.timestamp BETWEEN '2020-01-01' AND CAST('2020-01-31 22:00:00-05:00' AS TIMESTAMP_NS)`,
  'a TIMESTAMP_S and a TIMESTAMP_MS bound, which keep the wall clock': `SELECT count(*) AS n, max(v.timestamp) AS last FROM ${D} v WHERE v.station_id = '03987' AND v.timestamp BETWEEN CAST('2020-01-01 22:00:00-05:00' AS TIMESTAMP_S) AND CAST('2020-01-31 22:00:00-05:00' AS TIMESTAMP_MS)`,
  'hourly rows round midnight with a TIMESTAMPTZ end': `SELECT v.station_id, count(*) AS n, max(v.timestamp) AS last FROM ${H} v WHERE v.station_id IN ('01975', '03987') AND v.timestamp BETWEEN '2020-01-31' AND TIMESTAMPTZ '2020-01-31 20:00:00-05:00' GROUP BY ALL ORDER BY 1`,
  'hourly rows round midnight with offsets of the text': `SELECT v.station_id, count(*) AS n, min(v.timestamp) AS first, max(v.timestamp) AS last FROM ${H} v WHERE v.station_id = '03987' AND v.parameter = 'humidity' AND v.timestamp BETWEEN '2020-01-31 23:00:00+01:00' AND '2020-02-01 00:30:00+02:00' GROUP BY ALL ORDER BY 1`,
  'hourly rows at the edge of one day': `SELECT count(*) AS n, min(timestamp) AS first, max(timestamp) AS last FROM ${H} WHERE station_id = '01975' AND timestamp = '2020-01-31'`,

  'the example of the issue': `SELECT s.name, year(v.timestamp) AS y, round(avg(v.value), 2) AS mean FROM ${D} v JOIN ${S} s USING (station_id) WHERE s.name IN ('Hamburg-Fuhlsbüttel', 'Potsdam') AND v.timestamp BETWEEN '2019-12-20' AND '2020-01-31' AND v.parameter = 'temperature_air_mean_2m' GROUP BY ALL ORDER BY 1, 2`,
  'an OR of a name with a parameter, and a name': `SELECT s.name, v.parameter, count(*) AS n FROM ${D} v JOIN ${S} s USING (station_id) WHERE ((s.name = 'Hamburg-Fuhlsbüttel' AND v.parameter = 'temperature_air_mean_2m') OR s.name = 'Potsdam') AND v.timestamp BETWEEN '2020-01-01' AND '2020-01-31' GROUP BY ALL ORDER BY 1, 2`,
  'an OR of an id with a parameter not equal, and an id': `SELECT v.station_id, v.parameter, count(*) AS n FROM ${D} v WHERE ((v.station_id = '01975' AND v.parameter <> 'precipitation_height') OR v.station_id = '03987') AND v.timestamp BETWEEN '2020-01-01' AND '2020-01-31' GROUP BY ALL ORDER BY 1, 2`,
  'an OR of an id with a window, and an id': `SELECT v.station_id, count(*) AS n, min(v.timestamp) AS first FROM ${D} v WHERE ((v.station_id = '01975' AND v.timestamp >= '2020-01-10') OR v.station_id = '03987') AND v.timestamp BETWEEN '2020-01-01' AND '2020-01-31' GROUP BY ALL ORDER BY 1`,
  'an OR of three things': `SELECT s.name, count(*) AS n FROM ${D} v JOIN ${S} s USING (station_id) WHERE (s.name = 'Potsdam' OR s.name LIKE 'Kiel%' OR (s.region = 'Hamburg' AND s.elevation < 100)) AND v.timestamp BETWEEN '2020-01-01' AND '2020-01-05' GROUP BY ALL ORDER BY 1`,
  'offsets in the text of a window': `SELECT v.station_id, count(*) AS n, min(v.timestamp) AS first, max(v.timestamp) AS last FROM ${D} v WHERE v.station_id IN ('01975', '03987') AND v.timestamp BETWEEN '2020-01-01 00:00:00+01:00' AND '2020-01-31 00:00:00+01:00' GROUP BY ALL ORDER BY 1`,
  'a window with a negative offset': `SELECT count(*) AS n, max(v.timestamp) AS last FROM ${D} v WHERE v.station_id = '01975' AND v.timestamp >= '2020-01-01 00:30:00+02:00' AND v.timestamp < '2020-01-31 23:30:00-05:00'`,
  'a window of typed dates': `SELECT count(*) AS n FROM ${D} v WHERE v.station_id = '01975' AND v.timestamp BETWEEN DATE '2020-01-01' AND CAST('2020-01-31' AS TIMESTAMP)`,
  'a column alias list that renames the station columns': `SELECT v.station_id, s.elevation, s.latitude, count(*) AS n FROM ${S} s(resolution, dataset, station_id, start_timestamp, end_timestamp, elevation, longitude, latitude, name, region, wmo_id, wigos_id, icao_id) JOIN ${D} v USING (station_id) WHERE v.station_id IN ('01975', '03987', '05792') AND s.elevation > 50 AND v.timestamp BETWEEN '2020-01-01' AND '2020-01-05' GROUP BY ALL ORDER BY 1`,
  'a LIKE with a hyphen and an underscore': `SELECT DISTINCT s.name FROM ${D} v JOIN ${S} s USING (station_id) WHERE s.name LIKE 'Hamburg-Fuhlsb_ttel' AND v.timestamp BETWEEN '2020-01-01' AND '2020-01-05' ORDER BY 1`,
  'an ILIKE with a hyphen': `SELECT DISTINCT s.name FROM ${D} v JOIN ${S} s USING (station_id) WHERE s.name ILIKE 'kiel-%' AND v.timestamp BETWEEN '2020-01-01' AND '2020-01-05' ORDER BY 1`,
  'a NOT LIKE': `SELECT DISTINCT s.name FROM ${D} v JOIN ${S} s USING (station_id) WHERE s.name NOT LIKE '%-%' AND s.name NOT ILIKE 'z%' AND v.timestamp BETWEEN '2020-01-01' AND '2020-01-05' ORDER BY 1`,
  'a NOT IN and an unequal': `SELECT DISTINCT s.name FROM ${D} v JOIN ${S} s USING (station_id) WHERE s.name NOT IN ('Potsdam', 'Schleswig') AND s.region <> 'Berlin' AND v.timestamp BETWEEN '2020-01-01' AND '2020-01-05' ORDER BY 1`,
  'a NOT of a condition': `SELECT DISTINCT v.station_id FROM ${D} v JOIN ${S} s USING (station_id) WHERE v.station_id IN ('01975', '03987', '04411') AND NOT (s.name = 'Potsdam') AND v.timestamp BETWEEN '2020-01-01' AND '2020-01-05' ORDER BY 1`,
  'positions': `SELECT DISTINCT s.name FROM ${D} v JOIN ${S} s USING (station_id) WHERE s.latitude BETWEEN 52 AND 53.7 AND s.longitude > 9.5 AND s.elevation >= 11 AND v.timestamp BETWEEN '2020-01-01' AND '2020-01-05' ORDER BY 1`,
  'a left join that keeps the values': `SELECT v.station_id, s.name, count(*) AS n FROM ${D} v LEFT JOIN ${S} s ON v.station_id = s.station_id AND s.name = 'Potsdam' WHERE v.station_id IN ('01975', '03987') AND v.timestamp BETWEEN '2020-01-01' AND '2020-01-05' GROUP BY ALL ORDER BY 1, 2`,
  'a left join that keeps the stations': `SELECT s.name, count(v.value) AS n FROM ${S} s LEFT JOIN ${D} v ON s.station_id = v.station_id AND v.parameter = 'precipitation_height' WHERE s.name IN ('Potsdam', 'Kiel-Holtenau') AND v.station_id IN ('03987', '02564') AND v.timestamp BETWEEN '2020-01-01' AND '2020-01-05' GROUP BY ALL ORDER BY 1`,
  'a right join': `SELECT s.name, count(*) AS n FROM ${S} s RIGHT JOIN ${D} v USING (station_id) WHERE v.station_id IN ('03987', '99999') AND v.timestamp BETWEEN '2020-01-01' AND '2020-01-05' GROUP BY ALL ORDER BY 1`,
  'a full join': `SELECT s.name, count(v.value) AS n FROM ${S} s FULL JOIN ${D} v ON s.station_id = v.station_id AND v.timestamp BETWEEN '2020-01-01' AND '2020-01-03' WHERE v.station_id IN ('03987', '01975') AND v.timestamp BETWEEN '2020-01-01' AND '2020-01-03' GROUP BY ALL ORDER BY 1`,
  'an ON with a function that is named as a join is': `SELECT s.name, count(*) AS n FROM ${D} v JOIN ${S} s ON v.station_id = s.station_id AND left(s.name, 1) = 'P' WHERE s.name IN ('Potsdam', 'Kiel-Holtenau') AND v.timestamp BETWEEN '2020-01-01' AND '2020-01-05' GROUP BY ALL ORDER BY 1`,
  'a union of two windows': `SELECT station_id, timestamp, value FROM ${D} WHERE station_id = '01975' AND timestamp BETWEEN '2019-12-20' AND '2019-12-22' UNION ALL SELECT station_id, timestamp, value FROM ${D} WHERE station_id = '03987' AND timestamp BETWEEN '2020-01-01' AND '2020-01-03' ORDER BY 1, 2`,
  'an intersect of two stations': `SELECT timestamp FROM ${D} WHERE station_id = '01975' AND timestamp BETWEEN '2020-01-01' AND '2020-01-10' AND parameter = 'temperature_air_mean_2m' INTERSECT SELECT timestamp FROM ${D} WHERE station_id = '03987' AND timestamp BETWEEN '2020-01-05' AND '2020-01-20' AND parameter = 'temperature_air_mean_2m' ORDER BY 1`,
  'a self join of two parameters and two windows': `SELECT a.station_id, a.timestamp, a.value AS temperature, b.value AS rain FROM ${D} a JOIN ${D} b ON a.station_id = b.station_id AND a.timestamp = b.timestamp WHERE a.station_id = '01975' AND a.timestamp BETWEEN '2019-12-25' AND '2020-01-05' AND a.parameter = 'temperature_air_mean_2m' AND b.station_id = '01975' AND b.timestamp BETWEEN '2020-01-01' AND '2020-01-10' AND b.parameter = 'precipitation_height' ORDER BY 1, 2`,
  'a self join of two stations': `SELECT a.timestamp, a.value - b.value AS difference FROM ${D} a JOIN ${D} b ON a.timestamp = b.timestamp AND a.parameter = b.parameter WHERE a.station_id = '01975' AND b.station_id = '03987' AND a.timestamp BETWEEN '2020-01-01' AND '2020-01-10' AND b.timestamp BETWEEN '2020-01-01' AND '2020-01-10' AND a.parameter = 'precipitation_height' ORDER BY 1`,
  'the year of the timestamp': `SELECT year(timestamp) AS y, count(*) AS n FROM ${D} WHERE station_id = '01975' AND year(timestamp) = 2020 GROUP BY ALL`,
  'a range of years with a year left out': `SELECT year(timestamp) AS y, count(*) AS n FROM ${D} WHERE station_id IN ('01975', '03987') AND year(timestamp) BETWEEN 2019 AND 2020 AND year(timestamp) NOT BETWEEN 2019 AND 2019 GROUP BY ALL`,
  'years compared both ways round': `SELECT count(*) AS n FROM ${D} WHERE station_id = '01975' AND 2021 > year(timestamp) AND year(timestamp) >= 2020 AND timestamp < '2020-02-01'`,
  'a window of the end only, to today': `SELECT count(*) AS n FROM ${D} WHERE station_id = '01975' AND timestamp > '2020-02-01'`,
  'a subquery that is left to the browser': `SELECT DISTINCT v.station_id FROM ${D} v WHERE v.station_id IN ('01975', '03987', '05792') AND v.station_id IN (SELECT station_id FROM ${S} WHERE elevation > 50) AND v.timestamp BETWEEN '2020-01-01' AND '2020-01-05' ORDER BY 1`,
  'a CTE with its own conditions': `WITH d AS (SELECT * FROM ${D} WHERE station_id IN ('01975', '03987') AND timestamp BETWEEN '2020-01-01' AND '2020-01-31') SELECT station_id, avg(value) AS mean FROM d WHERE value > 3 GROUP BY ALL ORDER BY 1`,
  'a condition on the value and a computed one': `SELECT count(*) AS n FROM ${D} v WHERE v.station_id = '01975' AND v.timestamp BETWEEN '2020-01-01' AND '2020-01-31' AND v.value > 12 AND lower(v.parameter) = 'precipitation_height'`,
  'a HAVING and a window function': `SELECT station_id, parameter, row_number() OVER (PARTITION BY station_id ORDER BY timestamp) AS r FROM ${D} WHERE station_id IN ('01975', '04411') AND timestamp BETWEEN '2020-01-01' AND '2020-01-03' QUALIFY r <= 2 ORDER BY 1, 2, 3`,
  'parameters by a pattern and a list': `SELECT parameter, count(*) AS n FROM ${D} WHERE station_id = '01975' AND timestamp BETWEEN '2020-01-01' AND '2020-01-31' AND (parameter LIKE 'temp%' OR parameter IN ('nothing')) GROUP BY ALL ORDER BY 1`,
  'names and ids together': `SELECT DISTINCT v.station_id FROM ${D} v JOIN ${S} s ON s.station_id = v.station_id WHERE v.station_id IN ('01975', '03987', '05792') AND s.region IN ('Hamburg', 'Bayern') AND v.timestamp BETWEEN '2020-01-01' AND '2020-01-05' ORDER BY 1`,
  'a station table read with no values': `SELECT name FROM ${S} WHERE region = 'Bayern' ORDER BY 1`,
}

// the wide tables: what is named as a column is what is fetched
const WIDE_CASES: Record<string, string> = {
  'wide: the mean of a column by year, as the example of the issue': `SELECT s.name, year(v.timestamp) AS y, round(avg(v.${T}), 2) AS mean, round(sum(v.${R}), 1) AS rain FROM ${W} v JOIN ${S} s USING (station_id) WHERE s.name IN ('Hamburg-Fuhlsbüttel', 'Potsdam') AND v.timestamp BETWEEN '2019-12-20' AND '2020-01-31' GROUP BY ALL ORDER BY 1, 2`,
  'wide: a column used only in the WHERE': `SELECT timestamp FROM ${W} WHERE station_id = '01975' AND timestamp BETWEEN '2020-01-01' AND '2020-01-31' AND ${R} > 100 ORDER BY 1`,
  'wide: a column used only in the ORDER BY': `SELECT station_id, timestamp FROM ${W} WHERE station_id IN ('01975', '03987') AND timestamp BETWEEN '2020-01-01' AND '2020-01-31' ORDER BY ${T} DESC NULLS LAST, station_id, timestamp LIMIT 7`,
  'wide: a column used only in a HAVING and a GROUP BY': `SELECT station_id, ${R} > 100 AS wet, count(${R}) AS n FROM ${W} WHERE station_id IN ('01975', '03987') AND timestamp BETWEEN '2020-01-01' AND '2020-01-31' GROUP BY station_id, wet HAVING max(${R}) IS NOT NULL ORDER BY 1, 2`,
  'wide: a column used only in a window function': `SELECT station_id, timestamp, lag(${T}) OVER (PARTITION BY station_id ORDER BY timestamp) AS before FROM ${W} WHERE station_id IN ('01975', '03987') AND timestamp BETWEEN '2020-01-01' AND '2020-01-05' ORDER BY 1, 2`,
  'wide: a column used only in an ON': `SELECT count(*) AS n FROM ${W} a JOIN ${W} b ON a.station_id = b.station_id AND a.timestamp = b.timestamp AND b.${R} > 150 WHERE a.station_id = '01975' AND a.timestamp BETWEEN '2020-01-01' AND '2020-01-31' AND b.station_id = '01975' AND b.timestamp BETWEEN '2020-01-01' AND '2020-01-31'`,
  'wide: a quoted column in any case': `SELECT "Temperature_Air_Mean_2m" AS t FROM ${W} WHERE station_id = '03987' AND timestamp BETWEEN '2020-01-01' AND '2020-01-03' ORDER BY timestamp`,
  'wide: a column qualified by the whole name': `SELECT ${W}.${T} AS t FROM ${W} WHERE ${W}.station_id = '03987' AND ${W}.timestamp BETWEEN '2020-01-01' AND '2020-01-03' ORDER BY ${W}.timestamp`,
  'wide: every column by a star': `SELECT * FROM ${W} WHERE station_id IN ('01975', '03987') AND timestamp BETWEEN '2020-01-01' AND '2020-01-03' ORDER BY 1, 4`,
  'wide: every column of one table by a qualified star': `SELECT v.*, s.name FROM ${W} v JOIN ${S} s USING (station_id) WHERE s.name = 'Potsdam' AND v.timestamp BETWEEN '2020-01-01' AND '2020-01-03' ORDER BY v.timestamp`,
  'wide: a star with EXCLUDE': `SELECT * EXCLUDE (${T}, station_id) FROM ${W} WHERE station_id = '01975' AND timestamp BETWEEN '2020-01-01' AND '2020-01-03' ORDER BY timestamp`,
  'wide: a star with REPLACE': `SELECT * REPLACE (round(${T}) AS ${T}) FROM ${W} WHERE station_id = '01975' AND timestamp BETWEEN '2020-01-01' AND '2020-01-03' ORDER BY timestamp`,
  'wide: columns by a pattern': `SELECT timestamp, COLUMNS('temp.*|precip.*') FROM ${W} WHERE station_id = '01975' AND timestamp BETWEEN '2020-01-01' AND '2020-01-03' ORDER BY timestamp`,
  'wide: columns by a function': `SELECT COLUMNS(c -> c LIKE '%height') FROM ${W} WHERE station_id = '01975' AND timestamp BETWEEN '2020-01-01' AND '2020-01-03' ORDER BY timestamp`,
  'wide: the rows counted, which names no column': `SELECT station_id, count(*) AS n FROM ${W} WHERE station_id IN ('01975', '03987') AND timestamp BETWEEN '2020-01-01' AND '2020-01-31' GROUP BY ALL ORDER BY 1`,
  'wide: the rows counted with a column named too': `SELECT station_id, count(*) AS n, count(${T}) AS t FROM ${W} WHERE station_id IN ('01975', '03987') AND timestamp BETWEEN '2020-01-01' AND '2020-01-31' GROUP BY ALL ORDER BY 1`,
  'wide: a row as a struct': `SELECT CAST(v AS VARCHAR) AS row FROM ${W} v WHERE v.station_id = '01975' AND v.timestamp BETWEEN '2020-01-01' AND '2020-01-02' ORDER BY v.timestamp`,
  'wide: a table with no alias, as a struct': `SELECT CAST(w AS VARCHAR) AS row FROM ${W} w WHERE station_id = '01975' AND timestamp BETWEEN '2020-01-01' AND '2020-01-02' ORDER BY timestamp`,
  'wide: the stations with a list of names that renames its columns, a column of the values named': `SELECT v.station_id, s.elevation, avg(v.${T}) AS t FROM ${S} s(resolution, dataset, station_id, start_timestamp, end_timestamp, elevation, longitude, latitude, name, region, wmo_id, wigos_id, icao_id) JOIN ${W} v USING (station_id) WHERE v.station_id IN ('01975', '03987', '05792') AND s.elevation > 50 AND v.timestamp BETWEEN '2020-01-01' AND '2020-01-05' GROUP BY ALL ORDER BY 1`,
  'wide: a NATURAL join of two windows': `SELECT count(*) AS n FROM ${W} a NATURAL JOIN ${W} b WHERE a.station_id = '01975' AND a.timestamp BETWEEN '2020-01-01' AND '2020-01-31' AND b.station_id = '01975' AND b.timestamp BETWEEN '2020-01-10' AND '2020-01-20'`,
  'wide: a self join of two stations, one column each side': `SELECT a.timestamp, a.${T} - b.${T} AS difference FROM ${W} a JOIN ${W} b ON a.timestamp = b.timestamp WHERE a.station_id = '01975' AND b.station_id = '03987' AND a.timestamp BETWEEN '2020-01-01' AND '2020-01-10' AND b.timestamp BETWEEN '2020-01-01' AND '2020-01-10' ORDER BY 1`,
  'wide: a union of a star and a column': `SELECT * FROM ${W} WHERE station_id = '01975' AND timestamp BETWEEN '2020-01-01' AND '2020-01-02' UNION ALL SELECT station_id, resolution, dataset, timestamp, ${T}, NULL, NULL, NULL, NULL FROM ${W} WHERE station_id = '03987' AND timestamp BETWEEN '2020-01-01' AND '2020-01-02' ORDER BY 1, 4`,
  'wide: a CTE with a star and an outer column': `WITH d AS (SELECT * FROM ${W} WHERE station_id = '01975' AND timestamp BETWEEN '2020-01-01' AND '2020-01-05') SELECT timestamp, ${R} FROM d ORDER BY 1`,
  'wide: a subquery of columns under a star': `SELECT * FROM (SELECT timestamp, ${T} FROM ${W} WHERE station_id = '01975' AND timestamp BETWEEN '2020-01-01' AND '2020-01-05') ORDER BY 1`,
  'wide: a FROM with no SELECT': `FROM ${W} WHERE station_id = '01975' AND timestamp BETWEEN '2020-01-01' AND '2020-01-03' ORDER BY timestamp`,
  'wide: the stations whose rows are asked, by a name': `SELECT DISTINCT s.name FROM ${W} v JOIN ${S} s USING (station_id) WHERE s.name LIKE 'Kiel%' AND v.timestamp BETWEEN '2020-01-01' AND '2020-01-05' ORDER BY 1`,
  'wide: a long and a wide table of one dataset': `SELECT w.timestamp, w.${T} AS wide, l.value AS long FROM ${W} w JOIN ${D} l ON w.station_id = l.station_id AND w.timestamp = l.timestamp WHERE w.station_id = '01975' AND w.timestamp BETWEEN '2020-01-01' AND '2020-01-05' AND l.station_id = '01975' AND l.timestamp BETWEEN '2020-01-01' AND '2020-01-05' AND l.parameter = 'temperature_air_mean_2m' ORDER BY 1`,
  'wide: hourly rows round midnight with a TIMESTAMPTZ end': `SELECT station_id, count(humidity) AS n, max(timestamp) AS last FROM ${HW} WHERE station_id IN ('01975', '03987') AND timestamp BETWEEN '2020-01-31' AND TIMESTAMPTZ '2020-01-31 20:00:00-05:00' GROUP BY ALL ORDER BY 1`,
  'wide: hourly rows with a TIMESTAMP_NS bound and a column': `SELECT station_id, min(${T}) AS t, max(timestamp) AS last FROM ${HW} WHERE station_id = '03987' AND timestamp >= '2020-01-31 23:00:00' AND timestamp <= CAST('2020-01-31 20:30:00-05:00' AS TIMESTAMP_NS) GROUP BY ALL ORDER BY 1`,
}
Object.assign(WIDE_CASES, {
  'wide: a column by its place, which no name says': `SELECT v.timestamp, #8 AS rain FROM ${W} v WHERE v.station_id = '01975' AND v.timestamp BETWEEN '2020-01-01' AND '2020-01-05' AND v.${T} IS NOT NULL ORDER BY 1`,
  'wide: a star of the name of a table with no alias': `SELECT ${W}.* FROM ${W} WHERE ${W}.station_id = '01975' AND ${W}.timestamp BETWEEN '2020-01-01' AND '2020-01-03' ORDER BY ${W}.timestamp`,
  'wide: a star of the name of a table with no alias, with a column named too': `SELECT ${W}.${R}, ${W}.* FROM ${W} WHERE ${W}.station_id = '01975' AND ${W}.timestamp BETWEEN '2020-01-01' AND '2020-01-03' ORDER BY ${W}.timestamp`,
  'wide: COLUMNS of a star of the name of a table with no alias': `SELECT COLUMNS(${W}.*) FROM ${W} WHERE station_id = '01975' AND timestamp BETWEEN '2020-01-01' AND '2020-01-03' ORDER BY timestamp`,
  'wide: the stations and the values joined, each qualified by its whole name': `SELECT ${S}.name, count(${W}.${T}) AS n FROM ${W} JOIN ${S} USING (station_id) WHERE ${S}.name IN ('Potsdam', 'Kiel-Holtenau') AND ${W}.timestamp BETWEEN '2020-01-01' AND '2020-01-05' GROUP BY ${S}.name ORDER BY 1`,
  'wide: the name of the stations table as a star, joined to a long table': `SELECT ${S}.*, count(*) AS n FROM ${S} JOIN ${D} USING (station_id) WHERE ${S}.name = 'Potsdam' AND ${D}.timestamp BETWEEN '2020-01-01' AND '2020-01-03' AND ${D}.parameter = '${T}' GROUP BY ALL ORDER BY 1`,
  'wide: a correlated subquery that reaches the whole name of the table around it': `SELECT ${W}.timestamp, (SELECT count(*) FROM ${S} s2 WHERE s2.station_id = ${W}.station_id) AS n FROM ${W} WHERE ${W}.station_id = '01975' AND ${W}.timestamp BETWEEN '2020-01-01' AND '2020-01-03' AND ${W}.${T} IS NOT NULL ORDER BY 1`,
  'wide: a column by its place in the ON of a join': `SELECT a.timestamp, b.${T} AS t FROM ${W} a JOIN ${W} b ON a.station_id = b.station_id AND a.timestamp = b.timestamp AND #8 IS NOT NULL WHERE a.station_id = '01975' AND a.timestamp BETWEEN '2020-01-01' AND '2020-01-10' AND b.station_id = '01975' AND b.timestamp BETWEEN '2020-01-01' AND '2020-01-10' ORDER BY 1`,
  'wide: a column by its place in a subquery': `SELECT a.timestamp, (SELECT max(#8) FROM ${W} c WHERE c.station_id = '01975' AND c.timestamp BETWEEN '2020-01-01' AND '2020-01-10') AS m FROM ${W} a WHERE a.station_id = '01975' AND a.timestamp BETWEEN '2020-01-01' AND '2020-01-05' AND a.${T} IS NOT NULL ORDER BY 1`,
  'wide: a column by its place in a WHERE, and the output by its place': `SELECT station_id, timestamp FROM ${W} WHERE station_id = '01975' AND timestamp BETWEEN '2020-01-01' AND '2020-01-20' AND #8 > 100 ORDER BY 2`,
  'wide: the output by its place, which names nothing': `SELECT station_id, avg(${T}) AS t FROM ${W} WHERE station_id IN ('01975', '03987') AND timestamp BETWEEN '2020-01-01' AND '2020-01-31' GROUP BY 1 ORDER BY 1`,
  'wide: the distinct times, which names no column, on a table where rain has no row on some days': `SELECT station_id, count(DISTINCT timestamp) AS n FROM ${W} WHERE station_id IN ('01975', '03987') AND timestamp BETWEEN '2020-01-01' AND '2020-01-31' GROUP BY ALL ORDER BY 1`,
  'wide: the rows counted with the sparse column named too: count(*) takes every parameter, so the days rain has no row on are counted': `SELECT station_id, count(*) AS n, count(${R}) AS r FROM ${W} WHERE station_id IN ('01975', '03987') AND timestamp BETWEEN '2020-01-01' AND '2020-01-31' GROUP BY ALL ORDER BY 1`,
  'wide: a star with the sparse column named too': `SELECT ${R}, * FROM ${W} WHERE station_id = '01975' AND timestamp BETWEEN '2020-01-01' AND '2020-01-31' ORDER BY timestamp`,
  'wide: the rows counted with the dense column named, which has a row at every time': `SELECT station_id, count(timestamp) AS n, count(${T}) AS t FROM ${W} WHERE station_id IN ('01975', '03987') AND timestamp BETWEEN '2020-01-01' AND '2020-01-31' GROUP BY ALL ORDER BY 1`,
})
const ALL_CASES: Record<string, string> = { ...CASES, ...WIDE_CASES }

// What a query that names only a parameter with gaps does not give the same on: its table has the rows at which that parameter has one
// (documented in docs/web-app/query.md), so what counts rows, or tells a missing value by a null, sees fewer of them than the table of all
// the parameters. Each is held to the number it comes to, and to the same query on the dense column, which gives the same on both.
const DIVERGING: Record<string, string> = {
  'the times counted with the sparse column named': `SELECT station_id, count(timestamp) AS n, count(${R}) AS r FROM ${W} WHERE station_id IN ('01975', '03987') AND timestamp BETWEEN '2020-01-01' AND '2020-01-31' GROUP BY ALL ORDER BY 1`,
  'a missing value told by a null of the sparse column': `SELECT station_id, sum(CASE WHEN ${R} IS NULL THEN 1 ELSE 0 END) AS missing FROM ${W} WHERE station_id IN ('01975', '03987') AND timestamp BETWEEN '2020-01-01' AND '2020-01-31' GROUP BY ALL ORDER BY 1`,
}

/** The rows of a parameter of the fixture, of the stations and days of the window */
function fixtureRows(parameter: string, stations: string[]) {
  return values.filter(row => row.parameter === parameter && stations.includes(row.station_id) && row.timestamp.slice(0, 10) >= '2020-01-01' && row.timestamp.slice(0, 10) <= '2020-01-31')
}

let full: QueryEngine
let narrowed: QueryEngine

/**
 * Loads the tables on both engines: all the rows on one, on the other only those the requests ask for (all where a query reads no values
 * table), each dataset as the long table and as the wide table of the same rows, as the page makes them
 */
async function loadBoth(requests: ValuesRequest[] | null) {
  const asked = (rows: Value[], key: string, shape: 'wide' | 'long') => requests === null || !requests.length
    ? rows
    : rows.filter(row => requests.some(request =>
        request.table.dataset === key
        && request.table.shape === shape
        && request.stations.includes(row.station_id)
        && (request.parameters === null || request.parameters.includes(row.parameter))
        && (request.window === null || (row.timestamp.slice(0, 10) >= request.window.start && row.timestamp.slice(0, 10) <= request.window.end))))
  for (const [engine, narrow] of [[full, false], [narrowed, true]] as const) {
    await engine.clear()
    await engine.load({ provider: 'dwd', network: 'observation', table: 'stations', columns: STATIONS_COLUMNS, data: stationsColumns(DWD_STATIONS as never) })
    for (const [key, rows] of Object.entries(ROWS)) {
      const dataset = DATASETS[key]!
      for (const shape of ['wide', 'long'] as const) {
        const own = narrow ? asked(rows, key, shape) : rows
        await engine.load({
          provider: 'dwd',
          network: 'observation',
          table: engineTable(key, shape),
          columns: shape === 'wide' ? wideColumns(dataset) : VALUES_COLUMNS,
          data: shape === 'wide' ? wideRows(own, dataset.parameters.map(parameter => parameter.name)) : valuesColumns(own),
        })
      }
    }
  }
}

beforeAll(async () => {
  full = await QueryEngine.start(await nodeBackend())
  narrowed = await QueryEngine.start(await nodeBackend())
})

afterAll(async () => {
  await full.close()
  await narrowed.close()
})

function planned(written: string) {
  const { sql } = rewriteNames(written, CATALOG)
  const { requests } = resolve(analyse(readSql(sql), CATALOG), CATALOG, { 'dwd.observation': DWD_STATIONS }, { limits: LIMITS, now: NOW })
  return { sql, requests }
}

describe('a query on the rows its plan asks for', () => {
  it.each(Object.entries(ALL_CASES))('gives the result it gives on all the rows: %s', async (_name, written) => {
    const { sql, requests } = planned(written)
    await loadBoth(requests)
    const [all, some] = [await full.run(sql, undefined, 100_000), await narrowed.run(sql, undefined, 100_000)]
    expect(some.columns).toEqual(all.columns)
    expect(some.total).toBe(all.total)
    expect(some.rows).toEqual(all.rows)
    // the plan fetched less than all, or the case has no values table to fetch
    for (const request of requests) {
      const rows = ROWS[request.table.dataset!]!
      expect(request.stations.length < 6 || request.window !== null || request.parameters !== null).toBe(true)
      expect(rows.length).toBeGreaterThan(0)
    }
  })

  // one DuckDB-WASM load and query per case in a single test: it grows with the cases and with the runner's load
  it('has cases that return rows, so that equal is not equal for being empty', async () => {
    let nonEmpty = 0
    for (const written of Object.values(ALL_CASES)) {
      await loadBoth(null)
      if ((await full.run(rewriteNames(written, CATALOG).sql, undefined, 10)).total > 0)
        nonEmpty++
    }
    expect(nonEmpty).toBeGreaterThanOrEqual(Object.keys(ALL_CASES).length - 3)
  }, 60_000)

  it('asks for less of a wide table where it names columns, and all of it where it does not', () => {
    const fetched = (written: string) => planned(written).requests.map(request => request.fetched)
    expect(fetched(WIDE_CASES['wide: a column used only in the WHERE']!)).toEqual([[R]])
    expect(fetched(WIDE_CASES['wide: a column used only in the ORDER BY']!)).toEqual([[T]])
    expect(fetched(WIDE_CASES['wide: every column by a star']!)[0]).toHaveLength(5)
    expect(fetched(WIDE_CASES['wide: the rows counted, which names no column']!)[0]).toHaveLength(5)
    expect(fetched(WIDE_CASES['wide: a row as a struct']!)[0]).toHaveLength(5)
  })

  it('would see a plan that leaves a row out: the same queries on rows with one station less differ', async () => {
    const { sql, requests } = planned(CASES['an OR of an id with a parameter not equal, and an id']!)
    await loadBoth(requests.map(request => ({ ...request, stations: request.stations.filter(id => id !== '01975') })))
    const [all, some] = [await full.run(sql, undefined, 1000), await narrowed.run(sql, undefined, 1000)]
    expect(some.rows).not.toEqual(all.rows)
  })

  it.each(Object.entries(DIVERGING))('documents what a table of the parameters asked for gives: %s', async (name, written) => {
    const { sql, requests } = planned(written)
    expect(requests[0]!.fetched).toEqual([R])
    await loadBoth(requests)
    const [all, some] = [await full.run(sql, undefined, 1000), await narrowed.run(sql, undefined, 1000)]
    const stations = ['01975', '03987']
    const days = (id: string, rows: Value[]) => new Set(rows.filter(row => row.station_id === id).map(row => row.timestamp)).size
    const rain = fixtureRows(R, stations)
    const temperature = fixtureRows(T, stations)
    expect(some.total).toBe(all.total)
    if (name.startsWith('the times')) {
      // the sparse column's own count is the same; the count of the times is of the days it has a row
      expect(some.rows.map(row => row.r)).toEqual(all.rows.map(row => row.r))
      expect(some.rows.map(row => Number(row.n))).toEqual(stations.map(id => days(id, rain)))
      expect(all.rows.map(row => Number(row.n))).toEqual(stations.map(id => days(id, temperature)))
    }
    else {
      // the null of a value with a row, and not the day with no row at all, which only the table of all the parameters has
      const nulls = (id: string) => rain.filter(row => row.station_id === id && row.value === null).length
      expect(some.rows.map(row => Number(row.missing))).toEqual(stations.map(nulls))
      expect(all.rows.map(row => Number(row.missing))).toEqual(stations.map(id => nulls(id) + days(id, temperature) - days(id, rain)))
    }
    expect(some.rows).not.toEqual(all.rows)
  })

  it('has the days that rain has no row on, so that the cases above tell the rows of the tables apart', () => {
    expect(days_(R)).toBeLessThan(days_(T))
    function days_(parameter: string) {
      return fixtureRows(parameter, ['01975', '03987']).length
    }
  })

  it.each([
    `SELECT (SELECT count(*) FROM (TABLE ${W}) t) AS n FROM ${W} v WHERE v.station_id = '01975' AND v.timestamp BETWEEN '2020-01-01' AND '2020-01-02' AND v.${T} IS NOT NULL`,
    `SELECT (SELECT count(*) FROM (TABLE ${D}) t) AS n FROM ${D} v WHERE v.station_id = '01975' AND v.timestamp BETWEEN '2020-01-01' AND '2020-01-02'`,
    `SELECT count(*) FROM (TABLE ${S}) s`,
    `SELECT * FROM (SUMMARIZE ${W})`,
    `SELECT * FROM (DESCRIBE ${W})`,
    `SELECT * FROM (PIVOT ${D} ON parameter USING sum(value))`,
    `SELECT 1 AS a UNION ALL TABLE ${S}`,
    // after a list of CTEs, and nested
    `WITH c AS (SELECT * FROM ${D} v WHERE ${F}) TABLE ${D}`,
    `SELECT (SELECT count(*) FROM (WITH z AS (SELECT 1) TABLE ${D})) AS n FROM ${D} v WHERE ${F}`,
    // after the other words of a set operation
    `SELECT * FROM ${D} v WHERE ${F} UNION ALL BY NAME TABLE ${D}`,
    `SELECT * FROM ${D} v WHERE ${F} UNION DISTINCT TABLE ${D}`,
    `SELECT * FROM ${D} v WHERE ${F} EXCEPT TABLE ${D}`,
    // PIVOT and UNPIVOT after a list of CTEs, and the names DuckDB has for them
    `WITH c AS (SELECT * FROM ${D} v WHERE ${F}) PIVOT ${D} ON parameter USING count(*)`,
    `WITH c AS (SELECT * FROM ${D} v WHERE ${F}) UNPIVOT ${W} ON ${T}`,
    `SELECT * FROM (PIVOT_WIDER ${D} ON parameter USING sum(value))`,
    `SELECT * FROM (PIVOT_LONGER ${W} ON ${T})`,
    // words the list does not hold: the table is read where no source of it was recorded
    `SELECT * FROM (SHOW ${S})`,
    `SELECT * FROM (DESC ${W})`,
    `SELECT * FROM (FROM (SHOW ${S}))`,
  ])('refuses a table read by a statement of its own, which no request is planned for: %s', (written) => {
    expect(() => planned(written)).toThrowError(/query-statement/)
  })

  it('would see a wide plan that leaves a column out: a column not fetched is null, and the results differ', async () => {
    const { sql, requests } = planned(WIDE_CASES['wide: a column used only in the WHERE']!)
    await loadBoth(requests.map(request => ({ ...request, parameters: [T] })))
    const [all, some] = [await full.run(sql, undefined, 1000), await narrowed.run(sql, undefined, 1000)]
    expect(some.rows).not.toEqual(all.rows)
  })
})
