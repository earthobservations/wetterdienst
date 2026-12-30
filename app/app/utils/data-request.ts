/**
 * "Get this data" (GH-4801): the request behind what a tool shows, as a link, as `curl`, as Python and as a command of the command line.
 *
 * The request is the query the page sent to the REST API, exactly (the page builds it once: `explorerRequest`, `dwdStripesQuery`, `kostraQuery`,
 * `historyQuery`), so the link and `curl` are what the page asked, and Python and the command line are the same request read by one table, `OPTION_KEYS`
 * and the key lists of `OPERATIONS`: a key of the query that no table knows is an error here, not a line that is silently left out of a snippet.
 * `tests/unit/data-request.test.ts` holds the link to the OpenAPI snapshot, the command to the options of the command line and, through a file
 * of the snippets that `tests/ui/test_app_get_this_data.py` reads, the Python to the signatures of the library; both escapes (a shell's, Python's)
 * are tried against a real shell and a real Python.
 *
 * Pure (no Vue, no Nuxt), so that a unit test calls it with plain values. The dialog that shows it is loaded on the first press of its button (`GetDataButton.vue`):
 * nothing of this file is in the first load of a tool.
 */

import { requestClassOf } from './request-classes'
import { requestUnitTargets } from './unit-targets'

export type DataOperation = 'values' | 'interpolate' | 'summarize' | 'history' | 'kostra' | 'statistics' | 'stations' | 'alerts' | 'storm-cells' | 'station-ids'

export interface DataRequest {
  operation: DataOperation
  /** The query of the request as the page sends it, or the closest: the values it sends are text, numbers, booleans, lists and objects */
  query: Record<string, unknown>
  /** The reader is to see `with_metadata` in the request (the examples of the API page, whose units come from it); else it is the page's own and no part of it */
  metadata?: boolean
}

export interface Snippets {
  /** The address of the answer, from the origin of the page */
  url: string
  curl: string
  python: string
  cli: string
}

/** What a key of the query is, which decides how Python and the command line write it */
type Kind = 'text' | 'bool' | 'number' | 'integer' | 'list' | 'object'

/** The keys the page sends that are for the page alone: the answer is not asked for them, so a link for a reader does not carry them */
const PAGE_ONLY = new Set(['with_metadata'])

/** The REST option and what the library calls it (`Options`), and what it is */
const OPTION_KEYS: Record<string, { name: string, kind: Kind }> = {
  humanize: { name: 'humanize', kind: 'bool' },
  convert_units: { name: 'convert_units', kind: 'bool' },
  shape: { name: 'shape', kind: 'text' },
  min_coverage: { name: 'min_coverage', kind: 'number' },
  min_coverage_by: { name: 'min_coverage_by', kind: 'text' },
  drop_nulls: { name: 'drop_nulls', kind: 'bool' },
  unit_targets: { name: 'unit_targets', kind: 'object' },
  estimate_radius: { name: 'estimate_radius', kind: 'object' },
  estimate_radius_smooth: { name: 'estimate_radius_smooth', kind: 'number' },
  estimate_radius_patchy: { name: 'estimate_radius_patchy', kind: 'number' },
  estimate_nearby_radius: { name: 'estimate_nearby_radius', kind: 'number' },
}

/**
 * What `Options` is where the option is not given (and the command line is where the flag is not given): the snippets leave these out, so that a plain request is a short one.
 * `tests/ui/test_app_get_this_data.py` holds the table to `Options()` and to the command's options, so a default that the library changes fails there.
 */
export const LIBRARY_OPTION_DEFAULTS: Readonly<Record<string, unknown>> = {
  humanize: true,
  convert_units: true,
  shape: 'long',
  min_coverage: 0,
  min_coverage_by: 'min',
  drop_nulls: true,
  estimate_radius_smooth: 40,
  estimate_radius_patchy: 20,
  estimate_nearby_radius: 1,
}

