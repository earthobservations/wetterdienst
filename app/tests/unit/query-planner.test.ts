import type { StationLists } from '../../app/utils/query-planner'
import { describe, expect, it } from 'vitest'
import { analyse, likeRegExp, networksNamed, QueryRefused, resolve } from '../../app/utils/query-planner'
import { CATALOG, DWD_STATIONS, LIMITS, NOW, treeOf } from '../helpers/query-fixtures'

// The planner of the Query page (GH-4554): from a query, as the page's own reader gives it (`utils/query-sql.ts`), to the REST requests
// it needs. `tests/unit/query-differential.test.ts` holds the plans to DuckDB-wasm: the same query on all the rows and on those it fetches.

const DAILY = 'dwd.observation."daily/climate_summary"'
const STATIONS = 'dwd.observation.stations'
const LISTS: StationLists = { 'dwd.observation': DWD_STATIONS }

async function plan(sql: string, options: { limits?: typeof LIMITS, lists?: StationLists } = {}) {
  const analysis = analyse(await treeOf(sql), CATALOG)
  const resolved = resolve(analysis, CATALOG, options.lists ?? LISTS, { limits: options.limits ?? LIMITS, now: NOW })
  return { analysis, ...resolved }
}

async function refusal(sql: string, options: Parameters<typeof plan>[1] = {}): Promise<QueryRefused> {
  try {
    await plan(sql, options)
  }
  catch (error) {
    expect(error).toBeInstanceOf(QueryRefused)
    return error as QueryRefused
  }
  throw new Error('the query was not refused')
}

describe('the query of the issue', () => {
  const sql = `SELECT year(timestamp) AS year, s.name, round(avg(v.value), 2) AS mean_temp
FROM ${DAILY} v
JOIN ${STATIONS} s USING (station_id)
WHERE s.name IN ('Hamburg-Fuhlsbüttel', 'Potsdam')
  AND v.timestamp BETWEEN '1995-01-01' AND '2024-12-31'
  AND v.parameter = 'temperature_air_mean_2m'
GROUP BY ALL
ORDER BY year, s.name`

  it('is one values request for the two stations the names give, the parameter and the window', async () => {
    const { requests, analysis } = await plan(sql)
    expect(networksNamed(await treeOf(sql))).toEqual(['dwd.observation'])
    expect(requests).toHaveLength(1)
    expect(requests[0]!.query).toEqual({
      provider: 'dwd',
      network: 'observation',
      parameters: 'daily/climate_summary/temperature_air_mean_2m',
      stations: '01975,03987',
      timestamp: '1995-01-01/2024-12-31',
      shape: 'long',
      humanize: true,
      convert_units: true,
    })
    expect(requests[0]!.window).toEqual({ start: '1995-01-01', end: '2024-12-31' })
    // two stations, one parameter, 30 years of days: an upper bound
    expect(requests[0]!.rows).toBe(2 * 10_958)
    expect(analysis.local).toEqual([])
    expect(analysis.sent.map(sent => [sent.kind, sent.text])).toEqual([
      ['station', 's.name IN (\'Hamburg-Fuhlsbüttel\', \'Potsdam\')'],
      ['window', 'v.timestamp 1995-01-01 … 2024-12-31'],
      ['parameter', 'v.parameter = \'temperature_air_mean_2m\''],
    ])
  })

  it('reads the list of the network, for the names and for the stations table', async () => {
    const analysis = analyse(await treeOf(sql), CATALOG)
    expect(analysis.needsList).toEqual(['dwd.observation'])
    expect(analysis.stationDatasets).toEqual({ 'dwd.observation': ['daily/climate_summary'] })
    expect(analysis.tables.map(table => table.name)).toEqual([DAILY, STATIONS])
  })

  it('needs the list: without it the query cannot be planned', async () => {
    const analysis = analyse(await treeOf(sql), CATALOG)
    expect(() => resolve(analysis, CATALOG, {}, { limits: LIMITS, now: NOW })).toThrowError(QueryRefused)
  })
})

