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
 * The rows of a dataset's wide table from the long rows of its values: a row for each station and timestamp that has a value (or a
 * null) of any of the parameters asked for, a column for each of them (`parameters`, the order of the table's columns), by station
 * and time. The same value twice is the last. A parameter of the rows that is not among `parameters` is no column and is left out.
 */
export function wideRows(rows: readonly Value[], parameters: readonly string[]): Record<string, (string | number | Date | null)[]> {
  const columns = new Map(parameters.map(parameter => [parameter, new Map<string, number | null>()]))
  const groups = new Map<string, { station: string | null, resolution: string | null, dataset: string | null, at: Date | null }>()
  for (const row of rows) {
    const at = moment(row.timestamp)
    const key = `${row.station_id}\u0000${at ? at.getTime() : ''}`
    if (!groups.has(key))
      groups.set(key, { station: text(row.station_id), resolution: text(row.resolution), dataset: text(row.dataset), at })
    columns.get(String(row.parameter))?.set(key, number(row.value))
  }
  const order = [...groups.entries()].sort(([, a], [, b]) => (a.station ?? '') < (b.station ?? '') ? -1 : (a.station ?? '') > (b.station ?? '') ? 1 : (a.at?.getTime() ?? 0) - (b.at?.getTime() ?? 0))
  return {
    station_id: order.map(([, group]) => group.station),
    resolution: order.map(([, group]) => group.resolution),
    dataset: order.map(([, group]) => group.dataset),
    timestamp: order.map(([, group]) => group.at),
    ...Object.fromEntries([...columns.entries()].map(([parameter, held]) => [parameter, order.map(([key]) => held.get(key) ?? null)])),
  }
}

/** What the lists say of the record they are of, not of the station: the first copy's is the one kept, an empty field of it is no gap to fill from another list */
const OF_THE_LIST = new Set(['resolution', 'dataset', 'start_timestamp', 'end_timestamp'])
const POSITION = new Set(['latitude', 'longitude'])
const isEmpty = (value: unknown) => value === null || value === undefined || value === ''

/**
 * The stations of one or more lists as one: a station of two lists (the daily and the hourly one) is once, as the first list
 * has it, whose `resolution` and `dataset` the row names. A field the first copy leaves empty (a `wmo_id`, `wigos_id` or `icao_id` that
 * only a later list fills, a name, a region) is filled from the first later copy that has it (GH-4713), in a row of its own: the
 * lists are held for the visit and are never changed. The span of a record (`start_timestamp`, `end_timestamp`, whose null says the
 * record goes on) is the list's, not the station's, and is not filled.
 */
export function mergeStations(lists: readonly (readonly Station[])[]): Station[] {
  const at = new Map<string, number>()
  const merged: Station[] = []
  for (const list of lists) {
    for (const station of list) {
      const kept = at.get(station.station_id)
      if (kept === undefined) {
        at.set(station.station_id, merged.length)
        merged.push(station)
        continue
      }
      const first = merged[kept] as unknown as Record<string, unknown>
      const later = station as unknown as Record<string, unknown>
      // the point is one thing: the latitude of one list is not mixed with the longitude of another, so it is filled only where the first has neither (the elevation is a field of its own)
      const position = ['latitude', 'longitude'].every(key => isEmpty(first[key]) && !isEmpty(later[key])) ? ['latitude', 'longitude'] : []
      const fill = [...Object.keys(later).filter(key => !OF_THE_LIST.has(key) && !POSITION.has(key) && isEmpty(first[key]) && !isEmpty(later[key])), ...position]
      if (fill.length)
        merged[kept] = { ...first, ...Object.fromEntries(fill.map(key => [key, later[key]])) } as unknown as Station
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
