import type { Value } from '#shared/types/api'
import type { Backend, QueryEngine as Engine } from '../../app/utils/query-engine'
import net from 'node:net'
import { afterAll, beforeAll, describe, expect, it } from 'vitest'
import { STATIONS_COLUMNS, VALUES_COLUMNS } from '../../app/utils/query-catalog'
import { QueryEngine } from '../../app/utils/query-engine'
import { HARDENING } from '../../app/utils/query-hardening'
import { stationsColumns, valuesColumns } from '../../app/utils/query-tables'
import { timestampFault } from '../../app/utils/timestamp'
import { DWD_STATIONS } from '../helpers/query-fixtures'
import { nodeBackend } from '../helpers/query-node-backend'

// The DuckDB of the Query page (GH-4554), as the page starts and loads it, here on DuckDB-wasm's Node build: the same wasm as the
// page's, with no network (these tests are run with outbound traffic blocked, which a request to fetch an extension would meet as a
// hang, and every way the page's DuckDB could reach out from Node is watched: `fetch`, `XMLHttpRequest` (which the browser build
// uses) and a socket being connected).

/** What was asked of the network: the way and the address */
const reached: string[] = []
let engine: Engine
const original = { fetch: globalThis.fetch, xhr: (globalThis as { XMLHttpRequest?: unknown }).XMLHttpRequest }
const socketConnect = net.Socket.prototype.connect
function startWatch() {
  globalThis.fetch = ((input: unknown) => {
    reached.push(`fetch ${String(input)}`)
    return Promise.reject(new Error('watched'))
  }) as never
  ;(globalThis as { XMLHttpRequest?: unknown }).XMLHttpRequest = class {
    constructor() {
      reached.push('XMLHttpRequest')
    }
  }
  net.Socket.prototype.connect = function (this: net.Socket, ...args: unknown[]) {
    reached.push(`socket ${JSON.stringify(args[0])}`)
    return socketConnect.apply(this, args as never)
  } as never
}
function stopWatch() {
  globalThis.fetch = original.fetch
  ;(globalThis as { XMLHttpRequest?: unknown }).XMLHttpRequest = original.xhr
  net.Socket.prototype.connect = socketConnect
}
/** The statements the engine's backend was sent, in order */
const sent: string[] = []
function recording(backend: Backend): Backend {
  return {
    ...backend,
    query: (sql, signal) => {
      sent.push(sql)
      return backend.query(sql, signal)
    },
  }
}

function long(station: string, parameter: string, day: number, value: number | null): Value {
  return {
    station_id: station,
    resolution: 'daily',
    dataset: 'climate_summary',
    parameter,
    timestamp: `2020-01-${String(day).padStart(2, '0')}T00:00:00.000000+00:00`,
    value,
    quality_flags: value === null ? null : '10',
  }
}

beforeAll(async () => {
  startWatch()
  engine = await QueryEngine.start(recording(await nodeBackend()))
  await engine.load({
    provider: 'dwd',
    network: 'observation',
    table: 'stations',
    columns: STATIONS_COLUMNS,
    data: stationsColumns(DWD_STATIONS as never),
  })
  const rows = [
    long('01975', 'temperature_air_mean_2m', 1, 1.5),
    long('01975', 'temperature_air_mean_2m', 2, 2.5),
    long('03987', 'temperature_air_mean_2m', 1, 0.5),
    long('03987', 'temperature_air_mean_2m', 2, null),
    long('03987', 'precipitation_height', 1, 4),
  ]
  await engine.load({
    provider: 'dwd',
    network: 'observation',
    table: 'daily/climate_summary',
    columns: VALUES_COLUMNS,
    data: valuesColumns(rows),
  })
})

afterAll(async () => {
  stopWatch()
  await engine?.close()
})

