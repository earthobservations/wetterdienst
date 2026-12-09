import type { StationLists } from '../../app/utils/query-planner'
import { describe, expect, it } from 'vitest'
import { networksOf } from '../../app/utils/query-names'
import { analyse, likeRegExp, QueryRefused, resolve } from '../../app/utils/query-planner'
import { CATALOG, DWD_STATIONS, LIMITS, NOW, treeOf } from '../helpers/query-fixtures'

// The planner of the Query page (GH-4554): from a query, as the page's own reader gives it (`utils/query-sql.ts`), to the REST requests
// it needs. `tests/unit/query-differential.test.ts` holds the plans to DuckDB-wasm: the same query on all the rows and on those it fetches.

const DAILY = 'wetterdienst.dwd.observation.daily.climate_summary.long'
const STATIONS = 'wetterdienst.dwd.observation.stations'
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
    expect(networksOf(sql, CATALOG)).toEqual(['dwd.observation'])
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
    expect((await refusal(`SELECT * FROM wetterdienst.noaa.ghcn.daily.data.long WHERE station_id = 'USW00094728'`)).code).toBe('no-window')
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
    const provider = await refusal(`SELECT * FROM wetterdienst.dwdd.observation.stations`)
    expect(provider.code).toBe('unknown-provider')
    expect(provider.params.suggestions).toBe('dwd')
    const network = await refusal(`SELECT * FROM wetterdienst.dwd.observations.stations`)
    expect(network.code).toBe('unknown-network')
    expect(network.params.suggestions).toBe('observation')
    const table = await refusal(`SELECT * FROM wetterdienst.dwd.observation.daily.climate_sumary.long`)
    expect(table.code).toBe('unknown-table')
    expect(table.params.suggestions).toContain('wetterdienst.dwd.observation.daily.climate_summary')
  })

  it('a name that stops short, with the names that continue it', async () => {
    expect((await refusal(`SELECT * FROM wetterdienst`)).code).toBe('reserved-name')
    expect((await refusal(`SELECT * FROM wetterdienst.dwd`)).code).toBe('unknown-network')
    const table = await refusal(`SELECT * FROM wetterdienst.dwd.observation`)
    expect(table.code).toBe('unknown-table')
    expect(table.params.suggestions).toContain('wetterdienst.dwd.observation.stations')
    expect((await refusal(`SELECT * FROM wetterdienst.dwd.observation.daily`)).code).toBe('unknown-table')
  })

  it('a table with no provider or network', async () => {
    expect((await refusal(`SELECT * FROM stations`)).code).toBe('unknown-table')
    expect((await refusal(`SELECT * FROM observation.stations`)).code).toBe('unknown-table')
  })

  it('the names tables had before, with the name that is now the one', async () => {
    const stations = await refusal(`SELECT * FROM dwd.observation.stations`)
    expect(stations.code).toBe('unknown-table')
    expect(stations.params.suggestions).toBe('wetterdienst.dwd.observation.stations')
    const dataset = await refusal(`SELECT * FROM dwd.observation."daily/climate_summary" WHERE station_id = '01975'`)
    expect(dataset.code).toBe('unknown-table')
    expect(dataset.params.suggestions).toBe('wetterdienst.dwd.observation.daily.climate_summary')
  })

  it.each([
    'WITH wetterdienst AS (SELECT 1 AS a) SELECT * FROM wetterdienst',
    'WITH "WetterDienst" AS (SELECT 1 AS a) SELECT a FROM "WetterDienst"',
    `SELECT * FROM ${STATIONS} AS wetterdienst`,
    `SELECT * FROM ${STATIONS} WETTERDIENST`,
    `SELECT * FROM (SELECT 1 AS a) "wetterdienst"`,
    'SELECT * FROM range(3) AS Wetterdienst',
    'SELECT * FROM wetterdienst',
  ])('refuses the first word of the names as a CTE, an alias or a table: %s', async (sql) => {
    const error = await refusal(sql)
    expect(error.code).toBe('reserved-name')
    expect(error.params.name).toBe('wetterdienst')
  })

  it('a network that needs credentials the server does not hold', async () => {
    expect((await refusal(`SELECT * FROM wetterdienst.aemet.observation.stations`)).code).toBe('needs-credentials')
  })

  it('more stations than the server allows in one request, before anything is asked', async () => {
    const error = await refusal(`SELECT * FROM ${DAILY} WHERE station_id IN ('01975', '03987', '00433') AND timestamp BETWEEN '2020-01-01' AND '2020-02-01'`, { limits: { ...LIMITS, max_stations: 2 } })
    expect(error.code).toBe('too-many-stations')
    expect(error.params).toMatchObject({ count: 3, maximum: 2 })
  })

  it('more rows than the server sends in one answer, by its own count', async () => {
    const error = await refusal(`SELECT * FROM wetterdienst.dwd.observation.10_minutes.precipitation.long WHERE station_id IN ('01975', '03987') AND timestamp BETWEEN '2000-01-01' AND '2024-12-31'`)
    expect(error.code).toBe('too-many-rows')
    expect(error.params.maximum).toBe(500_000)
  })
})

