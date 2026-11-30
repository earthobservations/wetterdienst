import type { QueryCatalog, QueryNetwork } from './query-catalog'
import type { RowLimits } from './row-window'
import { defaultDataset, nearest, networkKey, STATIONS_COLUMNS, STATIONS_TABLE, tableName, VALUES_COLUMNS } from './query-catalog'
import { aboutRows, estimateRows } from './row-window'
import { timestampDate } from './timestamp'

// From a query to the REST requests it needs (GH-4554). Pure: the page hands in the query as `utils/query-sql.ts` read it,
// the catalogue of what can be named, and later the station lists, and gets back what to ask the server for, what is sent and what
// is left to the browser, or why the query is refused.
//
// The rule that makes it safe is that a condition sent to the server only ever *narrows what is fetched*: the whole query still runs
// in the browser, on the rows that came, with every condition it was written with. So a condition may be sent only where the rows
// it leaves out could never be in the result: those on a station (its id, name, region, WMO/WIGOS/ICAO id, position, elevation), on
// the parameter, and on the timestamp (also through `year(timestamp)`), as a top-level `AND` of the `WHERE` or of an inner join's
// `ON`, which may be an `OR` of such conditions of one table. What is sent is never narrower than what the condition lets through
// (a window is sent in whole days, so the whole of the last day comes). Everything else (an `OR` that mixes tables, a subquery, a
// computed value, a condition on `value`) only filters what was fetched.
//
// A values table is read only if the query says which stations (by a condition that is sent) and, for a network of observations, which
// window (a forecast is read for its latest issue, which is what it has no window for): it is refused with that hint otherwise, never read whole and never cut. Two references to one table (a
// self-join, a union) are read once, for what either needs (the union of the stations and parameters, the hull of the windows).

/** One node of the tree of a query (`utils/query-sql.ts`, in the shapes of DuckDB's JSON of a parsed query): read here only as far as it is used */
export type Ast = any

export type RefusalCode
  = | 'unknown-provider'
    | 'unknown-network'
    | 'unknown-table'
    | 'not-a-timeseries'
    | 'needs-credentials'
    | 'no-station'
    | 'no-window'
    | 'window-open-start'
    | 'window-empty'
    | 'no-stations-match'
    | 'unknown-parameter'
    | 'too-many-stations'
    | 'too-many-rows'
    | 'no-list'
    | 'table-by-name'

/** Why a query is not run, as data: the page words it in the reader's language (`query.refusal.<code>`) */
export class QueryRefused extends Error {
  code: RefusalCode
  params: Record<string, string | number>

  constructor(code: RefusalCode, params: Record<string, string | number> = {}) {
    super(`${code}: ${JSON.stringify(params)}`)
    this.name = 'QueryRefused'
    this.code = code
    this.params = params
  }
}

/** A table of the catalogue a query names */
export interface TableRef {
  kind: 'stations' | 'values'
  provider: string
  network: string
  /** `daily/climate_summary` for a values table */
  dataset?: string
  /** The three-part name, as it is written: `dwd.observation."daily/climate_summary"` */
  name: string
}

/** What a station condition is on: the list of a network, which the page fetches for it if it is not in hand */
export type Test
  = | { op: 'in', values: (string | number)[], negate: boolean }
    | { op: 'like', pattern: string, ci: boolean, negate: boolean }
    | { op: 'cmp', cmp: '<' | '<=' | '>' | '>=', value: number }
    | { op: 'between', low: number, high: number }

type Kind = 'station' | 'parameter' | 'window'

interface Leaf { t: 'leaf', kind: Kind, occ: number, column: string, test: Test, label: string, network: string }
interface WindowLeaf { t: 'window', kind: 'window', occ: number, lo: string | null, hi: string | null, label: string }
interface AndGroup { t: 'and', kind: Kind, occ: number, items: Cond[] }
interface OrGroup { t: 'or', kind: Kind, occ: number, items: Cond[] }
type Group = AndGroup | OrGroup
type Cond = Leaf | WindowLeaf | Group

/** One reference to a table in the query: its alias and the conditions that bear on it */
interface Occurrence {
  id: number
  ref: TableRef | null
  /** The names a column may be qualified by: the alias, else the table's name */
  names: string[]
  columns: Set<string>
  network: QueryNetwork | null
  /** The component of the `station_id` links (a join on the station id puts two tables in one) */
  group: number
}

/** A condition that is sent to the server, in words that are not the app's to translate (SQL) */
export interface SentCondition {
  table: string
  kind: Kind
  text: string
}

/** A condition that only filters what was fetched */
export interface LocalCondition {
  reason: 'or' | 'subquery' | 'computed' | 'stations'
  /** The columns it reads */
  columns: string[]
}

export interface Analysis {
  /** Every table of the catalogue the query names, once, in the order of the text */
  tables: TableRef[]
  /** What each reference to a values table needs, before any station list is read */
  needs: ValuesNeed[]
  sent: SentCondition[]
  local: LocalCondition[]
  /** The datasets of each network whose stations the query reads (the lists to fetch for the `stations` table) */
  stationDatasets: Record<string, string[]>
  /** The networks whose station list a condition needs (a name, a position, a pattern on the id): not one that is only about ids */
  needsList: string[]
}