describe('the database', () => {
  it('is shut before anything of the reader\'s reaches it: the statements the engine sent first, in this order', () => {
    expect(sent.slice(0, 6)).toEqual([
      'SET autoinstall_known_extensions=false',
      'SET autoload_known_extensions=false',
      'SET allow_community_extensions=false',
      'SET allowed_paths=[\'wetterdienst-query.csv\', \'tmp_wetterdienst-query.csv\']',
      'SET enable_external_access=false',
      'SET lock_configuration=true',
    ])
    expect(sent.slice(0, HARDENING.length)).toEqual([...HARDENING])
  })

  it('has its settings as it said: no installing, no loading, no community extensions, no outside, locked', async () => {
    const result = await engine.run(`SELECT name, value FROM duckdb_settings() WHERE name IN ('autoinstall_known_extensions', 'autoload_known_extensions', 'allow_community_extensions', 'enable_external_access', 'lock_configuration', 'allowed_paths') ORDER BY name`)
    expect(result.rows.map(row => [row.name, row.value])).toEqual([
      ['allow_community_extensions', 'false'],
      ['allowed_paths', '[tmp_wetterdienst-query.csv, wetterdienst-query.csv]'],
      ['autoinstall_known_extensions', 'false'],
      ['autoload_known_extensions', 'false'],
      ['enable_external_access', 'false'],
      ['lock_configuration', 'true'],
    ])
  })

  it('has a watch of the network that can fail: a fetch, a request and a socket are seen', async () => {
    const before = reached.length
    await fetch('http://127.0.0.1:9/').catch(() => {})
    const Request = (globalThis as unknown as { XMLHttpRequest: new () => unknown }).XMLHttpRequest
    expect(new Request()).toBeDefined()
    await new Promise<void>((resolve) => {
      const socket = net.connect({ port: 9, host: '127.0.0.1' })
      socket.on('error', () => resolve())
      socket.on('connect', () => {
        socket.destroy()
        resolve()
      })
    })
    expect(reached.slice(before).map(entry => entry.split(' ')[0])).toEqual(['fetch', 'XMLHttpRequest', 'socket'])
    reached.length = before
  })

  it('reads no file and no address: external access is off', async () => {
    await expect(engine.run(`SELECT * FROM read_csv('https://example.com/a.csv')`)).rejects.toThrowError(/disabled by configuration/)
    await expect(engine.run(`SELECT * FROM read_text('/etc/hosts')`)).rejects.toThrowError(/disabled by configuration/)
    await expect(engine.run(`SELECT * FROM glob('*')`)).rejects.toThrowError(/disabled by configuration/)
  })

  it('cannot be opened again: the configuration is locked', async () => {
    await expect(engine.run(`SELECT current_setting('enable_external_access') AS on`)).resolves.toMatchObject({ rows: [{ on: false }] })
    // a statement the validator never lets through, here to see the lock: the settings cannot be set again
    await expect((engine as unknown as { backend: { query: (sql: string) => Promise<unknown> } }).backend.query('SET enable_external_access=true')).rejects.toThrowError(/locked/)
    await expect((engine as unknown as { backend: { query: (sql: string) => Promise<unknown> } }).backend.query('SET autoinstall_known_extensions=true')).rejects.toThrowError(/locked/)
  })

  it('has no extension but the ones built in: Parquet and ICU are asked for, not fetched', async () => {
    const asked = [
      `SELECT * FROM read_parquet('x.parquet')`,
      `SELECT year(TIMESTAMPTZ '2020-01-01 00:00:00+00') AS y`,
      `SELECT current_date`,
    ]
    for (const sql of asked)
      await expect(engine.run(sql)).rejects.toThrowError(/parquet extension|icu extension|Loading external extensions is disabled|not in the catalog/)
    expect(reached).toEqual([])
  })

  it('writes no Parquet: the Parquet writer is an extension of its own, which this build does not link', async () => {
    await engine.run('SELECT 1 AS a')
    await expect((engine as unknown as { backend: { query: (sql: string) => Promise<unknown> } }).backend.query(`COPY __wetterdienst_result TO 'wetterdienst-query.parquet' (FORMAT PARQUET)`)).rejects.toThrowError(/parquet/i)
  })

  it('has DuckDB read a query on empty tables before anything is asked of the server, and tells what is wrong in DuckDB\'s words', async () => {
    // a database of its own: the tables it makes are the ones of the same names that the others are loaded in
    const engine = await QueryEngine.start(await nodeBackend())
    const tables = [
      { provider: 'dwd', network: 'observation', table: 'stations', columns: STATIONS_COLUMNS },
      { provider: 'dwd', network: 'observation', table: 'daily/climate_summary', columns: VALUES_COLUMNS },
    ]
    await expect(engine.check(`SELECT s.name, avg(v.value) FROM dwd.observation."daily/climate_summary" v JOIN dwd.observation.stations s USING (station_id) GROUP BY ALL`, tables)).resolves.toBeUndefined()
    await expect(engine.check(`SELECT v.nope FROM dwd.observation."daily/climate_summary" v`, tables)).rejects.toThrowError(/nope/)
    await expect(engine.check(`SELEKT 1`, tables)).rejects.toThrowError(/syntax error/i)
    await expect(engine.check(`SELECT * FROM dwd.observation.stations WHERE (name = 'x'`, [])).rejects.toThrowError(/syntax error|Parser Error/i)
    // the tables it made are gone, and a table of the query that the catalogue does not have is an error
    await expect(engine.run('SELECT count(*) AS n FROM dwd.observation.stations')).rejects.toThrowError(/does not exist/)
  })
})

