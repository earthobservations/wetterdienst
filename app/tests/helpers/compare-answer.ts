/**
 * What the generic API answers for the comparison of two stations (GH-4826): the stations that have the monthly values (`/api/stations` of
 * `monthly/climate_indices`) and `/api/statistics` by year and month, written as the API writes them. The values are made up, but have the
 * shape of the real ones: a seasonal curve, a station's own offset, the counts and sums that are zero where they must be.
 */
import type { Station, StatisticsGroup, StatisticsResponse } from '../../shared/types/api'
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

/** The parameters a request names, as `monthly/<dataset>/<parameter>` (what the page asks for) */
export const REQUESTED_PARAMETERS = COMPARE_MEASURES.map(measureParameter).join(',')
