import type { QueryCatalog, TableShape } from './query-catalog'
import type { SqlToken } from './query-sql'
import { engineTable, LONG_PART, NAME_ROOT, nearest, networkKey, STATIONS_TABLE, writtenName } from './query-catalog'
import { QueryRefused } from './query-planner'
import { tokenizeSql } from './query-sql'

// The names of the page's tables (GH-4554): `wetterdienst.dwd.observation.daily.climate_summary`. DuckDB cannot hold a name of five
// parts, so the page reads them out of the text, as far as the lexer does (not in a string, a comment or a quoted name, a part may be
// quoted, and one may begin with a digit: `10_minutes`), and writes the three parts DuckDB holds the table under in their place
// (`"dwd"."observation"."daily/climate_summary"`) before the query is checked and run. What DuckDB says about the query is turned back
// into the names the query wrote (`unmapNames`).
//
// A name is `wetterdienst` and then a provider and a network the catalogue has, and then `stations`, or a resolution and a dataset the
// network's coverage has, and for a dataset's long table `long`. What follows (`.temperature_air_mean_2m`) is a column of the table
// and is left as written. A name that is none of these is refused, with the names that are closest to it, before anything is asked of
// a server.

/** A table a query named: what the page holds it under, and what the query called it */
export interface NamedTable {
  provider: string
  network: string
  kind: 'stations' | 'values'
  /** `daily/climate_summary` of a values table */
  dataset?: string
  shape?: TableShape
  /** The table in the schema of its network, as DuckDB holds it (`daily/climate_summary`, `daily/climate_summary/long`, `stations`) */
  table: string
  /** The name as the page writes it */
  written: string
}

/** Where the name a query wrote was, and what stands in its place */
interface Replacement {
  start: number
  end: number
  text: string
  table: NamedTable
}

export interface Rewritten {
  sql: string
  /** The tables the query names, once each, in the order of the text */
  tables: NamedTable[]
  replacements: Replacement[]
  /** The query as it was written */
  original: string
}

/** A `wetterdienst.a.b.c` of the text: the tokens of the name and the lower-case parts after the first word */
interface Chain {
  tokens: SqlToken[]
  parts: string[]
}

const isName = (token: SqlToken | undefined) => token?.kind === 'word' || token?.kind === 'ident'
const isDot = (token: SqlToken | undefined) => token?.kind === 'punct' && token.text === '.'

/** The dotted names that begin with the first word, as the lexer cuts them (the name of a column or a table after a `.` is not one) */
export function chainsOf(tokens: readonly SqlToken[]): Chain[] {
  const chains: Chain[] = []
  for (let i = 0; i < tokens.length; i++) {
    const token = tokens[i]!
    if (!isName(token) || token.text.toLowerCase() !== NAME_ROOT || isDot(tokens[i - 1]))
      continue
    const own = [token]
    let at = i + 1
    while (isDot(tokens[at]) && isName(tokens[at + 1])) {
      own.push(tokens[at + 1]!)
      at += 2
    }
    // the first word on its own is no name (a column may be called so); `wetterdienst.` with nothing after is one, refused for it
    if (own.length === 1) {
      if (!isDot(tokens[at]))
        continue
      own.push({ kind: 'word', text: '', upper: '', start: tokens[at]!.end, end: tokens[at]!.end })
    }
    chains.push({ tokens: own, parts: own.slice(1).map(part => part.text.toLowerCase()) })
    i = at - 1
  }
  return chains
}

/** The statements DuckDB takes as a query in brackets, which this page does not read: a table named in them would be read from rows no condition narrowed */
const OTHER_QUERIES = new Set(['TABLE', 'SUMMARIZE', 'DESCRIBE', 'PIVOT', 'UNPIVOT'])
const AFTER_QUERY_WORD = new Set(['AS', 'FROM', 'WHERE', 'AND', 'OR', 'IS', 'IN', 'NOT', 'LIKE', 'ILIKE', 'BETWEEN', 'ASC', 'DESC', 'END', 'THEN', 'ELSE', 'WHEN'])
const SET_OPERATION_WORDS = new Set(['UNION', 'INTERSECT', 'EXCEPT', 'ALL'])