describe('what is refused', () => {
  it('a values table with no window, naming the table: a station\'s whole record is never asked for, whether or not the network requires a date', async () => {
    const error = await refusal(`SELECT * FROM ${DAILY} WHERE station_id = '01975'`)
    expect(error.code).toBe('no-window')
    expect(error.params.table).toBe(DAILY)
    expect(CATALOG['dwd.observation']!.dateRequired).toBe(false)
    expect(CATALOG['noaa.ghcn']!.dateRequired).toBe(true)
    expect((await refusal(`SELECT * FROM noaa.ghcn."daily/data" WHERE station_id = 'USW00094728'`)).code).toBe('no-window')
  })

  it('a values table with no station', async () => {
    const error = await refusal(`SELECT * FROM ${DAILY} WHERE timestamp BETWEEN '2020-01-01' AND '2020-12-31'`)
    expect(error.code).toBe('no-station')
  })

  it('a values table with neither', async () => {
    expect((await refusal(`SELECT * FROM ${DAILY}`)).code).toBe('no-station')
  })

  it('a window with an end and no start', async () => {
    expect((await refusal(`SELECT * FROM ${DAILY} WHERE station_id = '01975' AND timestamp < '2020-01-01'`)).code).toBe('window-open-start')
  })

  it('a window that is empty', async () => {
    const error = await refusal(`SELECT * FROM ${DAILY} WHERE station_id = '01975' AND timestamp >= '2021-01-01' AND timestamp <= '2020-01-01'`)
    expect(error.code).toBe('window-empty')
  })

  it('stations no station matches', async () => {
    expect((await refusal(`SELECT * FROM ${DAILY} v JOIN ${STATIONS} s USING (station_id) WHERE s.name = 'Atlantis' AND v.timestamp >= '2020-01-01' AND v.timestamp <= '2020-02-01'`)).code).toBe('no-stations-match')
  })

  it('stations that only a subquery names: a subquery is left to the browser, so it names none', async () => {
    const error = await refusal(`SELECT * FROM ${DAILY} WHERE station_id IN (SELECT station_id FROM ${STATIONS} WHERE name = 'Potsdam') AND timestamp BETWEEN '2020-01-01' AND '2020-02-01'`)
    expect(error.code).toBe('no-station')
  })

  it('a station condition that is an OR with something that is no station', async () => {
    const error = await refusal(`SELECT * FROM ${DAILY} WHERE (station_id = '01975' OR value > 30) AND timestamp BETWEEN '2020-01-01' AND '2020-02-01'`)
    expect(error.code).toBe('no-station')
  })

  it('a station id given as a number, which is not the text the network numbers it by', async () => {
    expect((await refusal(`SELECT * FROM ${DAILY} WHERE station_id = 1975 AND timestamp BETWEEN '2020-01-01' AND '2020-02-01'`)).code).toBe('no-station')
  })

  it('a parameter the dataset does not have, with the nearest it has', async () => {
    const error = await refusal(`SELECT * FROM ${DAILY} WHERE station_id = '01975' AND parameter = 'temperature_air_mean' AND timestamp BETWEEN '2020-01-01' AND '2020-02-01'`)
    expect(error.code).toBe('unknown-parameter')
    expect(error.params.suggestions).toContain('temperature_air_mean_2m')
  })

  it('an unknown provider, a network, a dataset', async () => {
    const provider = await refusal(`SELECT * FROM dwdd.observation.stations`)
    expect(provider.code).toBe('unknown-provider')
    expect(provider.params.suggestions).toBe('dwd')
    const network = await refusal(`SELECT * FROM dwd.observations.stations`)
    expect(network.code).toBe('unknown-network')
    expect(network.params.suggestions).toBe('observation')
    const table = await refusal(`SELECT * FROM dwd.observation."daily/climate_sumary"`)
    expect(table.code).toBe('unknown-table')
    expect(table.params.suggestions).toContain('daily/climate_summary')
  })

  it('a table with no provider or network', async () => {
    expect((await refusal(`SELECT * FROM stations`)).code).toBe('unknown-table')
    expect((await refusal(`SELECT * FROM observation.stations`)).code).toBe('unknown-table')
  })

  it('a network that needs credentials the server does not hold', async () => {
    expect((await refusal(`SELECT * FROM aemet.observation.stations`)).code).toBe('needs-credentials')
  })

  it('more stations than the server allows in one request, before anything is asked', async () => {
    const error = await refusal(`SELECT * FROM ${DAILY} WHERE station_id IN ('01975', '03987', '00433') AND timestamp BETWEEN '2020-01-01' AND '2020-02-01'`, { limits: { ...LIMITS, max_stations: 2 } })
    expect(error.code).toBe('too-many-stations')
    expect(error.params).toMatchObject({ count: 3, maximum: 2 })
  })

  it('more rows than the server sends in one answer, by its own count', async () => {
    const error = await refusal(`SELECT * FROM dwd.observation."10_minutes/precipitation" WHERE station_id IN ('01975', '03987') AND timestamp BETWEEN '2000-01-01' AND '2024-12-31'`)
    expect(error.code).toBe('too-many-rows')
    expect(error.params.maximum).toBe(500_000)
  })
})

