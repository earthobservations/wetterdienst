import type { QueryCatalog } from '../../app/utils/query-catalog'
import { describe, expect, it } from 'vitest'
import { STATIONS_COLUMNS, wideColumns } from '../../app/utils/query-catalog'
import { QueryEngine } from '../../app/utils/query-engine'
import { chainsOf, networksOf, refuseQueryStatements, rewriteNames, unmapNames } from '../../app/utils/query-names'
import { QueryRefused } from '../../app/utils/query-planner'
import { readSql, tokenizeSql } from '../../app/utils/query-sql'
import { CATALOG } from '../helpers/query-fixtures'
import { nodeBackend } from '../helpers/query-node-backend'

function refused(sql: string): QueryRefused {
  try {
    rewriteNames(sql, CATALOG)
  }
  catch (error) {
    expect(error).toBeInstanceOf(QueryRefused)
    return error as QueryRefused
  }
  throw new Error('the query was not refused')
}

const WIDE = 'wetterdienst.dwd.observation.daily.climate_summary'

describe('the names of the page\'s tables, written as DuckDB holds them', () => {
  it.each([
    ['stations', `SELECT * FROM wetterdienst.dwd.observation.stations`, `SELECT * FROM "dwd"."observation"."stations" AS "wetterdienst.dwd.observation.stations"`],
    ['a wide table', `SELECT * FROM ${WIDE}`, `SELECT * FROM "dwd"."observation"."daily/climate_summary" AS "${WIDE}"`],
    ['a long table', `SELECT * FROM ${WIDE}.long`, `SELECT * FROM "dwd"."observation"."daily/climate_summary/long" AS "${WIDE}.long"`],
    ['a resolution that begins with a digit', `SELECT * FROM wetterdienst.dwd.observation.10_minutes.precipitation`, `SELECT * FROM "dwd"."observation"."10_minutes/precipitation" AS "wetterdienst.dwd.observation.10_minutes.precipitation"`],
    ['quoted parts, any case', `SELECT * FROM "WetterDienst"."DWD".observation."Daily"."Climate_Summary"."LONG"`, `SELECT * FROM "dwd"."observation"."daily/climate_summary/long" AS "${WIDE}.long"`],
    ['spaces and comments between the parts', `SELECT * FROM wetterdienst . dwd /* x */ . observation\n.daily . climate_summary`, `SELECT * FROM "dwd"."observation"."daily/climate_summary" AS "${WIDE}"`],
    ['a column after the name', `SELECT ${WIDE}.precipitation_height, ${WIDE}.long.x FROM ${WIDE}`, `SELECT "${WIDE}".precipitation_height, "${WIDE}.long".x FROM "dwd"."observation"."daily/climate_summary" AS "${WIDE}"`],
    ['a star of the name, in COLUMNS too', `SELECT ${WIDE}.*, COLUMNS(${WIDE}.*) FROM ${WIDE}`, `SELECT "${WIDE}".*, COLUMNS("${WIDE}".*) FROM "dwd"."observation"."daily/climate_summary" AS "${WIDE}"`],
    ['two sources of one table part in two networks', `SELECT * FROM wetterdienst.dwd.observation.daily.climate_summary, wetterdienst.noaa.ghcn.daily.data`, `SELECT * FROM "dwd"."observation"."daily/climate_summary" AS "${WIDE}", "noaa"."ghcn"."daily/data" AS "wetterdienst.noaa.ghcn.daily.data"`],
    ['a source of its own alias keeps it', `SELECT x.station_id FROM ${WIDE} x`, `SELECT x.station_id FROM "dwd"."observation"."daily/climate_summary" x`],
    ['a column of stations', `SELECT wetterdienst.dwd.observation.stations.name FROM wetterdienst.dwd.observation.stations`, `SELECT "wetterdienst.dwd.observation.stations".name FROM "dwd"."observation"."stations" AS "wetterdienst.dwd.observation.stations"`],
    ['an alias after it', `SELECT w.station_id FROM ${WIDE} AS w JOIN ${WIDE}.long l USING (station_id)`, `SELECT w.station_id FROM "dwd"."observation"."daily/climate_summary" AS w JOIN "dwd"."observation"."daily/climate_summary/long" l USING (station_id)`],
  ])('%s', (_name, sql, expected) => {
    expect(rewriteNames(sql, CATALOG).sql).toBe(expected)
  })

  it('leaves what is no name of a table: strings, comments, quoted names, a part of another name, a word on its own', () => {
    const sql = `SELECT 'wetterdienst.dwd.observation.stations' AS a, "wetterdienst.dwd.observation.stations" AS b, x.wetterdienst.dwd AS c, e'wetterdienst.dwd.x' AS d, $$wetterdienst.dwd.x$$ AS e /* wetterdienst.dwd.observation.stations */ FROM t -- wetterdienst.x.y`
    expect(rewriteNames(sql, CATALOG)).toMatchObject({ sql, tables: [] })
    expect(rewriteNames(`SELECT wetterdienst FROM t`, CATALOG).sql).toBe(`SELECT wetterdienst FROM t`)
  })

  it('names each table once, in the order of the text, with the name it is written by', () => {
    const { tables } = rewriteNames(`SELECT * FROM ${WIDE}.long, wetterdienst.dwd.observation.stations, WETTERDIENST.DWD.OBSERVATION.DAILY.CLIMATE_SUMMARY.LONG, ${WIDE}`, CATALOG)
    expect(tables.map(table => [table.written, table.table, table.shape])).toEqual([
      [`${WIDE}.long`, 'daily/climate_summary/long', 'long'],
      ['wetterdienst.dwd.observation.stations', 'stations', undefined],
      [WIDE, 'daily/climate_summary', 'wide'],
    ])
  })

  it('finds the networks a query names before its coverage is read', () => {
    expect(networksOf(`SELECT * FROM ${WIDE}, wetterdienst.noaa.ghcn.daily.data, wetterdienst.nope.x.y.z, wetterdienst.dwd.mosmix.stations`, CATALOG).sort()).toEqual(['dwd.mosmix', 'dwd.observation', 'noaa.ghcn'])
  })

  it('cuts the tokens of a name where the lexer does', () => {
    expect(chainsOf(tokenizeSql(`SELECT a.wetterdienst.b, wetterdienst.dwd.x.10_minutes.y FROM wetterdienst.`)).map(chain => chain.parts)).toEqual([['dwd', 'x', '10_minutes', 'y'], ['']])
  })

  it.each([
    ['wetterdienst.dwdd.observation.stations', 'unknown-provider'],
    ['wetterdienst.dwd.observations.stations', 'unknown-network'],
    ['wetterdienst.dwd', 'unknown-network'],
    ['wetterdienst.', 'unknown-provider'],
    ['wetterdienst.dwd.observation', 'unknown-table'],
    ['wetterdienst.dwd.observation.daily', 'unknown-table'],
    ['wetterdienst.dwd.observation.daily.climate_sumary', 'unknown-table'],
    ['wetterdienst.dwd.observation.climate_summary', 'unknown-table'],
    ['wetterdienst.aemet.observation.stations', 'needs-credentials'],
  ])('refuses %s as %s, before anything is asked', (name, code) => {
    expect(refused(`SELECT * FROM ${name}`).code).toBe(code)
  })

  it('hands the closest names with the refusal, as the names are written', () => {
    expect(refused(`SELECT * FROM wetterdienst.dwd.observation.daily.climate_sumary`).params.suggestions).toBe('wetterdienst.dwd.observation.daily.climate_summary')
    expect(refused(`SELECT * FROM wetterdienst.dwd.observation.dayly.climate_summary`).params.suggestions).toContain('wetterdienst.dwd.observation.daily.climate_summary')
    expect(refused(`SELECT * FROM wetterdienst.dwd.observation.stationz`).params.suggestions).toContain('wetterdienst.dwd.observation.stations')
    expect(refused(`SELECT * FROM wetterdienst.dwdd.observation.stations`).params.suggestions).toBe('dwd')
  })
})

