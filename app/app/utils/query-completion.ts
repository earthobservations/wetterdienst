import type { QueryCatalog, QueryDataset, TableShape } from './query-catalog'
import type { ListedStation } from './query-planner'
import { defaultDataset, LONG_PART, NAME_ROOT, networkKey, STATIONS_COLUMNS, STATIONS_TABLE, VALUES_COLUMNS, WIDE_KEY_COLUMNS } from './query-catalog'

// What the editor of the Query page offers at the cursor (GH-4554), as plain data, so that it is tested without an editor:
//
// - after `FROM` and `JOIN`, a table: `wetterdienst`, then after `wetterdienst.` the providers, after `wetterdienst.dwd.` its networks,
//   after `wetterdienst.dwd.observation.` `stations` and the resolutions of the network, then the datasets of a resolution, and `long`
//   after a dataset;
// - after `alias.` the columns of that alias's table (of a wide table the parameters of its dataset, with their unit and the glossary's
//   words), and anywhere else the columns of the tables of the query;
// - after `parameter =`, `parameter IN (` and `parameter LIKE`, inside a string, the parameters of the datasets the query reads, each
//   with its unit and the glossary's words about it;
// - after `name =`, `name IN (` and the like (the column may be in double quotes, `s."icao_id" = '`), inside a string, the names of the stations of the
//   networks the query reads, where a table of the query has that column (a stations table: a values table has `station_id` and no `name`, `region` or id
//   of the WMO, WIGOS or ICAO, GH-4714; `s.name` is the column of the table `s` stands for) (and, for
//   `station_id`, their ids with the names, one for each station; and for `wmo_id`, `wigos_id` and `icao_id` the ids: only a station whose list
//   fills the id has one, and an id that several stations share (of one network or of two) is offered once, with the names of all of them),
//   as the lists of exactly the datasets the query reads of each network (GH-4702): the
//   planner reads the same lists, so the names are those the query can return (as far as the text is read with regular expressions: a table in a comment or a string counts). A network the query reads only through its `stations`
//   table has its default dataset's list, the one the planner takes that table for.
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
  /** A short word on the right: a unit, a type, the id of a station, the names of the stations of an id */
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
  /** What would add to these: the networks whose datasets, and the lists (of the datasets, by key) of a network's stations. The editor reads them and asks again */
  needs: { coverage: string[], stations: StationListNeed[] }
}

export interface StationListNeed {
  network: string
  /** The keys of the datasets whose lists the suggestions need, at least one of which is not in hand (the lists are read once, so asking for the held ones too costs nothing) */
  datasets: string[]
}

