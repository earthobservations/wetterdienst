import type { InterpolationSettings, ServerSettings, ValuesSettings } from '#shared/types/api'
import type { DataSettings } from '~/types/data-settings.type'

// what `GET /api/interpolate` and `GET /api/summarize` take at most (the bounds of their query parameters)
export const MAX_STATION_DISTANCE = 200
export const MAX_ADDITIONAL_STATIONS = 20

function finite(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value)
}

/**
 * A search radius as the server reports it. One it holds as infinite, written "Infinity", is kept
 * as such: the request leaves a radius that is no finite number out, and the server's then applies,
 * where the explorer's own 40 or 20 km would be sent in its place.
 */
function radius(value: unknown): number | undefined {
  if (value === 'Infinity')
    return Number.POSITIVE_INFINITY
  // one past what a request may name is the server's own to apply, as an infinite one is
  if (finite(value))
    return value > MAX_STATION_DISTANCE ? Number.POSITIVE_INFINITY : value
  return undefined
}

/**
 * The explorer's settings as `GET /api/settings` reports them: the `values` block's for the values
 * settings, the `interpolate` block's for the interpolation and summary ones, which the `summarize`
 * block reports alike, both being read from the same `WD_TS_ESTIMATE_*` variables. The names and units are
 * not among them: they are the app settings', which every request names (GH-3878).
 *
 * Only the settings the explorer holds one value for. Each is checked, as a backend of another
 * version may answer otherwise: one the answer lacks, or holds where the explorer can't (a nearby
 * station distance that is off or infinite), is left out, and the explorer keeps its own.
 */
export function serverDataSettings(server: ServerSettings): Partial<DataSettings> {
  const values: Partial<ValuesSettings> = server.values ?? {}
  const geo: Partial<InterpolationSettings> = server.interpolate ?? {}
  const settings: Partial<DataSettings> = {}
  if (values.shape === 'long' || values.shape === 'wide')
    settings.shape = values.shape
  // null is the server skipping no station, a number the share it asks of one; an answer without the key says neither
  if (values.min_coverage === null)
    settings.skipEmpty = false
  if (finite(values.min_coverage)) {
    settings.skipEmpty = true
    settings.skipThreshold = values.min_coverage
  }
  if (values.min_coverage_by === 'min' || values.min_coverage_by === 'mean' || values.min_coverage_by === 'max')
    settings.skipCriteria = values.min_coverage_by
  if (typeof values.drop_nulls === 'boolean')
    settings.dropNulls = values.drop_nulls
  if (finite(geo.estimate_nearby_radius))
    settings.useNearbyStationDistance = geo.estimate_nearby_radius
  const homogeneous = radius(geo.estimate_radius_smooth)
  if (homogeneous !== undefined)
    settings.stationDistanceHomogeneous = homogeneous
  const heterogeneous = radius(geo.estimate_radius_patchy)
  if (heterogeneous !== undefined)
    settings.stationDistanceHeterogeneous = heterogeneous
  // a gain of 0 is no value a request may send, so the explorer keeps its own
  if (finite(geo.min_gain_of_value_pairs) && geo.min_gain_of_value_pairs > 0)
    settings.minGainOfValuePairs = geo.min_gain_of_value_pairs
  if (finite(geo.num_additional_stations))
    settings.numAdditionalStations = Math.min(geo.num_additional_stations, MAX_ADDITIONAL_STATIONS)
  return settings
}
