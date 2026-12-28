// The comparison of the live example of the documentation (GH-5196): a station is left out and its readings are compared with an interpolation of
// them from the stations around it. The REST API cannot leave a station out, so the backend's rules are followed here, over the readings of every
// station within reach of the one left out: which stations count on a day (`core/interpolate.py`: listed on it, with a reading no check flags
// suspect, and able to answer at the height), the height correction (`core/util.py`), the natural neighbour weights and the rule for rain and
// snow. `tests/fixtures/live-compare.json` holds the answers to what the backend gives with the station left out. Pure.

import type { LiveData, LiveParameter, LiveRequest, LiveStation, ValuesAnswer } from './live-estimate'
import { LIVE_DATASET, valuesRequest, weightsAt } from './live-estimate'

/** A station nearer than this answers for the point by itself (`estimate_nearby_radius`), in km: it is left out with the station compared */
export const NEARBY_KM = 1

/** The temperature falls by this per metre of height (`_AIR_TEMPERATURE_LAPSE_RATE`), in °C */
const LAPSE_RATE = 0.0065

/** The heights the barometric formula is used for, in metres (`STATION_ELEVATIONS`) */
const PRESSURE_HEIGHTS = [-500, 9000] as const

/** The resolution of the example's readings */
const RESOLUTION = LIVE_DATASET.split('/')[0]!

/** How long after the end its station list states a station may still hold a daily reading (`_END_LAG_DEFAULT`), in days */
const END_LAG_DAYS = 2

/** Codes of `metadata.warnings` that say the readings are not all there, so that a day may be estimated from the wrong stations */
const INCOMPLETE = ['file-skipped', 'timeout-partial', 'rows-capped', 'answer-truncated']

/** The pressure the standard atmosphere expects at a height, in hPa (`standard_station_pressure`) */
const standardPressure = (metres: number) => 1013.25 * (1 - 2.25577e-5 * metres) ** 5.25588

/** A reading of a station as it would be at another height, or null where the station cannot be placed against it */
export function reduceToHeight(parameter: LiveParameter, value: number, station: number | null, target: number | null): number | null {
  if (target === null || parameter === 'precipitation_amount')
    return value
  if (station === null)
    return null
  if (parameter === 'temperature_air_mean_2m')
    return value - LAPSE_RATE * (target - station)
  if (station < PRESSURE_HEIGHTS[0] || station > PRESSURE_HEIGHTS[1])
    return null
  return value * (standardPressure(target) / standardPressure(station))
}

/** The resolutions below a day, at which something counts as having occurred with less of the weight (GH-5195) */
const SUBDAILY = ['1_minute', '5_minutes', '6_minutes', '10_minutes', '15_minutes', 'hourly', '6_hours', 'subdaily']

/** The share of the weight that the stations where something occurred need, by the resolution of the readings (GH-5195) */
export const occurrenceThreshold = (resolution: string) => SUBDAILY.includes(resolution) ? 0.3 : 0.5

/**
 * The rule for quantities that are zero when nothing occurred (`zero_inflated`): where the stations that recorded something have less of the
 * weight than `occurrenceThreshold` asks, the estimate is 0. A station that answers alone is taken as it is.
 */
export function occurrenceRule(parameter: LiveParameter, estimate: number, parts: readonly { value: number, weight: number }[], resolution = RESOLUTION): number {
  if (parameter !== 'precipitation_amount' || parts.length === 1)
    return estimate
  const occurred = parts.reduce((total, part) => total + (part.value > 0 ? part.weight : 0), 0)
  // short of it by no more than the rounding of the weights
  return occurred >= occurrenceThreshold(resolution) - 1e-9 ? estimate : 0
}

/**
 * The one request of a comparison: the readings of every station within reach of the station, `request` being the interpolation at it. With
 * the metadata, which names the unit.
 */
export function compareRequest(request: LiveRequest): { path: string, query: Record<string, string> } {
  const { path, query } = valuesRequest(request, [])
  return { path, query: { ...query, with_metadata: 'true' } }
}

/** Every day from the first to the last */
export function daysOf(start: string, end: string): string[] {
  const days: string[] = []
  for (let ms = Date.parse(`${start}T00:00:00Z`); ms <= Date.parse(`${end}T00:00:00Z`); ms += 86_400_000)
    days.push(new Date(ms).toISOString().slice(0, 10))
  return days
}

/** The days a station is listed for, by its station list: from its first to a little after its last */
function listedOn(row: { start_timestamp?: string | null, end_timestamp?: string | null }): (day: string) => boolean {
  const first = row.start_timestamp?.slice(0, 10) ?? ''
  const last = row.end_timestamp
    ? new Date(Date.parse(row.end_timestamp) + END_LAG_DAYS * 86_400_000).toISOString().slice(0, 10)
    : '9999-99-99'
  return day => day >= first && day <= last
}