// A date or a timestamp that does not exist (GH-4677): the planner could not read it, dropped the condition and told the query it had no
// window, which it had. DuckDB reads the same text and refuses it only when the query runs, after the values were fetched.
describe('a date or a timestamp that does not exist', () => {
  const FROM = `SELECT * FROM ${DAILY} WHERE station_id = '01975' AND `
  const JOINED = `SELECT s.name, w.timestamp, w.value FROM ${DAILY} w JOIN ${STATIONS} s USING (station_id) WHERE s.name IN ('Dresden-Klotzsche', 'Magdeburg') AND `

  it('is named, with why, for the query of the issue, and is not told as a missing window', async () => {
    const sql = `SELECT s.name, w.timestamp, w.value
FROM ${DAILY} w
JOIN ${STATIONS} s USING (station_id)
WHERE s.name IN ('Dresden-Klotzsche', 'Magdeburg', 'Zinnwald-Georgenfeld')
  AND w.timestamp BETWEEN '2002-08-09' AND '2002-08-32'
GROUP BY ALL
ORDER BY s.name`
    const error = await refusal(sql)
    expect(error.code).toBe('invalid-day')
    expect(error.params).toEqual({ literal: '2002-08-32', year: 2002, month: 8, days: 31 })
  })

  it.each([
    ['a day past the end of the month', `timestamp BETWEEN '2002-08-09' AND '2002-08-32'`, 'invalid-day', { literal: '2002-08-32', year: 2002, month: 8, days: 31 }],
    ['the 31st of a month of 30', `timestamp = '2002-04-31'`, 'invalid-day', { literal: '2002-04-31', year: 2002, month: 4, days: 30 }],
    ['29 February of a year that is no leap year', `timestamp >= '2023-02-29'`, 'invalid-day-february', { literal: '2023-02-29', year: 2023, month: 2, days: 28 }],
    ['29 February of a century that is no leap year', `timestamp >= '1900-02-29'`, 'invalid-day-february', { literal: '1900-02-29', year: 1900, month: 2, days: 28 }],
    ['30 February of a leap year', `timestamp >= '2024-02-30'`, 'invalid-day-february', { literal: '2024-02-30', year: 2024, month: 2, days: 29 }],
    ['month 13', `timestamp BETWEEN '2002-13-01' AND '2003-01-01'`, 'invalid-month', { literal: '2002-13-01', month: 13 }],
    ['month 0', `timestamp >= '2002-00-10'`, 'invalid-month', { literal: '2002-00-10', month: 0 }],
    ['day 0', `timestamp >= '2002-08-00'`, 'invalid-day-zero', { literal: '2002-08-00' }],
    ['an hour of 25', `timestamp <= '2002-08-09 25:00:00'`, 'invalid-hour', { literal: '2002-08-09 25:00:00', hour: 25 }],
    ['an hour of 24 that is not the end of the day, told in its own words', `timestamp <= '2002-08-09 24:30:00'`, 'invalid-hour-24', { literal: '2002-08-09 24:30:00' }],
    ['an hour of 24 with a fraction of a second', `timestamp <= '2002-08-09 24:00:00.5'`, 'invalid-hour-24', { literal: '2002-08-09 24:00:00.5' }],
    ['an hour of 24 whose seventh digit of fraction is not the end of the day either', `timestamp <= '2002-08-09 24:00:00.9999999'`, 'invalid-hour-24', { literal: '2002-08-09 24:00:00.9999999' }],
    ['a month of one digit', `timestamp BETWEEN '2002-8-9' AND '2002-8-32'`, 'invalid-day', { literal: '2002-8-32', year: 2002, month: 8, days: 31 }],
    ['month 13 of one digit for the day', `timestamp >= '2002-13-1'`, 'invalid-month', { literal: '2002-13-1', month: 13 }],
    ['29 February of a year that is no leap year, of one digit for the month', `timestamp >= '2023-2-29'`, 'invalid-day-february', { literal: '2023-2-29', year: 2023, month: 2, days: 28 }],
    ['a date with a space in front', `timestamp <= ' 2002-08-32'`, 'invalid-day', { literal: ' 2002-08-32', year: 2002, month: 8, days: 31 }],
    ['a date with a newline in front', `timestamp <= '\n2002-08-32'`, 'invalid-day', { literal: '\n2002-08-32', year: 2002, month: 8, days: 31 }],
    ['a date and a time with a space on both sides', `timestamp <= ' 2002-08-32 10:00:00 '`, 'invalid-day', { literal: ' 2002-08-32 10:00:00 ', year: 2002, month: 8, days: 31 }],
    ['a time of one digit', `timestamp <= '2002-8-9 25:2:3'`, 'invalid-hour', { literal: '2002-8-9 25:2:3', hour: 25 }],
    ['a date with a space after it, in a cast to DATE, which reads it', `timestamp >= CAST('2002-08-32 ' AS DATE)`, 'invalid-day', { literal: '2002-08-32 ', year: 2002, month: 8, days: 31 }],
    ['a cast to TIMESTAMP_S', `timestamp >= CAST('2002-08-32' AS TIMESTAMP_S)`, 'invalid-day', { literal: '2002-08-32', year: 2002, month: 8, days: 31 }],
    ['a cast to TIMESTAMP_MS', `timestamp >= CAST('2023-02-29' AS TIMESTAMP_MS)`, 'invalid-day-february', { literal: '2023-02-29', year: 2023, month: 2, days: 28 }],
    ['a cast to TIMESTAMP_NS', `timestamp >= CAST('2002-13-01' AS TIMESTAMP_NS)`, 'invalid-month', { literal: '2002-13-01', month: 13 }],
    ['a cast to TIMESTAMP', `timestamp >= CAST('2002-08-09 25:00:00' AS TIMESTAMP)`, 'invalid-hour', { literal: '2002-08-09 25:00:00', hour: 25 }],
    ['a minute of 61', `timestamp <= '2002-08-09 23:61:00'`, 'invalid-minute', { literal: '2002-08-09 23:61:00', minute: 61 }],
    ['a second of 60', `timestamp <= '2002-08-09T23:59:60'`, 'invalid-second', { literal: '2002-08-09T23:59:60', second: 60 }],
    ['a time on a day that does not exist, told by the day', `timestamp <= '2002-08-32 25:00:00'`, 'invalid-day', { literal: '2002-08-32 25:00:00', year: 2002, month: 8, days: 31 }],
    ['an offset after a time that is no time', `timestamp <= '2002-08-09 25:00:00+01:00'`, 'invalid-hour', { literal: '2002-08-09 25:00:00+01:00', hour: 25 }],
    ['a date on the left of the comparison', `'2002-08-32' < timestamp`, 'invalid-day', { literal: '2002-08-32', year: 2002, month: 8, days: 31 }],
    ['the low end of a BETWEEN', `timestamp BETWEEN '2002-08-32' AND '2002-09-01'`, 'invalid-day', { literal: '2002-08-32', year: 2002, month: 8, days: 31 }],
    ['a date in a list', `timestamp IN ('2002-08-09', '2002-08-32')`, 'invalid-day', { literal: '2002-08-32', year: 2002, month: 8, days: 31 }],
    ['a date in a list that is left out', `timestamp NOT IN ('2002-08-32')`, 'invalid-day', { literal: '2002-08-32', year: 2002, month: 8, days: 31 }],
    ['a date that is compared for inequality', `timestamp <> '2002-08-32'`, 'invalid-day', { literal: '2002-08-32', year: 2002, month: 8, days: 31 }],
    ['a DATE literal', `timestamp >= DATE '2002-08-32'`, 'invalid-day', { literal: '2002-08-32', year: 2002, month: 8, days: 31 }],
    ['a cast to DATE', `timestamp >= CAST('2002-08-32' AS DATE)`, 'invalid-day', { literal: '2002-08-32', year: 2002, month: 8, days: 31 }],
    ['a TIMESTAMP literal', `timestamp >= TIMESTAMP '2002-08-09 25:00:00'`, 'invalid-hour', { literal: '2002-08-09 25:00:00', hour: 25 }],
    ['a cast to TIMESTAMPTZ', `timestamp >= CAST('2002-08-09 23:61:00+01:00' AS TIMESTAMPTZ)`, 'invalid-minute', { literal: '2002-08-09 23:61:00+01:00', minute: 61 }],
    ['a branch of an OR', `(timestamp >= '2002-08-32' OR timestamp < '2000-01-01')`, 'invalid-day', { literal: '2002-08-32', year: 2002, month: 8, days: 31 }],
    ['a window that is otherwise whole', `timestamp >= '2002-08-01' AND timestamp <= '2002-08-32'`, 'invalid-day', { literal: '2002-08-32', year: 2002, month: 8, days: 31 }],
  ])('names the literal and why: %s', async (_name, condition, code, params) => {
    const error = await refusal(`${FROM}${condition}`)
    expect(error.code).toBe(code)
    expect(error.params).toEqual(params)
  })

  it('is told before the stations are looked at: the stations are named by their names, whose list is not read', async () => {
    const error = await refusal(`${JOINED}w.timestamp BETWEEN '2002-08-09' AND '2002-08-32'`, { lists: {} })
    expect(error.code).toBe('invalid-day')
  })

  it('is told for a condition of the ON of a join', async () => {
    const sql = `SELECT * FROM ${DAILY} w JOIN ${STATIONS} s ON s.station_id = w.station_id AND w.timestamp >= '2002-02-30' WHERE s.name = 'Potsdam'`
    expect((await refusal(sql)).code).toBe('invalid-day-february')
  })

  it('is told in a subquery, where the query has a table of the providers', async () => {
    const error = await refusal(`SELECT * FROM (SELECT * FROM ${DAILY} WHERE station_id = '01975' AND timestamp <= '2002-13-01') t`)
    expect(error.code).toBe('invalid-month')
  })

  it('is told where it is the only thing the query is refused for, and where the stations are missing too', async () => {
    expect((await refusal(`SELECT * FROM ${DAILY} WHERE timestamp BETWEEN '2002-08-09' AND '2002-08-32'`)).code).toBe('invalid-day')
  })

  it.each([
    ['a leap day', `timestamp BETWEEN '2024-02-29' AND '2024-03-01'`, '2024-02-29', '2024-03-01'],
    ['a leap day of a century that is one', `timestamp BETWEEN '2000-02-29' AND '2000-03-01'`, '2000-02-29', '2000-03-01'],
    ['28 February of a year that is no leap year', `timestamp BETWEEN '1900-02-28' AND '1900-03-01'`, '1900-02-28', '1900-03-01'],
    ['the 31st of a month of 31', `timestamp BETWEEN '2002-08-01' AND '2002-08-31'`, '2002-08-01', '2002-08-31'],
    ['the 30th of a month of 30', `timestamp BETWEEN '2002-04-01' AND '2002-04-30'`, '2002-04-01', '2002-04-30'],
    ['the last hour, minute and second', `timestamp BETWEEN '2002-08-09 00:00:00' AND '2002-08-09 23:59:59'`, '2002-08-09', '2002-08-09'],
    ['a fraction of a second', `timestamp BETWEEN '2002-08-09 00:00:00.000' AND '2002-08-10 23:59:59.999999'`, '2002-08-09', '2002-08-10'],
    ['a T between the date and the time', `timestamp BETWEEN '2002-08-09T00:00' AND '2002-08-09T12:30'`, '2002-08-09', '2002-08-09'],
    ['a time with an offset', `timestamp BETWEEN '2020-01-01 22:00:00-05:00' AND '2020-01-02 10:00:00+01:00'`, '2020-01-01', '2020-01-02'],
    ['a time with a Z', `timestamp BETWEEN '2020-01-01T00:00:00Z' AND '2020-01-31T23:59:59Z'`, '2020-01-01', '2020-01-31'],
    ['a cast to DATE', `timestamp BETWEEN CAST('2024-02-29' AS DATE) AND DATE '2024-03-05'`, '2024-02-29', '2024-03-05'],
    ['a cast to TIMESTAMPTZ, by the UTC day', `timestamp BETWEEN CAST('2020-01-01 22:00:00-05:00' AS TIMESTAMPTZ) AND '2020-01-31'`, '2020-01-02', '2020-01-31'],
    ['a list of days', `timestamp IN ('2024-02-29', '2024-03-02')`, '2024-02-29', '2024-03-02'],
    ['one day', `timestamp = '2024-02-29'`, '2024-02-29', '2024-02-29'],
    ['a year', `year(timestamp) = 2024`, '2024-01-01', '2024-12-31'],
  ])('plans %s as it did', async (_name, condition, start, end) => {
    const { requests } = await plan(`${FROM}${condition}`)
    expect(requests).toHaveLength(1)
    expect(requests[0]!.window).toEqual({ start, end })
    expect(requests[0]!.query.timestamp).toBe(`${start}/${end}`)
  })

  it.each([
    ['a date that is written with one digit for the month and the day, which DuckDB reads', `timestamp BETWEEN '2002-8-1' AND '2002-8-31'`],
    ['an offset of 25 hours, which DuckDB reads', `timestamp BETWEEN '2002-08-01 00:00:00+25:00' AND '2002-08-09'`],
    ['a month and a day of one digit that exist, which the planner cannot read as a day either', `timestamp BETWEEN '2024-2-29' AND '2024-3-1'`],
    ['a date with a space in front that exists', `timestamp BETWEEN ' 2024-02-29' AND '2024-03-01'`],
    ['a time with a space after it that exists', `timestamp BETWEEN '2024-02-29 00:00:00 ' AND '2024-03-01 10:00:00 '`],
    ['a time of one digit that exists', `timestamp BETWEEN '2024-02-29 0:0:0' AND '2024-03-01 1:2:3'`],
    ['24:00:00 with a seventh digit of fraction, which the engine reads as the next midnight', `timestamp BETWEEN '2002-08-01' AND '2002-08-09 24:00:00.0000001'`],
    ['a date with a space after it and no time, in a comparison, where the engine reads neither it nor its fault', `timestamp BETWEEN '2002-08-09' AND '2002-08-32 '`],
    ['a tab after a time, which the engine does not read', `timestamp BETWEEN '2002-08-09' AND '2002-08-32 10:00:00\t'`],
    ['a text that is no date', `timestamp BETWEEN 'last week' AND 'today'`],
    ['a day and a month with no year', `timestamp BETWEEN '08-01' AND '08-09'`],
  ])('leaves %s to the window check, as before: no window the planner can send', async (_name, condition) => {
    const error = await refusal(`${FROM}${condition}`)
    expect(['no-window', 'window-open-start']).toContain(error.code)
  })

  it('reads 24:00:00, the end of the day, which DuckDB reads, as no end: the window runs from its start to today, and says so', async () => {
    const { requests, warnings } = await plan(`${FROM}timestamp >= '2002-08-01' AND timestamp <= '2002-08-09 24:00:00'`)
    expect(requests[0]!.window!.start).toBe('2002-08-01')
    expect(requests[0]!.window!.end).not.toBe('2002-08-09')
    expect(warnings.map(warning => warning.code)).toEqual(['window-until-today'])
  })

  it('does not look at a date that is no condition on the time of a values table', async () => {
    const { requests } = await plan(`SELECT * FROM ${DAILY} WHERE station_id = '01975' AND timestamp BETWEEN '2020-01-01' AND '2020-01-31' AND quality_flags <> '2002-08-32'`)
    expect(requests).toHaveLength(1)
    const stations = await plan(`SELECT * FROM ${STATIONS} WHERE name = '2002-08-32' OR region = '2023-02-29'`)
    expect(stations.requests).toEqual([])
  })

  it('leaves a query with no condition on the time to the check of the window', async () => {
    const error = await refusal(`${FROM}value > 3`)
    expect(error.code).toBe('no-window')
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
    const { requests } = await plan(`SELECT * FROM wetterdienst.dwd.observation.hourly.temperature_air.long WHERE station_id = '01975' AND timestamp >= '2020-01-01 06:00:00' AND timestamp < TIMESTAMP '2020-01-03 12:00:00'`)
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
    const { requests } = await plan(`SELECT * FROM wetterdienst.dwd.mosmix.hourly.small.long WHERE station_id = '10382' AND parameter = 'temperature_air_mean_2m'`)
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
    const { requests } = await plan(`SELECT * FROM wetterdienst.dwd.mosmix.hourly.small.long WHERE station_id = '10382' AND timestamp BETWEEN '2026-12-01' AND '2026-12-02'`)
    expect(requests[0]!.query.timestamp).toBe('2026-12-01/2026-12-02')
  })

  it('names and quoting as DuckDB reads them: any case, and a quoted table', async () => {
    const { requests } = await plan(`SELECT * FROM WetterDienst.DWD."Observation".DAILY."Climate_Summary".LONG WHERE STATION_ID = '01975' AND Timestamp BETWEEN '2020-01-01' AND '2020-01-31'`)
    expect(requests[0]!.table.name).toBe(DAILY)
  })

  it('a part of a name that begins with a digit, bare or quoted, and spaces round the dots', async () => {
    for (const name of ['wetterdienst.dwd.observation.10_minutes.precipitation.long', 'wetterdienst.dwd.observation."10_minutes".precipitation.long', 'wetterdienst . dwd . observation . 10_minutes . precipitation . long']) {
      const { requests } = await plan(`SELECT * FROM ${name} WHERE station_id = '01975' AND timestamp BETWEEN '2020-01-01' AND '2020-01-02'`)
      expect(requests[0]!.table.name).toBe('wetterdienst.dwd.observation.10_minutes.precipitation.long')
      expect(requests[0]!.query.parameters).toBe('10_minutes/precipitation')
    }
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
    expect(await window(`BETWEEN CAST('2020-01-01 00:30:00+02:00' AS TIMESTAMP_S) AND CAST('2020-01-31 22:00:00-05:00' AS TIMESTAMP_MS)`)).toEqual({ start: '2020-01-01', end: '2020-01-31' })
  })

  it('reads the UTC day of a TIMESTAMPTZ and a TIMESTAMP_NS, which apply the offset (tests/unit/query-engine.test.ts holds each cast to DuckDB)', async () => {
    const window = async (between: string) => (await plan(`SELECT * FROM ${DAILY} v WHERE v.station_id = '01975' AND v.timestamp ${between}`)).requests[0]!.window
    expect(await window(`BETWEEN '2020-01-01' AND TIMESTAMPTZ '2020-01-31 22:00:00-05:00'`)).toEqual({ start: '2020-01-01', end: '2020-02-01' })
    expect(await window(`BETWEEN '2020-01-01' AND CAST('2020-01-31 22:00:00-05:00' AS TIMESTAMP_NS)`)).toEqual({ start: '2020-01-01', end: '2020-02-01' })
    expect(await window(`BETWEEN TIMESTAMPTZ '2020-01-01 00:30:00+02:00' AND '2020-02-01'`)).toEqual({ start: '2019-12-31', end: '2020-02-01' })
    // a text with no offset is UTC for them, the wall clock for the others: the same day
    expect(await window(`BETWEEN TIMESTAMPTZ '2020-01-01 22:00:00' AND TIMESTAMP_NS '2020-01-31 22:00:00'`)).toEqual({ start: '2020-01-01', end: '2020-01-31' })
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
    const error = await refusal(`SELECT * FROM ${name}('wetterdienst.dwd.observation.stations')`)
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
    const sql = `SELECT * FROM ${DAILY} d JOIN wetterdienst.noaa.ghcn.daily.data.long n ON d.timestamp = n.timestamp
      WHERE d.station_id = '01975' AND n.station_id = 'USW00094728' AND d.timestamp BETWEEN '2020-01-01' AND '2020-01-31' AND n.timestamp BETWEEN '2020-01-01' AND '2020-01-31'`
    expect(networksOf(sql, CATALOG).sort()).toEqual(['dwd.observation', 'noaa.ghcn'])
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
    expect(analysis.local).toEqual([{ reason: 'stations', columns: ['wetterdienst.dwd.observation.stations.name'] }])
  })

  it('read with values tables of two datasets is the lists of both', async () => {
    const analysis = analyse(await treeOf(`SELECT * FROM ${STATIONS} s JOIN ${DAILY} d USING (station_id) JOIN wetterdienst.dwd.observation.hourly.temperature_air.long h USING (station_id) WHERE s.name = 'Potsdam'`), CATALOG)
    expect(analysis.stationDatasets).toEqual({ 'dwd.observation': ['daily/climate_summary', 'hourly/temperature_air'] })
  })
})

