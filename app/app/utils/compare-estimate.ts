import type { InterpolatedValuesGeoJsonResponse } from '#shared/types/api'
import type { MeasureId } from './compare-measures'
import type { MonthKey, PeriodYears, SideMonths } from './compare-rollup'
import type { CompareFetch, CompareRecords } from './compare-source'
import { COMPARE_MEASURES } from './compare-measures'
import { monthValuesOfGroups, rollUp } from './compare-rollup'
import { fetchCompareRecords } from './compare-source'

// A place of Germany compared by an estimate (GH-5424): the server interpolates DWD's monthly values of the stations around the place at the place
// (`interpolate`, one request for each such side), and the answer is rolled up with the stations' own values as any other side. The estimate has the measures
// that are values (temperatures, precipitation, sunshine): the counts of frost and summer days cannot be interpolated. The height of a place is not known, so
// no height is given to the server and no value is corrected for height; the page warns where the stations used stand at very different heights.

/** What a link writes as the station of a side that is an estimate: `side=dwd/observation/estimate`, with `placeName` and `placeAt` */
export const ESTIMATE = 'estimate'

/** How far a station may be from the place to take part, in kilometres */
export const ESTIMATE_RADIUS_KM = 80

/** The spread of the heights of the stations used, in metres, above which the page warns: the height of the place is not known */
export const ESTIMATE_HEIGHT_WARNING_M = 300

/** Within this distance of a station, in kilometres, the server answers with that station's own value (`estimate_nearby_radius`) */
export const ESTIMATE_NEARBY_KM = 1

/** The measures that can be estimated: the values of the monthly climate summary, not the counts of days */
export const ESTIMATED_MEASURES = COMPARE_MEASURES.filter(measure => measure.dataset === 'climate_summary')

const PREFIX = `${ESTIMATE}_`

/** The id of the estimate of a place among the sides, which the records are kept under; it is also a part of the file's name */
export const estimateId = (place: { latitude: number, longitude: number }): string => `${PREFIX}${place.latitude.toFixed(4)}_${place.longitude.toFixed(4)}`
export const isEstimateId = (id: string): boolean => id.startsWith(PREFIX)

/** A station the values of an estimate were made from */
export interface CompareEstimateStation {
  id: string
  name: string
  elevation: number | null
  /** From the place, in kilometres */
  distanceKm: number
  /** The months it took part in, of any measure */
  months: number
}

export interface EstimateFacts {
  /** The stations used in any month, the ones used in most months first, then the closest */
  stations: CompareEstimateStation[]
  /** The lowest and the highest of their heights, in metres; null where none has one */
  heights: [number, number] | null
  /** The years of the period in which every month of a measure has a value: the most any of the temperature and the precipitation has */
  completeYears: number
  /** No month of any measure has a value: the stations within reach do not lie all around the place */
  empty: boolean
  /** The server did not make the estimate, as it would read more stations than it allows for a request: how many, and the most */
  tooMany?: { count: number, maximum: number }
  /** The server says that source data was left out: a file that did not arrive or a value that is implausible */
  leftOut?: boolean
}

export function estimateQuery(id: string, period: PeriodYears): Record<string, string> {
  const [latitude, longitude] = id.slice(PREFIX.length).split('_') as [string, string]
  return {
    provider: 'dwd',
    network: 'observation',
    parameters: ESTIMATED_MEASURES.map(measure => `monthly/${measure.dataset}/${measure.parameter}`).join(','),
    latitude,
    longitude,
    timestamp: `${period.from}/${period.to}`,
    estimate_radius_smooth: String(ESTIMATE_RADIUS_KM),
    // the radius of precipitation is doubled by the server for monthly values
    estimate_radius_patchy: String(ESTIMATE_RADIUS_KM / 2),
    format: 'geojson',
  }
}