/** The keys of the request itself, and what each is */
const REQUEST_KEYS: Record<string, Kind> = {
  provider: 'text',
  network: 'text',
  parameters: 'list',
  periods: 'list',
  lead_time: 'text',
  issue: 'text',
  timestamp: 'text',
  stations: 'list',
  station: 'text',
  latitude: 'number',
  longitude: 'number',
  elevation: 'number',
  sections: 'list',
  version: 'text',
  duration: 'integer',
  return_period: 'integer',
  rank: 'integer',
  first: 'integer',
  sort: 'text',
  filter: 'text',
  by: 'text',
  aggregate: 'list',
  language: 'text',
  distance: 'number',
  track: 'bool',
  wmo_id: 'text',
  with_metadata: 'bool',
}

/** The keys each operation takes: the path it is asked at, the request's own keys and whether the options of `OPTION_KEYS` go with it */
const OPERATIONS: Record<DataOperation, { path: string, keys: readonly string[], options: readonly string[] }> = {
  'values': {
    path: 'values',
    keys: ['provider', 'network', 'parameters', 'periods', 'lead_time', 'issue', 'timestamp', 'stations', 'sort', 'first', 'with_metadata'],
    options: ['humanize', 'convert_units', 'shape', 'min_coverage', 'min_coverage_by', 'drop_nulls', 'unit_targets'],
  },
  'interpolate': {
    path: 'interpolate',
    keys: ['provider', 'network', 'parameters', 'periods', 'lead_time', 'issue', 'timestamp', 'station', 'latitude', 'longitude', 'elevation', 'with_metadata'],
    options: ['humanize', 'convert_units', 'unit_targets', 'estimate_radius', 'estimate_radius_smooth', 'estimate_radius_patchy', 'estimate_nearby_radius'],
  },
  'summarize': {
    path: 'summarize',
    keys: ['provider', 'network', 'parameters', 'periods', 'lead_time', 'issue', 'timestamp', 'station', 'latitude', 'longitude', 'elevation', 'with_metadata'],
    options: ['humanize', 'convert_units', 'unit_targets', 'estimate_radius', 'estimate_radius_smooth', 'estimate_radius_patchy'],
  },
  'history': {
    path: 'history',
    keys: ['provider', 'network', 'parameters', 'stations', 'sections'],
    options: [],
  },
  'kostra': {
    path: 'kostra',
    keys: ['latitude', 'longitude', 'version', 'duration', 'return_period'],
    options: [],
  },
  'statistics': {
    path: 'statistics',
    keys: ['provider', 'network', 'parameters', 'timestamp', 'stations', 'filter', 'aggregate', 'by'],
    options: [],
  },
  'stations': {
    path: 'stations',
    keys: ['provider', 'network', 'parameters', 'timestamp', 'latitude', 'longitude', 'rank'],
    options: [],
  },
  'alerts': {
    path: 'alerts',
    keys: ['latitude', 'longitude', 'language'],
    options: [],
  },
  'storm-cells': {
    path: 'storm-cells',
    keys: ['latitude', 'longitude', 'distance', 'track'],
    options: [],
  },
  'station-ids': {
    path: 'station-ids',
    keys: ['wmo_id'],
    options: [],
  },
}

/** The stable path of the REST API: `/api/v1`, which does not move with the next version of the contract (the unversioned `/api` follows it), for a link that is kept */
export const API_PATH = '/api/v1'

// ------------------------------------------------------------------------------------------------------------------ the query

/** A value of the query as the text the request carries: a list as its comma-separated names, an object as JSON, `undefined` for what holds nothing */
function textOf(value: unknown): string | undefined {
  if (value === undefined || value === null)
    return undefined
  if (Array.isArray(value))
    return value.length ? value.map(String).join(',') : undefined
  if (typeof value === 'number')
    return Number.isFinite(value) ? String(value) : undefined
  if (typeof value === 'object')
    return JSON.stringify(value)
  const text = String(value)
  return text === '' ? undefined : text
}

export interface Param {
  key: string
  text: string
}

/**
 * The parameters of a request in the order the page sent them, without the ones that hold nothing and the ones that are the page's own.
 *
 * @throws {Error} A key that the operation does not take: the table of the keys is to be extended, with the library and the command line read for it
 */
