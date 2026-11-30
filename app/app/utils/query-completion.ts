import type { QueryCatalog, QueryDataset, TableShape } from './query-catalog'
import type { ListedStation } from './query-planner'
import { LONG_PART, NAME_ROOT, networkKey, STATIONS_COLUMNS, STATIONS_TABLE, VALUES_COLUMNS, WIDE_KEY_COLUMNS } from './query-catalog'

// What the editor of the Query page offers at the cursor (GH-4554), as plain data, so that it is tested without an editor:
//
// - after `FROM` and `JOIN`, a table: `wetterdienst`, then after `wetterdienst.` the providers, after `wetterdienst.dwd.` its networks,
//   after `wetterdienst.dwd.observation.` `stations` and the resolutions of the network, then the datasets of a resolution, and `long`
//   after a dataset;
// - after `alias.` the columns of that alias's table (of a wide table the parameters of its dataset, with their unit and the glossary's
//   words), and anywhere else the columns of the tables of the query;
// - after `parameter =`, `parameter IN (` and `parameter LIKE`, inside a string, the parameters of the datasets the query reads, each
//   with its unit and the glossary's words about it;
// - after `name =`, `name IN (` and the like, inside a string, the names of the stations of the networks the query reads (and, for
//   `station_id`, their ids with the names).
//
// The words of SQL (keywords, functions) are the editor's own. The text is as far as it has been typed, so it is read with regular
// expressions, never parsed.

export type SuggestionKind = 'provider' | 'network' | 'resolution' | 'table' | 'column' | 'parameter' | 'station'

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
  shape: TableShape | 'stations'
  /** What the query calls the table in a column's qualifier: its alias, else `stations`; none for a dataset table, which has only its whole name */
  alias: string
  /** The parts of the name as it is written, lower case: `wetterdienst`, `dwd`, `observation`, `daily`, `climate_summary` */
  parts: string[]
}

const PART = '"(?:[^"]|"")*"|\\w[\\w$]*'
const PATH = new RegExp(`((?:(?:${PART})\\.)*)("(?:[^"]|"")*|\\w[\\w$]*)?$`)
const SEGMENT = new RegExp(PART, 'g')
const unquote = (segment: string) => segment.startsWith('"') ? segment.slice(1, segment.endsWith('"') && segment.length > 1 ? -1 : undefined).replace(/""/g, '"') : segment

/** The tables the text reads, with the alias each goes by: `FROM wetterdienst.a.b.stations x`, `JOIN wetterdienst.a.b.c.d AS x`, `FROM …, …` */
export function tablesIn(text: string): TableUse[] {
  const uses: TableUse[] = []
  const reference = new RegExp(`\\b(?:FROM|JOIN|,)\\s*((?:"${NAME_ROOT}"|${NAME_ROOT})(?:\\s*\\.\\s*(?:${PART})){2,5})(?:\\s+(?:AS\\s+)?(?!(?:WHERE|JOIN|LEFT|RIGHT|INNER|FULL|CROSS|NATURAL|ON|USING|GROUP|ORDER|LIMIT|HAVING|UNION|QUALIFY|WINDOW)\\b)([A-Z_][\\w$]*))?`, 'gi')
  for (const match of text.matchAll(reference)) {
    const parts = [...match[1]!.matchAll(SEGMENT)].map(part => unquote(part[0]).toLowerCase())
    const [, provider, network, third, fourth, fifth] = parts
    if (!provider || !network)
      continue
    const alias = match[2]?.toLowerCase()
    if (third === STATIONS_TABLE && parts.length === 4)
      uses.push({ network: networkKey(provider, network), table: STATIONS_TABLE, shape: 'stations', alias: alias ?? STATIONS_TABLE, parts })
    else if (third && fourth && (parts.length === 5 || (parts.length === 6 && fifth === LONG_PART)))
      uses.push({ network: networkKey(provider, network), table: `${third}/${fourth}`, shape: fifth === LONG_PART ? 'long' : 'wide', alias: alias ?? '', parts })
  }
  return uses
}

