import type { Aggregation, GlossaryEntry, NetworkKind, Provider, ProviderNetworkCoverageResponse } from '#shared/types/api'

// What the Query page can name (GH-4554): the tables, as a query writes them, and what is in them.
//
//   wetterdienst.<provider>.<network>.stations
//   wetterdienst.<provider>.<network>.<resolution>.<dataset>         (wetterdienst.dwd.observation.daily.climate_summary)
//   wetterdienst.<provider>.<network>.<resolution>.<dataset>.long    (the same, one row for each value, with its quality flags)
//
// for every network that `GET /api/providers` lists and whose `values` the REST API answers: the observation, forecast and derived
// ones. A network that needs credentials the server does not hold is listed but not usable. `wetterdienst` is the first word of every
// name and so no name of a table, alias or CTE of a query's own; `utils/query-names.ts` turns the names into those DuckDB holds the
// tables under (a database for each provider, a schema for each network, and `daily/climate_summary` for a dataset's table). A dataset
// table is wide, a column for each parameter of the dataset; `.long` is the answer of `GET /api/values` as it comes. The columns are
// the API's, nothing else: what is not the API's is not in a table.

/** The kinds of network that have stations and values (`NetworkKind` also has the radar, the alerts and the storm cells) */
export const QUERY_KINDS: readonly NetworkKind[] = ['observation', 'forecast', 'derived']

/** The name of the table of a network's stations */
export const STATIONS_TABLE = 'stations'

/** The last part of the name of a dataset's long table */
export const LONG_PART = 'long'

/** The first word of the names of the page's tables */
export const NAME_ROOT = 'wetterdienst'

/** The shape of a dataset's table: a column for each parameter, or a row for each value */
export type TableShape = 'wide' | 'long'

export interface QueryColumn {
  name: string
  /** DuckDB's type of the column in the local table */
  type: 'VARCHAR' | 'DOUBLE' | 'TIMESTAMP'
  /** One line of what it holds, for the table browser and the completion (English: the column names are the API's) */
  note: string
}

/**
 * The columns of a long table, as the long answer of `GET /api/values` has them. `timestamp` is a `TIMESTAMP` in UTC (no zone
 * and no ICU, which DuckDB-wasm does not carry), so `year(timestamp)` and `timestamp BETWEEN '2020-01-01' AND '2020-12-31'` work as
 * written.
 */
export const VALUES_COLUMNS: readonly QueryColumn[] = [
  { name: 'station_id', type: 'VARCHAR', note: 'the id the network numbers the station by' },
  { name: 'resolution', type: 'VARCHAR', note: 'the resolution of the table, such as daily' },
  { name: 'dataset', type: 'VARCHAR', note: 'the dataset of the table' },
  { name: 'parameter', type: 'VARCHAR', note: 'the parameter, such as temperature_air_mean_2m' },
  { name: 'timestamp', type: 'TIMESTAMP', note: 'when the value is of, UTC' },
  { name: 'value', type: 'DOUBLE', note: 'the value, in the unit of the parameter' },
  { name: 'quality_flags', type: 'VARCHAR', note: 'what the provider and wetterdienst flag about the value' },
]

/** The columns of every wide table before the parameters: what a row is of */
export const WIDE_KEY_COLUMNS: readonly QueryColumn[] = [
  { name: 'station_id', type: 'VARCHAR', note: 'the id the network numbers the station by' },
  { name: 'resolution', type: 'VARCHAR', note: 'the resolution of the table, such as daily' },
  { name: 'dataset', type: 'VARCHAR', note: 'the dataset of the table' },
  { name: 'timestamp', type: 'TIMESTAMP', note: 'when the values are of, UTC' },
]