export function paramsOf(request: DataRequest): Param[] {
  const spec = OPERATIONS[request.operation]
  const params: Param[] = []
  for (const [key, value] of Object.entries(request.query)) {
    if (PAGE_ONLY.has(key) && !request.metadata)
      continue
    const text = textOf(value)
    if (text === undefined)
      continue
    if (!spec.keys.includes(key) && !spec.options.includes(key))
      throw new Error(`The query key "${key}" of ${request.operation} has no snippet: add it to the table of data-request.ts`)
    params.push({ key, text })
  }
  return params
}

/** A text as a part of a query: percent-encoded, but for the characters that read well and mean nothing there (`,` `/` `:`) */
function encodeQuery(text: string): string {
  return encodeURIComponent(text).replace(/%2C/g, ',').replace(/%2F/g, '/').replace(/%3A/g, ':')
}

/**
 * The parameters as the library and the command line take them: the page sends every option, the unit of every type included (`unit_targets`, 18 of them), and the library's own
 * are those (`LIBRARY_OPTION_DEFAULTS`; for the units `tests/model/test_app_unit_target_defaults.py` holds the two lists together), so what the reader did not change is not
 * a line of code; none changed leaves the option out
 */
export function libraryParamsOf(request: DataRequest): Param[] {
  const defaults = requestUnitTargets({})
  return paramsOf(request).flatMap((param) => {
    const option = OPTION_KEYS[param.key]
    if (option && OPERATIONS[request.operation].options.includes(param.key) && param.key !== 'unit_targets') {
      // an option at the library's own value is no line of code (a per-parameter distance that holds nothing is none either)
      const value = typed(param.key, param.text, option.kind)
      const given = option.kind === 'object' ? Object.keys(value as object).length === 0 : value === LIBRARY_OPTION_DEFAULTS[option.name]
      return given ? [] : [param]
    }
    if (param.key !== 'unit_targets')
      return [param]
    const changed = Object.fromEntries(Object.entries(JSON.parse(param.text) as Record<string, string>).filter(([type, unit]) => defaults[type] !== unit))
    return Object.keys(changed).length ? [{ key: param.key, text: JSON.stringify(changed) }] : []
  })
}

/** The address of the answer: the origin of the page, the stable path of the operation and the query as the page sent it */
export function urlOf(request: DataRequest, origin: string): string {
  const query = paramsOf(request).map(({ key, text }) => `${key}=${encodeQuery(text)}`).join('&')
  return `${origin.replace(/\/+$/, '')}${API_PATH}/${OPERATIONS[request.operation].path}${query ? `?${query}` : ''}`
}

// ------------------------------------------------------------------------------------------------------------------ escapes

const SHELL_SAFE = /^[\w@%+=:,./-]+$/

/** A word of a command for a POSIX shell: as it is where nothing in it means something to the shell, else in single quotes, in which the only character that needs a way out is the quote */
export function shellQuote(word: string): string {
  if (word === '')
    return '\'\''
  return SHELL_SAFE.test(word) ? word : `'${word.replace(/'/g, '\'\\\'\'')}'`
}

/** A text as a Python string literal: JSON's, whose escapes (`\"`, `\\`, `\n`, `\uXXXX`) Python reads as it does, and whose own characters it keeps as they are */
export function pythonString(text: string): string {
  return JSON.stringify(text)
}

/** A JSON value as the Python that makes it: `true` is `True`, `null` is `None`, an object a dict, an array a list; one line */
export function pythonValue(value: unknown): string {
  if (value === null || value === undefined)
    return 'None'
  if (typeof value === 'boolean')
    return value ? 'True' : 'False'
  if (typeof value === 'number')
    return String(value)
  if (typeof value === 'string')
    return pythonString(value)
  if (Array.isArray(value))
    return `[${value.map(pythonValue).join(', ')}]`
  return `{${Object.entries(value as Record<string, unknown>).map(([key, entry]) => `${pythonString(key)}: ${pythonValue(entry)}`).join(', ')}}`
}

// ------------------------------------------------------------------------------------------------------------------ typed values