describe('what is sent', () => {
  it('stations by their ids, with no list read', async () => {
    const sql = `SELECT * FROM ${DAILY} WHERE station_id IN ('01975', '03987') AND timestamp BETWEEN '2020-01-01' AND '2020-01-31'`
    const analysis = analyse(await treeOf(sql), CATALOG)
    expect(analysis.needsList).toEqual([])
    const { requests } = resolve(analysis, CATALOG, {}, { limits: LIMITS, now: NOW })
    expect(requests[0]!.stations).toEqual(['01975', '03987'])
    // no record is known, so the stations are counted over the window
    expect(requests[0]!.rows).toBe(2 * 5 * 31)
    expect(requests[0]!.parameters).toBeNull()
    expect(requests[0]!.query.parameters).toBe('daily/climate_summary')
  })

  it('stations by a pattern, a region, a position', async () => {
    const window = `v.timestamp BETWEEN '2020-01-01' AND '2020-01-31'`
    const select = (where: string) => `SELECT * FROM ${DAILY} v JOIN ${STATIONS} s USING (station_id) WHERE ${where} AND ${window}`
    expect((await plan(select(`s.name LIKE 'Kiel%'`))).requests[0]!.stations).toEqual(['02564'])
    expect((await plan(select(`s.name ILIKE 'potsd_m'`))).requests[0]!.stations).toEqual(['03987'])
    expect((await plan(select(`s.region = 'Schleswig-Holstein'`))).requests[0]!.stations).toEqual(['02564', '04411'])
    expect((await plan(select(`s.latitude BETWEEN 52 AND 53 AND s.longitude > 13`))).requests[0]!.stations).toEqual(['00433', '03987'])
    expect((await plan(select(`s.elevation >= 2000`))).requests[0]!.stations).toEqual(['05792'])
    expect((await plan(select(`s.name NOT LIKE '%a%' AND s.region <> 'Berlin'`))).requests[0]!.stations).toEqual(['04411', '05792'])
  })

  it('the ends of a box are in it, and a station that has no position is in no box', async () => {
    const lists = { 'dwd.observation': [...DWD_STATIONS, { station_id: '99999', name: 'Nowhere', latitude: null, longitude: null }] }
    const sql = `SELECT * FROM ${DAILY} v JOIN ${STATIONS} s USING (station_id) WHERE s.latitude >= 52.3813 AND s.latitude <= 52.3813 AND v.timestamp BETWEEN '2020-01-01' AND '2020-01-31'`
    expect((await plan(sql, { lists })).requests[0]!.stations).toEqual(['03987'])
  })

  it('a name that is NULL is neither equal to a name nor different from it', async () => {
    const lists = { 'dwd.observation': [...DWD_STATIONS, { station_id: '99999', name: null }] }
    const sql = `SELECT * FROM ${DAILY} v JOIN ${STATIONS} s USING (station_id) WHERE s.name NOT IN ('Potsdam') AND v.timestamp BETWEEN '2020-01-01' AND '2020-01-31'`
    const { requests } = await plan(sql, { lists })
    expect(requests[0]!.stations).not.toContain('99999')
    expect(requests[0]!.stations).not.toContain('03987')
    expect(requests[0]!.stations).toHaveLength(5)
  })

  it('stations joined by a condition of the WHERE, not USING', async () => {
    const sql = `SELECT * FROM ${DAILY} v, ${STATIONS} s WHERE v.station_id = s.station_id AND s.name = 'Potsdam' AND v.timestamp BETWEEN '2020-01-01' AND '2020-01-31'`
    expect((await plan(sql)).requests[0]!.stations).toEqual(['03987'])
  })

  it('stations joined by an inner join\'s ON', async () => {
    const sql = `SELECT * FROM ${DAILY} v JOIN ${STATIONS} s ON s.station_id = v.station_id AND s.name = 'Potsdam' WHERE v.timestamp BETWEEN '2020-01-01' AND '2020-01-31'`
    expect((await plan(sql)).requests[0]!.stations).toEqual(['03987'])
  })

  it('not the stations of a table that is not joined on the station id', async () => {
    const sql = `SELECT * FROM ${DAILY} v CROSS JOIN ${STATIONS} s WHERE s.name = 'Potsdam' AND v.station_id = '01975' AND v.timestamp BETWEEN '2020-01-01' AND '2020-01-31'`
    const { requests, analysis } = await plan(sql)
    expect(requests[0]!.stations).toEqual(['01975'])
    expect(analysis.local).toEqual([{ reason: 'stations', columns: ['s.name'] }])
  })

  it('not a condition of the ON of an outer join, which keeps the rows of the side it does not narrow', async () => {
    const sql = `SELECT * FROM ${DAILY} v LEFT JOIN ${STATIONS} s ON s.station_id = v.station_id AND s.name = 'Potsdam' WHERE v.station_id IN ('01975', '03987') AND v.timestamp BETWEEN '2020-01-01' AND '2020-01-31'`
    expect((await plan(sql)).requests[0]!.stations).toEqual(['01975', '03987'])
  })

  it('the parameters: one, several, a pattern, and the whole dataset where none is named', async () => {
    const sql = (where: string) => `SELECT * FROM ${DAILY} WHERE station_id = '01975' AND timestamp BETWEEN '2020-01-01' AND '2020-01-31' AND ${where}`
    expect((await plan(sql(`parameter = 'precipitation_height'`))).requests[0]!.parameters).toEqual(['precipitation_height'])
    expect((await plan(sql(`parameter IN ('sunshine_duration', 'precipitation_height')`))).requests[0]!.query.parameters)
      .toBe('daily/climate_summary/precipitation_height,daily/climate_summary/sunshine_duration')
    expect((await plan(sql(`parameter LIKE 'temperature%'`))).requests[0]!.parameters)
      .toEqual(['temperature_air_mean_2m', 'temperature_air_max_2m', 'temperature_air_min_2m'])
    expect((await plan(sql(`(parameter = 'temperature_air_mean_2m' OR parameter = 'sunshine_duration')`))).requests[0]!.parameters)
      .toEqual(['temperature_air_mean_2m', 'sunshine_duration'])
    // a parameter condition that leaves them all asks for the dataset
    expect((await plan(sql(`parameter NOT LIKE 'zzz%'`))).requests[0]!.parameters).toBeNull()
  })

  it('a parameter the dataset lacks among others it has is a warning, and the others are asked for', async () => {
    const { requests, warnings } = await plan(`SELECT * FROM ${DAILY} WHERE station_id = '01975' AND timestamp BETWEEN '2020-01-01' AND '2020-01-31' AND parameter IN ('precipitation_height', 'rain')`)
    expect(requests[0]!.parameters).toEqual(['precipitation_height'])
    expect(warnings).toMatchObject([{ code: 'unknown-parameter', params: { name: 'rain' } }])
  })

  it('the window in whole days: the end day comes whole, whatever time of it the query names', async () => {
    const { requests } = await plan(`SELECT * FROM dwd.observation."hourly/temperature_air" WHERE station_id = '01975' AND timestamp >= '2020-01-01 06:00:00' AND timestamp < TIMESTAMP '2020-01-03 12:00:00'`)
    expect(requests[0]!.window).toEqual({ start: '2020-01-01', end: '2020-01-03' })
    expect(requests[0]!.rows).toBe(3 * 24 * 2)
  })

  it('a window from dates cast to a date, or one date alone', async () => {
    const cast = await plan(`SELECT * FROM ${DAILY} WHERE station_id = '01975' AND timestamp BETWEEN DATE '2020-01-01' AND CAST('2020-01-31' AS DATE)`)
    expect(cast.requests[0]!.window).toEqual({ start: '2020-01-01', end: '2020-01-31' })
    const day = await plan(`SELECT * FROM ${DAILY} WHERE station_id = '01975' AND timestamp = '2020-06-01'`)
    expect(day.requests[0]!.window).toEqual({ start: '2020-06-01', end: '2020-06-01' })
  })

  it('a window by the year of the timestamp', async () => {
    const sql = (where: string) => `SELECT * FROM ${DAILY} WHERE station_id = '01975' AND ${where}`
    expect((await plan(sql(`year(timestamp) BETWEEN 1995 AND 2000`))).requests[0]!.window).toEqual({ start: '1995-01-01', end: '2000-12-31' })
    expect((await plan(sql(`year(timestamp) = 2020`))).requests[0]!.window).toEqual({ start: '2020-01-01', end: '2020-12-31' })
    expect((await plan(sql(`year(timestamp) >= 2020 AND year(timestamp) < 2022`))).requests[0]!.window).toEqual({ start: '2020-01-01', end: '2021-12-31' })
    expect((await plan(sql(`2021 > year(timestamp) AND year(timestamp) > 2018`))).requests[0]!.window).toEqual({ start: '2019-01-01', end: '2020-12-31' })
  })

  it('two bounds of a window are both met: the narrower one is sent', async () => {
    const { requests } = await plan(`SELECT * FROM ${DAILY} WHERE station_id = '01975' AND timestamp BETWEEN '2000-01-01' AND '2020-12-31' AND timestamp >= '2010-01-01' AND timestamp < '2012-01-01'`)
    expect(requests[0]!.window).toEqual({ start: '2010-01-01', end: '2012-01-01' })
  })

  it('a window with a start and no end runs to today, and says so', async () => {
    const { requests, warnings } = await plan(`SELECT * FROM ${DAILY} WHERE station_id = '01975' AND timestamp >= '2026-11-01'`)
    expect(requests[0]!.window).toEqual({ start: '2026-11-01', end: '2026-11-30' })
    expect(warnings).toMatchObject([{ code: 'window-until-today', params: { from: '2026-11-01', to: '2026-11-30' } }])
  })

  it('an OR of stations of one table, which are all sent', async () => {
    const { requests } = await plan(`SELECT * FROM ${DAILY} v JOIN ${STATIONS} s USING (station_id) WHERE (s.name = 'Potsdam' OR s.name LIKE 'Kiel%' OR (s.region = 'Hamburg' AND s.elevation < 100)) AND v.timestamp BETWEEN '2020-01-01' AND '2020-01-31'`)
    expect(requests[0]!.stations).toEqual(['01975', '02564', '03987'])
  })

  it('a forecast needs no window, and takes the latest issue', async () => {
    const { requests } = await plan(`SELECT * FROM dwd.mosmix."hourly/small" WHERE station_id = '10382' AND parameter = 'temperature_air_mean_2m'`)
    expect(requests[0]!.query).toEqual({
      provider: 'dwd',
      network: 'mosmix',
      parameters: 'hourly/small/temperature_air_mean_2m',
      stations: '10382',
      shape: 'long',
      humanize: true,
      convert_units: true,
    })
    expect(requests[0]!.window).toBeNull()
    expect(requests[0]!.rows).toBeNull()
  })

  it('a forecast with a window sends it', async () => {
    const { requests } = await plan(`SELECT * FROM dwd.mosmix."hourly/small" WHERE station_id = '10382' AND timestamp BETWEEN '2026-12-01' AND '2026-12-02'`)
    expect(requests[0]!.query.timestamp).toBe('2026-12-01/2026-12-02')
  })

  it('names and quoting as DuckDB reads them: any case, and a quoted table', async () => {
    const { requests } = await plan(`SELECT * FROM DWD.Observation."DAILY/Climate_Summary" WHERE STATION_ID = '01975' AND Timestamp BETWEEN '2020-01-01' AND '2020-01-31'`)
    expect(requests[0]!.table.name).toBe(DAILY)
  })
})