/** The columns of a stations table, as `GET /api/stations` has them */
export const STATIONS_COLUMNS: readonly QueryColumn[] = [
  { name: 'resolution', type: 'VARCHAR', note: 'the resolution of the list the station is from' },
  { name: 'dataset', type: 'VARCHAR', note: 'the dataset of the list the station is from' },
  { name: 'station_id', type: 'VARCHAR', note: 'the id the network numbers the station by' },
  { name: 'start_timestamp', type: 'TIMESTAMP', note: 'where its record begins, UTC' },
  { name: 'end_timestamp', type: 'TIMESTAMP', note: 'where its record ends, UTC, null while it goes on' },
  { name: 'latitude', type: 'DOUBLE', note: 'degrees north' },
  { name: 'longitude', type: 'DOUBLE', note: 'degrees east' },
  { name: 'elevation', type: 'DOUBLE', note: 'metres above sea level' },
  { name: 'name', type: 'VARCHAR', note: 'the name of the station' },
  { name: 'region', type: 'VARCHAR', note: 'the state, province or département the source lists it in' },
  { name: 'wmo_id', type: 'VARCHAR', note: 'the WMO number, where it has one' },
  { name: 'wigos_id', type: 'VARCHAR', note: 'the WIGOS identifier, where it has one' },
  { name: 'icao_id', type: 'VARCHAR', note: 'the ICAO code, where it has one' },
]

export interface QueryParameter {
  name: string
  /** The unit as it is written next to a number (the glossary's symbol), else the API's name for it */
  unit: string
  description: string
  /** What the value is relative to its interval, from the coverage (`sum` for a rainfall); null or none where it is not stated */
  aggregation?: Aggregation | null
}

export interface QueryDataset {
  /** `daily/climate_summary`: what the API takes as `parameters`, and the table's name in the schema of its network */
  key: string
  resolution: string
  dataset: string
  description: string
  parameters: QueryParameter[]
}

export interface QueryNetwork {
  provider: string
  network: string
  kind: NetworkKind
  /** False for a network that needs credentials which this server does not hold: its values would be refused */
  usable: boolean
  /** Whether `values` of this network refuses a request with no `timestamp` */
  dateRequired: boolean
  /** The datasets, once the coverage of the network is read (`GET /api/coverage`): null before */
  datasets: QueryDataset[] | null
}

/** The networks the Query page offers, by `provider.network` */
export type QueryCatalog = Record<string, QueryNetwork>

/** The key of a network in a catalog */
export function networkKey(provider: string, network: string): string {
  return `${provider}.${network}`.toLowerCase()
}

/** A name written as an SQL identifier: bare where it is a plain lower-case word, else between double quotes */
export function quoteIdentifier(name: string): string {
  return /^[a-z_][a-z0-9_]*$/.test(name) ? name : `"${name.replace(/"/g, '""')}"`
}

/** A part of a name of the page's tables as it is written: bare where it is letters, digits and underscores (`10_minutes` is), else quoted */
export function namePart(name: string): string {
  return /^\w+$/.test(name) ? name : `"${name.replace(/"/g, '""')}"`
}

/** The name a query writes for a table: `wetterdienst.dwd.observation.stations`, `wetterdienst.dwd.observation.daily.climate_summary[.long]` */
export function writtenName(provider: string, network: string, table: { dataset?: string, shape?: TableShape }): string {
  const parts = table.dataset ? [...table.dataset.split('/'), ...(table.shape === 'long' ? [LONG_PART] : [])] : [STATIONS_TABLE]
  return [NAME_ROOT, provider, network, ...parts].map(namePart).join('.')
}

/** The table a dataset's rows are held in, in the schema of its network: `daily/climate_summary`, and for the long one `daily/climate_summary/long` */
export function engineTable(key: string, shape: TableShape): string {
  return shape === 'long' ? `${key}/${LONG_PART}` : key
}

/** The columns of a dataset's wide table: what a row is of, then a column for each parameter, in the unit the API answers in */
export function wideColumns(dataset: QueryDataset): QueryColumn[] {
  return [
    ...WIDE_KEY_COLUMNS,
    ...dataset.parameters.map((parameter): QueryColumn => ({ name: parameter.name, type: 'DOUBLE', note: [parameter.unit, parameter.description].filter(Boolean).join(': ') })),
  ]
}