// The planner refuses a date or a timestamp that does not exist (`timestampFault`, GH-4677) and must agree with the engine, which refuses
// the same text when the query runs: a text the planner calls a fault is a Conversion Error here, and one it does not is read. The one
// reading the planner has no use for, 24:00:00 and an offset of 25 hours, are read by the engine and are no fault.
describe('which dates and timestamps the engine refuses', () => {
  const compare = (text: string) => `SELECT count(*) AS n FROM dwd.observation."daily/climate_summary" WHERE timestamp BETWEEN '2002-08-09' AND '${text}'`
  const toDate = (text: string) => `SELECT count(*) AS n FROM dwd.observation."daily/climate_summary" WHERE timestamp >= CAST('${text}' AS DATE)`

  it.each([
    '2002-08-32',
    '2002-08-00',
    '2002-04-31',
    '2023-02-29',
    '1900-02-29',
    '2024-02-30',
    '2002-13-01',
    '2002-00-10',
    '2002-08-09 25:00:00',
    '2002-08-09 24:30:00',
    '2002-08-09 24:00:01',
    '2002-08-09 24:00:00.5',
    '2002-08-09T25:00',
    '2002-08-09 23:61:00',
    '2002-08-09 23:59:60',
    '2002-08-09 23:59:61',
    '2002-08-09 99:99:99',
    '2002-08-32 10:00:00',
    // the engine keeps six digits of a fraction: a seventh that is not 0 makes it past the midnight of 24:00:00
    '2002-08-09 24:00:00.0000010',
    '2002-08-09 24:00:00.9999999',
    // a month and a day of one digit, white space in front, a time of one digit and a space after it: shapes the engine reads when valid
    '2002-8-32',
    '2002-13-1',
    '2023-2-29',
    ' 2002-08-32',
    '\n2002-08-32',
    ' 2002-08-32 10:00:00 ',
    '2002-8-9 25:2:3',
    '2002-8-9 1:61:3',
    '2002-08-09 25:00:00 ',
  ])('refuses %s, and the planner calls it a fault', async (text) => {
    expect(timestampFault(text)).not.toBeNull()
    await expect(engine.run(compare(text))).rejects.toThrowError(/Conversion Error/)
  })

  it.each([
    '2002-08-31',
    '2024-02-29',
    '2000-02-29',
    '1900-02-28',
    '2002-08-09 23:59:59',
    '2002-08-09T23:59',
    '2002-08-09 24:00',
    '2002-08-09 24:00:00',
    '2002-08-09 24:00:00.000',
    '2002-08-09 24:00:00.0000001',
    '2002-08-09 24:00:00.0000009',
    '2002-08-09 24:00:00.000000',
    '2002-8-9 24:0:0',
    '2002-8-9',
    '2002-08-9',
    '2002-8-09',
    '2024-2-29',
    '2002-8-9 1:2:3',
    '2002-08-09 1:02',
    ' 2002-08-09',
    '\n2002-08-09',
    '\t2002-08-09',
    ' 2002-8-9 10:00:00 ',
    '2002-08-09 10:00:00 ',
    '2002-08-09 10:00:00Z',
    '2002-08-09 10:00:00+01:00',
    '2002-08-09 10:00:00+25:00',
    '2002-08-09 10:00:00+05:61',
  ])('reads %s, and the planner finds no fault', async (text) => {
    expect(timestampFault(text)).toBeNull()
    await expect(engine.run(compare(text))).resolves.toMatchObject({ rows: [{ n: expect.any(Number) }] })
  })

  // the valid counterpart of a shape the engine does not read: a fault in it is left to the engine, whose own message it gets
  it.each([
    ['2002-08-09 ', '2002-08-32 '],
    [' 2002-08-09 ', ' 2002-08-32 '],
    ['2002-08-09\t', '2002-08-32\t'],
    ['2002-08-09 10:00:00\t', '2002-08-32 10:00:00\t'],
    ['2002-08-09 10:00:00\n', '2002-08-32 10:00:00\n'],
    ['\u00A02002-08-09', '\u00A02002-08-32'],
  ])('does not read %j, so the planner leaves %j to the engine', async (valid, invalid) => {
    await expect(engine.run(compare(valid))).rejects.toThrowError(/Error/)
    expect(timestampFault(invalid)).toBeNull()
  })

  it('reads white space after a date and after a time in a cast to DATE, so the planner looks at it there', async () => {
    for (const valid of ['2002-08-09 ', ' 2002-08-09 ', '2002-08-09\t', '2002-08-09 10:00:00\t', '2002-08-09 10:00:00\n'])
      await expect(engine.run(toDate(valid))).resolves.toBeDefined()
    for (const invalid of ['2002-08-32 ', ' 2002-08-32 ', '2002-08-32\t', '2002-08-32 10:00:00\n']) {
      expect(timestampFault(invalid, true)).not.toBeNull()
      await expect(engine.run(toDate(invalid))).rejects.toThrowError(/date field value out of range/)
    }
  })

  // the casts the planner reads a text through (`MOMENT_CASTS`): each refuses a date that does not exist, and reads the valid one. DuckDB-wasm
  // has no ICU here, and reads TIMESTAMPTZ with none: nothing is fetched
  it.each(['DATE', 'TIMESTAMP', 'TIMESTAMPTZ', 'TIMESTAMP_S', 'TIMESTAMP_MS', 'TIMESTAMP_NS'])('cAST(… AS %s) reads 2024-02-29 and refuses 2023-02-29, 2002-08-32 and 2002-13-01', async (type) => {
    const cast = (text: string) => `SELECT count(*) AS n FROM dwd.observation."daily/climate_summary" WHERE timestamp >= CAST('${text}' AS ${type})`
    await expect(engine.run(cast('2024-02-29'))).resolves.toMatchObject({ rows: [{ n: expect.any(Number) }] })
    for (const text of ['2023-02-29', '2002-08-32', '2002-13-01']) {
      expect(timestampFault(text)).not.toBeNull()
      await expect(engine.run(cast(text))).rejects.toThrowError(/Error/)
    }
  })

  it.each([
    // the planner leaves these to DuckDB: they are no shape it reads strictly, and the engine reads or refuses them as it will
    ['02-08-09', true],
    ['2002/08/09', true],
    ['banana', false],
    ['2002-08', false],
    ['20020809', false],
  ])('leaves %s to the engine (read: %s)', async (text, read) => {
    expect(timestampFault(text)).toBeNull()
    const answer = engine.run(compare(text))
    if (read)
      await expect(answer).resolves.toBeDefined()
    else
      await expect(answer).rejects.toThrowError(/Conversion Error/)
  })

  it('reads the date of a CAST to DATE alone, as the planner does: the time after it is no fault', async () => {
    expect(timestampFault('2002-08-09 25:61:61', true)).toBeNull()
    await expect(engine.run(toDate('2002-08-09 25:61:61'))).resolves.toBeDefined()
    expect(timestampFault('2002-08-32 10:00:00', true)).not.toBeNull()
    await expect(engine.run(toDate('2002-08-32 10:00:00'))).rejects.toThrowError(/date field value out of range/)
  })

  it('refuses nothing when the query is only explained: the error comes when it runs, after the values would have been fetched', async () => {
    const backend = (engine as unknown as { backend: { query: (sql: string) => Promise<unknown> } }).backend
    await expect(backend.query(`EXPLAIN ${compare('2002-08-32')}`)).resolves.toBeDefined()
    await expect(engine.run(compare('2002-08-32'))).rejects.toThrowError(/timestamp field value out of range: "2002-08-32"/)
  })
})

