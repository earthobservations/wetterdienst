import type { DataSettings } from '../types/data-settings.type'
import { MAX_ADDITIONAL_STATIONS, MAX_STATION_DISTANCE } from './server-settings'

/**
 * The settings of the values, interpolation and summary requests in the Explorer's address (GH-4842), beside the `shape`, `skipEmpty` and `dropNulls` it
 * always writes. Each is named as the page names it, and written only where it is not the server's own, so that a link pins no default. Read back with the
 * bounds `GET /api/values`, `/interpolate` and `/summarize` take; a value outside them is ignored.
 */

type NumberKey = 'skipThreshold' | 'useNearbyStationDistance' | 'stationDistanceHomogeneous' | 'stationDistanceHeterogeneous' | 'minGainOfValuePairs' | 'numAdditionalStations'

const NUMBERS: Record<NumberKey, (value: number) => boolean> = {
  skipThreshold: value => value > 0 && value <= 1,
  useNearbyStationDistance: value => value >= 0,
  stationDistanceHomogeneous: value => value >= 0 && value <= MAX_STATION_DISTANCE,
  stationDistanceHeterogeneous: value => value >= 0 && value <= MAX_STATION_DISTANCE,
  minGainOfValuePairs: value => value > 0 && value <= 1,
  numAdditionalStations: value => Number.isInteger(value) && value >= 0 && value <= MAX_ADDITIONAL_STATIONS,
}
const NUMBER_KEYS = Object.keys(NUMBERS) as NumberKey[]

/** `parameter:km`, comma-separated */
const PER_PARAMETER = 'stationDistancePerParameter'

// a repeated key arrives as an array, and the first one counts
function textOf(value: unknown): string {
  return String((Array.isArray(value) ? value[0] : value) ?? '')
}

// `Number` and not `parseFloat`, which would read `10km` as 10, and not `Number('')`, which is 0
function numberOf(text: string): number {
  return text.trim() === '' ? Number.NaN : Number(text)
}

/**
 * The radii of the selection's parameters: one named for any other changes no number. Spelled exactly as the parameter is: the backend refuses `Precipitation_Amount`
 */
export function selectedRadii(radii: Record<string, number>, parameters: readonly string[]): Record<string, number> {
  return Object.fromEntries(Object.entries(radii).filter(([name]) => parameters.includes(name)))
}

/**
 * What a link names of these settings, without whatever is unknown or malformed. The radii per parameter are taken as named: which parameters are selected is known
 * only once the selection has been checked against the network (a link may name none, which selects all), and `selectedRadii` then drops the others
 */
export function addressSettings(query: Record<string, unknown>): Partial<DataSettings> {
  const settings: Partial<DataSettings> = {}
  for (const key of NUMBER_KEYS) {
    const value = numberOf(textOf(query[key]))
    if (Number.isFinite(value) && NUMBERS[key](value))
      settings[key] = value
  }
  const criteria = textOf(query.skipCriteria)
  if (criteria === 'min' || criteria === 'mean' || criteria === 'max')
    settings.skipCriteria = criteria

  const radii: [string, number][] = []
  for (const entry of textOf(query[PER_PARAMETER]).split(',')) {
    const [name = '', distance = '', ...rest] = entry.split(':')
    const value = numberOf(distance)
    if (!rest.length && name && Number.isFinite(value) && NUMBERS.stationDistanceHomogeneous(value))
      radii.push([name, value])
  }
  if (radii.length)
    settings.useStationDistancePerParameter = Object.fromEntries(radii)
  return settings
}

/**
 * The query of these settings: each that is not the server's own (`defaults`), and each that `pinned` holds, which is asked while the server's answer is not
 * in yet. A box that holds no number (cleared, or a radius the server holds as infinite) is sent by no request, and is not written.
 */
export function settingsAddress(
  settings: DataSettings,
  defaults: DataSettings,
  parameters: readonly string[],
  pinned: (key: keyof DataSettings) => boolean = () => false,
): Record<string, string> {
  const query: Record<string, string> = {}
  for (const key of NUMBER_KEYS) {
    const value = settings[key]
    if (Number.isFinite(value) && (value !== defaults[key] || pinned(key)))
      query[key] = String(value)
  }
  if (settings.skipCriteria !== defaults.skipCriteria || pinned('skipCriteria'))
    query.skipCriteria = settings.skipCriteria

  const radii = Object.entries(selectedRadii(settings.useStationDistancePerParameter, parameters))
    .filter(([, value]) => Number.isFinite(value))
    .map(([name, value]) => `${name}:${value}`)
  if (radii.length)
    query[PER_PARAMETER] = radii.join(',')
  return query
}
