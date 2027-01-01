import type { ResponseWarning, Station, StationsResponse, StatisticsResponse } from '#shared/types/api'
import type { EstimateFacts } from './compare-estimate'
import type { MeasureId } from './compare-measures'
import type { MonthValues, PeriodYears, SideMonths } from './compare-rollup'
import type { ProviderTerms } from './provider-credit'
import { COMPARE_MEASURES, measureOfSeries, measureParameter, STATION_LIST_PARAMETERS } from './compare-measures'
import { monthValuesOfGroups } from './compare-rollup'

// Where the comparison's numbers come from, and how the app asks for them (GH-4826): one `statistics` request for the stations of all sides, the monthly
// values of DWD's observations as groups of a year and a month (`by=year,month`, `aggregate=mean`: a month has one value, so its mean is the value, and a
// month is `complete` where it has it). The roll-up (`compare-rollup.ts`) pairs those months itself. The units are the answer's: `statistics` takes no
// `unit_targets`, so the values come in the default unit of each type (degrees Celsius, millimetres, hours).

/** Reads an address of the API, and gives its JSON; a failure it throws (the page gives `$fetch` with the options every read has) */
export type CompareFetch = <T>(url: string, options?: { query?: Record<string, string>, signal?: AbortSignal }) => Promise<T>

const DWD = { provider: 'dwd', network: 'observation' } as const

/** The list of the stations the page offers, and whether DWD did not deliver a directory of it (`file-skipped`: the list may be partial, which is an outage and no fact about a station) */
export interface CompareStationList {
  stations: Station[]
  outage: boolean
}

/** The stations the page offers: those of the list of the monthly climate indices, which have the monthly climate summary too (see `STATION_LIST_PARAMETERS`) */
export async function fetchCompareStations(fetch: CompareFetch): Promise<CompareStationList> {
  const answer = await fetch<StationsResponse & { metadata?: { warnings?: { code: string }[] } }>('/api/stations', { query: { ...DWD, parameters: STATION_LIST_PARAMETERS, all: 'true' } })
  return { stations: answer.stations ?? [], outage: !!answer.metadata?.warnings?.some(warning => warning.code === 'file-skipped') }
}

/** The query of the `statistics` request for the stations of the sides over the years of the period */
export function statisticsQuery(stationIds: readonly string[], period: PeriodYears): Record<string, string> {
  return {
    ...DWD,
    parameters: COMPARE_MEASURES.map(measureParameter).join(','),
    stations: stationIds.join(','),
    timestamp: `${period.from}/${period.to}`,
    aggregate: 'mean',
    by: 'year,month',
    format: 'json',
  }
}

/** What was read of the stations of an answer: each station's months of every measure, the unit of each, and what the answer says of itself */
export interface CompareRecords {
  /** By station id */
  months: Map<string, SideMonths>
  /** The name of each station as the answer gives it */
  names: Map<string, string | null>
  /** The unit of each measure as the answer writes it (`°C`); the same for every station of one answer */
  units: Partial<Record<MeasureId, string>>
  provider: ProviderTerms | null
  warnings: ResponseWarning[]
  /** The stations asked for whose turn did not come before the answer was due (`timeout-partial`), asked for again once */
  notRead: string[]
  /** What each estimate of a place was made from (GH-5424), by the id of its side */
  estimates?: Map<string, EstimateFacts>
  /** Measures whose request failed, of GHCN, whose measures take several requests */
  failed?: MeasureId[]
}

/** The code of the warning of an answer that was cut short by the time it may take: the stations it did not read are the ones with no series */
export const TIMEOUT_PARTIAL = 'timeout-partial'

/** What an answer of `statistics` says of the stations it holds, by what was asked for: a series of a measure the page has no use for is left out */
export function recordsOfAnswer(answer: StatisticsResponse, asked: readonly string[]): CompareRecords {
  const months = new Map<string, SideMonths>()
  const names = new Map<string, string | null>()
  const units: Partial<Record<MeasureId, string>> = {}
  for (const series of answer.series ?? []) {
    const measure = measureOfSeries(series)
    if (!measure)
      continue
    const side: Record<string, MonthValues> = months.get(series.station_id) ?? {}
    side[measure.id] = monthValuesOfGroups(series.groups ?? [])
    months.set(series.station_id, side)
    names.set(series.station_id, series.name ?? null)
    units[measure.id] = series.unit_symbol
  }
  const warnings = answer.metadata?.warnings ?? []
  const partial = warnings.some(warning => warning.code === TIMEOUT_PARTIAL)
  const provider = answer.metadata?.provider
  return {
    months,
    names,
    units,
    provider: provider ? { attribution: provider.attribution ?? null, license: provider.license ?? null } : null,
    warnings,
    notRead: partial ? asked.filter(id => !months.has(id)) : [],
  }
}

/** Two reads of the same comparison as one: the stations of the later are added to the earlier's, and the stations it did read are no longer unread */
export function mergeRecords(first: CompareRecords, later: CompareRecords): CompareRecords {
  return {
    months: new Map([...first.months, ...later.months]),
    names: new Map([...first.names, ...later.names]),
    units: { ...first.units, ...later.units },
    provider: first.provider ?? later.provider,
    warnings: [...first.warnings, ...later.warnings],
    notRead: later.notRead,
  }
}

/**
 * The records of the stations over the period. An answer that ran out of time and read only some of the stations (`timeout-partial`) is followed by another
 * for exactly the stations it did not read, as long as each reads one more (of four, several may be needed); those that still do not arrive are `notRead`, and
 * the page shows the sides that have come and says which have not.
 */
export async function fetchCompareRecords(fetch: CompareFetch, stationIds: readonly string[], period: PeriodYears): Promise<CompareRecords> {
  const read = async (ids: readonly string[]) => recordsOfAnswer(await fetch<StatisticsResponse>('/api/statistics', { query: statisticsQuery(ids, period) }), ids)
  let records = await read(stationIds)
  let asked = stationIds.length
  // The backend answers in part only after it has read a station, so a station that is still too slow alone is no partial answer but a failure (a 504): the
  // stations that did arrive are kept, and the ones that did not are said not to have
  while (records.notRead.length && records.notRead.length < asked) {
    asked = records.notRead.length
    try {
      records = mergeRecords(records, await read(records.notRead))
    }
    catch {
      break
    }
  }
  return records
}
