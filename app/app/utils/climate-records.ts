import type { Month } from './climate-model'
import { annualOf } from './climate-rules'

// The records of a station (GH-4791): the warmest, coldest and wettest of its complete years and months. A value is ranked and compared as it is written, so
// that two that read the same share a rank and, over the same normal, have the same difference.

// one formatter for each number of decimals: ranking asks for thousands of values, and a formatter is dear to make
const formats = new Map<number, Intl.NumberFormat>()

/** A value as `formatNumber` writes it with these decimals: rounded half away from zero, which `Math.round` and `toFixed` are not */
export function shownValue(value: number, digits: number): number {
  let format = formats.get(digits)
  if (!format) {
    format = new Intl.NumberFormat('en-US', { useGrouping: false, minimumFractionDigits: digits, maximumFractionDigits: digits })
    formats.set(digits, format)
  }
  return Number(format.format(value))
}

/** The difference of a value to its normal, both as they are written */
export function shownDifference(value: number, normal: number, digits: number): number {
  return shownValue(shownValue(value, digits) - shownValue(normal, digits), digits)
}

export interface Year { year: number, value: number | null }

/** The figure of each year that has a group: null where one of its months is not complete */
export function annualValues(months: readonly Month[], kind: 'mean' | 'sum'): Year[] {
  const byYear = new Map<number, (number | null)[]>()
  for (const one of months) {
    const row = byYear.get(one.year) ?? Array.from({ length: 12 }).fill(null) as (number | null)[]
    row[one.month - 1] = one.value
    byYear.set(one.year, row)
  }
  return [...byYear].map(([year, values]) => ({ year, value: annualOf(values, kind, year) })).sort((a, b) => a.year - b.year)
}

export interface Ranked<T> { rank: number, item: T }

/** The first `count` of the items that have a value, and whatever is written the same as the last of them; the earlier of two equal ones first */
export function rankRecords<T extends { value: number | null }>(items: readonly T[], direction: 1 | -1, digits: number, count = 5): Ranked<T>[] {
  const sorted = items.filter(item => item.value !== null)
    .map(item => ({ item, shown: shownValue(item.value!, digits) }))
    .sort((a, b) => direction * (a.shown - b.shown))
  const ranked: Ranked<T>[] = []
  for (const [index, { item, shown }] of sorted.entries()) {
    const tied = index > 0 && shown === sorted[index - 1]!.shown
    if (index >= count && !tied)
      break
    ranked.push({ rank: tied ? ranked[index - 1]!.rank : index + 1, item })
  }
  return ranked
}

/** The months and years that are over: one still running can read as complete while its last days are to come (a month's mean may lack a few) */
export function finished<T extends { year: number, month?: number }>(items: readonly T[], today: Date): T[] {
  const year = today.getUTCFullYear()
  const month = today.getUTCMonth() + 1
  return items.filter(one => one.year < year || (one.year === year && one.month !== undefined && one.month < month))
}

/** The years and months that are not ranked because days are missing; the year and the month still running lack days to come, which is no gap */
export function leftOut(months: readonly Month[], years: readonly Year[], today: Date): { years: number[], months: number } {
  const year = today.getUTCFullYear()
  const month = year * 12 + today.getUTCMonth() + 1
  return {
    years: years.filter(one => one.value === null && one.year < year).map(one => one.year),
    months: months.filter(one => one.value === null && one.year * 12 + one.month < month).length,
  }
}
