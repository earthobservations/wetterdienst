import type { QueryCatalog, QueryDataset } from './query-catalog'
import type { ListedStation } from './query-planner'
import { networkKey, quoteIdentifier, STATIONS_COLUMNS, STATIONS_TABLE, VALUES_COLUMNS } from './query-catalog'

// What the editor of the Query page offers at the cursor (GH-4554), as plain data, so that it is tested without an editor:
//
// - after `FROM` and `JOIN`, a table: the providers, then (after `dwd.`) its networks, then (after `dwd.observation.`) `stations` and
//   the datasets of the network, with the name quoted where it needs it (`"daily/climate_summary"`);
// - after `alias.` the columns of that alias's table, and anywhere else the columns of the tables of the query;
// - after `parameter =`, `parameter IN (` and `parameter LIKE`, inside a string, the parameters of the datasets the query reads, each
//   with its unit and the glossary's words about it;
// - after `name =`, `name IN (` and the like, inside a string, the names of the stations of the networks the query reads (and, for
//   `station_id`, their ids with the names).
//
// The words of SQL (keywords, functions) are the editor's own. The text is as far as it has been typed, so it is read with regular
// expressions, never parsed.

export type SuggestionKind = 'provider' | 'network' | 'table' | 'column' | 'parameter' | 'station'

export interface Suggestion {
  /** What the list shows */
  label: string
  /** What is put in the text for the part that was typed */
  insert: string
  kind: SuggestionKind
  /** A short word on the right: a unit, a type, the id of a station */
  detail?: string
  /** What the entry says in more words */
  info?: string
}

export interface Suggestions {
  /** Where the part that is replaced begins; the cursor is where it ends */
  from: number
  options: Suggestion[]
  /** Whether these are all there is to offer here (a value in a string, a table, a column of an alias), the words of SQL not among them */
  exclusive: boolean
  /** The networks whose datasets or stations would add to these: the editor reads them and asks again */
  needs: { coverage: string[], stations: string[] }
}

export interface CompletionModel {
  catalog: QueryCatalog
  /** The stations of a network in hand (`provider.network`), undefined where they are not read */
  stations: (key: string) => readonly ListedStation[] | undefined
}

interface TableUse {
  network: string
  /** `stations`, or the key of a dataset */
  table: string
  alias: string
}

