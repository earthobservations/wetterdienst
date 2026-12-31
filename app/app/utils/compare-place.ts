import type { Station } from '#shared/types/api'
import type { PeriodYears } from './compare-rollup'
import type { Point } from './map-tool'
import type { NearStation } from './place-stations'
import { MIN_SHARED_YEARS } from './compare-rollup'
import { isReporting, NEAR_STATIONS_COUNT, stationsNear, withinReach } from './place-stations'

// Which station stands for a place in the comparison (GH-4826): the closest within `PLACE_REACH_KM` that still reports and whose record covers at least
// `MIN_SHARED_YEARS` full years of the period, since a station with fewer can give no figure. Where the closest is not that one, the page says so and names the
// closer one; where none has enough years, the closest is taken and the page says why most figures are missing. The record is that of the monthly climate indices
// list (its first and last month), which holds the temperatures and the counts of frost and summer days: a station with a longer rain record is judged by that, and
// the page does not say it has no figure at all. It is what the list says, not what the answer will hold: a station with gaps can still fail to give a figure.

/** The full years of the period (both ends in) that a station's record, as the list gives its first and last month, covers */
export function fullYearsInPeriod(station: Pick<Station, 'start_timestamp' | 'end_timestamp'>, period: PeriodYears, now = Date.now()): number {
  const start = station.start_timestamp ? new Date(station.start_timestamp) : null
  const end = station.end_timestamp ? new Date(station.end_timestamp) : null
  // a first year is full where the record starts on its 1 January; a last year where it ends in its December
  const first = start ? start.getUTCFullYear() + (start.getUTCMonth() === 0 && start.getUTCDate() === 1 ? 0 : 1) : Number.NEGATIVE_INFINITY
  // the running year is never full, whatever the list says of a record that has no end
  const last = Math.min(end ? end.getUTCFullYear() - (end.getUTCMonth() === 11 ? 0 : 1) : Number.POSITIVE_INFINITY, new Date(now).getUTCFullYear() - 1)
  return Math.max(0, Math.min(last, period.to) - Math.max(first, period.from) + 1)
}

/**
 * The years of the period that are over: the running year is no year that can be paired, and until DWD has published the December of the year that has just ended
 * (the list still ends in November) neither is that: the last year over is the newest the stations have whole
 */
function yearsOver(period: PeriodYears, stations: readonly Station[], now: number): number {
  const clock = new Date(now).getUTCFullYear() - 1
  const newest = Math.max(...stations.map(station => lastFullYear(station, now)))
  return Math.max(0, Math.min(period.to, clock, newest) - period.from + 1)
}

/** The last full year of a station's record, the running year left out */
function lastFullYear(station: Pick<Station, 'end_timestamp'>, now: number): number {
  const end = station.end_timestamp ? new Date(station.end_timestamp) : null
  return Math.min(end ? end.getUTCFullYear() - (end.getUTCMonth() === 11 ? 0 : 1) : Number.POSITIVE_INFINITY, new Date(now).getUTCFullYear() - 1)
}

export interface PlaceResolution {
  /** The station that stands for the place */
  station: NearStation<Station>
  /** The closest station that still reports, within reach, whatever its record */
  closest: NearStation<Station>
  /** Whether a station with enough years was found: without one the closest is taken, and has no figures */
  enough: boolean
  /** Whether a closer station was passed over because its record is too short for the period */
  passedOver: boolean
}

/** The station that stands for a place over a period, or null where none that still reports is within reach */
export function resolvePlace(place: Point, stations: readonly Station[], period: PeriodYears, now = Date.now(), needed = MIN_SHARED_YEARS): PlaceResolution | null {
  const reporting = stations.filter(station => isReporting(station, now))
  const near = stationsNear(place, reporting, reporting.length).filter(entry => withinReach(entry.distanceKm))
  const closest = near[0]
  if (!closest)
    return null
  // a period with fewer than the years a figure needs that are over (it ends in the running year) cannot be judged by the records: it is no station's fault, and the closest stands
  if (yearsOver(period, reporting, now) < needed)
    return { station: closest, closest, enough: true, passedOver: false }
  const chosen = near.find(entry => fullYearsInPeriod(entry.station, period, now) >= needed)
  return chosen
    ? { station: chosen, closest, enough: true, passedOver: chosen !== closest }
    : { station: closest, closest, enough: false, passedOver: false }
}

/**
 * The stations listed under a place: the nearest few, and the stations that matter and are not among them, the one in use and the one the page would choose (the reader
 * who tries another must be able to come back), in the order of their distance
 */
export function listedNear(place: Point, stations: readonly Station[], keepIds: readonly (string | null | undefined)[], count = NEAR_STATIONS_COUNT, now = Date.now()): NearStation<Station>[] {
  const reporting = stations.filter(station => isReporting(station, now))
  const nearest = stationsNear(place, reporting, count)
  const missing = keepIds.filter((id): id is string => !!id && !nearest.some(entry => entry.station.station_id === id))
  if (!missing.length)
    return nearest
  const extra = stationsNear(place, reporting, reporting.length).filter(entry => missing.includes(entry.station.station_id))
  return [...nearest, ...extra]
}

/** How far the height of the weather station that stands for a place, or a position, may be from the closest station's, in metres */
const WEATHER_STATION_HEIGHT_M = 150

/** How far a station's height is from another's, in metres: a height that is not given counts as not off */
function heightOff(station: { elevation?: number | null }, reference: { elevation?: number | null }): number {
  return station.elevation != null && reference.elevation != null ? Math.abs(station.elevation - reference.elevation) : 0
}

/**
 * The station that stands for a place, or the reader's position, worldwide (GH-5367): the closest with a record long enough, or the closest such station with a WMO
 * number, which is a weather station and reports the temperatures, unlike many rain gauges. The weather station is taken where its height differs from that of the
 * closest station of all by at most 150 m (about 1 K), or by no more than the other's. Where no record is long enough, it is the closest of all.
 */
export function resolveWeatherPlace(place: Point, stations: readonly Station[], period: PeriodYears, now = Date.now(), needed = MIN_SHARED_YEARS): PlaceResolution | null {
  const other = resolvePlace(place, stations, period, now, needed)
  const weather = resolvePlace(place, stations.filter(station => station.wmo_id), period, now, needed)
  if (!other || !weather?.enough)
    return other
  const reference = other.closest.station
  const off = heightOff(weather.station.station, reference)
  return off <= WEATHER_STATION_HEIGHT_M || off <= heightOff(other.station.station, reference) ? weather : other
}

/** Why the station that stands for a place is not a closer one: that one has no WMO number, or too short a record; or no record is long enough */
export type PlaceNote = { kind: 'wmo' | 'closer', closer: NearStation<Station> } | { kind: 'short' } | null

/**
 * What is said of the station that stands for a place or a position, so that both say the same. `all` is what all stations make of it, where the one found was
 * looked for among a part of them (worldwide, GH-5367)
 */
export function placeNote(found: PlaceResolution, all: PlaceResolution | null): PlaceNote {
  // a station was preferred for its WMO number: the closer one is named as passed over for that, or nothing would say why
  const nearer = found.enough && !found.passedOver ? all : null
  if (nearer && nearer.station.station.station_id !== found.station.station.station_id && !nearer.station.station.wmo_id)
    return { kind: 'wmo', closer: nearer.station }
  if (!found.enough)
    return { kind: 'short' }
  // the closer one may be passed over for its short record with no WMO number to tell it by: the look at all of them says so
  const passed = found.passedOver ? found : nearer?.passedOver ? nearer : null
  return passed ? { kind: 'closer', closer: passed.closest } : null
}