describe('what the review of the first version found', () => {
  const window = `timestamp BETWEEN '2020-01-01' AND '2020-01-31'`

  it('sends both things an OR says: its stations and its parameters, each the union of its branches\'', async () => {
    const { requests, analysis } = await plan(`SELECT * FROM ${DAILY} v WHERE ((v.parameter = 'sunshine_duration' AND v.station_id = '01975') OR (v.station_id = '03987' AND v.parameter = 'precipitation_height')) AND v.${window}`)
    expect(requests[0]!.stations).toEqual(['01975', '03987'])
    expect(requests[0]!.fetched).toEqual(['precipitation_height', 'sunshine_duration'])
    expect(analysis.sent.map(sent => sent.kind)).toEqual(['parameter', 'station', 'window'])
    expect(analysis.local).toEqual([])
  })

  it('reads the tables of a bracketed join after a bare JOIN, and refuses the one of them that no station is given for', async () => {
    const sql = `SELECT * FROM ${DAILY} a JOIN ${STATIONS} s ON a.station_id = s.station_id JOIN (${DAILY} b JOIN ${STATIONS} t ON b.station_id = t.station_id) ON b.timestamp = a.timestamp WHERE a.station_id = '01975' AND a.${window}`
    expect((await refusal(sql)).code).toBe('no-station')
    const { requests } = await plan(sql.replace('WHERE', `WHERE b.station_id = '03987' AND b.${window} AND`))
    expect(requests).toHaveLength(1)
    expect(requests[0]!.stations).toEqual(['01975', '03987'])
  })
})