describe('how the engine reads a timestamp with an offset', () => {
  // the planner sends the day the text writes (`utils/query-planner.ts`, `dayOf`); this is the engine it must agree with: with no ICU,
  // DuckDB reads `2020-01-31 00:00:00+01:00` as a TIMESTAMP at 00:00 on the 31st, wherever it is written to
  it.each([
    ['2020-01-01 22:00:00-05:00', '2020-01-01T22:00:00.000000+00:00'],
    ['2020-01-31 00:00:00+01:00', '2020-01-31T00:00:00.000000+00:00'],
    ['2020-01-31 23:30:00+05:30', '2020-01-31T23:30:00.000000+00:00'],
  ])('%s is the wall-clock moment, UTC, whatever the offset', async (text, expected) => {
    const result = await engine.run(`SELECT CAST('${text}' AS TIMESTAMP) AS moment`)
    expect(result.rows[0]!.moment).toBe(expected)
  })

  // the two casts that are not the wall clock: with no ICU, TIMESTAMPTZ and TIMESTAMP_NS apply the offset, so the day they name is the
  // UTC day (`dayOf` in utils/query-planner.ts), which for `22:00-05:00` is the next one. The others keep the wall clock, DATE the date
  it.each([
    ['DATE', '2020-01-01T00:00:00.000000+00:00'],
    ['TIMESTAMP', '2020-01-01T22:00:00.000000+00:00'],
    ['TIMESTAMP_S', '2020-01-01T22:00:00.000000+00:00'],
    ['TIMESTAMP_MS', '2020-01-01T22:00:00.000000+00:00'],
    ['TIMESTAMP_NS', '2020-01-02T03:00:00.000000+00:00'],
    ['TIMESTAMPTZ', '2020-01-02T03:00:00.000000+00:00'],
  ])('cAST(… AS %s) of a text with an offset is %s', async (type, expected) => {
    const result = await engine.run(`SELECT CAST(CAST('2020-01-01 22:00:00-05:00' AS ${type}) AS TIMESTAMP) AS moment`)
    expect(result.rows[0]!.moment).toBe(expected)
  })

  it('compares a text with an offset to a timestamp column by that wall-clock moment', async () => {
    await engine.load({ provider: 'tz', network: 'x', table: 'days', columns: VALUES_COLUMNS, data: valuesColumns([long('a', 'p', 30, 1), long('a', 'p', 31, 2)]) })
    const result = await engine.run(`SELECT day(timestamp) AS d FROM tz.x.days WHERE timestamp BETWEEN '2020-01-01 00:00:00+01:00' AND '2020-01-31 00:00:00+01:00' ORDER BY 1`)
    expect(result.rows).toEqual([{ d: 30 }, { d: 31 }])
  })
})