const PATH = /((?:(?:"(?:[^"]|"")*"|[A-Z_][\w$]*)\.)*)("(?:[^"]|"")*|[A-Z_][\w$]*)?$/i
const SEGMENT = /"(?:[^"]|"")*"|[A-Z_][\w$]*/gi
const unquote = (segment: string) => segment.startsWith('"') ? segment.slice(1, segment.endsWith('"') && segment.length > 1 ? -1 : undefined).replace(/""/g, '"') : segment

/** The tables the text reads, with the alias each goes by: `FROM a.b.c x`, `JOIN a.b.c AS x`, `FROM a.b.c, d.e.f` */
export function tablesIn(text: string): TableUse[] {
  const uses: TableUse[] = []
  const reference = /\b(?:FROM|JOIN|,)\s*((?:(?:"(?:[^"]|"")*"|[A-Z_][\w$]*)\.){2}(?:"(?:[^"]|"")*"|[A-Z_][\w$]*))(?:\s+(?:AS\s+)?(?!(?:WHERE|JOIN|LEFT|RIGHT|INNER|FULL|CROSS|ON|USING|GROUP|ORDER|LIMIT|HAVING|UNION|QUALIFY|WINDOW)\b)([A-Z_][\w$]*))?/gi
  for (const match of text.matchAll(reference)) {
    const parts = [...match[1]!.matchAll(SEGMENT)].map(part => unquote(part[0]))
    if (parts.length !== 3)
      continue
    uses.push({ network: networkKey(parts[0]!, parts[1]!), table: parts[2]!.toLowerCase(), alias: (match[2] ?? parts[2]!).toLowerCase() })
  }
  return uses
}

/** The datasets of the values tables the text reads */
function datasetsRead(uses: readonly TableUse[], catalog: QueryCatalog): QueryDataset[] {
  return uses.flatMap(use => catalog[use.network]?.datasets?.filter(dataset => dataset.key.toLowerCase() === use.table) ?? [])
}

const KEYWORD_BEFORE = /\b(?:FROM|JOIN)\s+$/i

/** Suggestions at `cursor` of `text`, or null where there is nothing of the page's to offer */
export function suggest(text: string, cursor: number, model: CompletionModel): Suggestions | null {
  const before = text.slice(0, cursor)
  const uses = tablesIn(text)
  const needs: Suggestions['needs'] = { coverage: [], stations: [] }

  // the value of a condition, inside a string: `parameter = 'temp`, `name IN ('Ham', 'Pots`
  const inString = /(?:\b(?:[A-Z_]\w*\.)?(parameter|name|station_id|region)\s*(?:=|<>|!=|(?:NOT\s+)?(?:LIKE|ILIKE))\s*|\b(?:[A-Z_]\w*\.)?(parameter|name|station_id|region)\s+(?:NOT\s+)?IN\s*\((?:[^)]*,)?\s*)'((?:[^']|'')*)$/i.exec(before)
  if (inString) {
    const column = (inString[1] ?? inString[2])!.toLowerCase()
    const typed = inString[3]!
    const from = cursor - typed.length
    if (column === 'parameter') {
      const read = datasetsRead(uses, model.catalog)
      for (const use of uses) {
        if (model.catalog[use.network]?.datasets === null)
          needs.coverage.push(use.network)
      }
      const seen = new Set<string>()
      const options: Suggestion[] = []
      for (const dataset of read) {
        for (const parameter of dataset.parameters) {
          if (seen.has(parameter.name))
            continue
          seen.add(parameter.name)
          options.push({ label: parameter.name, insert: parameter.name, kind: 'parameter', detail: parameter.unit || undefined, info: parameter.description || undefined })
        }
      }
      return { from, options, needs, exclusive: true }
    }
    const networks = [...new Set(uses.map(use => use.network))]
    const options: Suggestion[] = []
    for (const key of networks) {
      const list = model.stations(key)
      if (!list) {
        needs.stations.push(key)
        continue
      }
      for (const station of list) {
        if (column === 'station_id') {
          options.push({ label: station.station_id, insert: station.station_id, kind: 'station', detail: station.name ?? undefined })
        }
        else {
          const value = column === 'region' ? station.region : station.name
          if (value)
            options.push({ label: value, insert: value.replace(/'/g, '\'\''), kind: 'station', detail: station.station_id })
        }
      }
    }
    // a region is the same for many stations
    const unique = column === 'region' ? [...new Map(options.map(option => [option.label, option])).values()] : options
    return { from, options: unique, needs, exclusive: true }
  }

  // a name: tables after FROM and JOIN, the columns of an alias after `alias.`, the columns of the query's tables elsewhere
  const path = PATH.exec(before)
  const partial = path?.[2] ?? ''
  const typedFrom = cursor - partial.length
  const done = [...(path?.[1] ?? '').matchAll(SEGMENT)].map(part => unquote(part[0]))
  const inTablePosition = KEYWORD_BEFORE.test(before.slice(0, typedFrom - (path?.[1]?.length ?? 0)))
  // no quote is left open before the cursor in a position that is not a name: a string holds no suggestion of this
  if ((before.match(/'/g)?.length ?? 0) % 2 === 1)
    return null

  const providers = [...new Set(Object.values(model.catalog).map(network => network.provider))]
  if (inTablePosition) {
    if (done.length > 2)
      return null
    if (done.length === 0) {
      return {
        from: typedFrom,
        needs,
        exclusive: true,
        options: providers.map(provider => ({ label: provider, insert: provider, kind: 'provider' as const, detail: `${Object.values(model.catalog).filter(network => network.provider === provider).length}` })),
      }
    }
    if (done.length === 1) {
      return {
        from: typedFrom,
        needs,
        exclusive: true,
        options: Object.values(model.catalog)
          .filter(network => network.provider === done[0]!.toLowerCase())
          .map(network => ({ label: network.network, insert: network.network, kind: 'network' as const, detail: network.kind, info: network.usable ? undefined : 'needs credentials' })),
      }
    }
    const network = model.catalog[networkKey(done[0]!, done[1]!)]
    if (!network)
      return null
    if (network.datasets === null)
      needs.coverage.push(networkKey(network.provider, network.network))
    const tables: Suggestion[] = [{ label: STATIONS_TABLE, insert: STATIONS_TABLE, kind: 'table', detail: 'stations' }]
    for (const dataset of network.datasets ?? []) {
      tables.push({ label: dataset.key, insert: quoteIdentifier(dataset.key), kind: 'table', detail: `${dataset.parameters.length}`, info: dataset.description || undefined })
    }
    // the quote the reader has typed is part of what is replaced
    return { from: typedFrom, options: tables, needs, exclusive: true }
  }

  // `alias.` : the columns of the alias's table
  if (done.length === 1) {
    const use = uses.find(entry => entry.alias === done[0]!.toLowerCase())
    return use ? { from: typedFrom, options: columnsOf(use), needs, exclusive: true } : null
  }
  if (done.length > 1)
    return null

  // elsewhere: the columns of the tables the query reads, once
  const seen = new Set<string>()
  const options: Suggestion[] = []
  for (const use of uses) {
    for (const option of columnsOf(use)) {
      if (!seen.has(option.label)) {
        seen.add(option.label)
        options.push(option)
      }
    }
  }
  return { from: typedFrom, options, needs, exclusive: false }
}

function columnsOf(use: TableUse): Suggestion[] {
  const columns = use.table === STATIONS_TABLE ? STATIONS_COLUMNS : VALUES_COLUMNS
  return columns.map(column => ({ label: column.name, insert: column.name, kind: 'column' as const, detail: column.type, info: column.note }))
}
