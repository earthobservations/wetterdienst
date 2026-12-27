import type { DataSettings } from '../types/data-settings.type'
import { requestUnitTargets } from './unit-targets'

/**
 * The request the Explorer makes (`GET /api/values`, `/api/interpolate` or `/api/summarize`), as one function of what the page holds (GH-4801): the table is
 * fetched with it, a download of the request is made from it, and the dialog "Get this data" writes the link, `curl`, Python and the command from it
 * (`utils/data-request.ts`), so that none of them can ask for something else than the table shows. Pure, so that a unit test calls it with plain values.
 */

export type ExplorerMode = 'station' | 'interpolation' | 'summary'

/** Each mode's endpoint, the name its values are saved under, and the mode itself */
export const EXPLORER_ENDPOINTS = {
  values: { endpoint: '/api/values', filename: 'values', mode: 'station' },
  interpolate: { endpoint: '/api/interpolate', filename: 'interpolated', mode: 'interpolation' },
  summarize: { endpoint: '/api/summarize', filename: 'summary', mode: 'summary' },
} as const

export function explorerEndpoint(mode: ExplorerMode) {
  if (mode === 'interpolation')
    return EXPLORER_ENDPOINTS.interpolate
  if (mode === 'summary')
    return EXPLORER_ENDPOINTS.summarize
  return EXPLORER_ENDPOINTS.values
}

export interface ExplorerQueryInput {
  mode: ExplorerMode
  parameterSelection: { provider?: string, network?: string, resolution?: string, dataset?: string, parameters: readonly string[] }
  /** The ids of the stations of a request for values */
  stationIds: readonly string[]
  /** The point of an estimate */
  point?: { latitude?: number, longitude?: number, elevation?: number }
  dateRange?: { startDate?: string, endDate?: string }
  settings: DataSettings
  /** The app settings the request reads: the readable names, the unit conversion and the unit of each type */
  app: { friendlyLabels: boolean, convertUnits: boolean, units: Record<string, string | undefined> }
  leadTime?: 'short' | 'long'
}

/**
 * The two search radii. Sent whatever they are, as every other setting is: the explorer starts them from the server's own (GH-2359), and one left out would be
 * the server's `WD_TS_ESTIMATE_RADIUS_*` rather than the one the box shows.
 */
function estimateRadii(settings: DataSettings): Record<string, number> {
  const radii: Record<string, number> = {}
  // a cleared number input is null rather than a number, which would be sent as an empty value
  const given = (value: number) => Number.isFinite(value)
  if (given(settings.stationDistanceHomogeneous))
    radii.estimate_radius_smooth = settings.stationDistanceHomogeneous
  if (given(settings.stationDistanceHeterogeneous))
    radii.estimate_radius_patchy = settings.stationDistanceHeterogeneous
  return radii
}

/**
 * The per-parameter radii that hold a number. A cleared input is NaN, which JSON writes as null and the backend refuses with a 422, so the parameter is
 * left out and the general radius applies.
 */
function stationDistancePerParameterGiven(settings: DataSettings): Record<string, number> {
  return Object.fromEntries(
    Object.entries(settings.useStationDistancePerParameter)
      .filter(([, value]) => typeof value === 'number' && Number.isFinite(value)),
  )
}

/** The query of the request the page's selection makes */
export function explorerQuery(input: ExplorerQueryInput): Record<string, any> {
  const { mode, parameterSelection: ps, settings, app } = input
  const base: Record<string, any> = {
    provider: ps.provider,
    network: ps.network,
    parameters: ps.parameters.map(parameter => `${ps.resolution}/${ps.dataset}/${parameter}`).join(','),
    // the readable names, unit conversion and unit targets are the app settings' (GH-3878): read at each request, so that a change on the settings page is in the
    // next one. An Explorer link that names its own wins
    humanize: settings.humanize ?? app.friendlyLabels,
    convert_units: settings.convertUnits ?? app.convertUnits,
  }
  if (input.leadTime)
    base.lead_time = input.leadTime

  // every unit type the settings page lists, the user's choice there, so the request asks for the same units on any server
  base.unit_targets = JSON.stringify(requestUnitTargets(app.units))

  if (input.dateRange?.startDate) {
    base.timestamp = input.dateRange.startDate
    if (input.dateRange.endDate)
      base.timestamp = `${input.dateRange.startDate}/${input.dateRange.endDate}`
  }

  if (mode === 'interpolation') {
    const query: Record<string, any> = {
      ...base,
      latitude: input.point?.latitude,
      longitude: input.point?.longitude,
      elevation: input.point?.elevation,
      estimate_nearby_radius: settings.useNearbyStationDistance,
    }
    const perParameter = stationDistancePerParameterGiven(settings)
    if (Object.keys(perParameter).length > 0)
      query.estimate_radius = JSON.stringify(perParameter)
    Object.assign(query, estimateRadii(settings))
    // Always send interpolation settings (backend has matching defaults)
    query.min_gain_of_value_pairs = settings.minGainOfValuePairs
    query.num_additional_stations = settings.numAdditionalStations
    return query
  }
  if (mode === 'summary') {
    // no estimate_nearby_radius: a summary takes the nearest station anyway, and the backend refuses it there (GH-2333)
    const query: Record<string, any> = {
      ...base,
      latitude: input.point?.latitude,
      longitude: input.point?.longitude,
      elevation: input.point?.elevation,
    }
    const perParameter = stationDistancePerParameterGiven(settings)
    if (Object.keys(perParameter).length > 0)
      query.estimate_radius = JSON.stringify(perParameter)
    Object.assign(query, estimateRadii(settings))
    query.min_gain_of_value_pairs = settings.minGainOfValuePairs
    query.num_additional_stations = settings.numAdditionalStations
    return query
  }
  // a `min_coverage` of 0 where no station is to be skipped, so that a server's own does not apply. A cleared box of the share is the default the box starts with
  const { skipThreshold } = settings
  const share = Number.isFinite(skipThreshold) || Number.isNaN(skipThreshold) ? skipThreshold : 0.95
  return {
    ...base,
    stations: input.stationIds.join(','),
    shape: settings.shape,
    ...(settings.skipEmpty ? { min_coverage: share, min_coverage_by: settings.skipCriteria } : { min_coverage: 0 }),
    drop_nulls: settings.dropNulls,
  }
}