/** The value of a key as the kind it is: a number that is none, a boolean that is neither, an object that is not one are errors of the page that made the request */
function typed(key: string, text: string, kind: Kind): unknown {
  switch (kind) {
    case 'bool':
      if (text !== 'true' && text !== 'false')
        throw new Error(`"${key}" is not true or false: ${text}`)
      return text === 'true'
    case 'number':
    case 'integer': {
      const number = Number(text)
      if (!Number.isFinite(number) || (kind === 'integer' && !Number.isInteger(number)))
        throw new Error(`"${key}" is not a ${kind === 'integer' ? 'whole ' : ''}number: ${text}`)
      return number
    }
    case 'list':
      return text.split(',').filter(Boolean)
    case 'object': {
      const parsed: unknown = JSON.parse(text)
      if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed))
        throw new Error(`"${key}" is not an object: ${text}`)
      return parsed
    }
    default:
      return text
  }
}

interface Typed {
  request: Map<string, unknown>
  options: [name: string, value: unknown][]
}

function typedParams(request: DataRequest): Typed {
  const result: Typed = { request: new Map(), options: [] }
  for (const { key, text } of libraryParamsOf(request)) {
    const option = OPTION_KEYS[key]
    if (option && OPERATIONS[request.operation].options.includes(key))
      result.options.push([option.name, typed(key, text, option.kind)])
    else
      result.request.set(key, typed(key, text, REQUEST_KEYS[key] ?? 'text'))
  }
  return result
}

// ------------------------------------------------------------------------------------------------------------------ curl

/** `curl` for the request: the options of the query one to a line, which curl joins into it (`--get`) and encodes (`--data-urlencode`) */
export function curlOf(request: DataRequest, origin: string): string {
  const url = `${origin.replace(/\/+$/, '')}${API_PATH}/${OPERATIONS[request.operation].path}`
  const lines = [`curl --get ${shellQuote(url)}`]
  for (const { key, text } of paramsOf(request))
    lines.push(`  --data-urlencode ${shellQuote(`${key}=${text}`)}`)
  return lines.join(' \\\n')
}

// ------------------------------------------------------------------------------------------------------------------ the command line

/** The command of the command line for the request: its options are the keys of the query, in kebab case, one to a line */
export function cliOf(request: DataRequest): string {
  const lines = [`wetterdienst ${request.operation}`]
  for (const { key, text } of libraryParamsOf(request))
    lines.push(`  ${`--${key.replace(/_/g, '-')}=`}${shellQuote(text)}`)
  return lines.join(' \\\n')
}

// ------------------------------------------------------------------------------------------------------------------ Python

/** A call that is written on one line where it fits and with an argument to a line where it does not */
function call(head: string, args: string[], indent: string): string {
  const oneLine = `${head}(${args.join(', ')})`
  if (oneLine.length + indent.length <= 100)
    return oneLine
  return `${head}(\n${args.map(argument => `${indent}    ${argument},`).join('\n')}\n${indent})`
}

/** The window of a `timestamp` as `start` and `end`: an interval has both, a date alone is the whole of what it names, which is the same date at both ends */
function windowOf(timestamp: string): { start: string, end: string } {
  const [start, end] = timestamp.split('/')
  return { start: start!, end: end || start! }
}

function optionsOf(options: [string, unknown][]): string {
  if (!options.length)
    return ''
  return call('Options', options.map(([name, value]) => `${name}=${pythonValue(value)}`), '')
}

/** The requests that are no timeseries: what is imported, and what is done with the arguments */
const STANDALONE_PYTHON: Partial<Record<DataOperation, { module: string, name: string, lines: (args: string[]) => string[] }>> = {
  'alerts': {
    module: 'wetterdienst.provider.dwd.alerts',
    name: 'DwdWeatherAlertRequest',
    lines: args => [`alerts = ${call('DwdWeatherAlertRequest', args, '')}.query()`, 'print(alerts.df)'],
  },
  'storm-cells': {
    module: 'wetterdienst.provider.dwd.storm_cells',
    name: 'DwdStormCellsRequest',
    lines: args => [`cells = ${call('DwdStormCellsRequest', args, '')}.query()`, 'print(cells.df)'],
  },
  'station-ids': {
    module: 'wetterdienst.core.station_search',
    name: 'find_stations_by_id',
    lines: args => [`result = ${call('find_stations_by_id', args, '')}`, 'print(result.df)'],
  },
}