describe('an OR of conditions of several things (a review)', () => {
  const window = `v.timestamp BETWEEN '2020-01-01' AND '2020-01-31'`
  const join = `${DAILY} v JOIN ${STATIONS} s USING (station_id)`

  it('takes of each branch what is about the one thing it sends, and drops the rest, which only widens it', async () => {
    const both = await plan(`SELECT * FROM ${join} WHERE ((s.name = 'Hamburg-Fuhlsbüttel' AND v.parameter = 'temperature_air_mean_2m') OR s.name = 'Potsdam') AND ${window}`)
    expect(both.requests[0]!.stations).toEqual(['01975', '03987'])
    // the parameter is the other branch's no condition, so the whole dataset is asked for
    expect(both.requests[0]!.parameters).toBeNull()
    const ids = await plan(`SELECT * FROM ${DAILY} v WHERE ((v.station_id = '01975' AND v.parameter <> 'precipitation_height') OR v.station_id = '03987') AND ${window}`)
    expect(ids.requests[0]!.stations).toEqual(['01975', '03987'])
  })

  it('takes no window out of a branch: a window is no set of stations', async () => {
    const { requests } = await plan(`SELECT * FROM ${DAILY} v WHERE ((v.station_id = '01975' AND v.timestamp >= '2020-01-01') OR v.station_id = '03987') AND ${window}`)
    expect(requests[0]!.stations).toEqual(['01975', '03987'])
    expect(requests[0]!.window).toEqual({ start: '2020-01-01', end: '2020-01-31' })
  })

  it('says nothing if a branch says nothing of the thing', async () => {
    const error = await refusal(`SELECT * FROM ${join} WHERE ((s.name = 'Potsdam' AND v.parameter = 'x') OR v.parameter = 'temperature_air_mean_2m') AND ${window}`)
    expect(error.code).toBe('no-station')
  })
})

