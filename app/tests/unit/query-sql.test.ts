import type { Node } from '../../app/utils/query-sql'
import { describe, expect, it } from 'vitest'
import { analyse } from '../../app/utils/query-planner'
import { readSql, tokenizeSql, UnreadableQuery } from '../../app/utils/query-sql'
import { CATALOG, treeOf } from '../helpers/query-fixtures'

// The reader of the Query page's queries (GH-4554): the tables a SELECT names and the conditions the planner may read, as the shapes
// of DuckDB's own JSON of a query. What it does not understand it gives as opaque, which the planner leaves to the browser: so what
// is tested most is that a condition is never read into a place it is not in.

const where = (sql: string): Node => readSql(sql).nodes[0].where_clause
const types = (node: Node): unknown => node.class === 'CONJUNCTION' ? [node.type, node.children.map(types)] : node.type

describe('tokens', () => {
  it('cuts strings, quoted names, numbers and operators, and drops comments', () => {
    const tokens = tokenizeSql(`SELECT 'it''s, (a)' AS "x.y" /* c /* nested */ */, 1.5e3 -- tail\n >= 2 || '3'`)
    expect(tokens.map(token => [token.kind, token.text])).toEqual([
      ['word', 'SELECT'],
      ['string', 'it\'s, (a)'],
      ['word', 'AS'],
      ['ident', 'x.y'],
      ['punct', ','],
      ['number', '1.5e3'],
      ['op', '>='],
      ['number', '2'],
      ['op', '||'],
      ['string', '3'],
    ])
  })

  it('reads dollar-quoted and escape strings', () => {
    expect(tokenizeSql(`$$a'b$$ $t$c$$d$t$ E'x\\'y'`).map(token => token.text)).toEqual(['a\'b', 'c$$d', 'x\'y'])
  })

  it.each([`SELECT 'open`, `SELECT "open`, `SELECT /* open`, `SELECT $$open`])('refuses a text with something never closed: %s', (sql) => {
    expect(() => tokenizeSql(sql)).toThrowError(UnreadableQuery)
  })

  it('refuses a bracket never closed', () => {
    expect(() => readSql('SELECT * FROM (SELECT 1')).toThrowError(UnreadableQuery)
  })
})

