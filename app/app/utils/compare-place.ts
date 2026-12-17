import type { Station } from '#shared/types/api'
import type { PeriodYears } from './compare-rollup'
import type { Point } from './map-tool'
import type { NearStation } from './place-stations'
import { MIN_SHARED_YEARS } from './compare-rollup'
import { isReporting, NEAR_STATIONS_COUNT, stationsNear, withinReach } from './place-stations'

// Which station stands for a place in the comparison (GH-4826): the closest within `PLACE_REACH_KM` that still reports and whose record covers at least
// `MIN_SHARED_YEARS` full years of the period, since a station with fewer can give no figure. Where the closest is not that one, the page says so and names the
// closer one; where none has enough years, the closest is taken and the page says why there are no figures. The record is what the list says (its first and last
// month), not what the answer will hold: a station with gaps can still fail to give a figure.

/** The full years of the period (both ends in) that a station's record, as the list gives its first and last month, covers */
export function fullYearsInPeriod(station: Pick<Station, 'start_timestamp' | 'end_timestamp'>, period: PeriodYears): number {
  const start = station.start_timestamp ? new Date(station.start_timestamp) : null
  const end = station.end_timestamp ? new Date(station.end_timestamp) : null
  // a first year is full where the record starts on its 1 January; a last year where it ends in its December
  const first = start ? start.getUTCFullYear() + (start.getUTCMonth() === 0 && start.getUTCDate() === 1 ? 0 : 1) : Number.NEGATIVE_INFINITY
  const last = end ? end.getUTCFullYear() - (end.getUTCMonth() === 11 ? 0 : 1) : Number.POSITIVE_INFINITY
  return Math.max(0, Math.min(last, period.to) - Math.max(first, period.from) + 1)
}

/** The years of the period that are over: the running year is no year that can be paired */
function yearsOver(period: PeriodYears, now: number): number {
  return Math.max(0, Math.min(period.to, new Date(now).getUTCFullYear() - 1) - period.from + 1)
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
export function resolvePlace(place: Point, stations: readonly Station[], period: PeriodYears, now = Date.now()): PlaceResolution | null {
  const reporting = stations.filter(station => isReporting(station, now))
  const near = stationsNear(place, reporting, reporting.length).filter(entry => withinReach(entry.distanceKm))
  const closest = near[0]
  if (!closest)
    return null
  // a period with fewer than the years a figure needs that are over (it ends in the running year) cannot be judged by the records: it is no station's fault, and the closest stands
  if (yearsOver(period, now) < MIN_SHARED_YEARS)
    return { station: closest, closest, enough: true, passedOver: false }
  const chosen = near.find(entry => fullYearsInPeriod(entry.station, period) >= MIN_SHARED_YEARS)
  return chosen
    ? { station: chosen, closest, enough: true, passedOver: chosen !== closest }
    : { station: closest, closest, enough: false, passedOver: false }
}

/** The stations listed under a place: the nearest few, and the station in use where it is not among them (it is the one the page chose, so it is on the list) */
export function listedNear(place: Point, stations: readonly Station[], inUseId: string | null, count = NEAR_STATIONS_COUNT): NearStation<Station>[] {
  const reporting = stations.filter(station => isReporting(station))
  const nearest = stationsNear(place, reporting, count)
  if (!inUseId || nearest.some(entry => entry.station.station_id === inUseId))
    return nearest
  const used = stationsNear(place, reporting, reporting.length).find(entry => entry.station.station_id === inUseId)
  return used ? [...nearest, used] : nearest
}