export interface Comparison {
  data: LiveData
  /** The station compared, at distance 0 */
  station: LiveStation
  /** The other stations left out, as they would answer for it: within 1 km of it, or of its name under another id */
  alsoLeftOut: LiveStation[]
  /** The days whose reading of the station compared a check flags suspect */
  suspect: string[]
}

/**
 * The comparison of one station from the answer of `GET /api/values` for every station within reach of it. `request` is the interpolation at the
 * station, with the height the estimate is brought to. Null where the answer says that readings are missing from it.
 */
export function compare(request: LiveRequest, station: LiveStation, answer: ValuesAnswer): Comparison | null {
  const warnings = answer.metadata?.warnings ?? []
  if (warnings.some(warning => warning.code && INCOMPLETE.includes(warning.code)))
    return null
  const readings: LiveData['readings'] = {}
  // what a check flags suspect is shown as measured, and no estimate is made of it (`leave_out_suspect`)
  const usable: LiveData['readings'] = {}
  for (const row of answer.values) {
    const day = row.timestamp.slice(0, 10)
    ;(readings[row.station_id] ??= {})[day] = row.value
    ;(usable[row.station_id] ??= {})[day] = /(?:^|,)suspect:/.test(row.quality_flags ?? '') ? null : row.value
  }
  const rows = new Map((answer.stations ?? []).map(row => [row.station_id, row]))
  const others = [...rows.values()]
    .filter(row => row.station_id !== station.id && typeof row.distance === 'number')
    .map(row => ({
      station: { id: row.station_id, name: row.name, latitude: row.latitude, longitude: row.longitude, elevation: row.elevation, distance: row.distance! },
      listed: listedOn(row),
    }))
    .sort((a, b) => a.station.distance - b.station.distance)
  const answersForIt = (other: LiveStation) => other.distance < NEARBY_KM || other.name === station.name
  const alsoLeftOut = others.map(other => other.station).filter(answersForIt)
  const candidates = others.filter(other => !answersForIt(other.station))

  const used = new Set<string>()
  const estimates = daysOf(request.start, request.end).map((date) => {
    const available = candidates.flatMap(({ station: other, listed }) => {
      const reading = listed(date) ? usable[other.id]?.[date] ?? null : null
      const value = reading === null ? null : reduceToHeight(request.parameter, reading, other.elevation, request.elevation)
      return value === null ? [] : [{ station: other, value }]
    })
    const weights = weightsAt(request, available.map(part => part.station))
    const parts = available.flatMap((part, index) => weights?.[index] ? [{ ...part, weight: weights[index]! }] : [])
    if (!parts.length)
      return { date, value: null, taken: [] }
    const blend = parts.reduce((total, part) => total + part.value * part.weight, 0)
    for (const part of parts)
      used.add(part.station.id)
    // to the four decimals the backend rounds to
    const value = Math.round(occurrenceRule(request.parameter, blend, parts) * 1e4) / 1e4 || 0
    return { date, value, taken: parts.map(part => part.station.id) }
  })

  const compared = { ...station, distance: 0 }
  // the stations with a part in some day; where none has one, those with a reading, to show where they stand
  const shown = candidates
    .map(candidate => candidate.station)
    .filter(other => used.size ? used.has(other.id) : Object.values(readings[other.id] ?? {}).some(value => value !== null))
  const provider = answer.metadata?.provider
  return {
    station: compared,
    alsoLeftOut,
    suspect: daysOf(request.start, request.end).filter(date => (readings[station.id]?.[date] ?? null) !== null && usable[station.id]?.[date] === null),
    data: {
      estimates,
      stations: [compared, ...alsoLeftOut, ...shown],
      readings,
      unit: answer.metadata?.parameters?.[0]?.unit_symbol ?? '',
      attribution: provider?.attribution ?? '',
      license: provider?.license ?? null,
      processingNote: answer.metadata?.processing_note ?? '',
      warnings: [],
      warningCodes: [],
      leftOut: [station.id, ...alsoLeftOut.map(other => other.id)],
    },
  }
}

export interface Difference {
  /** The mean absolute difference between measured and estimated */
  mean: number
  /** The days that have both, which the mean is over */
  days: number
}

export function meanDifference(comparison: Comparison): Difference | null {
  const measured = comparison.data.readings[comparison.station.id] ?? {}
  const differences = comparison.data.estimates.flatMap(({ date, value }) => {
    const reading = comparison.suspect.includes(date) ? null : measured[date] ?? null
    return value === null || reading === null ? [] : [Math.abs(value - reading)]
  })
  return differences.length ? { mean: differences.reduce((a, b) => a + b, 0) / differences.length, days: differences.length } : null
}

/** "0.6 °C off on average", or what stands for a difference too small to write with one decimal */
export function differenceText({ mean }: Difference, unit: string): string {
  return `${mean && mean < 0.05 ? 'less than 0.1' : mean.toFixed(1)} ${unit} off on average`
}
