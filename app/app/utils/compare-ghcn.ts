import type { ResponseWarning, StatisticsResponse } from '#shared/types/api'
import type { MeasureId } from './compare-measures'
import type { MonthValues, PeriodYears } from './compare-rollup'
import type { CompareFetch, CompareRecords } from './compare-source'
import { monthKey } from './compare-rollup'
import { TIMEOUT_PARTIAL } from './compare-source'

// The months of NOAA's GHCN daily, made by `statistics` from the daily values (GH-5367). The rules are those of WMO-No. 1203, section 4.4: a mean, and a
// count of days, takes a month with at most 10 missing days and no more than 4 in a row; a count is scaled from the days observed to the days of the
// month; a sum takes every day. One request holds one `filter`, so there are four: the temperatures, the precipitation, the frost days, the summer days.
// The temperatures come first, since they make the server read each station's file, which the others then read from its cache.

interface GhcnRequest {
  /** The parameter of the request and the measure its series is */
  parameters: Record<string, MeasureId>
  query: Record<string, string>
  /** The value of a complete group, or null */
  value: (group: Group) => number | null
}

interface Group { year: number, month: number, complete: boolean, searched: number, expected: number, mean?: number | null, sum?: number | null, count?: number | null }

const GAPS = { max_missing: '10', max_missing_run: '4' }
// TODO(GH-5367): the option of `statistics` that lets a value NOAA flags as suspect count as missing, which is being added in a backend PR of its own; the page
// says it does, so this must be set before the change is pushed
const SUSPECT: Record<string, string> = {}
const finite = (value: number | null | undefined) => typeof value === 'number' && Number.isFinite(value) ? value : null
/** A count of days of the days observed, as the number to be expected of the whole month (WMO-No. 1203, 4.4.1 d) */
export const scaledCount = (group: Pick<Group, 'count' | 'searched' | 'expected'>) => group.searched > 0 && finite(group.count) !== null ? group.count! * group.expected / group.searched : null

export const GHCN_REQUESTS: readonly GhcnRequest[] = [
  { parameters: { temperature_air_mean_2m: 'temperatureMean', temperature_air_max_2m: 'temperatureMax', temperature_air_min_2m: 'temperatureMin' }, query: { aggregate: 'mean', ...GAPS }, value: group => finite(group.mean) },
  { parameters: { precipitation_amount: 'precipitation' }, query: { aggregate: 'sum' }, value: group => finite(group.sum) },
  { parameters: { temperature_air_min_2m: 'frostDays' }, query: { aggregate: 'count', filter: 'value<0', ...GAPS }, value: scaledCount },
  { parameters: { temperature_air_max_2m: 'summerDays' }, query: { aggregate: 'count', filter: 'value>=25', ...GAPS }, value: scaledCount },
]

/** What is loading: the temperatures, then the rest */
export type GhcnStep = 'temperatures' | 'rest'

/** The records of GHCN stations over the period; a station whose turn did not come before an answer was due is asked for again */
export async function fetchGhcnRecords(fetch: CompareFetch, stationIds: readonly string[], period: PeriodYears, onStep: (step: GhcnStep) => void, signal?: AbortSignal): Promise<CompareRecords> {
  const records: CompareRecords = { months: new Map(), names: new Map(), units: { frostDays: '', summerDays: '' }, provider: null, warnings: [], notRead: [] }
  const notRead = new Set<string>()
  const failed = new Set<MeasureId>()
  /** Stations a request could not be answered for: of the temperatures they are not read, of a later request its measures are missing */
  function giveUp(ids: readonly string[], request: GhcnRequest, later: boolean) {
    if (later)
      Object.values(request.parameters).forEach(measure => failed.add(measure))
    else
      ids.forEach(station => notRead.add(station))
  }
  async function read(request: GhcnRequest, stations: readonly string[] = stationIds, later = false) {
    let ids = [...stations]
    let repeated = false
    while (ids.length) {
      const asking = fetch<StatisticsResponse>('/api/statistics', {
        query: {
          provider: 'noaa',
          network: 'ghcn',
          parameters: Object.keys(request.parameters).map(name => `daily/data/${name}`).join(','),
          stations: ids.join(','),
          timestamp: `${period.from}-01-01/${period.to}-12-31`,
          by: 'year,month',
          format: 'json',
          ...SUSPECT,
          ...request.query,
        },
      })
      // a station too slow to be answered even alone is a failure and no partial answer: the ones that did arrive are kept
      // of a later request only its measures are then missing, however far it got; a load given up is neither, and ends here
      const answer = await asking.catch((error: unknown) => {
        if (signal?.aborted || !(repeated || later))
          throw error
        return null
      })
      if (!answer) {
        giveUp(ids, request, later)
        return
      }
      repeated = true
      const seen = new Set<string>()
      for (const series of answer.series ?? []) {
        const id = request.parameters[series.parameter]
        if (!id)
          continue
        seen.add(series.station_id)
        const side: Record<string, MonthValues> = records.months.get(series.station_id) ?? {}
        side[id] = new Map((series.groups as unknown as Group[] ?? []).map(group => [monthKey(group.year, group.month), group.complete ? request.value(group) : null]))
        records.months.set(series.station_id, side)
        records.names.set(series.station_id, series.name ?? null)
        // a count has no unit of its own: its days are named by the page
        if (request.query.aggregate !== 'count')
          records.units[id] = series.unit_symbol
      }
      const provider = answer.metadata?.provider
      if (provider)
        records.provider = { attribution: provider.attribution ?? null, license: provider.license ?? null }
      const warnings: ResponseWarning[] = answer.metadata?.warnings ?? []
      records.warnings.push(...warnings)
      const partial = warnings.find(warning => warning.code === TIMEOUT_PARTIAL)
      if (!partial)
        return
      // the warning names the stations not read: a station read and found empty has no series either
      const left = ids.filter(station => partial.stations ? partial.stations.includes(station) : !seen.has(station))
      if (!left.length)
        return
      if (left.length === ids.length) {
        giveUp(left, request, later)
        return
      }
      ids = left
    }
  }
  const [first, ...rest] = GHCN_REQUESTS
  onStep('temperatures')
  await read(first!)
  onStep('rest')
  // a station the temperatures could not be read for is not asked for again
  const arrived = stationIds.filter(station => !notRead.has(station))
  await Promise.all(rest.map(request => read(request, arrived, true)))
  records.notRead = [...notRead]
  records.failed = [...failed]
  return records
}
