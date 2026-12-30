// The examples of the API page (GH-5368): a question a reader has, the request that answers it, which `data-request.ts` writes as REST,
// Python, command line and MCP, and how the answer is read. Pure, so that a test can run every example against the API's description.
import type { DataRequest } from './data-request'

export type ExampleInput = 'station' | 'point' | 'day' | 'years' | 'wmo'

export interface ExampleValues {
  station: string
  point: string
  day: string
  firstYear: number
  lastYear: number
  wmo: string
}

export interface ExampleAnswer {
  columns: string[]
  rows: (string | number | null)[][]
  /** Drawn above the table where the answer is a series of numbers */
  chart?: { labels: string[], values: number[], unit: string }
}

export interface ApiExample {
  id: string
  icon: string
  inputs: ExampleInput[]
  request: (values: ExampleValues) => DataRequest
  // the answers are as different as the routes are

  answer: (body: any, t: (key: string) => string, name: (parameter: string) => string) => ExampleAnswer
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

const DWD = { provider: 'dwd', network: 'observation' }
const DAILY = 'daily/climate_summary'

function pointOf(values: ExampleValues) {
  const [latitude, longitude] = values.point.split(',').map(Number)
  return { latitude, longitude }
}

const day = (timestamp: string) => timestamp.slice(0, 10)
const minute = (timestamp: string | null) => timestamp ? `${timestamp.slice(0, 16).replace('T', ' ')} UTC` : null

/** Rows of long values as one row for each timestamp and one column for each parameter */
function wide(rows: { timestamp: string, parameter: string, value: number | null }[], t: (key: string) => string, name: (parameter: string) => string): ExampleAnswer {
  const parameters = [...new Set(rows.map(row => row.parameter))]
  const days = [...new Set(rows.map(row => row.timestamp))]
  return {
    columns: [t('api.examples.date'), ...parameters.map(name)],
    rows: days.map(at => [day(at), ...parameters.map(parameter => rows.find(row => row.timestamp === at && row.parameter === parameter)?.value ?? null)]),
  }
}

export const API_EXAMPLES: ApiExample[] = [
  {
    id: 'yesterday',
    icon: 'i-ph-calendar-blank',
    inputs: ['station', 'day'],
    request: values => ({
      operation: 'values',
      query: { ...DWD, parameters: ['temperature_air_mean_2m', 'temperature_air_max_2m', 'temperature_air_min_2m', 'precipitation_amount'].map(name => `${DAILY}/${name}`), stations: values.station, timestamp: values.day },
    }),
    answer: (body, t, name) => wide(body.values, t, name),
  },
  {
    id: 'record',
    icon: 'i-ph-thermometer-hot',
    inputs: ['station'],
    request: values => ({
      operation: 'values',
      query: { ...DWD, parameters: `${DAILY}/temperature_air_max_2m`, stations: values.station, periods: 'historical,recent', sort: '-value', first: 5 },
    }),
    answer: (body, t) => ({
      columns: [t('api.examples.date'), '°C'],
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
    answer: (body, t) => {
      const groups: { year: number, count: number | null, complete: boolean }[] = body.series[0]?.groups ?? []
      return {
        columns: [t('api.examples.year'), t('api.examples.frostDays')],
        rows: groups.map(group => [group.year, group.count]),
        chart: { labels: groups.map(group => String(group.year)), values: groups.map(group => group.count ?? 0), unit: '' },
      }
    },
  },
  {
    id: 'nearest',
    icon: 'i-ph-map-pin',
    inputs: ['point'],
    request: values => ({
      operation: 'stations',
      query: { ...DWD, parameters: DAILY, ...pointOf(values), rank: 5, timestamp: values.day },
    }),
    answer: (body, t) => ({
      columns: ['ID', t('api.examples.station'), 'km', 'm'],
      rows: body.stations.map((station: { station_id: string, name: string, distance: number, elevation: number }) => [station.station_id, station.name, Math.round(station.distance * 10) / 10, station.elevation]),
    }),
  },
  {
    id: 'warnings',
    icon: 'i-ph-warning',
    inputs: ['point'],
    request: values => ({ operation: 'alerts', query: { ...pointOf(values), language: 'en' } }),
    answer: (body, t) => ({
      columns: [t('api.examples.event'), t('api.examples.severity'), t('api.examples.from'), t('api.examples.until')],
      rows: body.alerts.map((alert: { event: string, severity: string, onset: string | null, expires: string | null }) => [alert.event, alert.severity, minute(alert.onset), minute(alert.expires)]),
    }),
  },
  {
    id: 'storms',
    icon: 'i-ph-cloud-lightning',
    inputs: ['point'],
    request: values => ({ operation: 'storm-cells', query: { ...pointOf(values), distance: 200, track: false } }),
    answer: (body, t) => ({
      columns: ['ID', t('api.examples.severity'), 'km'],
      rows: body.cells.map((cell: { cell_id: string, severity: number, distance: number }) => [cell.cell_id, cell.severity, cell.distance]),
    }),
  },
  {
    id: 'rainfall',
    icon: 'i-ph-cloud-rain',
    inputs: ['point'],
    request: values => ({ operation: 'kostra', query: { ...pointOf(values), duration: 60 } }),
    answer: (body, t) => {
      const rows: { return_period_years: number, depth_mm: number }[] = body.values
      return {
        columns: [t('api.examples.returnPeriod'), 'mm'],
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
      query: { ...DWD, parameters: `${DAILY}/temperature_air_mean_2m`, ...pointOf(values), timestamp: values.day },
    }),
    answer: (body, t) => ({
      columns: [t('api.examples.date'), '°C', t('api.examples.fromStations')],
      rows: body.values.map((row: { timestamp: string, value: number | null, taken_station_ids: string[] }) => [day(row.timestamp), row.value === null ? null : Math.round(row.value * 10) / 10, row.taken_station_ids.join(', ')]),
    }),
  },
  {
    id: 'summary',
    icon: 'i-ph-stack',
    inputs: ['point', 'day'],
    request: values => ({
      operation: 'summarize',
      query: { ...DWD, parameters: `${DAILY}/temperature_air_mean_2m`, ...pointOf(values), timestamp: values.day },
    }),
    answer: (body, t) => ({
      columns: [t('api.examples.date'), '°C', t('api.examples.fromStations'), 'km'],
      rows: body.values.map((row: { timestamp: string, value: number | null, taken_station_id: string, distance: number }) => [day(row.timestamp), row.value, row.taken_station_id, row.distance]),
    }),
  },
  {
    id: 'history',
    icon: 'i-ph-clock-counter-clockwise',
    inputs: ['station'],
    request: values => ({ operation: 'history', query: { ...DWD, parameters: DAILY, stations: values.station, sections: 'name' } }),
    answer: (body, t) => ({
      columns: [t('api.examples.station'), t('api.examples.from'), t('api.examples.until')],
      rows: (body.histories[0]?.name?.station ?? []).map((row: { station_name: string, valid_from: string, valid_to: string | null }) => [row.station_name, day(row.valid_from), row.valid_to ? day(row.valid_to) : null]),
    }),
  },
  {
    id: 'everywhere',
    icon: 'i-ph-globe-hemisphere-west',
    inputs: ['wmo'],
    request: values => ({ operation: 'station-ids', query: { wmo_id: values.wmo } }),
    answer: (body, t) => ({
      columns: [t('api.examples.provider'), t('api.examples.network'), 'ID', t('api.examples.station')],
      rows: body.stations.map((station: { provider: string, network: string, station_id: string, name: string }) => [station.provider, station.network, station.station_id, station.name]),
    }),
  },
]
