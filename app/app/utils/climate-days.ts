import type { StatisticsResponse } from '#shared/types/api'
import type { ClimateSource } from './climate-model'
import type { ClimateNormal, Reference } from './climate-rules'
import { climateQuery } from './climate-model'
import { monthNormalOf } from './climate-rules'

// The days a year past a threshold (GH-4791): what the climate page asks `statistics` for, and what it makes of the answers. The thresholds are those of
// DWD's Kenntage.

export const THRESHOLDS = [
  { id: 'frost', parameter: 'temperature_air_min_2m', filter: 'value<0' },
  { id: 'ice', parameter: 'temperature_air_max_2m', filter: 'value<0' },
  { id: 'summer', parameter: 'temperature_air_max_2m', filter: 'value>=25' },
  { id: 'hot', parameter: 'temperature_air_max_2m', filter: 'value>=30' },
  { id: 'tropical', parameter: 'temperature_air_min_2m', filter: 'value>=20' },
] as const
export type ThresholdId = typeof THRESHOLDS[number]['id']

const FILTERS = [...new Set(THRESHOLDS.map(one => one.filter))]

/** One request holds one `filter`: frost and ice days share theirs, so five thresholds are four requests */
export function thresholdQueries(source: ClimateSource, station: string): Record<string, string>[] {
  return FILTERS.map(filter => climateQuery(source, station, THRESHOLDS.filter(one => one.filter === filter).map(one => one.parameter), { aggregate: 'count', filter, by: 'year' }))
}

/** A year's days past a threshold. `count` is null where the year has no value at all; where it is not `complete`, there may have been more days */
export interface DayYear { year: number, count: number | null, complete: boolean, searched: number, expected: number | null }
export type ThresholdYears = Record<ThresholdId, DayYear[]>

interface Group { year: number, complete: boolean, searched: number, expected?: number | null, count?: number | null }

/** The years of each threshold from the first to the last the answer has, every year between them in its place; `answers` are those of `thresholdQueries` */
export function readThresholds(answers: StatisticsResponse[]): ThresholdYears {
  return Object.fromEntries(THRESHOLDS.map((threshold) => {
    const series = answers[FILTERS.indexOf(threshold.filter)]?.series?.find(one => one.parameter === threshold.parameter)
    // a group of the running year that has nothing yet is not a gap of the record
    const groups = ((series?.groups ?? []) as unknown as Group[]).filter(group => group.year < new Date().getUTCFullYear() || group.searched)
    if (!groups.some(group => group.searched))
      return [threshold.id, []]
    const byYear = new Map(groups.map(group => [group.year, group]))
    const first = Math.min(...byYear.keys())
    const years = Array.from({ length: Math.max(...byYear.keys()) - first + 1 }, (_, index): DayYear => {
      const year = first + index
      const group = byYear.get(year)
      const count = group?.searched ? group.count ?? null : null
      // where the server cannot say how many readings a year should have, it calls every group complete
      return { year, count, complete: count !== null && !!group!.complete && group!.expected !== null, searched: group?.searched ?? 0, expected: group?.expected ?? null }
    })
    return [threshold.id, years]
  })) as ThresholdYears
}

/** The mean number of days a year over the complete years of a reference, under the same rule as a normal */
export function averageDays(years: DayYear[], reference: Reference): ClimateNormal {
  return monthNormalOf(years.map(one => ({ year: one.year, value: one.complete ? one.count : null })), reference)
}