/** The networks of `GET /api/providers` that have a table: the timeseries ones, usable or not */
export function catalogOf(providers: readonly Provider[] | undefined): QueryCatalog {
  const catalog: QueryCatalog = {}
  for (const provider of providers ?? []) {
    for (const network of provider.networks) {
      if (!QUERY_KINDS.includes(network.kind))
        continue
      catalog[networkKey(provider.provider, network.network)] = {
        provider: provider.provider,
        network: network.network,
        kind: network.kind,
        usable: !network.auth || network.configured,
        dateRequired: network.date_required,
        datasets: null,
      }
    }
  }
  return catalog
}

/**
 * The datasets of a network and their parameters, from its coverage, with the glossary's unit symbol and words where the glossary
 * has the parameter (the coverage names the unit by its name, `degree_celsius`)
 */
export function datasetsOf(coverage: ProviderNetworkCoverageResponse, glossary?: readonly GlossaryEntry[]): QueryDataset[] {
  const known = new Map((glossary ?? []).map(entry => [entry.name, entry]))
  const datasets: QueryDataset[] = []
  for (const [resolution, entry] of Object.entries(coverage)) {
    for (const [dataset, body] of Object.entries(entry?.datasets ?? {})) {
      datasets.push({
        key: `${resolution}/${dataset}`,
        resolution,
        dataset,
        description: body.description ?? '',
        parameters: body.parameters.map((parameter) => {
          const entry = known.get(parameter.name)
          return {
            name: parameter.name,
            unit: entry?.unit_symbol || entry?.unit || ('unit' in parameter && typeof parameter.unit === 'string' ? parameter.unit : ''),
            description: entry?.description || parameter.description || '',
            aggregation: parameter.aggregation ?? null,
          }
        }),
      })
    }
  }
  return datasets
}

/**
 * The dataset a network's `stations` table stands for where the query names no values table of the network: the daily one if the
 * network has daily data, else the hourly, the monthly and the annual, else the first; within a resolution the one with the most
 * parameters. The stations of a list are of a dataset (a station with no daily record is not in the daily list), so a query that
 * joins stations to values reads the list of the values' dataset, and this is only the answer for a query that reads stations alone.
 */
export function defaultDataset(datasets: readonly QueryDataset[]): QueryDataset | undefined {
  for (const resolution of ['daily', 'hourly', 'monthly', 'annual']) {
    const found = datasets.filter(dataset => dataset.resolution === resolution)
    if (found.length)
      return found.reduce((best, dataset) => dataset.parameters.length > best.parameters.length ? dataset : best)
  }
  return datasets[0]
}

/** The names closest to `name` among `candidates`, for "did you mean": those within two edits, the nearest first, at most three */
export function nearest(name: string, candidates: readonly string[]): string[] {
  const wanted = name.toLowerCase()
  const scored = candidates
    .map(candidate => ({ candidate, distance: editDistance(wanted, candidate.toLowerCase()) }))
    .filter(({ candidate, distance }) => distance <= 2 || candidate.toLowerCase().includes(wanted) || (wanted.length >= 3 && wanted.includes(candidate.toLowerCase())))
  return scored.sort((a, b) => a.distance - b.distance).slice(0, 3).map(({ candidate }) => candidate)
}

function editDistance(a: string, b: string): number {
  const row = Array.from({ length: b.length + 1 }, (_, index) => index)
  for (let i = 1; i <= a.length; i++) {
    let diagonal = row[0]!
    row[0] = i
    for (let j = 1; j <= b.length; j++) {
      const above = row[j]!
      row[j] = Math.min(above + 1, row[j - 1]! + 1, diagonal + (a[i - 1] === b[j - 1] ? 0 : 1))
      diagonal = above
    }
  }
  return row[b.length]!
}