describe('the names of the page\'s tables', () => {
  it('has the parts of a name as words, also where one begins with a digit, and only after a dot that follows a name', () => {
    const texts = (sql: string) => tokenizeSql(sql).map(token => `${token.kind}:${token.text}`)
    expect(texts(`wetterdienst.dwd.observation.10_minutes.precipitation`)).toEqual(['word:wetterdienst', 'punct:.', 'word:dwd', 'punct:.', 'word:observation', 'punct:.', 'word:10_minutes', 'punct:.', 'word:precipitation'])
    expect(texts(`a . 5_minutes`)).toEqual(['word:a', 'punct:.', 'word:5_minutes'])
    // a number is still one: `.5` and `1.5`, and `x .5` is an operand next to a name
    expect(texts(`SELECT .5, 1.5, 10_000 FROM t`)).toEqual(['word:SELECT', 'number:.5', 'punct:,', 'number:1.5', 'punct:,', 'number:10_000', 'word:FROM', 'word:t'])
  })

  it('has where each token is in the text', () => {
    const sql = `SELECT  'a b'  AS "x", t.y FROM  z`
    for (const token of tokenizeSql(sql))
      expect(sql.slice(token.start, token.end).replace(/^['"]|['"]$/g, '')).toBe(token.text)
  })
})

describe('what expands to columns without naming them', () => {
  const stars = (sql: string): { all: boolean, of: string[] }[] => readSql(sql).nodes.map((node: Node) => ({ all: node.star_all, of: node.star_of }))

  it.each([
    ['SELECT * FROM t', true, []],
    ['SELECT DISTINCT * FROM t', true, []],
    ['SELECT DISTINCT ON (a) * FROM t', true, []],
    ['SELECT a, * EXCLUDE (b) FROM t', true, []],
    ['SELECT count(*) FROM t', true, []],
    ['SELECT count() FROM t', true, []],
    ['SELECT a FROM t GROUP BY 1 ORDER BY 1, 2', false, []],
    ['SELECT COLUMNS(\'a.*\') FROM t', true, []],
    ['SELECT columns(c -> c LIKE \'a%\') FROM t', true, []],
    ['SELECT a FROM t HAVING count(*) > 1', true, []],
    ['SELECT t.* FROM t', false, ['t']],
    ['SELECT "x"."y"."T".* FROM x.y.t', false, ['t']],
    ['SELECT a * b, a*2, (a + 1) * 3, 2 * a FROM t', false, []],
    ['SELECT a FROM t WHERE b * 2 > 3 ORDER BY c * d', false, []],
  ])('%s', (sql, all, of) => {
    expect(stars(sql)).toEqual([{ all, of }])
  })

  it('leaves a subquery to its own scope', () => {
    expect(stars(`SELECT a FROM t WHERE b IN (SELECT * FROM u)`).map(star => star.all)).toEqual([false, true])
    expect(stars(`SELECT * FROM (SELECT a FROM t) q`).map(star => star.all)).toEqual([true, false])
  })

  it('says that a query with no SELECT is every column', () => {
    expect(readSql(`FROM t WHERE a = 1`).nodes[0].implicit_select).toBe(true)
    expect(readSql(`FROM t SELECT a`).nodes[0].implicit_select).toBe(false)
    expect(readSql(`SELECT a FROM t`).nodes[0].implicit_select).toBe(false)
  })
})

describe('a column by its place', () => {
  it.each([
    ['SELECT #8 AS rain FROM t', true],
    ['SELECT a FROM t WHERE #3 > 1', true],
    ['SELECT a FROM t ORDER BY #1', true],
    ['SELECT a FROM t JOIN u ON t.x = u.x AND #8 IS NOT NULL', true],
    ['SELECT (SELECT max(#2) FROM u) FROM t', true],
    ['WITH c AS (SELECT #1 FROM u) SELECT a FROM c', true],
    ['SELECT a # 2 FROM t', true],
    ['SELECT a FROM t GROUP BY 1 ORDER BY 1, 2', false],
    ['SELECT \'#8\' AS a, "#8" FROM t -- #8', false],
    ['SELECT a FROM t WHERE b = 8 # comment is no comment in SQL, but a # with no number is none', false],
  ])('%s: the statement has one: %s', (sql, positional) => {
    expect(readSql(sql).positional).toBe(positional)
  })
})

describe('the tables of a query', () => {
  const tables = (sql: string) => readSql(sql).nodes.flatMap((node: Node) => collect(node.from_table))
  function collect(node: Node): Node[] {
    if (node.type === 'BASE_TABLE')
      return [node]
    return node.type === 'JOIN' ? [...collect(node.left), ...collect(node.right)] : []
  }

  it('are named by up to three parts, between quotes where they need it, with an alias with or without AS', () => {
    expect(tables(`SELECT * FROM a.b."c/d" v, a.b.stations AS s JOIN x ON 1 = 1`)).toEqual([
      { type: 'BASE_TABLE', catalog_name: 'a', schema_name: 'b', table_name: 'c/d', alias: 'v' },
      { type: 'BASE_TABLE', catalog_name: 'a', schema_name: 'b', table_name: 'stations', alias: 's' },
      { type: 'BASE_TABLE', catalog_name: '', schema_name: '', table_name: 'x', alias: '' },
    ])
  })

  it('are named by the first word and the parts after it, however the parts are written', () => {
    const names = tables(`SELECT * FROM wetterdienst.dwd.observation.daily.climate_summary v, WetterDienst . dwd . observation . 10_minutes . precipitation . long, "wetterdienst".dwd."observation".stations`)
    expect(names.map((table: Node) => table.wetterdienst)).toEqual([
      ['dwd', 'observation', 'daily', 'climate_summary'],
      ['dwd', 'observation', '10_minutes', 'precipitation', 'long'],
      ['dwd', 'observation', 'stations'],
    ])
    expect(names[0]!.alias).toBe('v')
  })

  it('a bare JOIN ( opens a bracketed join: the ON before it ends, and the tables inside are read', () => {
    const [node] = readSql(`SELECT * FROM a.b.c a JOIN a.b.d s ON a.x = s.x JOIN (a.b.c b JOIN a.b.d t ON b.x = t.x) ON b.y = a.y`).nodes
    const names = collect(node.from_table).map((table: Node) => table.alias)
    expect(names).toEqual(['a', 's', 'b', 't'])
    // left( and right( are functions in an ON, as before
    const [other] = readSql(`SELECT * FROM a.b.c a JOIN a.b.d s ON left(s.name, 1) = 'P' AND right(s.name, 1) = 'x'`).nodes
    expect(collect(other.from_table)).toHaveLength(2)
    expect(other.from_table.condition.type).toBe('CONJUNCTION_AND')
  })

  it('are not a keyword\'s alias, and a table\'s clause words end it', () => {
    expect(tables(`SELECT * FROM a.b.c WHERE 1 = 1`)[0]!.alias).toBe('')
    expect(tables(`SELECT * FROM a.b.c LEFT JOIN a.b.d USING (x) ORDER BY 1`).map((table: Node) => table.alias)).toEqual(['', ''])
    expect(tables(`SELECT * FROM a.b.c GROUP BY ALL`)[0]!.alias).toBe('')
  })

  it('are not the functions and the subqueries of a FROM, whose own tables are scopes of their own', () => {
    const tree = readSql(`SELECT * FROM range(3) r, (SELECT * FROM a.b.c WHERE x = 1) q, generate_series(1, 2)`)
    expect(tree.nodes).toHaveLength(2)
    expect(tree.nodes.map((node: Node) => node.from_table.type).sort()).toEqual(['BASE_TABLE', 'JOIN'])
  })

  it('give the names of the CTEs, and read each CTE as a scope', () => {
    const tree = readSql(`WITH RECURSIVE a (x) AS (SELECT 1), b AS MATERIALIZED (SELECT * FROM a.b.c WHERE y = 2) SELECT * FROM a JOIN b ON true`)
    expect(tree.cte_map.map.map((entry: Node) => entry.key)).toEqual(['a', 'b'])
    expect(tree.nodes).toHaveLength(3)
  })

  it('are read in each side of a set operation and in a bracketed operand', () => {
    expect(readSql(`SELECT 1 FROM a.b.c UNION ALL SELECT 2 FROM a.b.d`).nodes).toHaveLength(2)
    expect(readSql(`(SELECT 1 FROM a.b.c) UNION (SELECT 2 FROM a.b.d WHERE z = 1)`).nodes).toHaveLength(2)
  })

  it('are read in a subquery of the select list, a WHERE and a HAVING, each a scope', () => {
    const tree = readSql(`SELECT (SELECT max(v) FROM a.b.c WHERE p = 1) FROM a.b.d WHERE k IN (SELECT k FROM a.b.e) GROUP BY 1 HAVING count(*) > (SELECT 1 FROM a.b.f)`)
    expect(tree.nodes).toHaveLength(4)
  })

  it('are marked as having other columns when pivoted', () => {
    const [table] = tables(`SELECT * FROM a.b.c PIVOT (sum(v) FOR p IN ('x')) pv`)
    expect(table).toMatchObject({ table_name: 'c', alias: 'pv', opaque_columns: true })
  })

  it('is joined as the text says: the kind, the ON and the USING', () => {
    const [node] = readSql(`SELECT * FROM a.b.c JOIN a.b.d USING (station_id, x) LEFT JOIN a.b.e e ON e.k = c.k CROSS JOIN a.b.f`).nodes
    const outer = node.from_table
    expect(outer).toMatchObject({ type: 'JOIN', ref_type: 'CROSS' })
    const left = outer.left
    expect(left).toMatchObject({ join_type: 'LEFT', ref_type: 'REGULAR' })
    expect(left.condition.type).toBe('COMPARE_EQUAL')
    expect(left.left).toMatchObject({ join_type: 'INNER', using_columns: ['station_id', 'x'] })
  })

  it('does not take IS DISTINCT FROM for a FROM', () => {
    const [node] = readSql(`SELECT * FROM a.b.c WHERE x IS DISTINCT FROM y AND z = 1`).nodes
    expect(node.from_table).toMatchObject({ type: 'BASE_TABLE', table_name: 'c' })
    expect(node.where_clause.children).toHaveLength(2)
  })
})

describe('the conditions', () => {
  it('are split at AND and OR as SQL binds them: an OR is looser', () => {
    expect(types(where(`SELECT 1 FROM t WHERE a = 1 OR b = 2 AND c = 3`))).toEqual(['CONJUNCTION_OR', ['COMPARE_EQUAL', ['CONJUNCTION_AND', ['COMPARE_EQUAL', 'COMPARE_EQUAL']]]])
    expect(types(where(`SELECT 1 FROM t WHERE (a = 1 OR b = 2) AND c = 3`))).toEqual(['CONJUNCTION_AND', [['CONJUNCTION_OR', ['COMPARE_EQUAL', 'COMPARE_EQUAL']], 'COMPARE_EQUAL']])
  })

  it('keep the AND of a BETWEEN in it', () => {
    const tree = where(`SELECT 1 FROM t WHERE a BETWEEN 1 AND 2 AND b = 3`)
    expect(types(tree)).toEqual(['CONJUNCTION_AND', ['COMPARE_BETWEEN', 'COMPARE_EQUAL']])
  })

  it('keep the AND of a CASE in it, so that none of its parts is read as a condition of its own', () => {
    const tree = where(`SELECT 1 FROM t WHERE CASE WHEN a = 1 AND parameter = 'x' THEN true ELSE false END AND b = 3`)
    expect(types(tree)).toEqual(['CONJUNCTION_AND', ['OPAQUE', 'COMPARE_EQUAL']])
  })

  it('keep what is in brackets, a function\'s arguments and a subquery, whole', () => {
    const tree = where(`SELECT 1 FROM t WHERE list_contains(['a', 'b'], x) AND y IN (SELECT y FROM u WHERE parameter = 'z' AND w = 1) AND a = 1`)
    expect(types(tree)).toEqual(['CONJUNCTION_AND', ['OPAQUE', 'OPAQUE', 'COMPARE_EQUAL']])
    // the subquery's own conditions are its own
    const nodes = readSql(`SELECT 1 FROM t WHERE y IN (SELECT y FROM u WHERE parameter = 'z')`).nodes
    expect(nodes).toHaveLength(2)
    expect(nodes[1].where_clause.type).toBe('COMPARE_EQUAL')
  })

  it('give what a condition is about where it is opaque: the columns it names, a subquery in it', () => {
    const tree = where(`SELECT 1 FROM t WHERE s.name || 'x' = other(v.value) AND z IN (SELECT 1)`)
    const [first, second] = tree.children
    expect(first.children.filter((child: Node) => child.class === 'COLUMN_REF').map((child: Node) => child.column_names.join('.'))).toEqual(['s.name', 'v.value'])
    expect(second.children.some((child: Node) => child.class === 'SUBQUERY')).toBe(true)
  })

  it('are taken only where the whole of them is one of the forms', () => {
    const opaque = (condition: string) => where(`SELECT 1 FROM t WHERE ${condition}`).type
    for (const condition of [`a = 1 + 2`, `NOT a = 1`, `a = 1 IS TRUE`, `a IS NULL`, `a IN (1, b)`, `a IN (SELECT 1)`, `a NOT BETWEEN 1 AND 2`, `a LIKE b`, `a LIKE 'x' ESCAPE '\\'`, `a = 'x' || 'y'`, `lower(a) = 'x'`, `a = NULL`, `a = TRUE`, `year(a, b) = 2020`, `a ~ 'x'`, `x = 1 = 2`])
      expect(opaque(condition), condition).toBe('OPAQUE')
  })

  it('are the forms: a comparison, either way round, IN, NOT IN, BETWEEN, LIKE, ILIKE, NOT LIKE, year()', () => {
    const type = (condition: string) => where(`SELECT 1 FROM t WHERE ${condition}`).type
    expect(type(`a = 'x'`)).toBe('COMPARE_EQUAL')
    expect(type(`'x' = a`)).toBe('COMPARE_EQUAL')
    expect(type(`a <> 'x'`)).toBe('COMPARE_NOTEQUAL')
    expect(type(`a != 'x'`)).toBe('COMPARE_NOTEQUAL')
    expect(type(`a >= -1.5`)).toBe('COMPARE_GREATERTHANOREQUALTO')
    expect(type(`a IN ('x', 'y')`)).toBe('COMPARE_IN')
    expect(type(`s.a NOT IN ('x')`)).toBe('COMPARE_NOT_IN')
    expect(type(`a BETWEEN 1 AND 2`)).toBe('COMPARE_BETWEEN')
    expect(type(`year(a) BETWEEN 1990 AND 2000`)).toBe('COMPARE_BETWEEN')
    expect(type(`year(a) >= 1990`)).toBe('COMPARE_GREATERTHANOREQUALTO')
    expect(where(`SELECT 1 FROM t WHERE a LIKE 'x%'`).function_name).toBe('~~')
    expect(where(`SELECT 1 FROM t WHERE a ILIKE 'x%'`).function_name).toBe('~~*')
    expect(where(`SELECT 1 FROM t WHERE a NOT LIKE 'x%'`).function_name).toBe('!~~')
    expect(where(`SELECT 1 FROM t WHERE a NOT ILIKE 'x%'`).function_name).toBe('!~~*')
  })

  it('read a date as DuckDB does: DATE \'…\', \'…\'::DATE and CAST(\'…\' AS TIMESTAMP)', () => {
    const cast = (condition: string) => where(`SELECT 1 FROM t WHERE ${condition}`).right
    expect(cast(`a >= DATE '2020-01-01'`)).toMatchObject({ class: 'CAST', cast_type: { id: 'DATE' }, child: { value: { value: '2020-01-01' } } })
    expect(cast(`a >= '2020-01-01'::TIMESTAMP`)).toMatchObject({ class: 'CAST', cast_type: { id: 'TIMESTAMP' } })
    expect(cast(`a >= CAST('2020-01-01' AS date)`)).toMatchObject({ class: 'CAST', cast_type: { id: 'DATE' } })
  })

  it('name a column that is a word of SQL, `timestamp` and `date`, where it is not a typed text', () => {
    expect(where(`SELECT 1 FROM t WHERE timestamp >= '2020-01-01'`).left).toMatchObject({ class: 'COLUMN_REF', column_names: ['timestamp'] })
    expect(where(`SELECT 1 FROM t WHERE v.timestamp >= TIMESTAMP '2020-01-01 10:00'`).left).toMatchObject({ column_names: ['v', 'timestamp'] })
  })

  it('are not found in a string or a comment', () => {
    const [node] = readSql(`SELECT 'WHERE a = 1' AS x FROM t -- WHERE b = 2\n WHERE c = 3 /* AND d = 4 */`).nodes
    expect(node.where_clause).toMatchObject({ type: 'COMPARE_EQUAL', left: { column_names: ['c'] } })
  })
})

describe('what the planner makes of what it reads', () => {
  it('names the tables of a query in all its scopes', async () => {
    const tree = await treeOf(`WITH d AS (SELECT * FROM wetterdienst.dwd.observation.daily.climate_summary.long WHERE station_id = '01975' AND timestamp = '2020-01-01') SELECT * FROM d JOIN wetterdienst.dwd.observation.stations USING (station_id)`)
    expect(analyse(tree, CATALOG).tables.map(table => table.name)).toEqual(['wetterdienst.dwd.observation.daily.climate_summary.long', 'wetterdienst.dwd.observation.stations'])
  })

  it('reads no condition into a pivoted table\'s columns, whose are not the table\'s', async () => {
    const tree = await treeOf(`SELECT * FROM wetterdienst.dwd.observation.stations PIVOT (count(*) FOR region IN ('Hamburg')) WHERE name = 'x'`)
    expect(analyse(tree, CATALOG).local).toEqual([{ reason: 'computed', columns: ['name'] }])
  })
})
