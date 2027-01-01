import type { Station, StationsResponse, StatisticsResponse } from '#shared/types/api'
import type { ClimateNormal, Reference } from './climate-rules'
import { MEAN_COMPLETENESS, monthNormalOf } from './climate-rules'
import { fetchStripesStations, hasLongRecord } from './stripes-source'

// The climate of a place (GH-4791): what the page asks `statistics` for, and what it makes of the answers, for one station of DWD's daily observations or of
// NOAA's GHCN daily. The months are `statistics`' own groups (`by=year,month`), and the page makes the normals of them (`normalsOf`, under `climate-rules.ts`).
// Where `statistics` answers normals itself (`reference`, `normals=true`), those queries and `normalsOf` are what changes: the page reads only `Normals`.
// GHCN has a mean temperature (TAVG) at few stations and for parts of their records, so its monthly mean is the midpoint of the mean daily maximum and
// minimum, as in the climate stripes (GH-4078); TAVG is read only where a station has no month with both, and the two are never in one series. A value NOAA flags as
// suspect counts as missing, as in the comparison (GH-5367).

export type ClimateFetch = <T>(url: string, options?: { query?: Record<string, string>, signal?: AbortSignal }) => Promise<T>

export type ClimateSource = 'dwd' | 'ghcn'
export const NETWORKS = { dwd: { provider: 'dwd', network: 'observation' }, ghcn: { provider: 'noaa', network: 'ghcn' } } as const
export const DATASETS = { dwd: 'daily/climate_summary', ghcn: 'daily/data' } as const

/** Whether the provider did not deliver a file of what was asked (`file-skipped`): what is missing is then no fact about a station */
export const wasSkipped = (answer: unknown) => !!(answer as { metadata?: { warnings?: { code: string }[] } }).metadata?.warnings?.some(warning => warning.code === 'file-skipped')

/** The stations offered: DWD's whose record can hold ten years, closed ones too; of GHCN the list of the climate stripes (a long temperature record, still reporting) */
export async function fetchClimateStations(fetch: ClimateFetch, source: ClimateSource): Promise<{ stations: Station[], outage: boolean }> {
  if (source === 'ghcn')
    return { stations: await fetchStripesStations(fetch, 'ghcn', 'temperature'), outage: false }
  const answer = await fetch<StationsResponse>('/api/stations', { query: { ...NETWORKS.dwd, parameters: `${DATASETS.dwd}/temperature_air_mean_2m`, all: 'true' } })
  return { stations: (answer.stations ?? []).filter(hasLongRecord), outage: wasSkipped(answer) }
}

export function climateQuery(source: ClimateSource, station: string, parameters: readonly string[], query: Record<string, string>): Record<string, string> {
  return {
    ...NETWORKS[source],
    parameters: parameters.map(name => `${DATASETS[source]}/${name}`).join(','),
    stations: station,
    // GHCN daily asks for a window: from before its first reading to the end of the running year, whose year is then never complete
    ...(source === 'ghcn' ? { plausibility_source: 'hard', timestamp: `1700-01-01/${new Date().getUTCFullYear()}-12-31` } : {}),
    ...query,
    format: 'json',
  }
}

export function monthlyTemperatureQuery(source: ClimateSource, station: string): Record<string, string> {
  const kinds = source === 'ghcn' ? ['min', 'max'] : ['min', 'mean', 'max']
  return climateQuery(source, station, kinds.map(kind => `temperature_air_${kind}_2m`), { aggregate: 'mean', by: 'year,month', ...MEAN_COMPLETENESS })
}

/** Asked only of a GHCN station with no month that has both a maximum and a minimum */
export function monthlyMeanQuery(station: string): Record<string, string> {
  return climateQuery('ghcn', station, ['temperature_air_mean_2m'], { aggregate: 'mean', by: 'year,month', ...MEAN_COMPLETENESS })
}