describe('the statements of a table that the page does not read', () => {
  it.each([
    ['(TABLE t)', 'SELECT * FROM (TABLE wetterdienst.dwd.observation.stations) s', 'TABLE', 'wetterdienst.dwd.observation.stations'],
    ['a TABLE in lower case, in a CTE', 'WITH x AS (table wetterdienst.dwd.observation.daily.climate_summary) SELECT * FROM x', 'TABLE', 'wetterdienst.dwd.observation.daily.climate_summary'],
    ['a TABLE in an expression', 'SELECT (SELECT count(*) FROM (TABLE t)) FROM u', 'TABLE', 't'],
    ['a TABLE after a set operation', 'SELECT 1 UNION ALL TABLE s', 'TABLE', 's'],
    ['(SUMMARIZE t)', 'SELECT * FROM (SUMMARIZE s)', 'SUMMARIZE', 's'],
    ['(DESCRIBE t)', 'SELECT * FROM (DESCRIBE "s")', 'DESCRIBE', '"s"'],
    ['(PIVOT t …)', 'SELECT * FROM (PIVOT s ON p USING sum(v))', 'PIVOT', 's'],
    ['(UNPIVOT t …)', 'SELECT * FROM (UNPIVOT s ON a, b)', 'UNPIVOT', 's'],
  ])('refuses %s, with the statement and what it names', (_name, sql, statement, name) => {
    try {
      refuseQueryStatements(sql)
    }
    catch (error) {
      expect(error).toBeInstanceOf(QueryRefused)
      expect((error as QueryRefused).code).toBe('query-statement')
      expect((error as QueryRefused).params).toEqual({ statement, name })
      return
    }
    throw new Error('the query was not refused')
  })

  it.each([
    'SELECT table, describe, summarize FROM t',
    'SELECT (table) AS a, (describe + 1) AS b, count(summarize) FROM t',
    'SELECT t.table, x.pivot FROM t, x',
    'SELECT * FROM s PIVOT (sum(v) FOR p IN (\'a\'))',
    'SELECT * FROM s UNPIVOT (v FOR p IN (a, b))',
    'SELECT * FROM (SELECT 1 AS table) t WHERE (table AS x) IS NULL OR (describe AND true)',
    'SELECT \'(TABLE t)\' AS a /* (TABLE t) */ FROM s',
    'SELECT * FROM (SELECT table FROM s)',
  ])('leaves a column or a word of that name alone: %s', (sql) => {
    expect(() => refuseQueryStatements(sql)).not.toThrow()
  })

  it.each([
    ['PIVOT_WIDER', 'SELECT * FROM (PIVOT_WIDER s ON p USING sum(v))', 'PIVOT_WIDER', 's'],
    ['PIVOT_LONGER', 'SELECT * FROM (pivot_longer s ON a)', 'PIVOT_LONGER', 's'],
    ['TABLE after a CTE list', 'WITH c AS (SELECT 1) TABLE s', 'TABLE', 's'],
    ['TABLE after a nested CTE list', 'SELECT (SELECT count(*) FROM (WITH z AS (SELECT 1) TABLE s)) FROM u', 'TABLE', 's'],
    ['PIVOT after a CTE list', 'WITH c AS (SELECT 1) PIVOT s ON p USING count(*)', 'PIVOT', 's'],
    ['UNPIVOT after a CTE list', 'WITH c AS (SELECT 1) UNPIVOT s ON a', 'UNPIVOT', 's'],
    ['UNION ALL BY NAME TABLE', 'SELECT 1 UNION ALL BY NAME TABLE s', 'TABLE', 's'],
    ['UNION BY NAME TABLE', 'SELECT 1 UNION BY NAME TABLE s', 'TABLE', 's'],
    ['UNION DISTINCT TABLE', 'SELECT 1 UNION DISTINCT TABLE s', 'TABLE', 's'],
    ['INTERSECT TABLE', 'SELECT 1 INTERSECT TABLE s', 'TABLE', 's'],
    ['EXCEPT ALL TABLE', 'SELECT 1 EXCEPT ALL TABLE s', 'TABLE', 's'],
  ])('refuses, with the friendlier message: %s', (_name, sql, statement, name) => {
    expect(() => refuseQueryStatements(sql)).toThrowError(new RegExp(`query-statement: ${JSON.stringify({ statement, name }).replaceAll(/[{}"]/g, '\\$&')}`))
  })

  it.each([
    'SELECT * FROM s PIVOT (sum(v) FOR p IN (\'a\')) ORDER BY 1',
    'WITH c AS (SELECT 1 AS table) SELECT table FROM c',
    'SELECT x FROM t ORDER BY (x) DESC LIMIT 5',
    'SELECT name table, id pivot, x describe FROM t',
    'SELECT * FROM t UNION ALL SELECT * FROM u UNION BY NAME SELECT * FROM v',
  ])('leaves a word of that name alone, where no query begins: %s', (sql) => {
    expect(() => refuseQueryStatements(sql)).not.toThrow()
  })

  it('is part of the rewrite of the names, so no way round it reaches DuckDB', () => {
    expect(() => rewriteNames('SELECT * FROM (TABLE wetterdienst.dwd.observation.stations)', CATALOG)).toThrowError(/query-statement/)
  })
})