/** The months and facts of an estimate, from the answer of `interpolate` (format `geojson`) */
export function estimateOfAnswer(answer: InterpolatedValuesGeoJsonResponse, period: PeriodYears): { months: SideMonths, facts: EstimateFacts } {
  const feature = answer.features[0]
  const rows = feature?.values ?? []
  const months: SideMonths = {}
  const monthsOfStation = new Map<string, Set<string>>()
  for (const measure of ESTIMATED_MEASURES) {
    const own = rows.filter(row => row.parameter === measure.parameter)
    for (const row of own) {
      if (row.value === null)
        continue
      for (const station of row.taken_station_ids ?? [])
        monthsOfStation.set(station, (monthsOfStation.get(station) ?? new Set()).add(row.timestamp))
    }
    if (own.some(row => row.value !== null))
      months[measure.id] = monthValuesOfGroups(own.map(row => ({ year: Number(row.timestamp.slice(0, 4)), month: Number(row.timestamp.slice(5, 7)), mean: row.value, complete: row.value !== null })))
  }
  const listed = new Map((feature?.stations ?? []).map(station => [station.station_id, station]))
  const stations: CompareEstimateStation[] = [...monthsOfStation].map(([id, found]) => {
    const station = listed.get(id)
    return { id, name: station?.name ?? id, elevation: station?.elevation ?? null, distanceKm: station?.distance ?? 0, months: found.size }
  }).sort((a, b) => b.months - a.months || a.distanceKm - b.distanceKm)
  const heights = stations.map(station => station.elevation).filter((height): height is number => height !== null)
  const needed: MeasureId[] = ['temperatureMean', 'precipitation']
  const completeYears = Math.max(...needed.map((id) => {
    const measure = COMPARE_MEASURES.find(entry => entry.id === id)!
    return rollUp(measure, [months[id] ?? new Map<MonthKey, number | null>()], period).sharedYears.length
  }))
  return {
    months,
    facts: {
      stations,
      heights: heights.length ? [Math.round(Math.min(...heights)), Math.round(Math.max(...heights))] : null,
      completeYears,
      empty: Object.keys(months).length === 0,
      ...(answer.metadata.warnings?.some(warning => warning.code === 'source-data-left-out') ? { leftOut: true } : {}),
    },
  }
}

/** Whether the stations used stand at heights far enough apart to warn of */
export const warnsOfHeights = (heights: [number, number] | null): boolean => heights !== null && heights[1] - heights[0] > ESTIMATE_HEIGHT_WARNING_M

/** The closest station used, where it is within `ESTIMATE_NEARBY_KM` of the place, else null */
export function nearbyStation(stations: readonly CompareEstimateStation[]): CompareEstimateStation | null {
  return stations.filter(station => station.distanceKm <= ESTIMATE_NEARBY_KM).sort((a, b) => a.distanceKm - b.distanceKm)[0] ?? null
}

const noRecords = (): CompareRecords => ({ months: new Map(), names: new Map(), units: {}, provider: null, warnings: [], notRead: [] })

/** What the server says of a request that reads more stations than it allows for one (its radius counts every station of the years), else null */
export function stationLimitOf(error: unknown): { count: number, maximum: number } | null {
  const failed = error as { statusCode?: number, data?: { limit?: unknown, maximum?: unknown, requested?: unknown } } | null
  const { limit, maximum, requested } = failed?.data ?? {}
  return failed?.statusCode === 400 && limit === 'stations' && typeof maximum === 'number' && typeof requested === 'number' ? { count: requested, maximum } : null
}

/** An estimate, or what the server says of why it made none; any other failure is thrown */
async function readEstimate(fetch: CompareFetch, id: string, period: PeriodYears) {
  try {
    return { id, answer: await fetch<InterpolatedValuesGeoJsonResponse>('/api/interpolate', { query: estimateQuery(id, period) }) }
  }
  catch (error) {
    const tooMany = stationLimitOf(error)
    if (!tooMany)
      throw error
    return { id, tooMany }
  }
}

/** The records of the sides of DWD's source: the stations by `statistics`, each estimate by its own `interpolate` */
export async function fetchSideRecords(fetch: CompareFetch, ids: readonly string[], period: PeriodYears): Promise<CompareRecords> {
  const stations = ids.filter(id => !isEstimateId(id))
  const [records, ...estimates] = await Promise.all([
    stations.length ? fetchCompareRecords(fetch, stations, period) : Promise.resolve(noRecords()),
    ...ids.filter(isEstimateId).map(id => readEstimate(fetch, id, period)),
  ])
  if (!estimates.length)
    return records
  const read: CompareRecords = { ...records, months: new Map(records.months), warnings: [...records.warnings], estimates: new Map() }
  for (const { id, answer, tooMany } of estimates) {
    if (!answer) {
      read.estimates!.set(id, { stations: [], heights: null, completeYears: 0, empty: true, tooMany })
      continue
    }
    const { months, facts } = estimateOfAnswer(answer, period)
    if (!facts.empty)
      read.months.set(id, months)
    read.estimates!.set(id, facts)
    read.warnings.push(...answer.metadata.warnings ?? [])
    const provider = answer.metadata.provider
    read.provider ??= provider ? { attribution: provider.attribution ?? null, license: provider.license ?? null } : null
  }
  return read
}
