/**
 * What the generic API answers for the comparison of two stations (GH-4826): the stations that have the monthly values (`/api/stations` of
 * `monthly/climate_indices`) and `/api/statistics` by year and month, written as the API writes them. The values are made up, but have the
 * shape of the real ones: a seasonal curve, a station's own offset, the counts and sums that are zero where they must be.
 */
import type { InterpolatedValuesGeoJsonResponse, Station, StatisticsGroup, StatisticsResponse } from '../../shared/types/api'
import { COMPARE_MEASURES, measureParameter } from '../../app/utils/compare-measures'

const RUNNING_END = new Date(Date.now() - 2 * 86_400_000).toISOString().replace(/T.*$/, 'T00:00:00+00:00')

/** The stations of the comparison's list: two that are far apart and long, one with a short record, one that has ended */
export const COMPARE_STATIONS: Station[] = [
  { station_id: '01975', name: 'Hamburg-Fuhlsbüttel', region: 'Hamburg', latitude: 53.6332, longitude: 9.9881, elevation: 11, wmo_id: '10147', start_timestamp: '1936-01-01T00:00:00+00:00', end_timestamp: RUNNING_END },
  { station_id: '03379', name: 'München-Stadt', region: 'Bayern', latitude: 48.1632, longitude: 11.5429, elevation: 515, wmo_id: '10865', start_timestamp: '1954-06-01T00:00:00+00:00', end_timestamp: RUNNING_END },
  { station_id: '00433', name: 'Berlin-Tempelhof', region: 'Berlin', latitude: 52.4676, longitude: 13.4021, elevation: 48, wmo_id: '10384', start_timestamp: '1991-01-01T00:00:00+00:00', end_timestamp: RUNNING_END },
  { station_id: '05792', name: 'Zugspitze', region: 'Bayern', latitude: 47.4209, longitude: 10.9847, elevation: 2964, wmo_id: '10961', start_timestamp: '2008-03-01T00:00:00+00:00', end_timestamp: RUNNING_END },
  // two stations near Bad Tölz whose records are too short for the standard years: one began this year, one in 2004
  { station_id: '19912', name: 'Bichl', region: 'Bayern', latitude: 47.7236, longitude: 11.4161, elevation: 620, start_timestamp: '2026-08-01T00:00:00+00:00', end_timestamp: RUNNING_END },
  { station_id: '19913', name: 'Dietramszell', region: 'Bayern', latitude: 47.8, longitude: 11.55, elevation: 700, start_timestamp: '2004-01-01T00:00:00+00:00', end_timestamp: RUNNING_END },
  { station_id: '00198', name: 'Artern', region: 'Thüringen', latitude: 51.3745, longitude: 11.2915, elevation: 164, start_timestamp: '1991-01-01T00:00:00+00:00', end_timestamp: '2018-12-31T00:00:00+00:00' },
]

/** The answer of the list of the stations that have monthly values */
export const compareStationsAnswer = () => ({ stations: COMPARE_STATIONS })

const PROVIDER = {
  name_local: 'Deutscher Wetterdienst',
  copyright: '© Deutscher Wetterdienst (DWD), Climate Data Center (CDC)',
  attribution: 'Source: Deutscher Wetterdienst',
  license: { spdx_id: 'CC-BY-4.0', name: 'Creative Commons Attribution 4.0 International', url: 'https://creativecommons.org/licenses/by/4.0/' },
}

/** What differs between two stations of the made-up record: a temperature offset, a rain factor and a sun factor, by station */
const CHARACTER: Record<string, { offset: number, rain: number, sun: number, first: number, firstMonth?: number }> = {
  '01975': { offset: 0, rain: 1, sun: 1, first: 1936 },
  '03379': { offset: 0.4, rain: 1.25, sun: 1.1, first: 1954 },
  '00433': { offset: 0.8, rain: 0.7, sun: 1.05, first: 1991 },
  '05792': { offset: -8, rain: 2.6, sun: 1.3, first: 2008, firstMonth: 3 },
  '00198': { offset: 0.5, rain: 0.6, sun: 1.05, first: 1991 },
  '19912': { offset: 0.2, rain: 1.4, sun: 1.0, first: 2026 },
  '19913': { offset: 0.1, rain: 1.3, sun: 1.0, first: 2004 },
}

