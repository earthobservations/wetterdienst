import type { Value } from '#shared/types/api'
import type { QueryEngine as Engine } from '../../app/utils/query-engine'
import { afterAll, beforeAll, describe, expect, it, vi } from 'vitest'
import { STATIONS_COLUMNS, VALUES_COLUMNS } from '../../app/utils/query-catalog'
import { QueryEngine } from '../../app/utils/query-engine'
import { HARDENING } from '../../app/utils/query-hardening'
import { stationsColumns, valuesColumns } from '../../app/utils/query-tables'
import { DWD_STATIONS } from '../helpers/query-fixtures'
import { nodeBackend } from '../helpers/query-node-backend'

// The DuckDB of the Query page (GH-4554), as the page starts and loads it, here on DuckDB-wasm's Node build: the same wasm as the
// page's, with no network (these tests are run with outbound traffic blocked, which a request to fetch an extension would meet as a
// hang, and `fetch` is spied on).

const fetchSpy = vi.fn()
let engine: Engine
const original = globalThis.fetch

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
  globalThis.fetch = fetchSpy as never
  engine = await QueryEngine.start(await nodeBackend())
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
  globalThis.fetch = original
  await engine?.close()
})

describe('the database', () => {
  it('is shut before anything of the reader\'s reaches it, in this order', () => {
    expect(HARDENING).toEqual([
      'SET autoinstall_known_extensions=false',
      'SET autoload_known_extensions=false',
      'SET allow_community_extensions=false',
      'SET allowed_paths=[\'wetterdienst-query.csv\', \'tmp_wetterdienst-query.csv\']',
      'SET enable_external_access=false',
      'SET lock_configuration=true',
    ])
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
    expect(fetchSpy).not.toHaveBeenCalled()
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
    expect(fetchSpy).not.toHaveBeenCalled()
  })
})