/**
 * Throws {@link QueryRefused} for `(TABLE t)`, `(SUMMARIZE t)`, `(DESCRIBE t)`, `(PIVOT t …)` and `(UNPIVOT t …)` as a query in brackets, and
 * for `UNION TABLE t`: DuckDB reads the table in them, and the page's reader makes no scope of them, so a request would never be planned
 * for it and the name would be read from the rows another reference of the table fetched. The way to write it is a SELECT.
 */
export function refuseQueryStatements(sql: string, tokens: readonly SqlToken[] = tokenizeSql(sql)): void {
  for (let i = 0; i < tokens.length; i++) {
    const token = tokens[i]!
    const next = tokens[i + 1]
    if (token.kind !== 'word' || !OTHER_QUERIES.has(token.upper) || !isName(next) || (next!.kind === 'word' && AFTER_QUERY_WORD.has(next!.upper)))
      continue
    const before = tokens[i - 1]
    const opens = before?.kind === 'punct' && before.text === '('
    const afterSetOperation = token.upper === 'TABLE' && before?.kind === 'word' && SET_OPERATION_WORDS.has(before.upper)
    if (!opens && !afterSetOperation)
      continue
    let last = next!
    let at = i + 2
    while (isDot(tokens[at]) && isName(tokens[at + 1])) {
      last = tokens[at + 1]!
      at += 2
    }
    throw new QueryRefused('query-statement', { statement: token.upper, name: sql.slice(next!.start, last.end).slice(0, 120) })
  }
}

/** The networks the query names (`provider.network`) whose coverage the page needs to read the rest of the names: those the catalogue has */
export function networksOf(sql: string, catalog: QueryCatalog): string[] {
  const keys = new Set<string>()
  for (const chain of chainsOf(tokenizeSql(sql))) {
    const [provider, network] = chain.parts
    if (provider && network && catalog[networkKey(provider, network)])
      keys.add(networkKey(provider, network))
  }
  return [...keys]
}

/** The table a chain names and how many of its tokens (the first word included) the name takes */
function resolveChain(chain: Chain, catalog: QueryCatalog): { table: NamedTable, consumed: number } {
  const [provider, network, ...rest] = chain.parts
  const providers = [...new Set(Object.values(catalog).map(entry => entry.provider))]
  if (!provider || !providers.includes(provider))
    throw new QueryRefused('unknown-provider', { name: provider ?? '', suggestions: nearest(provider ?? '', providers).join(', '), providers: providers.join(', ') })
  const networks = Object.values(catalog).filter(entry => entry.provider === provider).map(entry => entry.network)
  const entry = network ? catalog[networkKey(provider, network)] : undefined
  if (!network || !entry)
    throw new QueryRefused('unknown-network', { provider, name: network ?? '', suggestions: nearest(network ?? '', networks).join(', '), networks: networks.join(', ') })
  if (!entry.usable)
    throw new QueryRefused('needs-credentials', { provider: entry.provider, network: entry.network })
  const here = `${entry.provider}.${entry.network}`
  if (rest[0] === STATIONS_TABLE) {
    return {
      consumed: 4,
      table: { provider: entry.provider, network: entry.network, kind: 'stations', table: STATIONS_TABLE, written: writtenName(entry.provider, entry.network, {}) },
    }
  }
  const datasets = entry.datasets ?? []
  const dataset = rest.length >= 2 ? datasets.find(candidate => candidate.key.toLowerCase() === `${rest[0]}/${rest[1]}`) : undefined
  if (!dataset) {
    const wanted = rest.slice(0, 2).join('.')
    const known = [STATIONS_TABLE, ...datasets.map(candidate => candidate.key.replace('/', '.'))]
    throw new QueryRefused('unknown-table', {
      name: [NAME_ROOT, provider, network, ...rest.slice(0, 2)].join('.'),
      suggestions: nearest(wanted, known).map(name => writtenName(entry.provider, entry.network, name === STATIONS_TABLE ? {} : { dataset: name.replace('.', '/') })).join(', '),
      network: here,
    })
  }
  const shape: TableShape = rest[2] === LONG_PART ? 'long' : 'wide'
  return {
    consumed: shape === 'long' ? 6 : 5,
    table: {
      provider: entry.provider,
      network: entry.network,
      kind: 'values',
      dataset: dataset.key,
      shape,
      table: engineTable(dataset.key, shape),
      written: writtenName(entry.provider, entry.network, { dataset: dataset.key, shape }),
    },
  }
}