/** The seasonal curve of a measure at a station, for a month (1 to 12) and a year (a slow trend and a small wobble of the year) */
export function monthlyValue(station: string, measure: (typeof COMPARE_MEASURES)[number], year: number, month: number): number {
  const c = CHARACTER[station] ?? CHARACTER['01975']!
  const season = -Math.cos(((month - 0.5) / 12) * 2 * Math.PI)
  const wobble = Math.sin(year * 1.7 + month) * 0.4
  const trend = (year - 1990) * 0.03
  switch (measure.id) {
    case 'temperatureMean': return Number((9.5 + c.offset + trend + 9 * season + wobble).toFixed(2))
    case 'temperatureMax': return Number((13.5 + c.offset + trend + 9.5 * season + wobble).toFixed(2))
    case 'temperatureMin': return Number((5.5 + c.offset + trend + 8.5 * season + wobble).toFixed(2))
    case 'precipitation': return Number(((55 + 15 * (-season)) * c.rain * (1 + wobble / 4)).toFixed(1))
    case 'sunshine': return Number(((125 + 95 * season) * c.sun * (1 + wobble / 8)).toFixed(1))
    case 'frostDays': return Math.max(0, Math.round((8 - 9 * season) * Math.max(0, 1 - c.offset / 12) + wobble * 2 - trend))
    case 'summerDays': return Math.max(0, Math.round((season - 0.2) * 14 * (1 + c.offset / 6) + wobble * 2 + trend))
  }
}

export interface StatisticsOptions {
  /** The window as the request names it, `1991/2020` */
  timestamp: string
  /** The months a station lacks, by station: `[year, month]` of a month the answer holds as an incomplete group */
  gaps?: Record<string, [number, number][]>
  /** The stations the answer leaves out (a timeout that read none of them, `timeout-partial`) */
  unread?: string[]
  /** DWD did not deliver a file: the answer says so (`file-skipped`) */
  outage?: boolean
}

/** The answer of `/api/statistics` for the comparison's request: a series for each station and measure, a group for each month of the years the station has */
export function statisticsAnswer(stations: string[], options: StatisticsOptions): StatisticsResponse {
  const [from, to] = options.timestamp.split('/').map(Number) as [number, number]
  const unread = options.unread ?? []
  const series = stations.filter(id => !unread.includes(id)).flatMap(id => COMPARE_MEASURES.map((measure) => {
    const name = COMPARE_STATIONS.find(station => station.station_id === id)?.name ?? id
    const first = CHARACTER[id]?.first ?? 1991
    const groups: StatisticsGroup[] = []
    for (let year = Math.max(from, first); year <= to; year++) {
      for (let month = year === first ? (CHARACTER[id]?.firstMonth ?? 1) : 1; month <= 12; month++) {
        const lacks = options.gaps?.[id]?.some(([gapYear, gapMonth]) => gapYear === year && gapMonth === month)
        groups.push(lacks
          ? { year, month, mean: null, searched: 0, expected: 1, complete: false }
          : { year, month, mean: monthlyValue(id, measure, year, month), searched: 1, expected: 1, complete: true })
      }
    }
    const unit = measure.id.startsWith('temperature') ? '°C' : measure.id === 'precipitation' ? 'mm' : measure.id === 'sunshine' ? 'h' : '-'
    return { station_id: id, name, resolution: 'monthly', dataset: measure.dataset, parameter: measure.parameter, unit: 'unit', unit_symbol: unit, groups }
  }))
  return {
    metadata: {
      provider: PROVIDER,
      warnings: [
        ...(unread.length ? [{ code: 'timeout-partial', message: 'The answer is partial: the stations not read are listed.', stations: unread }] : []),
        ...(options.outage ? [{ code: 'file-skipped', message: 'DWD did not deliver a file.' }] : []),
      ],
    },
    series,
  } as unknown as StatisticsResponse
}

