// The examples of the API page (GH-5368): a question a reader has, the request that answers it, which `data-request.ts` writes as REST,
// Python, command line and MCP, and how the answer is read. Pure, so that a test can run every example against the API's description.
import type { DataRequest } from './data-request'
import { levelKey, parseWarning } from './warnings'

export type ExampleInput = 'station' | 'point' | 'day' | 'years' | 'wmo'

export interface ExampleValues {
  station: string
  point: string
  day: string
  /** The last 30 days, as a `timestamp`: the stations that report in them */
  recent: string
  firstYear: number
  lastYear: number
  wmo: string
  /** The language of the warning texts, the reader's where DWD writes them in it */
  language: string
}

export interface ExampleAnswer {
  columns: string[]
  rows: (string | number | null)[][]
  /** Drawn above the table where the answer is a series of numbers; a `marked` bar is a group that is not complete */
  chart?: { labels: string[], values: (number | null)[], unit: string, marked?: boolean[] }
  /** What the marks of the table and the chart mean, where there are any */
  note?: string
}

export interface ExampleWords {
  t: (key: string) => string
  /** The name of a parameter as the app writes it */
  name: (parameter: string) => string
}

export interface ApiExample {
  id: string
  icon: string
  inputs: ExampleInput[]
  request: (values: ExampleValues) => DataRequest
  // the answers are as different as the routes are

  answer: (body: any, words: ExampleWords) => ExampleAnswer
}

export const EXAMPLE_STATIONS = [
  { value: '01975', label: 'Hamburg-Fuhlsbüttel' },
  { value: '00433', label: 'Berlin-Tempelhof' },
  { value: '01420', label: 'Frankfurt/Main' },
  { value: '05792', label: 'Zugspitze' },
]

export const EXAMPLE_POINTS = [
  { value: '53.55,9.99', label: 'Hamburg' },
  { value: '50.11,8.68', label: 'Frankfurt am Main' },
  { value: '48.14,11.58', label: 'München' },
]

/** The languages DWD writes its warnings in, of those the app has */
export const WARNING_LANGUAGES = ['de', 'en', 'es', 'fr']

const DWD = { provider: 'dwd', network: 'observation' }
const DAILY = 'daily/climate_summary'

function pointOf(values: ExampleValues) {
  const [latitude, longitude] = values.point.split(',').map(Number)
  return { latitude, longitude }
}

const day = (timestamp: string) => timestamp.slice(0, 10)
const minute = (timestamp: string | null) => timestamp ? `${timestamp.slice(0, 16).replace('T', ' ')} UTC` : null
const rounded = (value: number | null) => value === null ? null : Math.round(value * 10) / 10

/** A column head: what it holds, and the unit where it has one */
export function head(name: string, unit?: string | null): string {
  return unit ? `${name}, ${unit}` : name
}

/** The unit of each parameter, as the answer says it (`with_metadata`) */
function unitsOf(body: { metadata?: { parameters?: { name: string, unit_symbol?: string | null }[] } }): Map<string, string> {
  return new Map((body.metadata?.parameters ?? []).flatMap(parameter => parameter.unit_symbol ? [[parameter.name, parameter.unit_symbol]] : []))
}

/** Rows of long values as one row for each timestamp and one column for each parameter */
function wide(body: { metadata?: { parameters?: { name: string, unit_symbol?: string | null }[] }, values: { timestamp: string, parameter: string, value: number | null }[] }, { t, name }: ExampleWords): ExampleAnswer {
  const units = unitsOf(body)
  const parameters = [...new Set(body.values.map(row => row.parameter))]
  const days = [...new Set(body.values.filter(row => row.value !== null).map(row => row.timestamp))]
  return {
    columns: [t('api.examples.date'), ...parameters.map(parameter => head(name(parameter), units.get(parameter)))],
    rows: days.map(at => [day(at), ...parameters.map(parameter => body.values.find(row => row.timestamp === at && row.parameter === parameter)?.value ?? null)]),
  }
}