describe('what a review found in the details', () => {
  const join = `${DAILY} v JOIN ${STATIONS} s USING (station_id) WHERE`
  const window = `v.timestamp BETWEEN '2020-01-01' AND '2020-01-31'`

  it('reads LIKE patterns with hyphens and other punctuation as DuckDB does', async () => {
    const stations = async (like: string) => (await plan(`SELECT * FROM ${join} s.name ${like} AND ${window}`)).requests[0]!.stations
    expect(await stations(`LIKE 'Hamburg-Fuhlsb_ttel'`)).toEqual(['01975'])
    expect(await stations(`ILIKE 'kiel-%'`)).toEqual(['02564'])
    expect(await stations(`LIKE 'Berlin-Tempelhof'`)).toEqual(['00433'])
    expect(await stations(`LIKE '%-%'`)).toEqual(['00433', '01975', '02564'])
  })

  it.each(['a-b', 'a/b', 'a.b', 'a+b', 'a?b', 'a(b)', 'a[b]', 'a{b}', 'a|b', 'a^b', 'a$b', 'a\\b', 'a*b', 'ä-ö', '日本-語'])('has a regular expression for the text %s that matches it, and only it', (text) => {
    expect(likeRegExp(text, false).test(text)).toBe(true)
    expect(likeRegExp(text, false).test(`${text}x`)).toBe(false)
  })

  it('reads the day of a timestamp as the text writes it, whatever offset follows (this build has no ICU)', async () => {
    const window = async (between: string) => (await plan(`SELECT * FROM ${DAILY} v WHERE v.station_id = '01975' AND v.timestamp ${between}`)).requests[0]!.window
    expect(await window(`BETWEEN '2020-01-01 00:00:00+01:00' AND '2020-01-31 00:00:00+01:00'`)).toEqual({ start: '2020-01-01', end: '2020-01-31' })
    expect(await window(`BETWEEN '2020-01-01 22:00:00-05:00' AND '2020-01-31 23:30:00-05:00'`)).toEqual({ start: '2020-01-01', end: '2020-01-31' })
    expect(await window(`BETWEEN TIMESTAMPTZ '2020-01-01 00:30:00+02:00' AND '2020-02-01'`)).toEqual({ start: '2020-01-01', end: '2020-02-01' })
  })

  it('reads no condition into a table whose columns are renamed by a list of names', async () => {
    const sql = `SELECT * FROM ${STATIONS} s(resolution, dataset, station_id, start_timestamp, end_timestamp, elevation, longitude, latitude) JOIN ${DAILY} v USING (station_id) WHERE v.station_id IN ('01975', '03987') AND s.elevation > 50 AND ${window}`
    const { requests, analysis } = await plan(sql)
    expect(requests[0]!.stations).toEqual(['01975', '03987'])
    expect(analysis.local).toEqual([{ reason: 'computed', columns: ['s.elevation'] }])
  })

  it('reads an ON that has a function named as a join is (left(), right())', async () => {
    const sql = `SELECT * FROM ${DAILY} v JOIN ${STATIONS} s ON v.station_id = s.station_id AND left(s.name, 1) = 'P' WHERE s.name = 'Potsdam' AND ${window}`
    expect((await plan(sql)).requests[0]!.stations).toEqual(['03987'])
  })

  it.each(['query', 'query_table'])('refuses %s, which names a table by a text', async (name) => {
    const error = await refusal(`SELECT * FROM ${name}('dwd.observation.stations')`)
    expect(error.code).toBe('table-by-name')
    expect(error.params.name).toBe(name)
  })
})