export interface EstimateOptions {
  /** No station lies all around the place: no value */
  empty?: boolean
  /** The years the stations surround the place in; all of the window's where none is said */
  years?: [number, number]
  /** The heights of the three stations used, and how far the first is from the place, in kilometres */
  heights?: [number, number, number]
  distance?: number
  /** The server left source data out of the estimate */
  leftOut?: boolean
}

/** The answer of `/api/interpolate` in `format=geojson` for a place: three stations, and monthly values like Hamburg's, a degree warmer */
export function interpolateAnswer(query: { timestamp?: string | null, parameters?: string | null }, options: EstimateOptions = {}): InterpolatedValuesGeoJsonResponse {
  const [from, to] = (query.timestamp ?? '1991/2020').split('/').map(Number) as [number, number]
  const [first, last] = options.years ?? [from, to]
  const heights = options.heights ?? [20, 60, 90]
  const stations = [['00001', 'Nord', options.distance ?? 12], ['00002', 'Ost', 25], ['00003', 'Süd', 31]].map(([station_id, name, distance], index) => ({ station_id: station_id as string, name: name as string, distance: distance as number, elevation: heights[index]! }))
  const asked = (query.parameters ?? '').split(',').map(parameter => parameter.split('/').at(-1))
  const values = COMPARE_MEASURES.filter(measure => asked.includes(measure.parameter)).flatMap((measure) => {
    const rows: InterpolatedValuesGeoJsonResponse['features'][number]['values'] = []
    for (let year = from; year <= to; year++) {
      for (let month = 1; month <= 12; month++) {
        const has = !options.empty && year >= first && year <= last
        rows.push({ parameter: measure.parameter, timestamp: `${year}-${String(month).padStart(2, '0')}-01T00:00:00.000000+00:00`, value: has ? monthlyValue('01975', measure, year, month) + (measure.temperature ? 1 : 0) : null, taken_station_ids: has ? stations.map(station => station.station_id) : [] })
      }
    }
    return rows
  })
  return {
    metadata: { provider: PROVIDER, warnings: [
      ...options.empty ? [{ code: 'point-not-surrounded', message: 'The stations do not surround the point.' }] : [],
      ...options.leftOut ? [{ code: 'source-data-left-out', message: 'Source data was left out.' }] : [],
    ] },
    features: [{ stations: options.empty ? [] : stations, values }],
  } as unknown as InterpolatedValuesGeoJsonResponse
}

/** The parameters a request names, as `monthly/<dataset>/<parameter>` (what the page asks for) */
export const REQUESTED_PARAMETERS = COMPARE_MEASURES.map(measureParameter).join(',')

/** Three stations of GHCN for the worldwide comparison (GH-5367): Hamburg is complete, New York reports no mean temperature, Tokyo few daily minima */
export const GHCN_COMPARE_STATIONS: Station[] = [
  { station_id: 'GM000010147', name: 'HAMBURG FUHLSBUETTEL', region: null, latitude: 53.6331, longitude: 9.9881, elevation: 11, wmo_id: '10147', start_timestamp: '1891-01-01T00:00:00+00:00', end_timestamp: null },
  { station_id: 'USW00094728', name: 'NY CITY CNTRL PARK', region: null, latitude: 40.7789, longitude: -73.9692, elevation: 43, wmo_id: '72506', start_timestamp: '1869-01-01T00:00:00+00:00', end_timestamp: null },
  { station_id: 'JA000047662', name: 'TOKYO', region: null, latitude: 35.6833, longitude: 139.7667, elevation: 36, wmo_id: '47662', start_timestamp: '1875-01-01T00:00:00+00:00', end_timestamp: null },
]