export interface ValuesNeed {
  ref: TableRef
  /** The station conditions that bear on this reference, ANDed (its own and those of the tables joined to it on the station id) */
  stations: Cond[]
  parameters: Cond[]
  /** The days the references's conditions leave: null where open */
  lo: string | null
  hi: string | null
}

// -- reading DuckDB's tree ------------------------------------------------------------------------------------------------

function isNode(value: unknown): value is Record<string, any> {
  return value !== null && typeof value === 'object'
}

/** Every object under a value, itself first */
function* walk(value: unknown): Generator<Record<string, any>> {
  if (Array.isArray(value)) {
    for (const item of value)
      yield* walk(item)
  }
  else if (isNode(value)) {
    yield value
    for (const child of Object.values(value))
      yield* walk(child)
  }
}

const NUMBER_TYPES = new Set(['TINYINT', 'SMALLINT', 'INTEGER', 'BIGINT', 'UTINYINT', 'USMALLINT', 'UINTEGER', 'UBIGINT', 'DOUBLE', 'FLOAT'])

/** A constant's value as a number or a string, or undefined for anything else (a NULL, a boolean, a type this does not read) */
function constant(node: Ast): string | number | undefined {
  if (!isNode(node) || node.class !== 'CONSTANT')
    return undefined
  const { type, value, is_null: isNull } = node.value ?? {}
  if (isNull || !type)
    return undefined
  if (type.id === 'VARCHAR' && typeof value === 'string')
    return value
  if (NUMBER_TYPES.has(type.id) && typeof value === 'number')
    return value
  if (type.id === 'DECIMAL' && typeof value === 'number')
    return value / 10 ** (type.type_info?.scale ?? 0)
  return undefined
}

/** A day (`2020-01-31`) from a text or a cast of a text to a date or a timestamp, or undefined */
function dayOf(node: Ast): string | undefined {
  let text: unknown
  if (isNode(node) && node.class === 'CAST' && ['DATE', 'TIMESTAMP', 'TIMESTAMPTZ', 'TIMESTAMP_WITH_TIME_ZONE', 'TIMESTAMP_MS', 'TIMESTAMP_S', 'TIMESTAMP_NS'].includes(node.cast_type?.id))
    text = constant(node.child)
  else
    text = constant(node)
  if (typeof text !== 'string')
    return undefined
  // the day as the text writes it, whatever offset follows: this build has no ICU, so DuckDB reads `2020-01-01 22:00:00-05:00` as a
  // TIMESTAMP at 22:00 on the 1st (tests/unit/query-engine.test.ts holds that to the engine)
  if (!timestampDate(text))
    return undefined
  return /^\d{4}-\d{2}-\d{2}/.exec(text)?.[0]
}

function conjuncts(expr: Ast): Ast[] {
  if (!isNode(expr))
    return []
  return expr.type === 'CONJUNCTION_AND' ? expr.children.flatMap(conjuncts) : [expr]
}

const COMPARISONS: Record<string, { cmp: '<' | '<=' | '>' | '>=', flipped: '<' | '<=' | '>' | '>=' }> = {
  COMPARE_LESSTHAN: { cmp: '<', flipped: '>' },
  COMPARE_LESSTHANOREQUALTO: { cmp: '<=', flipped: '>=' },
  COMPARE_GREATERTHAN: { cmp: '>', flipped: '<' },
  COMPARE_GREATERTHANOREQUALTO: { cmp: '>=', flipped: '<=' },
}

const STRING_COLUMNS = new Set(['station_id', 'name', 'region', 'wmo_id', 'wigos_id', 'icao_id', 'parameter'])
const NUMBER_COLUMNS = new Set(['latitude', 'longitude', 'elevation'])
const STATION_COLUMNS = new Set([...STRING_COLUMNS, ...NUMBER_COLUMNS].values())
STATION_COLUMNS.delete('parameter')

// -- the analysis ---------------------------------------------------------------------------------------------------------

/** The provider and network each table the query names belongs to, so the page can read their coverage before the query is analysed */
export function networksNamed(ast: Ast): string[] {
  const ctes = cteNames(ast)
  const found = new Set<string>()
  for (const node of walk(ast)) {
    if (node.type === 'BASE_TABLE' && node.catalog_name && !ctes.has(String(node.table_name).toLowerCase()))
      found.add(`${node.catalog_name}.${node.schema_name}`.toLowerCase())
  }
  return [...found]
}

/**
 * Throws {@link QueryRefused} for a table named by a text (`query_table('dwd.observation.stations')`), which the page cannot plan a
 * request for. The page asks before DuckDB reads the query, which would only say that the table is not there.
 */
export function refuseTablesByName(ast: Ast): void {
  for (const node of walk(ast)) {
    if (node.type === 'TABLE_FUNCTION' && ['query', 'query_table'].includes(String(node.function_name).toLowerCase()))
      throw new QueryRefused('table-by-name', { name: String(node.function_name) })
  }
}

/** The tables the query names that are not its own CTEs, as written (lower case): `[provider, network, table]`, or fewer parts where a name has fewer */
export function tablesNamed(ast: Ast): string[][] {
  const ctes = cteNames(ast)
  const found = new Map<string, string[]>()
  for (const node of walk(ast)) {
    if (node.type !== 'BASE_TABLE')
      continue
    const parts = [node.catalog_name, node.schema_name, node.table_name].filter(Boolean).map((part: unknown) => String(part))
    if (parts.length === 1 && ctes.has(parts[0]!.toLowerCase()))
      continue
    found.set(parts.map(part => part.toLowerCase()).join('.'), parts)
  }
  return [...found.values()]
}