describe('what is left to the browser', () => {
  it('conditions on the value, a computed one, an OR across tables, a subquery', async () => {
    const sql = `SELECT * FROM ${DAILY} v JOIN ${STATIONS} s USING (station_id)
      WHERE s.name = 'Potsdam' AND v.timestamp BETWEEN '2020-01-01' AND '2020-01-31'
        AND v.value > 5
        AND lower(v.parameter) = 'x'
        AND (v.value < 0 OR s.name = 'Kiel-Holtenau')
        AND v.quality_flags IN (SELECT quality_flags FROM ${DAILY} WHERE station_id = '01975' AND timestamp = '2020-01-01')`
    const { analysis, requests } = await plan(sql)
    expect(requests.map(request => request.table.name)).toEqual([DAILY])
    expect(analysis.local.map(local => local.reason)).toEqual(['computed', 'computed', 'or', 'subquery'])
    expect(analysis.local[2]!.columns).toEqual(['v.value', 's.name'])
    // the subquery reads the table again, for the station and the day it names: one request for what both need
    expect(requests[0]!.stations).toEqual(['01975', '03987'])
    expect(requests[0]!.window).toEqual({ start: '2020-01-01', end: '2020-01-31' })
  })

  it('a table read twice is read once, for the union of the stations and the hull of the windows', async () => {
    const sql = `SELECT * FROM ${DAILY} a JOIN ${DAILY} b USING (station_id)
      WHERE a.station_id = '01975' AND a.timestamp BETWEEN '2000-01-01' AND '2000-12-31' AND a.parameter = 'precipitation_height'
        AND b.station_id = '01975' AND b.timestamp BETWEEN '2020-01-01' AND '2020-12-31' AND b.parameter = 'sunshine_duration'`
    const { requests } = await plan(sql)
    expect(requests).toHaveLength(1)
    expect(requests[0]!.parameters).toEqual(['precipitation_height', 'sunshine_duration'])
    expect(requests[0]!.window).toEqual({ start: '2000-01-01', end: '2020-12-31' })
  })

  it('a table read twice is refused if one reading names nothing', async () => {
    const sql = `SELECT * FROM ${DAILY} a, ${DAILY} b WHERE a.station_id = '01975' AND a.timestamp BETWEEN '2000-01-01' AND '2000-12-31'`
    expect((await refusal(sql)).code).toBe('no-station')
  })

  it('a union of two queries reads each for what it names', async () => {
    const sql = `SELECT value FROM ${DAILY} WHERE station_id = '01975' AND timestamp = '2020-01-01'
      UNION ALL SELECT value FROM ${DAILY} WHERE station_id = '03987' AND timestamp = '2020-01-02'`
    const { requests } = await plan(sql)
    expect(requests).toHaveLength(1)
    expect(requests[0]!.stations).toEqual(['01975', '03987'])
    expect(requests[0]!.window).toEqual({ start: '2020-01-01', end: '2020-01-02' })
  })

  it('a CTE is its own query: what it names is read, and a table of the outer query is the CTE', async () => {
    const sql = `WITH d AS (SELECT * FROM ${DAILY} WHERE station_id = '01975' AND timestamp BETWEEN '2020-01-01' AND '2020-01-31')
      SELECT avg(value) FROM d WHERE value > 0`
    const { requests, analysis } = await plan(sql)
    expect(requests).toHaveLength(1)
    expect(analysis.tables.map(table => table.name)).toEqual([DAILY])
  })

  it('a query that names no table of the catalogue asks for nothing', async () => {
    const { requests, analysis } = await plan(`SELECT range AS n FROM range(3)`)
    expect(requests).toEqual([])
    expect(analysis.tables).toEqual([])
  })

  it('a values table of two networks, each for what it names', async () => {
    const sql = `SELECT * FROM ${DAILY} d JOIN noaa.ghcn."daily/data" n ON d.timestamp = n.timestamp
      WHERE d.station_id = '01975' AND n.station_id = 'USW00094728' AND d.timestamp BETWEEN '2020-01-01' AND '2020-01-31' AND n.timestamp BETWEEN '2020-01-01' AND '2020-01-31'`
    expect(networksNamed(await treeOf(sql)).sort()).toEqual(['dwd.observation', 'noaa.ghcn'])
    const { requests } = await plan(sql)
    expect(requests.map(request => request.table.provider)).toEqual(['dwd', 'noaa'])
  })
})