/** The list of the stations of GHCN as the app's server hands it out, as columns */
export function ghcnColumnsAnswer(stations: Station[] = GHCN_COMPARE_STATIONS) {
  const year = (timestamp: string | null | undefined) => timestamp ? Number(timestamp.slice(0, 4)) : null
  return {
    count: stations.length,
    retrieved_at: null,
    station_id: stations.map(station => station.station_id),
    latitude: stations.map(station => station.latitude),
    longitude: stations.map(station => station.longitude),
    first_year: stations.map(station => year(station.start_timestamp)),
    last_year: stations.map(station => year(station.end_timestamp)),
    name: stations.map(station => station.name),
    wmo_id: stations.map(station => station.wmo_id),
    elevation: stations.map(station => station.elevation),
  }
}

const GHCN_OFFSET: Record<string, number> = { GM000010147: 0, USW00094728: 3, JA000047662: 6 }
const GHCN_MEASURE: Record<string, string> = { temperature_air_mean_2m: 'temperatureMean', temperature_air_max_2m: 'temperatureMax', temperature_air_min_2m: 'temperatureMin', precipitation_amount: 'precipitation' }

/** The answer of `/api/statistics` for one of the four requests of the worldwide comparison */
export function ghcnStatisticsAnswer(query: { stations?: string | null, parameters?: string | null, timestamp?: string | null, aggregate?: string | null }): StatisticsResponse {
  const [from, to] = (query.timestamp ?? '').split('/').map(date => Number(date.slice(0, 4))) as [number, number]
  const aggregate = query.aggregate ?? 'mean'
  const names = (query.parameters ?? '').split(',').map(parameter => parameter.split('/').pop()!)
  const series = (query.stations ?? '').split(',').filter(Boolean).flatMap(id => names.flatMap((parameter) => {
    // New York reports no mean temperature: it has no series of it
    if (id === 'USW00094728' && parameter === 'temperature_air_mean_2m')
      return []
    const measure = COMPARE_MEASURES.find(entry => entry.id === GHCN_MEASURE[parameter])
    const groups = []
    for (let year = from; year <= to; year++) {
      for (let month = 1; month <= 12; month++) {
        // Tokyo's daily minimum is there in the first five years only
        const complete = !(id === 'JA000047662' && parameter === 'temperature_air_min_2m' && year >= from + 5)
        const offset = GHCN_OFFSET[id] ?? 0
        const warm = -Math.cos(((month - 0.5) / 12) * 2 * Math.PI)
        const value = aggregate === 'count'
          ? Math.max(0, Math.round(parameter === 'temperature_air_min_2m' ? 8 - 9 * warm - offset / 2 : 14 * (warm - 0.2) + offset))
          : measure?.id === 'precipitation' ? 60 + offset * 5 : 9 + offset + 9 * warm
        groups.push({ year, month, [aggregate]: complete ? Number(value.toFixed(2)) : null, searched: complete ? 30 : 12, expected: 30, complete })
      }
    }
    const unit = aggregate === 'count' ? '-' : parameter === 'precipitation_amount' ? 'mm' : '°C'
    const name = GHCN_COMPARE_STATIONS.find(station => station.station_id === id)?.name ?? id
    return [{ station_id: id, name, resolution: 'daily', dataset: 'data', parameter, unit: 'unit', unit_symbol: unit, groups }]
  }))
  return {
    metadata: { provider: { attribution: 'NOAA National Centers for Environmental Information', license: { spdx_id: 'CC0-1.0', name: 'Creative Commons Zero v1.0 Universal', url: 'https://creativecommons.org/publicdomain/zero/1.0/' } }, warnings: [] },
    series,
  } as unknown as StatisticsResponse
}