/** The Python of the library for the request: what is imported, the request, the stations or the point, and what is read from them */
export function pythonOf(request: DataRequest): string {
  const { request: given, options } = typedParams(request)
  if (request.operation === 'kostra') {
    const args = ['latitude', 'longitude', 'version', 'duration', 'return_period']
      .filter(key => given.has(key))
      .map(key => `${key}=${pythonValue(given.get(key))}`)
    return [
      'from wetterdienst.provider.dwd.kostra import DwdKostraRequest',
      '',
      `request = ${call('DwdKostraRequest', args, '')}`,
      'print(request.query().to_dict())',
    ].join('\n')
  }

  const standalone = STANDALONE_PYTHON[request.operation]
  if (standalone) {
    const args = [...given].map(([key, value]) => `${key}=${pythonValue(value)}`)
    return [`from ${standalone.module} import ${standalone.name}`, '', ...standalone.lines(args)].join('\n')
  }

  for (const key of ['provider', 'network', 'parameters']) {
    if (!given.has(key))
      throw new Error(`The request has no ${key}`)
  }
  const requestArguments: string[] = []
  if (given.has('parameters'))
    requestArguments.push(`parameters=[${(given.get('parameters') as string[]).map(pythonString).join(', ')}]`)
  if (given.has('timestamp')) {
    const { start, end } = windowOf(given.get('timestamp') as string)
    requestArguments.push(`start=${pythonString(start)}`, `end=${pythonString(end)}`)
  }
  if (given.has('periods'))
    requestArguments.push(`periods=${pythonValue(given.get('periods'))}`)
  if (given.has('lead_time'))
    requestArguments.push(`lead_time=${pythonString(given.get('lead_time') as string)}`)
  if (given.has('issue'))
    requestArguments.push(`issue=${pythonString(given.get('issue') as string)}`)
  const optionsCall = optionsOf(options)
  if (optionsCall)
    requestArguments.push(`options=${optionsCall}`)

  // the request class is imported from its package, as the README and the docs do; a network this app does not know yet is resolved by name, as the library does
  const provider = String(given.get('provider'))
  const network = String(given.get('network'))
  const known = requestClassOf(provider, network)
  const imports = [
    ...(optionsCall ? ['from wetterdienst import Options'] : []),
    ...(known ? [`from ${known.module} import ${known.name}`] : ['from wetterdienst import Wetterdienst']),
  ]
  const construct = known ? known.name : `Wetterdienst.resolve(${pythonString(provider)}, ${pythonString(network)})`
  const lines = [...imports, '', `request = ${construct}(\n${requestArguments.map(argument => `    ${argument.split('\n').join('\n    ')},`).join('\n')}\n)`]

  if (request.operation === 'stations') {
    lines.push(
      `stations = request.filter_by_rank(latlon=(${pythonValue(given.get('latitude'))}, ${pythonValue(given.get('longitude'))}), rank=${pythonValue(given.get('rank'))})`,
      // `stations.df` holds every station, sorted by distance: the ones nearest that have values are the values' own
      'result = stations.values().all()',
      'print(result.df_stations)',
    )
    return lines.join('\n')
  }

  if (request.operation === 'statistics') {
    const ids = (given.get('stations') as string[] | undefined) ?? []
    const [aggregate] = given.get('aggregate') as string[]
    const args = [pythonString(aggregate!), ...['by', 'filter'].filter(key => given.has(key)).map(key => `${key}=${pythonString(given.get(key) as string)}`)]
    lines.push(
      `values = request.filter_by_station_id(station_id=(${ids.map(pythonString).join(', ')}${ids.length === 1 ? ',' : ''})).values()`,
      `result = ${call('values.statistics', args, '')}`,
      'print(result.df)',
    )
    return lines.join('\n')
  }

  if (request.operation === 'values' || request.operation === 'history') {
    const ids = (given.get('stations') as string[] | undefined) ?? []
    lines.push(`stations = request.filter_by_station_id(station_id=(${ids.map(pythonString).join(', ')}${ids.length === 1 ? ',' : ''}))`)
    if (request.operation === 'values') {
      const sort = given.get('sort') as string | undefined
      const first = given.get('first') as number | undefined
      // the order of an answer is the REST API's: the library's frame is ordered by polars, and `first` keeps the ties of the last row
      const column = sort?.replace(/^-/, '')
      const descending = pythonValue(sort?.startsWith('-') ?? false)
      const kept = column && first ? `.filter(pl.col(${pythonString(column)}).rank("min", descending=${descending}) <= ${first})` : ''
      if (kept)
        lines.unshift('import polars as pl')
      lines.push('result = stations.values().all()', `print(result.df${column ? `${kept}.sort(${pythonString(column)}, descending=${descending}, maintain_order=True)` : ''})`)
    }
    else {
      const sections = given.get('sections') as string[] | undefined
      lines.push('for history in stations.history().query():', `    print(history.to_json(${sections ? `sections={${sections.map(pythonString).join(', ')}}` : ''}))`)
    }
    return lines.join('\n')
  }

  // an estimate for a point, or for the place of a station, named as the README names them
  const estimated = request.operation === 'interpolate' ? 'interpolated' : 'summarized'
  const elevation = given.has('elevation') ? `, elevation=${pythonValue(given.get('elevation'))}` : ''
  if (given.has('station'))
    lines.push(`${estimated} = request.${request.operation}_by_station_id(station_id=${pythonString(given.get('station') as string)}${elevation})`)
  else
    lines.push(`${estimated} = request.${request.operation}(latlon=(${pythonValue(given.get('latitude'))}, ${pythonValue(given.get('longitude'))})${elevation})`)
  lines.push(`print(${estimated}.df)`)
  return lines.join('\n')
}