function cteNames(ast: Ast): Set<string> {
  const names = new Set<string>()
  for (const node of walk(ast)) {
    if (Array.isArray(node.cte_map?.map)) {
      for (const entry of node.cte_map.map)
        names.add(String(entry.key).toLowerCase())
    }
  }
  return names
}

/**
 * What a query needs of the server, and what is left to the browser. Throws {@link QueryRefused} for a table the catalogue does not
 * have, and for a values table whose stations the conditions that are sent do not name.
 *
 * @param ast - The query as `readSql` read it
 * @param catalog - The networks; those the query names must have their datasets read (`networksNamed` says which)
 */
export function analyse(ast: Ast, catalog: QueryCatalog): Analysis {
  refuseTablesByName(ast)
  const ctes = cteNames(ast)
  const tables = new Map<string, TableRef>()
  const needs: ValuesNeed[] = []
  const sent: SentCondition[] = []
  const local: LocalCondition[] = []
  const handled = new Set<unknown>()

  function refOf(node: Ast): TableRef | null {
    const [catalogName, schemaName, name] = [node.catalog_name, node.schema_name, node.table_name].map((part: unknown) => String(part ?? '').toLowerCase())
    if (!catalogName && !schemaName && ctes.has(name!))
      return null
    const written = [node.catalog_name, node.schema_name, node.table_name].filter(Boolean).join('.')
    if (!catalogName) {
      throw new QueryRefused('unknown-table', {
        name: written,
        suggestions: '',
      })
    }
    const network = catalog[networkKey(catalogName, schemaName!)]
    if (!network) {
      const providers = [...new Set(Object.values(catalog).map(entry => entry.provider))]
      if (!providers.includes(catalogName)) {
        throw new QueryRefused('unknown-provider', { name: node.catalog_name, suggestions: nearest(catalogName, providers).join(', ') })
      }
      const networks = Object.values(catalog).filter(entry => entry.provider === catalogName).map(entry => entry.network)
      throw new QueryRefused('unknown-network', { provider: catalogName, name: node.schema_name || '', suggestions: nearest(schemaName!, networks).join(', '), networks: networks.join(', ') })
    }
    if (!network.usable)
      throw new QueryRefused('needs-credentials', { provider: network.provider, network: network.network })
    if (name === STATIONS_TABLE)
      return remember({ kind: 'stations', provider: network.provider, network: network.network, name: tableName(network.provider, network.network, STATIONS_TABLE) })
    const dataset = network.datasets?.find(entry => entry.key.toLowerCase() === name)
    if (!dataset) {
      const keys = (network.datasets ?? []).map(entry => entry.key)
      throw new QueryRefused('unknown-table', { name: written, suggestions: nearest(name!, [STATIONS_TABLE, ...keys]).join(', '), network: `${network.provider}.${network.network}` })
    }
    return remember({ kind: 'values', provider: network.provider, network: network.network, dataset: dataset.key, name: tableName(network.provider, network.network, dataset.key) })
  }

  function remember(ref: TableRef): TableRef {
    return tables.get(ref.name) ?? (tables.set(ref.name, ref), ref)
  }

  function analyseNode(select: Ast) {
    const occurrences: Occurrence[] = []
    const links: [number, number][] = []
    const onConditions: Ast[] = []

    // the tables of the FROM, through the joins; a subquery or a function is another scope (or none) and a name of its own
    function fromRefs(from: Ast) {
      if (!isNode(from))
        return
      if (from.type === 'BASE_TABLE') {
        handled.add(from)
        const ref = refOf(from)
        const network = ref ? catalog[networkKey(ref.provider, ref.network)]! : null
        const columns = ref?.kind === 'stations' ? STATIONS_COLUMNS : VALUES_COLUMNS
        const alias = String(from.alias || '').toLowerCase()
        occurrences.push({
          id: occurrences.length,
          ref,
          names: alias ? [alias] : [String(from.table_name).toLowerCase()],
          // a table that is pivoted or unpivoted has other columns than its own: none of a condition's is read as one of it
          columns: new Set(ref && !from.opaque_columns ? columns.map(column => column.name) : []),
          network,
          group: occurrences.length,
        })
      }
      else if (from.type === 'JOIN') {
        const before = occurrences.length
        fromRefs(from.left)
        const leftEnd = occurrences.length
        fromRefs(from.right)
        const using: string[] = (from.using_columns ?? []).map((name: string) => String(name).toLowerCase())
        if (using.includes('station_id')) {
          for (let left = before; left < leftEnd; left++) {
            for (let right = leftEnd; right < occurrences.length; right++) {
              if (occurrences[left]!.columns.has('station_id') && occurrences[right]!.columns.has('station_id'))
                links.push([left, right])
            }
          }
        }
        // an inner join's ON bears on both sides; an outer join's only on the one that is not kept whole
        if (from.condition && from.join_type === 'INNER' && from.ref_type === 'REGULAR')
          onConditions.push(from.condition)
      }
    }
    fromRefs(select.from_table)

    // `a.station_id = b.station_id`: the same station, so a condition on one is a condition on the other
    const conjs = [...conjuncts(select.where_clause), ...onConditions.flatMap(conjuncts)]
    const parent = occurrences.map((_, index) => index)
    const find = (id: number): number => parent[id] === id ? id : (parent[id] = find(parent[id]!))
    const union = (a: number, b: number) => {
      parent[find(a)] = find(b)
    }
    const resolve = (names: string[]): { occ: Occurrence, column: string } | null => {
      const parts = names.map(part => String(part).toLowerCase())
      const column = parts.at(-1)!
      if (parts.length === 1) {
        const owners = occurrences.filter(occ => occ.ref && occ.columns.has(column))
        if (owners.length === 1)
          return { occ: owners[0]!, column }
        // `station_id` of two tables joined on it is one column
        if (owners.length > 1 && column === 'station_id') {
          const group = (id: number) => find(id)
          if (owners.every(owner => group(owner.id) === group(owners[0]!.id)))
            return { occ: owners[0]!, column }
        }
        return null
      }
      const qualifier = parts.at(-2)!
      const owners = occurrences.filter(occ => occ.ref && occ.names.includes(qualifier) && occ.columns.has(column))
      return owners.length === 1 ? { occ: owners[0]!, column } : null
    }
    for (const [a, b] of links)
      union(a, b)
    for (const conj of conjs) {
      if (conj.type === 'COMPARE_EQUAL' && conj.left?.class === 'COLUMN_REF' && conj.right?.class === 'COLUMN_REF') {
        const left = resolve(conj.left.column_names)
        const right = resolve(conj.right.column_names)
        if (left && right && left.column === 'station_id' && right.column === 'station_id')
          union(left.occ.id, right.occ.id)
      }
    }
    for (const occ of occurrences)
      occ.group = find(occ.id)

    const labelOf = (occ: Occurrence, column: string) => `${occ.names[0]}.${column}`

    function leafOf(expr: Ast): Cond | null {
      if (!isNode(expr))
        return null
      const column = (node: Ast) => node?.class === 'COLUMN_REF' ? resolve(node.column_names) : null
      // string comparison, IN, LIKE on a station column or the parameter
      const textTest = (target: { occ: Occurrence, column: string }, test: Test): Cond | null => {
        const isStationTable = target.occ.ref!.kind === 'stations'
        const kind: Kind | null = isStationTable
          ? (STATION_COLUMNS.has(target.column) ? 'station' : null)
          : target.column === 'station_id' ? 'station' : target.column === 'parameter' ? 'parameter' : null
        if (!kind)
          return null
        const numeric = NUMBER_COLUMNS.has(target.column)
        if (test.op === 'in' && test.values.some(value => (typeof value === 'number') !== numeric))
          return null
        if (test.op === 'like' && numeric)
          return null
        if ((test.op === 'cmp' || test.op === 'between') && !numeric)
          return null
        return { t: 'leaf', kind, occ: target.occ.id, column: target.column, test, label: labelOf(target.occ, target.column), network: networkKey(target.occ.ref!.provider, target.occ.ref!.network) }
      }
      switch (expr.type) {
        case 'COMPARE_EQUAL':
        case 'COMPARE_NOTEQUAL': {
          const [left, right] = [column(expr.left), column(expr.right)]
          const [target, value] = left ? [left, constant(expr.right)] : right ? [right, constant(expr.left)] : [null, undefined]
          if (!target)
            return expr.type === 'COMPARE_EQUAL' ? yearOf(expr) : null
          if (target.column === 'timestamp' && expr.type === 'COMPARE_EQUAL')
            return windowOf(target, dayOf(left ? expr.right : expr.left), dayOf(left ? expr.right : expr.left))
          return value !== undefined ? textTest(target, { op: 'in', values: [value], negate: expr.type === 'COMPARE_NOTEQUAL' }) : null
        }
        case 'COMPARE_IN':
        case 'COMPARE_NOT_IN': {
          const target = column(expr.children?.[0])
          if (!target)
            return null
          const values = expr.children.slice(1).map(constant)
          if (values.includes(undefined))
            return null
          if (target.column === 'timestamp') {
            if (expr.type === 'COMPARE_NOT_IN')
              return null
            const days = expr.children.slice(1).map(dayOf)
            return days.includes(undefined) ? null : windowOf(target, [...days].sort()[0], [...days].sort().at(-1))
          }
          return textTest(target, { op: 'in', values, negate: expr.type === 'COMPARE_NOT_IN' })
        }
        case 'COMPARE_BETWEEN': {
          const target = column(expr.input)
          if (!target)
            return yearOf(expr)
          if (target.column === 'timestamp')
            return windowOf(target, dayOf(expr.lower), dayOf(expr.upper))
          const [low, high] = [constant(expr.lower), constant(expr.upper)]
          return typeof low === 'number' && typeof high === 'number' ? textTest(target, { op: 'between', low, high }) : null
        }
        case 'COMPARE_LESSTHAN':
        case 'COMPARE_LESSTHANOREQUALTO':
        case 'COMPARE_GREATERTHAN':
        case 'COMPARE_GREATERTHANOREQUALTO': {
          const { cmp, flipped } = COMPARISONS[expr.type]!
          const [left, right] = [column(expr.left), column(expr.right)]
          const target = left ?? right
          if (!target)
            return yearOf(expr)
          const op = left ? cmp : flipped
          const other = left ? expr.right : expr.left
          if (target.column === 'timestamp') {
            const day = dayOf(other)
            return op.startsWith('>') ? windowOf(target, day, null) : windowOf(target, null, day)
          }
          const value = constant(other)
          return typeof value === 'number' ? textTest(target, { op: 'cmp', cmp: op, value }) : null
        }
        case 'FUNCTION': {
          const name = expr.function_name
          if ((name === '~~' || name === '~~*' || name === '!~~' || name === '!~~*') && expr.children?.length === 2) {
            const target = column(expr.children[0])
            const pattern = constant(expr.children[1])
            if (target && typeof pattern === 'string')
              return textTest(target, { op: 'like', pattern, ci: name.endsWith('*'), negate: name.startsWith('!') })
          }
          return null
        }
        case 'OPERATOR_NOT': {
          // NOT of a LIKE or an IN, which are leaves with a flag, no more
          const inner = leafOf(expr.children?.[0])
          if (inner?.t === 'leaf' && (inner.test.op === 'in' || inner.test.op === 'like'))
            return { ...inner, test: { ...inner.test, negate: !inner.test.negate } }
          return null
        }
        default:
          return null
      }
    }

    // `year(timestamp)` compared to a whole number: the days that year (or those years) hold
    function yearOf(expr: Ast): Cond | null {
      const year = (node: Ast) => node?.class === 'FUNCTION' && node.function_name === 'year' && node.children?.length === 1 && node.children[0]?.class === 'COLUMN_REF'
        ? resolve(node.children[0].column_names)
        : null
      const asDay = (value: number, end: boolean) => Number.isInteger(value) && value >= 1 && value <= 9999 ? `${String(value).padStart(4, '0')}-${end ? '12-31' : '01-01'}` : undefined
      const num = (node: Ast) => {
        const value = constant(node)
        return typeof value === 'number' ? value : undefined
      }
      if (expr.type === 'COMPARE_BETWEEN') {
        const target = year(expr.input)
        const [low, high] = [num(expr.lower), num(expr.upper)]
        return target?.column === 'timestamp' && low !== undefined && high !== undefined ? windowOf(target, asDay(low, false), asDay(high, true)) : null
      }
      const info = COMPARISONS[expr.type]
      const left = year(expr.left)
      const right = year(expr.right)
      const target = left ?? right
      if (!target || target.column !== 'timestamp')
        return null
      const value = num(left ? expr.right : expr.left)
      if (value === undefined)
        return null
      const op = expr.type === 'COMPARE_EQUAL' ? '=' : info ? (left ? info.cmp : info.flipped) : null
      if (op === '=')
        return windowOf(target, asDay(value, false), asDay(value, true))
      if (op === '>' || op === '>=')
        return windowOf(target, asDay(op === '>' ? value + 1 : value, false), null)
      if (op === '<' || op === '<=')
        return windowOf(target, null, asDay(op === '<' ? value - 1 : value, true))
      return null
    }

    function windowOf(target: { occ: Occurrence, column: string }, lo: string | null | undefined, hi: string | null | undefined): Cond | null {
      if (target.occ.ref!.kind !== 'values' || lo === undefined || hi === undefined)
        return null
      return { t: 'window', kind: 'window', occ: target.occ.id, lo, hi, label: labelOf(target.occ, 'timestamp') }
    }

    function condOf(expr: Ast): Cond | null {
      if (!isNode(expr))
        return null
      if (expr.type === 'CONJUNCTION_AND') {
        // an AND of an OR's branch: what it says of several things is kept whole, for the OR to take the one it sends
        const items = expr.children.map(condOf).filter((item: Cond | null): item is Cond => item !== null)
        if (!items.length)
          return null
        return items.length === 1 ? items[0]! : { t: 'and', kind: items[0]!.kind, occ: items[0]!.occ, items }
      }
      if (expr.type === 'CONJUNCTION_OR') {
        const branches = expr.children.map(condOf)
        // an OR sends nothing unless every branch says something of the one table and the one thing it sends
        if (branches.includes(null))
          return null
        for (const [kind, occ] of aboutOf(branches as Cond[])) {
          const items = (branches as Cond[]).map(branch => restrict(branch, kind, occ))
          if (!items.includes(null))
            return { t: 'or', kind, occ, items: items as Cond[] }
        }
        return null
      }
      return leafOf(expr)
    }

    const stationConds = new Map<number, Cond[]>()
    const parameterConds = new Map<number, Cond[]>()
    const windows = new Map<number, { lo: string | null, hi: string | null }>()
    for (const conj of conjs) {
      const cond = condOf(conj)
      if (!cond) {
        local.push(localOf(conj))
        continue
      }
      const target = occurrences[cond.occ]!
      const text = describe(cond)
      if (cond.kind === 'station') {
        // on every table joined on the station id: the stations the condition leaves are the only ones any of them can have a row of
        const reached = occurrences.filter(other => other.ref?.kind === 'values' && other.group === target.group)
        for (const other of reached)
          stationConds.set(other.id, [...(stationConds.get(other.id) ?? []), cond])
        // a condition on stations that no values table is joined to has nothing to narrow: it filters the list here
        if (!reached.length) {
          local.push({ reason: 'stations', columns: [conditionLabel(cond)] })
          continue
        }
      }
      else if (cond.kind === 'parameter') {
        parameterConds.set(target.id, [...(parameterConds.get(target.id) ?? []), cond])
      }
      else if (cond.t === 'window') {
        const current = windows.get(target.id) ?? { lo: null, hi: null }
        windows.set(target.id, {
          lo: cond.lo && (!current.lo || cond.lo > current.lo) ? cond.lo : current.lo,
          hi: cond.hi && (!current.hi || cond.hi < current.hi) ? cond.hi : current.hi,
        })
      }
      sent.push({ table: target.ref!.name, kind: cond.kind, text })
    }

    for (const occ of occurrences) {
      if (!occ.ref)
        continue
      if (!tables.has(occ.ref.name))
        tables.set(occ.ref.name, occ.ref)
      if (occ.ref.kind === 'values') {
        const window = windows.get(occ.id)
        needs.push({ ref: occ.ref, stations: stationConds.get(occ.id) ?? [], parameters: parameterConds.get(occ.id) ?? [], lo: window?.lo ?? null, hi: window?.hi ?? null })
      }
    }
  }

  // every select of the query is its own scope (a subquery, a CTE, a side of a UNION)
  for (const node of walk(ast)) {
    if (node.type === 'SELECT_NODE')
      analyseNode(node)
  }
  // a reference outside any FROM chain that this reads (inside a PIVOT, say) has no conditions, so it is read for no station
  for (const node of walk(ast)) {
    if (node.type === 'BASE_TABLE' && !handled.has(node)) {
      const ref = refOf(node)
      if (ref?.kind === 'values')
        needs.push({ ref, stations: [], parameters: [], lo: null, hi: null })
    }
  }

  // the networks whose station list is read: where a condition needs it, and where the query reads the `stations` table
  const needsList = new Set<string>()
  for (const need of needs) {
    if (need.stations.some(requiresList))
      needsList.add(networkKey(need.ref.provider, need.ref.network))
  }
  for (const ref of tables.values()) {
    if (ref.kind === 'stations')
      needsList.add(networkKey(ref.provider, ref.network))
  }
  // each as the lists of the datasets the query reads of it, or of its default where it reads stations alone
  const stationDatasets: Record<string, string[]> = {}
  for (const key of needsList) {
    const read = [...tables.values()].filter(ref => ref.kind === 'values' && networkKey(ref.provider, ref.network) === key).map(ref => ref.dataset!)
    const fallback = defaultDataset(catalog[key]?.datasets ?? [])
    stationDatasets[key] = read.length ? read : fallback ? [fallback.key] : []
  }
  return { tables: [...tables.values()], needs, sent, local, stationDatasets, needsList: [...needsList] }
}