describe('what the page reads of a result: the kinds of its columns, more rows for a chart, SUMMARIZE', () => {
  const sql = `SELECT v.station_id, v.timestamp, CAST(v.timestamp AS DATE) AS day, year(v.timestamp) AS year, v.value, count(*) OVER () AS n, v.value > 1 AS big, [v.value] AS list FROM dwd.observation."daily/climate_summary" v ORDER BY 1, 2, v.parameter`

  it('says what each column holds, as the chart needs to know it', async () => {
    const result = await engine.run(sql)
    expect(result.types).toEqual(['text', 'time', 'time', 'integer', 'number', 'integer', 'other', 'other'])
    expect((await engine.run(`SELECT 1::DECIMAL(9, 0) AS a, 1.5::DECIMAL(9, 2) AS b, 2::BIGINT AS c, 2::HUGEINT AS d, 1.5::FLOAT AS e`)).types).toEqual(['integer', 'number', 'integer', 'integer', 'number'])
  })

  it('hands back more rows of the result held than the table shows, and none that is not in it', async () => {
    await engine.run(sql, undefined, 2)
    expect((await engine.rows(3)).map(row => row.station_id)).toEqual(['01975', '01975', '03987'])
    expect(await engine.rows(0)).toEqual([])
    expect(await engine.rows(1000)).toHaveLength(5)
  })

  it('summarizes the result under the settings the engine was shut with: a row for each column', async () => {
    await engine.run(`SELECT station_id, value, timestamp FROM dwd.observation."daily/climate_summary" v ORDER BY 1, 2, timestamp`)
    const summary = await engine.summarize()
    expect(summary.map(column => column.name)).toEqual(['station_id', 'value', 'timestamp'])
    expect(summary[0]).toMatchObject({ type: 'VARCHAR', count: 5, nulls: 0, nullPercent: 0, min: '01975', max: '03987', mean: null, std: null, distinct: 2, distinctExact: true })
    expect(summary[1]).toMatchObject({ type: 'DOUBLE', count: 5, nulls: 1, nullPercent: 20, min: '0.5', max: '4.0' })
    expect(Number(summary[1]!.mean)).toBeCloseTo(2.125, 3)
    expect(Number(summary[1]!.std)).toBeGreaterThan(0)
    expect(summary[2]).toMatchObject({ type: 'TIMESTAMP', min: '2020-01-01 00:00:00', max: '2020-01-02 00:00:00', mean: null })
  })

  it('counts the different values of each column where SUMMARIZE only estimates them: exactly, in the same call, never above the rows', async () => {
    await engine.run(`SELECT i % 7 AS seven, i AS own, CAST(i AS VARCHAR) AS text, CASE WHEN i % 2 = 0 THEN NULL ELSE i % 3 END AS gaps, [i % 2] AS list, "x"."a" FROM (SELECT i, {'a': i % 5} AS "x" FROM range(300) t(i))`)
    const summary = await engine.summarize()
    expect(summary.map(column => [column.name, column.distinct, column.distinctExact])).toEqual([['seven', 7, true], ['own', 300, true], ['text', 300, true], ['gaps', 3, true], ['list', 2, true], ['a', 5, true]])
    // a null is no value that is different from the others
    expect(summary.find(column => column.name === 'gaps')).toMatchObject({ nulls: 150, count: 300 })
  })

  it('says the estimate is one where the result is over the rows it counts exactly, and keeps it to the rows that have a value', async () => {
    await engine.run(`SELECT i AS own, CASE WHEN i % 2 = 0 THEN NULL ELSE i END AS half FROM range(1000) t(i)`)
    const estimated = await engine.summarize(undefined, 10)
    expect(estimated.map(column => column.distinctExact)).toEqual([false, false])
    expect(estimated[0]!.distinct).toBeLessThanOrEqual(1000)
    expect(estimated[1]!.distinct).toBeLessThanOrEqual(500)
    expect(estimated[0]!.distinct).toBeGreaterThan(900)
    expect((await engine.summarize()).map(column => [column.distinct, column.distinctExact])).toEqual([[1000, true], [500, true]])
  })

  it('counts a column named with a quote and a reserved word', async () => {
    await engine.run(`SELECT 1 AS "select", 2 AS "a""b"`)
    expect((await engine.summarize()).map(column => [column.name, column.distinct])).toEqual([['select', 1], ['a"b', 1]])
  })

  it('summarizes a result of no rows, and one of a single value', async () => {
    await engine.run(`SELECT station_id FROM dwd.observation."daily/climate_summary" WHERE false`)
    expect(await engine.summarize()).toMatchObject([{ name: 'station_id', count: 0, nulls: 0, distinct: 0 }])
    await engine.run(`SELECT 1.5 AS x`)
    expect((await engine.summarize())[0]).toMatchObject({ name: 'x', count: 1 })
  })

  it('is no way for the reader\'s query to run a SUMMARIZE of its own: the statement stays a SELECT or a WITH', async () => {
    const { validateQuery } = await import('../../app/utils/query-validator')
    expect(validateQuery('SUMMARIZE SELECT 1').valid).toBe(false)
    expect(validateQuery('SELECT 1; SUMMARIZE SELECT 1').valid).toBe(false)
  })

  it('went through the engine\'s queue and its hardening: SUMMARIZE is sent after the lock, and no outside was reached', async () => {
    await engine.run(`SELECT 1 AS a`)
    await engine.summarize()
    const lock = sent.indexOf('SET lock_configuration=true')
    const summarize = sent.findLastIndex(statement => statement.startsWith('SUMMARIZE'))
    expect(lock).toBeGreaterThanOrEqual(0)
    expect(summarize).toBeGreaterThan(lock)
    expect(reached.filter(entry => !entry.includes('127.0.0.1:9') && !entry.includes('"port":9'))).toEqual([])
  })
})