/**
 * The query with every name of a page's table written as the three parts DuckDB holds it under. Throws {@link QueryRefused} for a
 * name that names none. The coverage of the networks the query names (`networksOf`) must have been read.
 */
export function rewriteNames(sql: string, catalog: QueryCatalog): Rewritten {
  const replacements: Replacement[] = []
  const tables = new Map<string, NamedTable>()
  const tokens = tokenizeSql(sql)
  refuseQueryStatements(sql, tokens)
  for (const chain of chainsOf(tokens)) {
    const { table, consumed } = resolveChain(chain, catalog)
    const last = chain.tokens[consumed - 1]!
    const quote = (part: string) => `"${part.replace(/"/g, '""')}"`
    replacements.push({ start: chain.tokens[0]!.start, end: last.end, text: [table.provider, table.network, table.table].map(quote).join('.'), table })
    if (!tables.has(table.written))
      tables.set(table.written, table)
  }
  let text = ''
  let from = 0
  for (const replacement of replacements) {
    text += sql.slice(from, replacement.start) + replacement.text
    from = replacement.end
  }
  text += sql.slice(from)
  return { sql: text, tables: [...tables.values()], replacements, original: sql }
}

/**
 * DuckDB's words about a query that was rewritten, in the names the query wrote: the quoted line of the query it shows and where under
 * it the error is, and the names of the tables wherever DuckDB gives them.
 */
export function unmapNames(message: string, rewritten: Rewritten): string {
  if (!rewritten.replacements.length)
    return message
  // the name DuckDB gives a table, the longest first, and what the page calls it
  const forms = new Map<string, string>()
  for (const { table } of rewritten.replacements) {
    const quoted = (part: string) => `"${part.replace(/"/g, '""')}"`
    for (const form of [
      [table.provider, table.network, table.table].map(quoted).join('.'),
      `${table.provider}.${table.network}.${quoted(table.table)}`,
      `${table.provider}.${table.network}.${table.table}`,
      `${table.network}.${quoted(table.table)}`,
      ...(table.table.includes('/') ? [quoted(table.table)] : []),
    ])
      forms.set(form, table.written)
  }
  const ordered = [...forms.entries()].sort((a, b) => b[0].length - a[0].length)
  const swap = (line: string, caret?: number): { line: string, caret?: number } => {
    let out = ''
    let shift = 0
    for (let i = 0; i < line.length;) {
      const hit = ordered.find(([form]) => line.startsWith(form, i))
      if (hit) {
        if (caret !== undefined && i < caret)
          shift += hit[1].length - hit[0].length
        out += hit[1]
        i += hit[0].length
      }
      else {
        out += line[i]
        i++
      }
    }
    return { line: out, caret: caret === undefined ? undefined : caret + shift }
  }
  // `LINE 1: <the query's line>` and a line of spaces and `^` under it: the line is swapped and the caret moved with it
  const lines = message.split('\n')
  for (let i = 0; i < lines.length; i++) {
    const shown = /^(LINE \d+: )(.*)$/.exec(lines[i]!)
    const mark = /^( *)\^\s*$/.exec(lines[i + 1] ?? '')
    if (shown && mark) {
      const caret = mark[1]!.length - shown[1]!.length
      const swapped = swap(shown[2]!, Math.max(0, caret))
      lines[i] = `${shown[1]}${swapped.line}`
      lines[i + 1] = `${' '.repeat(Math.max(0, shown[1]!.length + (swapped.caret ?? 0)))}^`
      i++
    }
    else {
      lines[i] = swap(lines[i]!).line
    }
  }
  return lines.join('\n')
}
