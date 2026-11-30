import type { Value } from '#shared/types/api'
import { afterAll, beforeAll, describe, expect, it } from 'vitest'
import { STATIONS_COLUMNS, VALUES_COLUMNS } from '../../app/utils/query-catalog'
import { QueryEngine } from '../../app/utils/query-engine'
import { analyse, resolve } from '../../app/utils/query-planner'
import { readSql } from '../../app/utils/query-sql'
import { stationsColumns, valuesColumns } from '../../app/utils/query-tables'
import { CATALOG, DWD_STATIONS, LIMITS, NOW } from '../helpers/query-fixtures'
import { nodeBackend } from '../helpers/query-node-backend'

// The plans held to DuckDB-wasm itself (GH-4554): a query is run twice, once on all the rows of the tables and once on only the rows the
// plan would ask the server for, and the two results must be the same. A condition that is sent must never leave out a row the query
// needed. The tables are small and made to have what the conditions can tell apart: six stations (one of them closed), two parameters,
// 53 days, nulls among the values, and the stations table in full on both sides, as the page loads it.

const D = 'dwd.observation."daily/climate_summary"'
const S = 'dwd.observation.stations'
const TABLE = D

const PARAMETERS = ['temperature_air_mean_2m', 'precipitation_height']
const values: Value[] = []
for (const [stationIndex, station] of DWD_STATIONS.entries()) {
  for (const [parameterIndex, parameter] of PARAMETERS.entries()) {
    for (let day = 0; day < 53; day++) {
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

const CASES: Record<string, string> = {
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

let full: QueryEngine
let narrowed: QueryEngine

async function loadBoth(rowsOfBoth: (rows: Value[]) => Value[]) {
  for (const [engine, rows] of [[full, values], [narrowed, rowsOfBoth(values)]] as const) {
    await engine.clear()
    await engine.load({ provider: 'dwd', network: 'observation', table: 'stations', columns: STATIONS_COLUMNS, data: stationsColumns(DWD_STATIONS as never) })
    await engine.load({ provider: 'dwd', network: 'observation', table: 'daily/climate_summary', columns: VALUES_COLUMNS, data: valuesColumns(rows) })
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

describe('a query on the rows its plan asks for', () => {
  it.each(Object.entries(CASES))('gives the result it gives on all the rows: %s', async (_name, sql) => {
    const analysis = analyse(readSql(sql), CATALOG)
    const { requests } = resolve(analysis, CATALOG, { 'dwd.observation': DWD_STATIONS }, { limits: LIMITS, now: NOW })
    const kept = (rows: Value[]) => rows.filter(row => requests.some(request =>
      request.table.name === TABLE
      && request.stations.includes(row.station_id)
      && (request.parameters === null || request.parameters.includes(row.parameter))
      && (request.window === null || (row.timestamp.slice(0, 10) >= request.window.start && row.timestamp.slice(0, 10) <= request.window.end))))
    await loadBoth(rows => requests.length ? kept(rows) : rows)
    const [all, some] = [await full.run(sql, undefined, 100_000), await narrowed.run(sql, undefined, 100_000)]
    expect(some.columns).toEqual(all.columns)
    expect(some.total).toBe(all.total)
    expect(some.rows).toEqual(all.rows)
    // the plan fetched less than all, or the case has no values table to fetch
    if (requests.length)
      expect(kept(values).length).toBeLessThan(values.length)
  })

  it('has cases that return rows, so that equal is not equal for being empty', async () => {
    let nonEmpty = 0
    for (const sql of Object.values(CASES)) {
      await loadBoth(rows => rows)
      if ((await full.run(sql, undefined, 10)).total > 0)
        nonEmpty++
    }
    expect(nonEmpty).toBeGreaterThanOrEqual(Object.keys(CASES).length - 2)
  })

  it('would see a plan that leaves a row out: the same queries on rows with one station less differ', async () => {
    const sql = CASES['an OR of an id with a parameter not equal, and an id']!
    await loadBoth(rows => rows.filter(row => row.station_id !== '01975'))
    const [all, some] = [await full.run(sql, undefined, 1000), await narrowed.run(sql, undefined, 1000)]
    expect(some.rows).not.toEqual(all.rows)
  })
})