describe('calls that overlap', () => {
  it('take turns: two checks and a load at once leave no table of the loading, and no error of one that exists', async () => {
    const own = await QueryEngine.start(await nodeBackend())
    const tables = [{ provider: 'dwd', network: 'observation', table: 'stations', columns: STATIONS_COLUMNS }]
    const query = 'SELECT count(*) AS n FROM dwd.observation.stations'
    const results = await Promise.allSettled([
      own.check(query, tables),
      own.check(query, tables),
      own.load({ ...tables[0]!, data: stationsColumns(DWD_STATIONS as never) }),
      own.run(query),
      own.check(query, tables),
    ])
    expect(results.map(result => result.status)).toEqual(['fulfilled', 'fulfilled', 'fulfilled', 'fulfilled', 'fulfilled'])
    // in turn: the checks that came before the load cleared what they made, and the one after it cleared the loaded table too
    await expect(own.run(query)).rejects.toThrowError(/does not exist/)
  })

  it('go on after one failed', async () => {
    const own = await QueryEngine.start(await nodeBackend())
    const failed = own.run('SELECT nope FROM nowhere')
    const next = own.run('SELECT 1 AS one')
    await expect(failed).rejects.toThrowError()
    await expect(next).resolves.toMatchObject({ rows: [{ one: 1 }] })
  })
})

