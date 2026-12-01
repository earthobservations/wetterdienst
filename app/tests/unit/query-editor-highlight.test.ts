import { PostgreSQL } from '@codemirror/lang-sql'
import { describe, expect, it } from 'vitest'
import { tableNameSpans } from '../../app/utils/query-highlight'

// The editor of the Query page highlights with CodeMirror's SQL grammar (GH-4554), which does not know the names of the page's tables
// (`wetterdienst.dwd.observation.10_minutes.precipitation`, with a part that begins with a digit): it reads `.10` as a number and puts
// an error node on the `_`, which it draws no differently. The editor marks the whole name over that, in one colour; this holds what is
// marked, and that the grammar still reads every text through, with no exception and the nodes of a name where the name is.

const names = (sql: string) => tableNameSpans(sql).map(({ from, to }) => sql.slice(from, to))

describe('the names of tables the editor marks', () => {
  it.each([
    ['SELECT * FROM wetterdienst.dwd.observation.stations', ['wetterdienst.dwd.observation.stations']],
    ['SELECT * FROM wetterdienst.dwd.observation.daily.climate_summary.long l', ['wetterdienst.dwd.observation.daily.climate_summary.long']],
    ['SELECT * FROM wetterdienst.dwd.observation.10_minutes.precipitation w', ['wetterdienst.dwd.observation.10_minutes.precipitation']],
    ['FROM "wetterdienst".dwd."observation"."10_minutes".x', []],
    ['FROM WetterDienst . dwd . observation . 5_minutes . flow', ['WetterDienst . dwd . observation . 5_minutes . flow']],
    ['FROM wetterdienst.dwd.observation."10_minutes".precipitation', ['wetterdienst.dwd.observation."10_minutes".precipitation']],
    ['SELECT w.temperature_air_mean_2m FROM wetterdienst.dwd.observation.hourly.temperature_air w, wetterdienst.dwd.observation.stations s', ['wetterdienst.dwd.observation.hourly.temperature_air', 'wetterdienst.dwd.observation.stations']],
    ['SELECT x.wetterdienst.dwd, my_wetterdienst.dwd, wetterdienst FROM t', []],
  ])('in %s', (sql, found) => {
    expect(names(sql)).toEqual(found)
  })

  it('leaves the choice of a string or a comment to the grammar, which says where they are', () => {
    const sql = `SELECT 'wetterdienst.dwd.observation.stations' -- wetterdienst.dwd.x\nFROM wetterdienst.dwd.observation.stations`
    const spans = tableNameSpans(sql)
    expect(spans).toHaveLength(3)
    const tree = PostgreSQL.language.parser.parse(sql)
    const inCode = spans.filter(({ from }) => !['String', 'LineComment', 'BlockComment', 'QuotedIdentifier'].includes(tree.resolveInner(from, 1).name))
    expect(inCode.map(({ from, to }) => sql.slice(from, to))).toEqual(['wetterdienst.dwd.observation.stations'])
  })
})

describe('the SQL grammar on the names of tables', () => {
  it.each([
    'SELECT * FROM wetterdienst.dwd.observation.stations',
    'SELECT * FROM wetterdienst.dwd.observation.10_minutes.precipitation w WHERE w.timestamp > \'2020-01-01\'',
    'SELECT * FROM wetterdienst.dwd.observation."10_minutes".precipitation',
    'SELECT avg(w.precipitation_height) FROM wetterdienst.eaufrance.hydrometry.5_minutes.flow w',
  ])('reads %s through: the nodes cover its text, and the keywords after the name are keywords', (sql) => {
    const tree = PostgreSQL.language.parser.parse(sql)
    expect(tree.length).toBe(sql.length)
    const keywords: string[] = []
    tree.iterate({ enter: (node) => {
      if (node.name === 'Keyword')
        keywords.push(sql.slice(node.from, node.to))
    } })
    expect(keywords).toContain('SELECT')
    expect(keywords).toContain('FROM')
    if (sql.includes('WHERE'))
      expect(keywords).toContain('WHERE')
  })
})