// ------------------------------------------------------------------------------------------------------------------ MCP

/** The arguments the tools declare as arrays, which the REST query writes separated by commas (`tests/ui/test_app_api_examples.py`) */
const MCP_ARRAYS = new Set(['parameters', 'periods', 'stations', 'sections', 'wmo_id'])

/** The call of the MCP tool of the same name, whose arguments are the query of the REST request */
export function mcpOf(request: DataRequest): string {
  const args = libraryParamsOf(request).map(({ key, text }) => {
    const kind = REQUEST_KEYS[key]
    const bare = kind === 'number' || kind === 'integer' || kind === 'bool'
    const value = MCP_ARRAYS.has(key) ? `[${text.split(',').map(item => JSON.stringify(item)).join(', ')}]` : bare ? text : JSON.stringify(text)
    return `  ${key}=${value}`
  })
  return `${OPERATIONS[request.operation].path.replace(/-/g, '_')}(\n${args.join(',\n')}\n)`
}

// ------------------------------------------------------------------------------------------------------------------ all of them

/** The four ways to the request, for an app served at `origin` (`https://wetterdienst.eobs.org`) */
export function snippetsOf(request: DataRequest, origin: string): Snippets {
  return {
    url: urlOf(request, origin),
    curl: curlOf(request, origin),
    python: pythonOf(request),
    cli: cliOf(request),
  }
}

/**
 * The extras of the library the request needs, which `pip install` has to name: `interpolation` (utm) for an interpolation, `bufr` for DWD's road
 * weather (`DwdRoadRequest` decodes BUFR). Read from the whole request, so that the hint holds for every request and not the first one asked.
 */
export function extrasOf(request: DataRequest): string[] {
  const extras: string[] = []
  if (request.operation === 'interpolate')
    extras.push('interpolation')
  if (request.operation !== 'kostra' && request.query.provider === 'dwd' && request.query.network === 'road')
    extras.push('bufr')
  return extras
}

/** `pip install wetterdienst`, with the extras the request needs */
export function installOf(request: DataRequest): string {
  const extras = extrasOf(request)
  return extras.length ? `pip install "wetterdienst[${extras.join(',')}]"` : 'pip install wetterdienst'
}
