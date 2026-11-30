import type { Station, Value } from '#shared/types/api'
import { timestampDate } from './timestamp'

// The rows of the answers of `GET /api/values` and `GET /api/stations` as the columns of the local tables of the Query page
// (GH-4554): one array per column, in the order of `VALUES_COLUMNS` and `STATIONS_COLUMNS` (utils/query-catalog.ts), ready to be
// made an Arrow table and loaded into DuckDB.

const text = (value: unknown): string | null => value === null || value === undefined ? null : String(value)
const number = (value: unknown): number | null => typeof value === 'number' && Number.isFinite(value) ? value : null
/** A timestamp of the API as a moment (UTC), null where it is none */
const moment = (value: unknown): Date | null => typeof value === 'string' ? timestampDate(value) : null

/** The columns of the long rows of a values answer */
export function valuesColumns(rows: readonly Value[]): Record<string, (string | number | Date | null)[]> {
  return {
    station_id: rows.map(row => text(row.station_id)),
    resolution: rows.map(row => text(row.resolution)),
    dataset: rows.map(row => text(row.dataset)),
    parameter: rows.map(row => text(row.parameter)),
    timestamp: rows.map(row => moment(row.timestamp)),
    value: rows.map(row => number(row.value)),
    quality_flags: rows.map(row => text(row.quality_flags)),
  }
}

/**
 * The stations of one or more lists as one: a station of two lists (the daily and the hourly one) is once, as the first list
 * has it. The lists are of different datasets, whose `resolution` and `dataset` the first row of a station names.
 */
export function mergeStations(lists: readonly (readonly Station[])[]): Station[] {
  const seen = new Set<string>()
  const merged: Station[] = []
  for (const list of lists) {
    for (const station of list) {
      if (seen.has(station.station_id))
        continue
      seen.add(station.station_id)
      merged.push(station)
    }
  }
  return merged
}

/** The columns of a station list */
export function stationsColumns(rows: readonly Station[]): Record<string, (string | number | Date | null)[]> {
  const any = (row: Station) => row as unknown as Record<string, unknown>
  return {
    resolution: rows.map(row => text(any(row).resolution)),
    dataset: rows.map(row => text(any(row).dataset)),
    station_id: rows.map(row => text(row.station_id)),
    start_timestamp: rows.map(row => moment(row.start_timestamp)),
    end_timestamp: rows.map(row => moment(row.end_timestamp)),
    latitude: rows.map(row => number(row.latitude)),
    longitude: rows.map(row => number(row.longitude)),
    elevation: rows.map(row => number(row.elevation)),
    name: rows.map(row => text(row.name)),
    region: rows.map(row => text(row.region)),
    wmo_id: rows.map(row => text(any(row).wmo_id)),
    wigos_id: rows.map(row => text(any(row).wigos_id)),
    icao_id: rows.map(row => text(any(row).icao_id)),
  }
}