describe('the tables', () => {
  it('are loaded with nothing compiled from a string, which the Content-Security-Policy of the app does not allow', async () => {
    const original = globalThis.Function
    // a `new Function` or an eval is a violation of the policy in the browser: here it is an error
    globalThis.Function = new Proxy(original, {
      construct: () => {
        throw new Error('Evaluating a string as JavaScript violates the Content Security Policy')
      },
    })
    try {
      await engine.load({
        provider: 'dwd',
        network: 'observation',
        table: 'unicode/test',
        columns: VALUES_COLUMNS,
        data: valuesColumns([long('0197ü', 'température_äöß', 3, null), long('日本', 'x', 4, 2.5)]),
      })
    }
    finally {
      globalThis.Function = original
    }
    const result = await engine.run(`SELECT station_id, parameter, timestamp, value, quality_flags FROM dwd.observation."unicode/test" ORDER BY station_id`)
    expect(result.rows).toEqual([
      { station_id: '0197ü', parameter: 'température_äöß', timestamp: '2020-01-03T00:00:00.000000+00:00', value: null, quality_flags: null },
      { station_id: '日本', parameter: 'x', timestamp: '2020-01-04T00:00:00.000000+00:00', value: 2.5, quality_flags: '10' },
    ])
  })

  it('are named as the query names them, three parts, the dataset between quotes', async () => {
    const result = await engine.run(`SELECT s.name, v.parameter, v.timestamp, v.value
      FROM dwd.observation."daily/climate_summary" v JOIN dwd.observation.stations s USING (station_id)
      WHERE v.parameter = 'temperature_air_mean_2m' ORDER BY s.name, v.timestamp`)
    expect(result.columns).toEqual(['name', 'parameter', 'timestamp', 'value'])
    expect(result.total).toBe(4)
    expect(result.rows).toEqual([
      { name: 'Hamburg-Fuhlsbüttel', parameter: 'temperature_air_mean_2m', timestamp: '2020-01-01T00:00:00.000000+00:00', value: 1.5 },
      { name: 'Hamburg-Fuhlsbüttel', parameter: 'temperature_air_mean_2m', timestamp: '2020-01-02T00:00:00.000000+00:00', value: 2.5 },
      { name: 'Potsdam', parameter: 'temperature_air_mean_2m', timestamp: '2020-01-01T00:00:00.000000+00:00', value: 0.5 },
      { name: 'Potsdam', parameter: 'temperature_air_mean_2m', timestamp: '2020-01-02T00:00:00.000000+00:00', value: null },
    ])
  })

  it('have the columns of the API\'s answers, with a timestamp that is a plain UTC timestamp', async () => {
    const values = await engine.run(`SELECT column_name, data_type FROM information_schema.columns WHERE table_name = 'daily/climate_summary' ORDER BY ordinal_position`)
    expect(values.rows.map(row => [row.column_name, row.data_type])).toEqual([
      ['station_id', 'VARCHAR'],
      ['resolution', 'VARCHAR'],
      ['dataset', 'VARCHAR'],
      ['parameter', 'VARCHAR'],
      ['timestamp', 'TIMESTAMP'],
      ['value', 'DOUBLE'],
      ['quality_flags', 'VARCHAR'],
    ])
    const stations = await engine.run(`SELECT column_name FROM information_schema.columns WHERE table_name = 'stations' ORDER BY ordinal_position`)
    expect(stations.rows.map(row => row.column_name)).toEqual(STATIONS_COLUMNS.map(column => column.name))
  })

  it('answer year(), grouping and the dates as written, with no ICU', async () => {
    const result = await engine.run(`SELECT year(timestamp) AS y, parameter, count(*) AS n, round(avg(value), 2) AS mean
      FROM dwd.observation."daily/climate_summary" WHERE timestamp BETWEEN '2020-01-01' AND '2020-01-31' GROUP BY ALL ORDER BY parameter`)
    expect(result.rows).toEqual([
      { y: 2020, parameter: 'precipitation_height', n: 1, mean: 4 },
      { y: 2020, parameter: 'temperature_air_mean_2m', n: 4, mean: 1.5 },
    ])
  })

  it('are forgotten by clear, and loaded again by name', async () => {
    await engine.load({ provider: 'dwd', network: 'mosmix', table: 'hourly/small', columns: VALUES_COLUMNS, data: valuesColumns([]) })
    await expect(engine.run('SELECT count(*) AS n FROM dwd.mosmix."hourly/small"')).resolves.toMatchObject({ rows: [{ n: 0 }] })
    await engine.clear()
    await expect(engine.run('SELECT count(*) AS n FROM dwd.mosmix."hourly/small"')).rejects.toThrowError(/does not exist/)
    await expect(engine.run('SELECT count(*) AS n FROM dwd.observation.stations')).rejects.toThrowError(/does not exist/)
  })
})