/** The kinds of thing and the tables the leaves of the conditions are about, in the order they are met, a window being none of them */
function aboutOf(conds: readonly Cond[]): [Kind, number][] {
  const found: [Kind, number][] = []
  const visit = (cond: Cond) => {
    if (cond.t === 'window')
      return
    if (cond.t === 'leaf') {
      if (!found.some(([kind, occ]) => kind === cond.kind && occ === cond.occ))
        found.push([cond.kind, cond.occ])
      return
    }
    cond.items.forEach(visit)
  }
  conds.forEach(visit)
  return found
}

/**
 * What a condition says of one kind of thing of one table, or null where it says nothing of it. Inside an AND the parts that are
 * about another thing are dropped, which only widens what it lets through (the whole condition still runs in the browser); inside an
 * OR every branch must say something, or the OR says nothing.
 */
function restrict(cond: Cond, kind: Kind, occ: number): Cond | null {
  if (cond.t === 'window')
    return null
  if (cond.t === 'leaf')
    return cond.kind === kind && cond.occ === occ ? cond : null
  const items = cond.items.map(item => restrict(item, kind, occ))
  if (cond.t === 'or')
    return items.includes(null) ? null : { ...cond, kind, occ, items: items as Cond[] }
  const kept = items.filter((item): item is Cond => item !== null)
  if (!kept.length)
    return null
  return kept.length === 1 ? kept[0]! : { t: 'and', kind, occ, items: kept }
}