export function monthlyPrecipitationQuery(source: ClimateSource, station: string): Record<string, string> {
  return climateQuery(source, station, ['precipitation_amount'], { aggregate: 'sum', by: 'year,month' })
}

/** A group of the running month or year, or a later one, that has nothing yet is not a gap of the record; a month of this year that is over is one */
function isToCome(group: { year: number, month?: number, searched: number }): boolean {
  const today = new Date()
  const year = today.getUTCFullYear()
  return !group.searched && (group.year > year || (group.year === year && (group.month === undefined || group.month >= today.getUTCMonth() + 1)))
}

interface Group { year: number, month: number, complete: boolean, searched: number, expected?: number | null, mean?: number | null, sum?: number | null }

export interface Month { year: number, month: number, value: number | null }
export type MonthlyId = 'min' | 'mean' | 'max' | 'precipitation'
/** How the mean temperature of a month was had: the source's daily means, or the midpoint of the mean daily maximum and minimum */
export type MeanMethod = 'daily' | 'midpoint'
export interface ClimateMonths {
  series: Record<MonthlyId, Month[]>
  method: MeanMethod
}

const ID_OF: Record<string, MonthlyId> = {
  temperature_air_min_2m: 'min',
  temperature_air_mean_2m: 'mean',
  temperature_air_max_2m: 'max',
  precipitation_amount: 'precipitation',
}

export function readMonths(source: ClimateSource, temperature: StatisticsResponse, precipitation: StatisticsResponse, meanOnly?: StatisticsResponse): ClimateMonths {
  const series: ClimateMonths['series'] = { min: [], mean: [], max: [], precipitation: [] }
  for (const answered of [...(temperature.series ?? []), ...(precipitation.series ?? []), ...(meanOnly?.series ?? [])]) {
    const id = ID_OF[answered.parameter]
    if (!id)
      continue
    series[id] = (answered.groups as unknown as Group[]).filter(group => !isToCome(group)).map((group) => {
      const value = id === 'precipitation' ? group.sum : group.mean
      // where the server cannot say how many readings a month should have, it calls every group complete: such a month is none of a normal
      return { year: group.year, month: group.month, value: group.complete && group.expected !== null && typeof value === 'number' ? value : null }
    })
  }
  // of GHCN the TAVG is taken where it has a complete month, or where there is no maximum and minimum to make a midpoint of: else the midpoint's months stay,
  // null as they are, so that what they lack can be told
  if (source === 'dwd' || series.mean.some(month => month.value !== null) || (series.mean.length && !series.max.length && !series.min.length))
    return { series, method: 'daily' }
  const key = (one: Month) => one.year * 12 + one.month
  const minima = new Map(series.min.map(one => [key(one), one.value]))
  const maxima = new Map(series.max.map(one => [key(one), one.value]))
  // every month either of the two has: a year of minima alone is one without a mean
  series.mean = [...new Set([...series.max, ...series.min].map(key))].sort((a, b) => a - b).map((at) => {
    const high = maxima.get(at)
    const low = minima.get(at)
    return { year: Math.floor((at - 1) / 12), month: (at - 1) % 12 + 1, value: high === null || high === undefined || low === null || low === undefined ? null : (high + low) / 2 }
  })
  // (no month with a mean: nothing on the page is a midpoint, as at a station of rain alone)
  return { series, method: series.mean.some(month => month.value !== null) ? 'midpoint' : 'daily' }
}

/** The normal of each calendar month, January first, of each series: none where the station has nothing of the series */
export type Normals = Record<MonthlyId, ClimateNormal[]>

export function normalsOf(months: ClimateMonths, reference: Reference): Normals {
  const of = (series: Month[]) => Array.from({ length: 12 }, (_, index) => monthNormalOf(series.filter(one => one.month === index + 1), reference))
  return { min: of(months.series.min), mean: of(months.series.mean), max: of(months.series.max), precipitation: of(months.series.precipitation) }
}
