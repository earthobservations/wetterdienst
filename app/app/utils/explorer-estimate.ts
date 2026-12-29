// What the Explorer's map of an interpolation or a summary shows (GH-5204): the stations an answer took at one timestamp, the one request that
// brings their positions, heights and readings, and each one's weight. The weights are worked out from the positions as the backend does
// (`live-estimate.ts`), of the stations the answer names, which are those with a weight: leaving out the others changes none of them, so the
// height correction, the rule for rain and the nearby-station rule change the value and not the weights. Pure.

import type { LiveMode } from './live-estimate.ts'
import { sharesOf } from './live-estimate.ts'
import { distanceKm } from './map-tool'

/** A row of `/api/interpolate` or `/api/summarize` */
export interface EstimateRow {
  timestamp: string
  resolution: string
  dataset: string
  parameter: string
  value: number | null
  taken_station_id?: string | null
  taken_station_ids?: readonly string[] | null
  /** A summary's distance to its station, in km */
  distance?: number | null
}

/** A station as `/api/values` names it with `with_stations` */
export interface AnswerStation {
  station_id: string
  name: string
  latitude: number
  longitude: number
  elevation?: number | null
}

/** The part of the answer of `/api/values` that is read */
export interface StationsAnswer {
  stations?: AnswerStation[]
  metadata?: { data_updated_at?: string | null }
  values: { station_id: string, resolution?: string, dataset?: string, parameter?: string, timestamp: string, value: number | null }[]
}

/**
 * The most stations asked for at a timestamp that took none, which shows those the answer took at other times; a timestamp with a value
 * asks for its own, which the answer bounds.
 */
export const OTHER_STATIONS = 12

export const parameterKey = (row: { resolution: string, dataset: string, parameter: string }) => `${row.resolution}/${row.dataset}/${row.parameter}`

/** The ids of the stations a row's value was made of */
export function takenOf(row: EstimateRow): string[] {
  if (row.value === null)
    return []
  return row.taken_station_ids ? [...row.taken_station_ids] : row.taken_station_id ? [row.taken_station_id] : []
}

/** The rows of each parameter, in the order of their first row, each in time order */
export function seriesOf(rows: readonly EstimateRow[]): Map<string, EstimateRow[]> {
  const series = new Map<string, EstimateRow[]>()
  for (const row of rows) {
    const key = parameterKey(row)
    let of = series.get(key)
    if (!of)
      series.set(key, of = [])
    of.push(row)
  }
  for (const of of series.values())
    of.sort((a, b) => Date.parse(a.timestamp) - Date.parse(b.timestamp))
  return series
}

/**
 * The stations a parameter's rows took at any time, at most `OTHER_STATIONS`: those of the times nearest the row at `from` first, which are the
 * ones that were there when it has no value.
 */
export function takenAtAnyTime(series: readonly EstimateRow[], from = 0): string[] {
  const ids = new Set<string>()
  for (let away = 0; away < series.length; away++) {
    for (const row of away ? [series[from - away], series[from + away]] : [series[from]]) {
      for (const id of row ? takenOf(row) : []) {
        ids.add(id)
        if (ids.size === OTHER_STATIONS)
          return [...ids]
      }
    }
  }
  return [...ids]
}

/** What of the query behind the rows says which readings are meant: the same source, names and units */
const KEPT = ['provider', 'network', 'humanize', 'convert_units', 'unit_targets', 'lead_time'] as const

/** The one request of a timestamp: the readings of the stations then, with their positions and heights */
export function stationsRequest(query: Record<string, unknown>, row: EstimateRow, ids: readonly string[]): { path: string, query: Record<string, unknown> } {
  return {
    path: '/api/values',
    query: {
      ...Object.fromEntries(KEPT.flatMap(key => query[key] === undefined ? [] : [[key, query[key]]])),
      parameters: parameterKey(row),
      stations: ids.join(','),
      timestamp: row.timestamp,
      // one row for a station, whatever a server's own settings are, and no station passed over for its gaps
      shape: 'long',
      min_coverage: 0,
      with_stations: true,
    },
  }
}

/**
 * The request for the stations of `ids` that the readings' answer does not name, as it names only those with a row: one without a reading at
 * the time. `GET /api/stations` by their ids.
 */