function localOf(expr: Ast): LocalCondition {
  const columns = new Set<string>()
  let reason: LocalCondition['reason'] = expr.type === 'CONJUNCTION_OR' ? 'or' : 'computed'
  for (const node of walk(expr)) {
    if (node.class === 'COLUMN_REF')
      columns.add(node.column_names.join('.'))
    if (node.class === 'SUBQUERY')
      reason = 'subquery'
  }
  return { reason, columns: [...columns] }
}

/** Whether a station condition needs the network's station list: all but one that only names ids */
function requiresList(cond: Cond): boolean {
  if (cond.t === 'window')
    return false
  if (cond.t === 'leaf')
    return !(cond.column === 'station_id' && cond.test.op === 'in' && !cond.test.negate)
  return cond.items.some(requiresList)
}

/** The column a condition is on, as the query writes it (`s.name`); of a group, the first it names */
function conditionLabel(cond: Cond): string {
  return cond.t === 'and' || cond.t === 'or' ? conditionLabel(cond.items[0]!) : cond.label
}

function describe(cond: Cond): string {
  if (cond.t === 'window')
    return `${cond.label} ${cond.lo ?? '…'} … ${cond.hi ?? '…'}`
  if (cond.t === 'and' || cond.t === 'or')
    return cond.items.map(item => cond.t === 'or' && item.t !== 'leaf' ? `(${describe(item)})` : describe(item)).join(cond.t === 'and' ? ' AND ' : ' OR ')
  const { test, label } = cond
  const quote = (value: string | number) => typeof value === 'string' ? `'${value.replace(/'/g, '\'\'')}'` : String(value)
  switch (test.op) {
    case 'in':
      return test.values.length === 1
        ? `${label} ${test.negate ? '<>' : '='} ${quote(test.values[0]!)}`
        : `${label} ${test.negate ? 'NOT IN' : 'IN'} (${test.values.map(quote).join(', ')})`
    case 'like':
      return `${label} ${test.negate ? 'NOT ' : ''}${test.ci ? 'ILIKE' : 'LIKE'} ${quote(test.pattern)}`
    case 'cmp':
      return `${label} ${test.cmp} ${test.value}`
    case 'between':
      return `${label} BETWEEN ${test.low} AND ${test.high}`
  }
}