/** The datasets of the long tables the text reads, which have a `parameter` column (a wide table has a column for each parameter instead) */
function datasetsRead(uses: readonly TableUse[], catalog: QueryCatalog): QueryDataset[] {
  return uses.filter(use => use.shape === 'long').flatMap(use => catalog[use.network]?.datasets?.filter(dataset => dataset.key.toLowerCase() === use.table) ?? [])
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
    const [root, provider, network, resolution, dataset] = done.map(part => part.toLowerCase())
    const all = { from: typedFrom, needs, exclusive: true }
    if (done.length === 0)
      return { ...all, options: [{ label: NAME_ROOT, insert: NAME_ROOT, kind: 'table', detail: 'tables' }] }
    if (root !== NAME_ROOT || done.length > 5)
      return null
    if (done.length === 1)
      return { ...all, options: providers.map(name => ({ label: name, insert: name, kind: 'provider' as const, detail: `${Object.values(model.catalog).filter(entry => entry.provider === name).length}` })) }
    if (done.length === 2) {
      return {
        ...all,
        options: Object.values(model.catalog)
          .filter(entry => entry.provider === provider)
          .map(entry => ({ label: entry.network, insert: entry.network, kind: 'network' as const, detail: entry.kind, info: entry.usable ? undefined : 'needs credentials' })),
      }
    }
    const entry = model.catalog[networkKey(provider!, network!)]
    if (!entry)
      return null
    if (entry.datasets === null)
      needs.coverage.push(networkKey(entry.provider, entry.network))
    const datasets = entry.datasets ?? []
    if (done.length === 3) {
      // `stations`, then each resolution of the network once, with how many datasets it has
      const resolutions = [...new Set(datasets.map(item => item.resolution))]
      return {
        ...all,
        options: [
          { label: STATIONS_TABLE, insert: STATIONS_TABLE, kind: 'table', detail: 'stations' },
          ...resolutions.map(name => ({ label: name, insert: name, kind: 'resolution' as const, detail: `${datasets.filter(item => item.resolution === name).length}` })),
        ],
      }
    }
    if (resolution === STATIONS_TABLE)
      return null
    if (done.length === 4) {
      return {
        ...all,
        options: datasets.filter(item => item.resolution === resolution).map(item => ({ label: item.dataset, insert: item.dataset, kind: 'table' as const, detail: `${item.parameters.length}`, info: item.description || undefined })),
      }
    }
    // a dataset's table is wide; its long form is asked for by `long`
    return datasets.some(item => item.resolution === resolution && item.dataset === dataset)
      ? { ...all, options: [{ label: LONG_PART, insert: LONG_PART, kind: 'table', detail: 'rows', info: 'one row for each value, with the quality flags' }] }
      : null
  }

  // `alias.` : the columns of the alias's table; and after the whole name of a table the columns of that table
  if (done.length === 1) {
    const use = uses.find(entry => entry.alias === done[0]!.toLowerCase())
    return use ? { from: typedFrom, options: columnsOf(use, model.catalog, needs), needs, exclusive: true } : null
  }
  if (done.length > 1) {
    const use = uses.find(entry => entry.parts.length === done.length && entry.parts.every((part, index) => part === done[index]!.toLowerCase()))
    return use ? { from: typedFrom, options: columnsOf(use, model.catalog, needs), needs, exclusive: true } : null
  }

  // elsewhere: the columns of the tables the query reads, once
  const seen = new Set<string>()
  const options: Suggestion[] = []
  for (const use of uses) {
    for (const option of columnsOf(use, model.catalog, needs)) {
      if (!seen.has(option.label)) {
        seen.add(option.label)
        options.push(option)
      }
    }
  }
  return { from: typedFrom, options, needs, exclusive: false }
}

/** The columns of a table the query reads: the stations', a long table's, or a wide table's, with the parameters of its dataset (their unit and the glossary's words) */
function columnsOf(use: TableUse, catalog: QueryCatalog, needs: Suggestions['needs']): Suggestion[] {
  const plain = (columns: typeof STATIONS_COLUMNS) => columns.map(column => ({ label: column.name, insert: column.name, kind: 'column' as const, detail: column.type, info: column.note }))
  if (use.shape === 'stations')
    return plain(STATIONS_COLUMNS)
  if (use.shape === 'long')
    return plain(VALUES_COLUMNS)
  const network = catalog[use.network]
  if (network?.datasets === null)
    needs.coverage.push(use.network)
  const dataset = network?.datasets?.find(entry => entry.key.toLowerCase() === use.table)
  return [
    ...plain(WIDE_KEY_COLUMNS),
    ...(dataset?.parameters ?? []).map(parameter => ({ label: parameter.name, insert: parameter.name, kind: 'parameter' as const, detail: parameter.unit || undefined, info: parameter.description || undefined })),
  ]
}