export const API_EXAMPLES: ApiExample[] = [
  {
    id: 'yesterday',
    icon: 'i-ph-calendar-blank',
    inputs: ['station', 'day'],
    request: values => ({
      operation: 'values',
      metadata: true,
      query: { ...DWD, parameters: ['temperature_air_mean_2m', 'temperature_air_max_2m', 'temperature_air_min_2m', 'precipitation_amount'].map(parameter => `${DAILY}/${parameter}`), stations: values.station, timestamp: values.day, with_metadata: true },
    }),
    answer: wide,
  },
  {
    id: 'record',
    icon: 'i-ph-thermometer-hot',
    inputs: ['station'],
    request: values => ({
      operation: 'values',
      metadata: true,
      query: { ...DWD, parameters: `${DAILY}/temperature_air_max_2m`, stations: values.station, periods: 'historical,recent', sort: '-value', first: 5, with_metadata: true },
    }),
    answer: (body, { t, name }) => ({
      columns: [t('api.examples.date'), head(name('temperature_air_max_2m'), unitsOf(body).get('temperature_air_max_2m'))],
      rows: body.values.map((row: { timestamp: string, value: number }) => [day(row.timestamp), row.value]),
    }),
  },
  {
    id: 'frost',
    icon: 'i-ph-snowflake',
    inputs: ['station', 'years'],
    request: values => ({
      operation: 'statistics',
      query: { ...DWD, parameters: `${DAILY}/temperature_air_min_2m`, stations: values.station, timestamp: `${values.firstYear}/${values.lastYear}`, filter: 'value<0', aggregate: 'count', by: 'year' },
    }),
    answer: (body, { t }) => {
      const groups: { year: number, count: number | null, complete: boolean }[] = body.series[0]?.groups ?? []
      const marked = groups.map(group => !group.complete)
      const label = (group: { year: number, complete: boolean }) => group.complete ? String(group.year) : `${group.year} *`
      return {
        columns: [t('api.examples.year'), t('api.examples.frostDays')],
        rows: groups.map(group => [label(group), group.count]),
        chart: { labels: groups.map(label), values: groups.map(group => group.count), unit: t('api.examples.days'), marked },
        ...(marked.includes(true) ? { note: t('api.examples.incomplete') } : {}),
      }
    },
  },
  {
    id: 'nearest',
    icon: 'i-ph-map-pin',
    inputs: ['point'],
    request: values => ({
      operation: 'stations',
      query: { ...DWD, parameters: DAILY, ...pointOf(values), rank: 5, timestamp: values.recent },
    }),
    answer: (body, { t }) => ({
      columns: ['ID', t('api.examples.station'), head(t('api.examples.distance'), 'km'), head(t('api.examples.height'), 'm')],
      rows: body.stations.map((station: { station_id: string, name: string, distance: number, elevation: number }) => [station.station_id, station.name, rounded(station.distance), station.elevation]),
    }),
  },
  {
    id: 'warnings',
    icon: 'i-ph-warning',
    inputs: ['point'],
    request: values => ({ operation: 'alerts', query: { ...pointOf(values), language: values.language } }),
    answer: (body, { t }) => ({
      columns: [t('api.examples.event'), t('api.examples.severity'), t('api.examples.from'), t('api.examples.until')],
      rows: body.alerts.map((alert: { event: string, severity: string, onset: string | null, expires: string | null }) => {
        // named as the app's list of warnings names it: by the level, and DWD's preliminary information as what it is
        const warning = parseWarning(alert)
        return [alert.event, warning ? t(`warnings.level.${levelKey(warning)}`) : alert.severity, minute(alert.onset), minute(alert.expires)]
      }),
    }),
  },
  {
    id: 'storms',
    icon: 'i-ph-cloud-lightning',
    inputs: ['point'],
    request: values => ({ operation: 'storm-cells', query: { ...pointOf(values), distance: 200, track: false } }),
    answer: (body, { t }) => ({
      // a cell's severity is a scale of its own (0 to 3), not the level of a warning: said in the radar page's words
      columns: ['ID', t('api.examples.cellSeverity'), head(t('api.examples.distance'), 'km')],
      rows: body.cells.map((cell: { cell_id: string, severity_label: string | null, distance: number }) => [cell.cell_id, cell.severity_label ? t(`radar.cellsSeverityLabel.${cell.severity_label}`) : t('radar.cellsSeverityUnknown'), rounded(cell.distance)]),
    }),
  },
  {
    id: 'rainfall',
    icon: 'i-ph-cloud-rain',
    inputs: ['point'],
    request: values => ({ operation: 'kostra', query: { ...pointOf(values), duration: 60 } }),
    answer: (body, { t }) => {
      const rows: { return_period_years: number, depth_mm: number | null }[] = body.values
      return {
        columns: [t('api.examples.returnPeriod'), head(t('api.examples.depth'), 'mm')],
        rows: rows.map(row => [row.return_period_years, row.depth_mm]),
        chart: { labels: rows.map(row => String(row.return_period_years)), values: rows.map(row => row.depth_mm), unit: 'mm' },
      }
    },
  },
  {
    id: 'between',
    icon: 'i-ph-crosshair',
    inputs: ['point', 'day'],
    request: values => ({
      operation: 'interpolate',
      metadata: true,
      query: { ...DWD, parameters: `${DAILY}/temperature_air_mean_2m`, ...pointOf(values), timestamp: values.day, with_metadata: true },
    }),
    answer: (body, { t, name }) => ({
      columns: [t('api.examples.date'), head(name('temperature_air_mean_2m'), unitsOf(body).get('temperature_air_mean_2m')), t('api.examples.fromStations')],
      rows: body.values.filter((row: { value: number | null }) => row.value !== null).map((row: { timestamp: string, value: number | null, taken_station_ids: string[] }) => [day(row.timestamp), rounded(row.value), row.taken_station_ids.join(', ')]),
    }),
  },
  {
    id: 'summary',
    icon: 'i-ph-stack',
    inputs: ['point', 'day'],
    request: values => ({
      operation: 'summarize',
      metadata: true,
      query: { ...DWD, parameters: `${DAILY}/temperature_air_mean_2m`, ...pointOf(values), timestamp: values.day, with_metadata: true },
    }),
    answer: (body, { t, name }) => ({
      columns: [t('api.examples.date'), head(name('temperature_air_mean_2m'), unitsOf(body).get('temperature_air_mean_2m')), t('api.examples.fromStation'), head(t('api.examples.distance'), 'km')],
      rows: body.values.filter((row: { value: number | null }) => row.value !== null).map((row: { timestamp: string, value: number | null, taken_station_id: string, distance: number }) => [day(row.timestamp), rounded(row.value), row.taken_station_id, rounded(row.distance)]),
    }),
  },
  {
    id: 'history',
    icon: 'i-ph-clock-counter-clockwise',
    inputs: ['station'],
    request: values => ({ operation: 'history', query: { ...DWD, parameters: DAILY, stations: values.station, sections: 'name' } }),
    // the section of the names holds who has run the station as well
    answer: (body, { t }) => ({
      columns: [t('api.examples.operator'), t('api.examples.from'), t('api.examples.until')],
      rows: (body.histories[0]?.name?.operator ?? []).map((row: { operator_name: string, valid_from: string, valid_to: string | null }) => [row.operator_name, day(row.valid_from), row.valid_to ? day(row.valid_to) : null]),
    }),
  },
  {
    id: 'everywhere',
    icon: 'i-ph-globe-hemisphere-west',
    inputs: ['wmo'],
    request: values => ({ operation: 'station-ids', query: { wmo_id: values.wmo } }),
    answer: (body, { t }) => ({
      columns: [t('api.examples.provider'), t('api.examples.network'), 'ID', t('api.examples.station')],
      rows: body.stations.map((station: { provider: string, network: string, station_id: string, name: string }) => [station.provider, station.network, station.station_id, station.name]),
    }),
  },
]