// -- from the analysis to requests ----------------------------------------------------------------------------------------

/** A row of a station list as far as the conditions and the estimate read it */
export interface ListedStation {
  station_id: string
  name?: string | null
  region?: string | null
  wmo_id?: string | null
  wigos_id?: string | null
  icao_id?: string | null
  latitude?: number | null
  longitude?: number | null
  elevation?: number | null
  start_timestamp?: string | null
  end_timestamp?: string | null
}

/** The station lists in hand, by network (`provider.network`): the union of the lists of the datasets the query reads */
export type StationLists = Record<string, readonly ListedStation[]>

/** A SQL LIKE pattern as a regular expression, matching the whole text: `%` any text, `_` any one character */
export function likeRegExp(pattern: string, ci: boolean): RegExp {
  const source = [...pattern].map(char => char === '%' ? '[\\s\\S]*' : char === '_' ? '[\\s\\S]' : char.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('')
  return new RegExp(`^${source}$`, ci ? 'iu' : 'u')
}

function testOf(test: Test): (value: string | number | null | undefined) => boolean {
  switch (test.op) {
    case 'in':
      // an unknown value (SQL's NULL) satisfies neither a comparison nor its negation
      return value => value !== null && value !== undefined && test.values.includes(value) !== test.negate
    case 'like': {
      const pattern = likeRegExp(test.pattern, test.ci)
      return value => typeof value === 'string' && pattern.test(value) !== test.negate
    }
    case 'cmp':
      return value => typeof value === 'number' && (test.cmp === '<' ? value < test.value : test.cmp === '<=' ? value <= test.value : test.cmp === '>' ? value > test.value : value >= test.value)
    case 'between':
      return value => typeof value === 'number' && value >= test.low && value <= test.high
  }
}

/** A row a condition is tried on: what it stands for (a station's id, a parameter's name) and the value of the column */
interface Candidate {
  id: string
  value: string | number | null
}

/** The set a condition leaves: the leaf's own rows, the intersection of an AND and the union of an OR */
function setOf(cond: Cond, candidates: (leaf: Leaf) => Candidate[] | null): Set<string> {
  if (cond.t === 'window')
    throw new Error('a window is no set')
  if (cond.t === 'leaf') {
    // ids that are named need no list
    if (cond.kind === 'station' && cond.column === 'station_id' && cond.test.op === 'in' && !cond.test.negate)
      return new Set(cond.test.values.map(String))
    const test = testOf(cond.test)
    return new Set((candidates(cond) ?? []).filter(candidate => test(candidate.value)).map(candidate => candidate.id))
  }
  const sets = cond.items.map(item => setOf(item, candidates))
  return cond.t === 'and'
    ? sets.reduce((all, set) => new Set([...all].filter(value => set.has(value))))
    : new Set(sets.flatMap(set => [...set]))
}

function intersection(sets: Set<string>[]): Set<string> {
  return sets.reduce((all, set) => new Set([...all].filter(value => set.has(value))))
}

/** The REST request of one values table and what it comes to */
export interface ValuesRequest {
  table: TableRef
  /** The query of `GET /api/values` */
  query: Record<string, string | number | boolean>
  stations: string[]
  /** The parameters named; null where the whole dataset is asked for */
  parameters: string[] | null
  parameterCount: number
  /** The window in whole days, null where the network wants none and none was given */
  window: { start: string, end: string } | null
  /** An upper bound of the rows, null where nothing can be said */
  rows: number | null
  /** Stations whose record is not known and so were counted over the window alone */
  unknownRecords: number
}

export interface Resolved {
  requests: ValuesRequest[]
  warnings: { code: 'unknown-parameter' | 'window-until-today', params: Record<string, string | number> }[]
}

export interface ResolveOptions {
  limits: RowLimits
  now?: number
}

const today = (now: number) => new Date(now).toISOString().slice(0, 10)

/**
 * The requests a query needs, once the station lists its conditions read are in hand. Throws {@link QueryRefused} where a values
 * table has no station or no window, where no station matches, and where a request is over the server's limits (which the server
 * would refuse as well, before it read anything).
 */
export function resolve(analysis: Analysis, catalog: QueryCatalog, lists: StationLists, options: ResolveOptions): Resolved {
  const now = options.now ?? Date.now()
  const warnings: Resolved['warnings'] = []
  const byTable = new Map<string, ValuesNeed[]>()
  for (const need of analysis.needs)
    byTable.set(need.ref.name, [...(byTable.get(need.ref.name) ?? []), need])
  const requests: ValuesRequest[] = []

  const stationCandidates = (leaf: Leaf): Candidate[] => {
    const list = lists[leaf.network]
    if (!list)
      throw new QueryRefused('no-list', { network: leaf.network })
    return list.map(station => ({ id: station.station_id, value: (station as unknown as Record<string, string | number | null | undefined>)[leaf.column] ?? null }))
  }

  for (const [name, group] of byTable) {
    const ref = group[0]!.ref
    const network = catalog[networkKey(ref.provider, ref.network)]!
    const dataset = network.datasets!.find(entry => entry.key === ref.dataset)!

    // the stations of any reference; each must name some
    const stations = new Set<string>()
    for (const need of group) {
      if (!need.stations.length)
        throw new QueryRefused('no-station', { table: name })
      intersection(need.stations.map(cond => setOf(cond, stationCandidates))).forEach(id => stations.add(id))
    }
    if (!stations.size)
      throw new QueryRefused('no-stations-match', { table: name })

    // the window: the hull of the references'
    const window = windowOfGroup(group, network.kind !== 'forecast', name, now, warnings)

    // the parameters: a reference that names none wants the whole dataset
    const known = dataset.parameters.map(parameter => parameter.name)
    const candidates = (): Candidate[] => known.map(parameter => ({ id: parameter, value: parameter }))
    let parameters: string[] | null = null
    if (group.every(need => need.parameters.length)) {
      const wanted = new Set<string>()
      for (const need of group)
        intersection(need.parameters.map(cond => setOf(cond, candidates))).forEach(parameter => wanted.add(parameter))
      const named = [...new Set(group.flatMap(need => need.parameters.flatMap(literalValues)))]
      const unknown = named.filter(value => !known.includes(value))
      if (!wanted.size) {
        throw new QueryRefused('unknown-parameter', {
          table: name,
          names: unknown.join(', ') || group.flatMap(need => need.parameters.map(describe)).join(', '),
          suggestions: unknown.flatMap(value => nearest(value, known)).slice(0, 3).join(', '),
        })
      }
      for (const value of unknown)
        warnings.push({ code: 'unknown-parameter', params: { table: name, name: value, suggestions: nearest(value, known).join(', ') } })
      parameters = known.filter(parameter => wanted.has(parameter))
      if (parameters.length === known.length)
        parameters = null
    }
    const parameterCount = (parameters ?? known).length

    const ids = [...stations].sort()
    if (options.limits.max_stations > 0 && ids.length > options.limits.max_stations)
      throw new QueryRefused('too-many-stations', { table: name, count: ids.length, maximum: options.limits.max_stations })

    const listed = new Map((lists[networkKey(ref.provider, ref.network)] ?? []).map(station => [station.station_id, station]))
    const estimate = estimateRows({
      resolution: dataset.resolution as never,
      records: ids.map(id => listed.get(id) ?? {}),
      parameterCount,
      range: window ? { startDate: window.start, endDate: window.end } : undefined,
      now,
    })
    if (options.limits.max_rows > 0 && estimate.rows !== null && estimate.rows > options.limits.max_rows)
      throw new QueryRefused('too-many-rows', { table: name, rows: aboutRows(estimate.rows), maximum: options.limits.max_rows })

    const query: ValuesRequest['query'] = {
      provider: ref.provider,
      network: ref.network,
      parameters: parameters ? parameters.map(parameter => `${dataset.key}/${parameter}`).join(',') : dataset.key,
      stations: ids.join(','),
      shape: 'long',
      humanize: true,
      convert_units: true,
    }
    if (window)
      query.timestamp = `${window.start}/${window.end}`
    requests.push({
      table: ref,
      query,
      stations: ids,
      parameters,
      parameterCount,
      window,
      rows: estimate.rows,
      unknownRecords: estimate.unknown,
    })
  }
  return { requests, warnings }
}

/**
 * The window of the references to one table: the hull of theirs. A reference with none reads a station's whole record, which is never
 * asked for of a network of observations (some of them would answer it, whether or not they require a date: DWD's sends decades) and
 * is what a forecast network's answer is, so a forecast with no window asks for none; one with an end and no start is refused, and
 * one with a start and no end runs to today.
 */
function windowOfGroup(group: ValuesNeed[], required: boolean, table: string, now: number, warnings: Resolved['warnings']): { start: string, end: string } | null {
  if (group.some(need => !need.lo && !need.hi)) {
    if (required)
      throw new QueryRefused('no-window', { table })
    return null
  }
  let start = ''
  let end = ''
  for (const need of group) {
    if (!need.lo)
      throw new QueryRefused('window-open-start', { table })
    const last = need.hi ?? today(now)
    if (!need.hi)
      warnings.push({ code: 'window-until-today', params: { table, from: need.lo, to: last } })
    start = !start || need.lo < start ? need.lo : start
    end = !end || last > end ? last : end
  }
  if (start > end)
    throw new QueryRefused('window-empty', { table, from: start, to: end })
  return { start, end }
}

function literalValues(cond: Cond): string[] {
  if (cond.t === 'window')
    return []
  if (cond.t === 'leaf')
    return cond.test.op === 'in' && !cond.test.negate ? cond.test.values.map(String) : []
  return cond.items.flatMap(literalValues)
}