export function unnamedRequest(query: Record<string, unknown>, row: EstimateRow, ids: readonly string[], answer: StationsAnswer): { path: string, query: Record<string, unknown> } | null {
  const named = new Set((answer.stations ?? []).map(station => station.station_id))
  const missing = ids.filter(id => !named.has(id))
  return missing.length
    ? { path: '/api/stations', query: { provider: query.provider, network: query.network, parameters: parameterKey(row), stations: missing.join(',') } }
    : null
}

/** The sources whose list states 0 m where it does not know the height, as the backend's `ELEVATION_ZERO_IS_UNKNOWN` names them */
const ZERO_IS_UNKNOWN = ['noaa/ghcn']

/** A height a station list gives: none for no number, a missing-value code such as -999, or the 0 of a list that states it for unknown */
export const stationHeight = (elevation: number | null | undefined, source = '') => elevation === null || elevation === undefined || elevation < -500 || elevation > 9000 || (elevation === 0 && ZERO_IS_UNKNOWN.includes(source)) ? null : elevation

export interface EstimateStation {
  id: string
  /** Empty where the stations' answer does not name it */
  name: string
  /** Null where the stations' answer has no position for it */
  latitude: number | null
  longitude: number | null
  elevation: number | null
  /** km from the point */
  distance: number | null
  /** Its reading at the timestamp, as measured, or null */
  reading: number | null
  /** The value was made of it */
  taken: boolean
  /** Of an interpolation's taken station its share, or null where the positions give none */
  weight: number | null
}

/**
 * The stations of one row: those its value was made of, or where it has none the ids asked for, nearest first. `answer` is that of
 * `stationsRequest` for the same ids.
 */
export function stationsOf(mode: LiveMode, point: { latitude: number, longitude: number }, row: EstimateRow, ids: readonly string[], answer: StationsAnswer, source = ''): EstimateStation[] {
  const taken = new Set(takenOf(row))
  // the first row of a station, where a list has one for each dataset
  const listed = new Map([...answer.stations ?? []].reverse().map(station => [station.station_id, station]))
  const moment = Date.parse(row.timestamp)
  const readings = new Map(answer.values.flatMap(reading => Date.parse(reading.timestamp) === moment ? [[reading.station_id, reading.value] as const] : []))
  const stations = ids.map((id): EstimateStation => {
    const station = listed.get(id)
    const measured = station ? distanceKm(point, station) : null
    return {
      id,
      name: station?.name ?? '',
      latitude: station?.latitude ?? null,
      longitude: station?.longitude ?? null,
      elevation: stationHeight(station?.elevation, source),
      // a summary's row states its own distance
      distance: mode === 'summary' && taken.has(id) ? row.distance ?? measured : measured,
      reading: readings.get(id) ?? null,
      taken: taken.has(id),
      weight: null,
    }
  })
  if (mode === 'interpolation' && taken.size) {
    const placed = stations.filter((station): station is EstimateStation & { latitude: number, longitude: number } => station.taken && station.latitude !== null && station.longitude !== null)
    // all of them, or the weights of the rest would be other than the answer's
    const shares = placed.length === taken.size ? sharesOf(point, placed) : null
    // a station the answer names has a weight: where one comes out with none, the positions are not the answer's, and none is told
    if (shares && shares.every(share => share.weight > 0)) {
      for (const station of placed)
        station.weight = shares.find(share => share.id === station.id)!.weight
    }
  }
  return stations.sort((a, b) => (a.distance ?? Infinity) - (b.distance ?? Infinity))
}

/**
 * Whether the estimate is 0 by the rule for rain and snow, as the row, the readings and the weights show it: an interpolation of 0 although a
 * station it was made of recorded something, and those that did hold less than half of the weight, as they do wherever the rule applies (its
 * thresholds are 0.3 and 0.5). A temperature that comes out at 0 by its height correction has its weight where the readings are.
 */
export function zeroedByRule(mode: LiveMode, row: EstimateRow, stations: readonly EstimateStation[]): boolean {
  const taken = stations.filter(station => station.taken)
  if (mode !== 'interpolation' || row.value !== 0 || taken.length < 2)
    return false
  if (!taken.every(station => station.reading !== null && station.reading >= 0 && station.weight !== null))
    return false
  const recorded = taken.filter(station => station.reading! > 0)
  return recorded.length > 0 && recorded.reduce((sum, station) => sum + station.weight!, 0) < 0.5
}