describe('a run', () => {
  it('hands back the first rows and counts all of them', async () => {
    const result = await engine.run('SELECT range AS n FROM range(2500)', undefined, 100)
    expect(result.total).toBe(2500)
    expect(result.rows).toHaveLength(100)
    expect(result.rows[99]).toEqual({ n: 99 })
  })

  it('gives a result of no rows its columns', async () => {
    const result = await engine.run(`SELECT 1 AS a, 'x' AS b WHERE false`)
    expect(result.total).toBe(0)
    expect(result.rows).toEqual([])
    expect(result.columns).toEqual(['a', 'b'])
  })

  it('names the columns of a query that names one twice apart', async () => {
    const result = await engine.run('SELECT 1 AS a, 2 AS a')
    expect(result.columns).toEqual(['a', 'a_1'])
  })

  it('takes a WITH, and an error is DuckDB\'s own', async () => {
    await expect(engine.run('WITH x AS (SELECT 41 AS n) SELECT n + 1 AS answer FROM x')).resolves.toMatchObject({ rows: [{ answer: 42 }] })
    await expect(engine.run('SELECT nope FROM dwd.observation.stations')).rejects.toThrowError(/nope/)
  })

  it('is exported as CSV with the credit as comment lines before the header, all rows and not the first ones shown, and again', async () => {
    await engine.run('SELECT range AS n, \'a,b\' AS text FROM range(3)', undefined, 1)
    const csv = await (await engine.exportCsv(['Source: Deutscher Wetterdienst', 'two\nlines'])).text()
    expect(csv).toBe('# Source: Deutscher Wetterdienst\n# two lines\nn,text\n0,"a,b"\n1,"a,b"\n2,"a,b"\n')
    // a second file of the same name is written over the first
    await engine.run('SELECT 7 AS n', undefined, 1)
    expect(await (await engine.exportCsv()).text()).toBe('n\n7\n')
  })

  it('asked for nothing outside, however it was asked', () => {
    expect(reached).toEqual([])
  })
})