export interface CompletionModel {
  catalog: QueryCatalog
  /** The stations of the lists of these datasets of a network (`provider.network`) in hand, undefined where one of the lists is not read: never the stations of other datasets' lists */
  stations: (key: string, datasets: readonly string[]) => readonly ListedStation[] | undefined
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

/**
 * The datasets whose lists are the stations of a network for this query, as the planner reads them (`stationDatasets` of `planQuery`):
 * those of the long and wide tables the query names of it, or, where it names none, the default dataset's, which the `stations` table
 * stands for. Null where the network's datasets are not read yet (asked for in `needs.coverage`).
 */
function listsOf(network: string, uses: readonly TableUse[], catalog: QueryCatalog, needs: Suggestions['needs']): string[] | null {
  const datasets = catalog[network]?.datasets
  if (datasets === null) {
    needs.coverage.push(network)
    return null
  }
  if (!datasets)
    return []
  const named = uses.filter(use => use.network === network && use.shape !== 'stations')
  if (!named.length)
    return defaultDataset(datasets) ? [defaultDataset(datasets)!.key] : []
  // a table that names no dataset of the network (a mistyped name) is read for nothing
  return datasets.filter(dataset => named.some(use => use.table === dataset.key.toLowerCase())).map(dataset => dataset.key)
}

const ID_COLUMNS = ['wmo_id', 'wigos_id', 'icao_id'] as const
const isIdColumn = (column: string): column is typeof ID_COLUMNS[number] => (ID_COLUMNS as readonly string[]).includes(column)

/** The entries of one id as one, its detail the distinct names of the stations that carry it */
function onePerId(options: readonly Suggestion[]): Suggestion[] {
  const byId = new Map<string, { option: Suggestion, names: string[] }>()
  for (const option of options) {
    const held = byId.get(option.label)
    if (!held)
      byId.set(option.label, { option, names: option.detail ? [option.detail] : [] })
    else if (option.detail && !held.names.includes(option.detail))
      held.names.push(option.detail)
  }
  return [...byId.values()].map(({ option, names }) => ({ ...option, detail: names.join(' / ') || undefined }))
}

/** The columns whose values the editor offers inside a string */
const VALUE_COLUMNS = 'parameter|name|station_id|region|wmo_id|wigos_id|icao_id'
/**
 * `parameter = '`, `s.name LIKE '`, `"icao_id" <> '`, `name IN ('Ham', '`: the qualifier (group 1 or 2, an alias), the column (3, as written, quoted or
 * not) and what has been typed of the value (4). A quoted qualifier (`"s"."icao_id"`) is read, but `tablesIn` records only an unquoted alias, so it names no table and the columns of every table of the query are looked at.
 */
const VALUE_CONDITION = new RegExp(`(?<![\\w$"])(?:(?:"([^"]+)"|([A-Z_][\\w$]*))\\.)?("(?:${VALUE_COLUMNS})"|${VALUE_COLUMNS})(?:\\s*(?:=|<>|!=|(?:NOT\\s+)?(?:LIKE|ILIKE))\\s*|\\s+(?:NOT\\s+)?IN\\s*\\((?:[^)]*,)?\\s*)'((?:[^']|'')*)$`, 'i')

/** Whether a table has a column of those whose values are offered: a stations table the columns of the stations, a long table those of the values, a wide table its key columns (its other columns are parameters, which are no column of these) */
function hasColumn(use: TableUse, column: string): boolean {
  const columns = use.shape === 'stations' ? STATIONS_COLUMNS : use.shape === 'long' ? VALUES_COLUMNS : WIDE_KEY_COLUMNS
  return columns.some(entry => entry.name === column)
}

/**
 * What is typed of a value still fits the list of values: no quote but the doubled one, which is how a value with an apostrophe is
 * written (`D''Hondt`, GH-4714); a lone quote ends the string and the list with it
 */
export const VALUE_VALID_FOR = /^(?:[^']|'')*$/

/**
 * What the editor's list shows and matches for a suggestion. A table's and a station value's `label` is what is put in the text, as it is
 * written (`"daily/cl`, `D''Hon`), so that what is typed matches it; a value written with its quote doubled is shown as it is
 * (`displayLabel`, GH-4714).
 */
export function listEntry(option: Suggestion): { label: string, displayLabel?: string, apply: string } {
  const written = option.kind === 'table' || option.kind === 'station'
  return {
    label: written ? option.insert : option.label,
    ...(option.kind === 'station' && option.insert !== option.label ? { displayLabel: option.label } : {}),
    apply: option.insert,
  }
}

const KEYWORD_BEFORE = /\b(?:FROM|JOIN)\s+$/i

/** Suggestions at `cursor` of `text`, or null where there is nothing of the page's to offer */
export function suggest(text: string, cursor: number, model: CompletionModel): Suggestions | null {
  const before = text.slice(0, cursor)
  const uses = tablesIn(text)
  const needs: Suggestions['needs'] = { coverage: [], stations: [] }

  // the value of a condition, inside a string: `parameter = 'temp`, `name IN ('Ham', 'Pots`, `s."icao_id" = '`
  const inString = VALUE_CONDITION.exec(before)
  if (inString) {
    const qualifier = (inString[1] ?? inString[2])?.toLowerCase()
    const column = unquote(inString[3]!).toLowerCase()
    const typed = inString[4]!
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
    // only a table that has the column offers its values: `name` is a column of a stations table, never of a values table (GH-4714);
    // `s.name` is the column of the table `s` stands for, where the query says which that is (a table with no alias by its own last name)
    const named = qualifier ? uses.filter(use => use.alias === qualifier || (use.alias === '' && use.parts.at(-1) === qualifier)) : []
    const holders = (named.length ? named : uses).filter(use => hasColumn(use, column))
    const networks = [...new Set(holders.map(use => use.network))]
    const options: Suggestion[] = []
    for (const key of networks) {
      const datasets = listsOf(key, uses, model.catalog, needs)
      if (!datasets?.length)
        continue
      const list = model.stations(key, datasets)
      if (!list) {
        needs.stations.push({ network: key, datasets })
        continue
      }
      for (const station of list) {
        if (column === 'station_id') {
          options.push({ label: station.station_id, insert: station.station_id, kind: 'station', detail: station.name ?? undefined })
        }
        else if (isIdColumn(column)) {
          // only a station whose list fills the id has one to offer
          const id = station[column]
          if (id)
            options.push({ label: id, insert: id.replace(/'/g, '\'\''), kind: 'station', detail: station.name ?? undefined })
        }
        else {
          const value = column === 'region' ? station.region : station.name
          if (value)
            options.push({ label: value, insert: value.replace(/'/g, '\'\''), kind: 'station', detail: station.station_id })
        }
      }
    }
    // a region is the same for many stations; an id that several stations share, of one network or of two (a
    // station of two datasets' lists is one already), is offered once, with the names of its stations
    const unique = column === 'region'
      ? [...new Map(options.map(option => [option.label, option])).values()]
      : isIdColumn(column) ? onePerId(options) : options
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