describe('the invariant: a name that is rewritten stands where a source of it was recorded', () => {
  const at = (sql: string) => sql.indexOf('wetterdienst')
  const sourcesAt = (offsets: number[]) => new Map(offsets.map(offset => [offset, { end: offset, aliased: false }]))
  const refusedAs = (sql: string, sources: number[]) => {
    try {
      rewriteNames(sql, CATALOG, sourcesAt(sources))
    }
    catch (error) {
      expect(error).toBeInstanceOf(QueryRefused)
      return (error as QueryRefused).params
    }
    throw new Error('the query was not refused')
  }

  it('refuses a name with no recorded source, whatever the word before it, and tells the word', () => {
    const sql = `SELECT * FROM ${WIDE}`
    expect(refusedAs(sql, [])).toEqual({ statement: 'FROM', name: WIDE })
    expect(refusedAs(`SELECT * FROM (SHOW ${WIDE})`, [])).toEqual({ statement: 'SHOW', name: WIDE })
    expect(refusedAs(`SELECT * FROM (DESC ${WIDE} )`, [])).toEqual({ statement: 'DESC', name: WIDE })
    expect(refusedAs(`SELECT ${WIDE} FROM x`, [])).toEqual({ statement: 'SELECT', name: WIDE })
  })

  it('lets a name through that has its source recorded, or is the qualifier of a column', () => {
    const sql = `SELECT ${WIDE}.precipitation_height, ${WIDE}.long.x FROM ${WIDE}`
    expect(() => rewriteNames(sql, CATALOG, sourcesAt([sql.lastIndexOf('wetterdienst')]))).not.toThrow()
    expect(() => rewriteNames(`SELECT * FROM ${WIDE}`, CATALOG, sourcesAt([at(`SELECT * FROM ${WIDE}`)]))).not.toThrow()
  })

  it('has the reader record the sources: every FROM, JOIN, comma, bracketed join, CTE and subquery of the names, and no other', () => {
    const sql = `WITH c AS (SELECT * FROM ${WIDE} a) SELECT (SELECT 1 FROM ${WIDE} b), x.${WIDE} FROM ${WIDE} d JOIN (${WIDE} e JOIN ${WIDE}.long f ON 1 = 1) ON 1 = 1, wetterdienst.dwd.observation.stations s`
    const starts = [...sql.matchAll(/(?<![.\w])wetterdienst/g)].map(match => match.index!)
    // the one after `x.` is no name (a part of another), and the rest are sources
    expect([...readSql(sql).sources.keys()].sort((a, b) => a - b)).toEqual(starts.filter(start => sql[start - 1] !== '.'))
    expect(starts).toHaveLength(6)
  })

  it('is told for every name of a query, not for the first', () => {
    const sql = `SELECT * FROM ${WIDE} a JOIN (SHOW ${WIDE}) b ON 1 = 1`
    expect(refusedAs(sql, [at(sql)])).toEqual({ statement: 'SHOW', name: WIDE })
  })
})