describe('wide tables: the parameters a query names as columns are the ones fetched', () => {
  const WIDE = 'wetterdienst.dwd.observation.daily.climate_summary'
  const where = `station_id = '01975' AND timestamp BETWEEN '2020-01-01' AND '2020-01-31'`
  const ALL = ['temperature_air_mean_2m', 'temperature_air_max_2m', 'temperature_air_min_2m', 'precipitation_height', 'sunshine_duration']
  const fetched = async (sql: string) => (await plan(sql)).requests[0]!
  /** The same condition on a table by its alias */
  const on = (alias: string) => `${alias}.station_id = '01975' AND ${alias}.timestamp BETWEEN '2020-01-01' AND '2020-01-31'`

  it('asks for the parameter of the one column the query names, as a long request of that parameter', async () => {
    const request = await fetched(`SELECT avg(temperature_air_mean_2m) FROM ${WIDE} WHERE ${where}`)
    expect(request.parameters).toEqual(['temperature_air_mean_2m'])
    expect(request.fetched).toEqual(['temperature_air_mean_2m'])
    expect(request.query).toMatchObject({ parameters: 'daily/climate_summary/temperature_air_mean_2m', shape: 'long', stations: '01975', timestamp: '2020-01-01/2020-01-31' })
    expect(request.table).toMatchObject({ shape: 'wide', name: WIDE, table: 'daily/climate_summary' })
  })

  it.each([
    ['the SELECT', `SELECT precipitation_height FROM ${WIDE} WHERE ${where}`],
    ['the WHERE', `SELECT station_id FROM ${WIDE} WHERE ${where} AND precipitation_height > 1`],
    ['the ORDER BY', `SELECT station_id FROM ${WIDE} WHERE ${where} ORDER BY precipitation_height`],
    ['the GROUP BY and HAVING', `SELECT count(precipitation_height) FROM ${WIDE} WHERE ${where} GROUP BY year(timestamp), precipitation_height > 1 HAVING max(precipitation_height) > 0`],
    ['a window function', `SELECT row_number() OVER (PARTITION BY station_id ORDER BY precipitation_height) FROM ${WIDE} WHERE ${where}`],
    ['a QUALIFY', `SELECT station_id FROM ${WIDE} WHERE ${where} QUALIFY rank() OVER (ORDER BY precipitation_height) = 1`],
    ['an ON', `SELECT 1 FROM ${WIDE} a JOIN ${WIDE} b ON a.station_id = b.station_id AND a.timestamp = b.timestamp AND b.precipitation_height > 1 WHERE ${on('a')} AND ${on('b')}`],
    ['a USING', `SELECT 1 FROM ${WIDE} a JOIN ${WIDE} b USING (station_id, precipitation_height) WHERE ${on('a')} AND ${on('b')}`],
    ['a quoted name in any case', `SELECT "Precipitation_Height" FROM ${WIDE} WHERE ${where}`],
    ['a qualified column', `SELECT w.precipitation_height FROM ${WIDE} w WHERE ${where}`],
    ['a column qualified by the whole name', `SELECT ${WIDE}.precipitation_height FROM ${WIDE} WHERE ${WIDE}.station_id = '01975' AND ${WIDE}.timestamp BETWEEN '2020-01-01' AND '2020-01-31'`],
    ['a column of a subquery', `SELECT (SELECT max(precipitation_height)) FROM ${WIDE} WHERE ${where}`],
  ])('has a parameter named only in %s fetched, and no other', async (_where, sql) => {
    expect((await fetched(sql)).fetched).toEqual(['precipitation_height'])
  })

  it('asks for the parameters of several columns, in the order of the dataset', async () => {
    const request = await fetched(`SELECT sunshine_duration, temperature_air_min_2m, temperature_air_mean_2m FROM ${WIDE} WHERE ${where}`)
    expect(request.fetched).toEqual(['temperature_air_mean_2m', 'temperature_air_min_2m', 'sunshine_duration'])
    expect(request.query.parameters).toBe('daily/climate_summary/temperature_air_mean_2m,daily/climate_summary/temperature_air_min_2m,daily/climate_summary/sunshine_duration')
  })

  it.each([
    ['a star', `SELECT * FROM ${WIDE} WHERE ${where}`],
    ['a star after DISTINCT', `SELECT DISTINCT * FROM ${WIDE} WHERE ${where}`],
    ['a qualified star', `SELECT w.* FROM ${WIDE} w WHERE ${where}`],
    ['a star of the table\'s whole name', `SELECT ${WIDE}.* FROM ${WIDE} WHERE ${where}`],
    ['a star with a column named as well', `SELECT temperature_air_mean_2m, * FROM ${WIDE} WHERE ${where}`],
    ['EXCLUDE', `SELECT * EXCLUDE (temperature_air_mean_2m) FROM ${WIDE} WHERE ${where}`],
    ['REPLACE', `SELECT * REPLACE (round(temperature_air_mean_2m) AS temperature_air_mean_2m) FROM ${WIDE} WHERE ${where}`],
    ['COLUMNS of a pattern', `SELECT COLUMNS('temp.*') FROM ${WIDE} WHERE ${where}`],
    ['COLUMNS of a function', `SELECT COLUMNS(c -> c LIKE 'temp%') FROM ${WIDE} WHERE ${where}`],
    ['count(*), which names no column', `SELECT count(*) FROM ${WIDE} WHERE ${where}`],
    ['a row used as a struct', `SELECT w FROM ${WIDE} w WHERE ${where}`],
    ['a row in a function', `SELECT to_json(w) FROM ${WIDE} w WHERE ${where}`],
    ['a NATURAL join', `SELECT a.station_id FROM ${WIDE} a NATURAL JOIN ${WIDE} b WHERE a.station_id = '01975' AND a.timestamp BETWEEN '2020-01-01' AND '2020-01-31' AND b.station_id = '01975' AND b.timestamp BETWEEN '2020-01-01' AND '2020-01-31'`],
    ['a query that is only a FROM', `FROM ${WIDE} WHERE ${where}`],
    ['no column named at all', `SELECT station_id, timestamp FROM ${WIDE} WHERE ${where}`],
    ['no column named at all, only a condition on the ids', `SELECT DISTINCT station_id FROM ${WIDE} WHERE ${where}`],
  ])('asks for every parameter where the query has %s', async (_what, sql) => {
    const request = await fetched(sql)
    expect(request.parameters).toBeNull()
    expect(request.fetched).toEqual(ALL)
    expect(request.query.parameters).toBe('daily/climate_summary')
  })

  it.each([
    ['a list of names that renames the columns', `SELECT a, b FROM ${WIDE} w(a, b, c, d, e) WHERE a = '01975'`],
    ['a PIVOT', `SELECT * FROM ${WIDE} PIVOT (max(temperature_air_mean_2m) FOR station_id IN ('01975'))`],
    ['an UNPIVOT', `SELECT * FROM ${WIDE} UNPIVOT (v FOR p IN (temperature_air_mean_2m))`],
  ])('reads every parameter where the table has %s, whose conditions it reads nowhere', async (_what, sql) => {
    const { needs } = analyse(await treeOf(sql), CATALOG)
    expect(needs.map(need => need.columns)).toEqual([null])
    expect((await refusal(sql)).code).toBe('no-station')
  })

  it('refuses the name of a table used as a row, which stands where no source of the table was recorded', async () => {
    const error = await refusal(`SELECT ${WIDE} FROM ${WIDE} WHERE ${where}`)
    expect(error.code).toBe('query-statement')
    expect(error.params).toEqual({ statement: 'SELECT', name: WIDE })
  })

  it('does not let the star of another table, a subquery or a function ask for what the table\'s columns do not', async () => {
    const join = `FROM ${WIDE} v JOIN ${STATIONS} s USING (station_id) WHERE ${on('v')}`
    expect((await fetched(`SELECT s.*, v.precipitation_height ${join}`)).fetched).toEqual(['precipitation_height'])
    expect((await fetched(`SELECT * FROM (SELECT precipitation_height FROM ${WIDE} WHERE ${where}) q`)).fetched).toEqual(['precipitation_height'])
    expect((await fetched(`SELECT max(precipitation_height) FROM ${WIDE} WHERE ${where} AND station_id IN (SELECT station_id FROM ${STATIONS} WHERE region IN (SELECT region FROM ${STATIONS}))`)).fetched).toEqual(['precipitation_height'])
    // a multiplication is no star, however it is spaced
    expect((await fetched(`SELECT precipitation_height*2, 2 * precipitation_height, (precipitation_height) * 2 FROM ${WIDE} WHERE ${where}`)).fetched).toEqual(['precipitation_height'])
  })

  it('asks for every parameter of a CTE\'s star, and for the one the outer query names of a CTE that names it', async () => {
    expect((await fetched(`WITH d AS (SELECT * FROM ${WIDE} WHERE ${where}) SELECT precipitation_height FROM d`)).fetched).toEqual(ALL)
    expect((await fetched(`WITH d AS (SELECT precipitation_height, station_id FROM ${WIDE} WHERE ${where}) SELECT * FROM d`)).fetched).toEqual(['precipitation_height'])
  })

  it('reads two references to a table once, for the columns of either, and every parameter where one has no name', async () => {
    const both = `SELECT a.precipitation_height, b.sunshine_duration FROM ${WIDE} a JOIN ${WIDE} b ON a.timestamp = b.timestamp WHERE a.station_id = '01975' AND b.station_id = '01975' AND a.timestamp BETWEEN '2020-01-01' AND '2020-01-31' AND b.timestamp BETWEEN '2020-01-01' AND '2020-01-31'`
    const { requests } = await plan(both)
    expect(requests).toHaveLength(1)
    expect(requests[0]!.fetched).toEqual(['precipitation_height', 'sunshine_duration'])
    const star = await plan(both.replace('SELECT a.precipitation_height, b.sunshine_duration', 'SELECT a.*, b.sunshine_duration'))
    expect(star.requests[0]!.parameters).toBeNull()
  })

  it('asks for the parameters of a wide table and the long one of the same dataset each for what it names', async () => {
    const { requests } = await plan(`SELECT w.precipitation_height, l.value FROM ${WIDE} w JOIN ${DAILY} l ON w.station_id = l.station_id AND w.timestamp = l.timestamp WHERE w.station_id = '01975' AND w.timestamp BETWEEN '2020-01-01' AND '2020-01-31' AND l.timestamp BETWEEN '2020-01-01' AND '2020-01-31' AND l.parameter = 'sunshine_duration'`)
    expect(requests.map(request => [request.table.name, request.fetched])).toEqual([[WIDE, ['precipitation_height']], [DAILY, ['sunshine_duration']]])
  })

  it('still sends the parameter of a long table\'s condition, and the station and the window of a wide one', async () => {
    const long = await fetched(`SELECT * FROM ${DAILY} WHERE ${where} AND parameter = 'sunshine_duration'`)
    expect(long.fetched).toEqual(['sunshine_duration'])
    const wide = await plan(`SELECT sunshine_duration FROM ${WIDE} w JOIN ${STATIONS} s USING (station_id) WHERE s.name = 'Potsdam' AND year(w.timestamp) = 2020`)
    expect(wide.requests[0]!.stations).toEqual(['03987'])
    expect(wide.requests[0]!.window).toEqual({ start: '2020-01-01', end: '2020-12-31' })
    expect(wide.analysis.sent.map(sent => sent.kind)).toEqual(['station', 'window'])
  })

  it('has a column that is not a parameter of the dataset left to DuckDB, which says it is not there', async () => {
    expect((await fetched(`SELECT parameter, value FROM ${WIDE} WHERE ${where}`)).parameters).toBeNull()
    // a condition on a column of the wide table that is a parameter is the browser\'s, not sent
    const { analysis } = await plan(`SELECT precipitation_height FROM ${WIDE} WHERE ${where} AND precipitation_height > 5`)
    expect(analysis.local).toEqual([{ reason: 'computed', columns: ['precipitation_height'] }])
  })

  it('says what a request comes to: the values asked for, and the rows of the table they make', async () => {
    const request = await fetched(`SELECT precipitation_height, sunshine_duration FROM ${WIDE} WHERE ${where}`)
    expect(request.parameterCount).toBe(2)
    // two parameters of 31 days of one station are 62 values and 31 rows of the table
    expect(request.rows).toBe(62)
    expect(request.tableRows).toBe(31)
    expect((await fetched(`SELECT value FROM ${DAILY} WHERE ${where}`)).tableRows).toBe(5 * 31)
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