describe('the stations table', () => {
  it('read alone is the list of the network\'s default dataset, and only that', async () => {
    const analysis = analyse(await treeOf(`SELECT name FROM ${STATIONS} WHERE name LIKE 'P%'`), CATALOG)
    expect(analysis.needs).toEqual([])
    expect(analysis.needsList).toEqual(['dwd.observation'])
    expect(analysis.stationDatasets).toEqual({ 'dwd.observation': ['daily/climate_summary'] })
    // the condition filters the list here: it is not sent anywhere
    expect(analysis.sent).toEqual([])
    expect(analysis.local).toEqual([{ reason: 'stations', columns: ['stations.name'] }])
  })

  it('read with values tables of two datasets is the lists of both', async () => {
    const analysis = analyse(await treeOf(`SELECT * FROM ${STATIONS} s JOIN ${DAILY} d USING (station_id) JOIN dwd.observation."hourly/temperature_air" h USING (station_id) WHERE s.name = 'Potsdam'`), CATALOG)
    expect(analysis.stationDatasets).toEqual({ 'dwd.observation': ['daily/climate_summary', 'hourly/temperature_air'] })
  })
})

describe('likeRegExp', () => {
  it('matches the whole text, with % for any text and _ for one character', () => {
    const like = (pattern: string, text: string, ci = false) => likeRegExp(pattern, ci).test(text)
    expect(like('Ham%', 'Hamburg-Fuhlsbüttel')).toBe(true)
    expect(like('ham%', 'Hamburg')).toBe(false)
    expect(like('ham%', 'Hamburg', true)).toBe(true)
    expect(like('P_tsdam', 'Potsdam')).toBe(true)
    expect(like('Potsda', 'Potsdam')).toBe(false)
    expect(like('%burg%', 'Hamburg-Fuhlsbüttel')).toBe(true)
    expect(like('a.c', 'abc')).toBe(false)
    expect(like('a.c', 'a.c')).toBe(true)
    expect(like('(x)', '(x)')).toBe(true)
    expect(like('%', 'with\nnewline')).toBe(true)
    expect(like('Ü%', 'Überlingen')).toBe(true)
  })
})