describe('what DuckDB says about a query, in the names the query wrote', () => {
  const dataset = CATALOG['dwd.observation']!.datasets![0]!
  const tables = [
    { provider: 'dwd', network: 'observation', table: 'daily/climate_summary', columns: wideColumns(dataset) },
    { provider: 'dwd', network: 'observation', table: 'daily/climate_summary/long', columns: [{ name: 'station_id', type: 'VARCHAR' as const, note: '' }] },
  ]
  async function errorOf(sql: string): Promise<{ raw: string, mapped: string }> {
    const engine = await QueryEngine.start(await nodeBackend())
    const rewritten = rewriteNames(sql, CATALOG)
    try {
      await engine.check(rewritten.sql, tables)
    }
    catch (error) {
      const raw = (error as Error).message
      return { raw, mapped: unmapNames(raw, rewritten) }
    }
    finally {
      await engine.close()
    }
    throw new Error('DuckDB accepted the query')
  }

  it('tells a column that is not there by the name the query gave the table', async () => {
    const { raw, mapped } = await errorOf(`SELECT w.nope FROM ${WIDE} w`)
    expect(raw).toContain('daily/climate_summary')
    expect(mapped).not.toContain('daily/climate_summary"')
    expect(mapped).toContain(`FROM ${WIDE} w`)
    expect(mapped).toMatch(/Referenced column "w.nope"|nope/)
  })

  it('moves the caret under the line with the text it points at', async () => {
    const { mapped } = await errorOf(`SELECT station_id, nope FROM ${WIDE} w WHERE nope > 1`)
    const [shown, caret] = mapped.split('\n').slice(-2) as [string, string]
    expect(shown.startsWith('LINE 1: ')).toBe(true)
    // the caret is under the `nope` of the line it points at (the first of the two the select has) whichever name the table has
    const at = caret.indexOf('^')
    expect(shown.slice(at, at + 4)).toBe('nope')
  })

  it('tells a table with no such name by the names the page has for it', async () => {
    const { mapped } = await errorOf(`SELECT * FROM ${WIDE}.long l JOIN ${WIDE} w ON l.nope = w.station_id`)
    // DuckDB cuts the start of a long line short, so the first table's name may be cut with it
    expect(mapped).toContain(`${WIDE} w ON l.nope`)
    expect(mapped).not.toMatch(/"dwd"\."observation"/)
  })

  it('has DuckDB take the aliases of sources with no alias of their own: a star of the name, a source of one table part in two networks, a correlated subquery', async () => {
    const both: QueryCatalog = {
      ...CATALOG,
      'noaa.ghcn': { ...CATALOG['noaa.ghcn']!, datasets: [{ ...dataset, key: 'daily/climate_summary', parameters: dataset.parameters.slice(0, 2) }] },
    }
    const engine = await QueryEngine.start(await nodeBackend())
    const columns = (key: string) => wideColumns(both[key]!.datasets![0]!)
    const placeholders = [
      { provider: 'dwd', network: 'observation', table: 'daily/climate_summary', columns: columns('dwd.observation') },
      { provider: 'noaa', network: 'ghcn', table: 'daily/climate_summary', columns: columns('noaa.ghcn') },
      { provider: 'dwd', network: 'observation', table: 'stations', columns: STATIONS_COLUMNS },
    ]
    const N = 'wetterdienst.noaa.ghcn.daily.climate_summary'
    for (const sql of [
      `SELECT ${WIDE}.*, COLUMNS(${WIDE}.*) FROM ${WIDE}`,
      `SELECT ${WIDE}.station_id, ${N}.station_id AS other FROM ${WIDE}, ${N} WHERE ${WIDE}.timestamp = ${N}.timestamp`,
      `SELECT (SELECT count(*) FROM ${N} c WHERE c.station_id = ${WIDE}.station_id) FROM ${WIDE}`,
      `SELECT wetterdienst.dwd.observation.stations.* FROM wetterdienst.dwd.observation.stations`,
    ])
      await expect(engine.check(rewriteNames(sql, both).sql, placeholders)).resolves.toBeUndefined()
    // the same table twice with no alias is DuckDB's own ambiguity, in the name the query wrote
    const twice = rewriteNames(`SELECT ${WIDE}.station_id FROM ${WIDE}, ${WIDE}`, both)
    await expect(engine.check(twice.sql, placeholders)).rejects.toThrowError(/mbiguous/)
    await engine.close()
  })

  it('shows the written name and not the alias made for it in what DuckDB says of the query, the caret still under what it points at', async () => {
    const engine = await QueryEngine.start(await nodeBackend())
    const rewritten = rewriteNames(`SELECT ${WIDE}.nope, 1 FROM ${WIDE} WHERE ${WIDE}.station_id = 'a'`, CATALOG)
    const placeholder = [{ provider: 'dwd', network: 'observation', table: 'daily/climate_summary', columns: wideColumns(CATALOG['dwd.observation']!.datasets![0]!) }]
    const message = await engine.check(rewritten.sql, placeholder).then(() => '', (error: Error) => unmapNames(error.message, rewritten))
    await engine.close()
    expect(message).not.toContain('AS "')
    expect(message).not.toContain('"dwd"."observation"')
    const [shown, caret] = message.split('\n').slice(-2) as [string, string]
    // the error is at the column, which begins where the name of its table does, in the name the query wrote
    const at = caret.indexOf('^')
    expect(shown.slice(at, at + WIDE.length)).toBe(WIDE)
  })

  it('does not map the parts of a written name again where DuckDB lists its columns as candidates', async () => {
    const engine = await QueryEngine.start(await nodeBackend())
    const S = 'wetterdienst.dwd.observation.stations'
    const rewritten = rewriteNames(`SELECT station_id FROM ${WIDE} JOIN ${S} USING (station_id) WHERE ${S}.name = 'x' AND ${WIDE}.timestamp > '2020-01-01' AND ${WIDE}.temperature_air_mean_2m > 1 AND badcol = 2`, CATALOG)
    const placeholders = [
      { provider: 'dwd', network: 'observation', table: 'daily/climate_summary', columns: wideColumns(CATALOG['dwd.observation']!.datasets![0]!) },
      { provider: 'dwd', network: 'observation', table: 'stations', columns: STATIONS_COLUMNS },
    ]
    const message = await engine.check(rewritten.sql, placeholders).then(() => '', (error: Error) => unmapNames(error.message, rewritten))
    await engine.close()
    expect(message).toContain('badcol')
    expect(message).toContain(`${S}.resolution`)
    expect(message).not.toContain('wetterdienst.wetterdienst')
    expect(message).not.toContain('"dwd"."observation"')
  })

  it('leaves a message with no table in it alone', async () => {
    const { raw, mapped } = await errorOf(`SELEKT 1 FROM ${WIDE}`)
    expect(mapped.split('\n')[0]).toBe(raw.split('\n')[0])
  })
})
