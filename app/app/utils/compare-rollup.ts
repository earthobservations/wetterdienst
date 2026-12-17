import type { CompareMeasure, MeasureId } from './compare-measures'
import { COMPARE_MEASURES } from './compare-measures'

// The roll-up of a comparison of two stations (GH-4826): from the monthly values of each side to a month and a year over the years that
// both have. Pure: numbers in, numbers out, no request and no text, so that every rule of it is held by a test that works a case out by hand.
//
// The rule that a value is paired is the backend's own, which the page asks `statistics` for (`by=year,month`, `max_missing=0`): a group
// that is `complete` rests on the month's one value, and a month is a number only where it is complete. A month that is not a number is a gap,
// and a month that the answer has no group for (before the station's first value or after its last) is one too.
//
//   - A year counts with all twelve months present on both sides. A year in which either side lacks a month is left out of the year and of
//     every month of the roll-up of that measure, so the twelve months and the year rest on the same years (stricter than WMO-No. 1203 allows
//     for a normal; easy to say, and the count is shown).
//   - The year of a mean (a temperature) is the mean of its twelve monthly means, a month counting as much as any other, which is how DWD makes its
//     own annual values (checked against them: within the rounding of a month, 0.005 K, for München-Stadt and Hamburg-Fuhlsbüttel 1991 to 2020); the
//     year of a total (precipitation, sunshine, the frost and summer days) is the sum of its twelve months.
//   - The figure of a side is the mean of that yearly figure over the shared years, and a month's figure the mean of that month over the same
//     years. The difference is A minus B of those figures, made from the numbers before they are rounded, so it is the mean of the yearly
//     differences of the years both have.
//   - A measure with fewer than `MIN_SHARED_YEARS` shared years has no figures: it is said, not hidden, and no number is made of fewer years.

/** The fewest years both sides must have for a figure to be given (the number of years of a climate normal's usable record) */
export const MIN_SHARED_YEARS = 20

/** The longest and the shortest period the page compares, in years: the first is what one request holds, the second what a figure needs */
export const MAX_PERIOD_YEARS = 140

/** A month of a year as one number, `year * 100 + month` (month 1 to 12) */
export type MonthKey = number

export const monthKey = (year: number, month: number): MonthKey => year * 100 + month

/** The values of one side and one measure: the month's value, or null where its group is not complete */
export type MonthValues = ReadonlyMap<MonthKey, number | null>

/** The years from `from` to `to`, both of them */
export interface PeriodYears {
  from: number
  to: number
}

export const periodLength = (window: PeriodYears): number => window.to - window.from + 1

/** What is known of one side of a measure over the years of the window */
export interface SideRollup {
  /** The years of the window in which this side has all twelve months, whatever the other has */
  completeYears: number[]
  /** The years of the window in which it lacks a month (the other side may have them) */
  lackedYears: number[]
}

export interface MeasureRollup {
  measure: MeasureId
  window: PeriodYears
  /** The years of the window both sides have all twelve months of: what every figure rests on */
  sharedYears: number[]
  a: SideRollup
  b: SideRollup
  /** Whether there are `MIN_SHARED_YEARS` shared years or more: with fewer no figure is given */
  usable: boolean
  /** The figure of each side for the year and the difference A - B; null where the measure is not usable */
  year: { a: number | null, b: number | null, difference: number | null }
  /** The figure of each side for each of the twelve months (January first) and the difference; all null where the measure is not usable */
  months: { a: (number | null)[], b: (number | null)[], difference: (number | null)[] }
}

/** The twelve values of a year of a side, or null where one is a gap */
function twelveMonths(values: MonthValues, year: number): number[] | null {
  const months: number[] = []
  for (let month = 1; month <= 12; month++) {
    const value = values.get(monthKey(year, month))
    if (value === null || value === undefined || !Number.isFinite(value))
      return null
    months.push(value)
  }
  return months
}

/** The figure of a year from its twelve months, by the measure's rule: the mean of the months (each counting alike, as DWD's annual mean does) or their sum */
export function yearFigure(measure: Pick<CompareMeasure, 'year'>, months: readonly number[]): number {
  const total = months.reduce((sum, value) => sum + value, 0)
  return measure.year === 'sum' ? total : total / months.length
}

const mean = (numbers: readonly number[]): number => numbers.reduce((total, value) => total + value, 0) / numbers.length

/** The roll-up of one measure over a window, from the monthly values of the two sides */
export function rollUp(measure: CompareMeasure, a: MonthValues, b: MonthValues, window: PeriodYears): MeasureRollup {
  const side = (): SideRollup => ({ completeYears: [], lackedYears: [] })
  const sides = { a: side(), b: side() }
  const shared: { year: number, a: number[], b: number[] }[] = []
  for (let year = window.from; year <= window.to; year++) {
    const monthsA = twelveMonths(a, year)
    const monthsB = twelveMonths(b, year)
    ;(monthsA ? sides.a.completeYears : sides.a.lackedYears).push(year)
    ;(monthsB ? sides.b.completeYears : sides.b.lackedYears).push(year)
    if (monthsA && monthsB)
      shared.push({ year, a: monthsA, b: monthsB })
  }
  const usable = shared.length >= MIN_SHARED_YEARS
  const nothing = (): (number | null)[] => Array.from<number | null>({ length: 12 }).fill(null)
  const result: MeasureRollup = {
    measure: measure.id,
    window,
    sharedYears: shared.map(entry => entry.year),
    a: sides.a,
    b: sides.b,
    usable,
    year: { a: null, b: null, difference: null },
    months: { a: nothing(), b: nothing(), difference: nothing() },
  }
  if (!usable)
    return result
  const yearA = mean(shared.map(entry => yearFigure(measure, entry.a)))
  const yearB = mean(shared.map(entry => yearFigure(measure, entry.b)))
  result.year = { a: yearA, b: yearB, difference: yearA - yearB }
  for (let index = 0; index < 12; index++) {
    const monthA = mean(shared.map(entry => entry.a[index]!))
    const monthB = mean(shared.map(entry => entry.b[index]!))
    result.months.a[index] = monthA
    result.months.b[index] = monthB
    result.months.difference[index] = monthA - monthB
  }
  return result
}

/** One side of a comparison, as the roll-up reads it: its months of every measure */
export type SideMonths = Partial<Record<MeasureId, MonthValues>>

const NO_MONTHS: MonthValues = new Map()

/** The roll-up of every measure of the page, in its order */
export function rollUpAll(a: SideMonths, b: SideMonths, window: PeriodYears): MeasureRollup[] {
  return COMPARE_MEASURES.map(measure => rollUp(measure, a[measure.id] ?? NO_MONTHS, b[measure.id] ?? NO_MONTHS, window))
}

/** What the heading of a comparison says of the years: the measure that has the most shared years stands for the rest */
export interface Overlap {
  window: PeriodYears
  /** How many years the window has */
  years: number
  /** The most years any measure has in common (the heading's count) */
  shared: number
  /** The years of the window the measure that has the most lacks on side A, and on side B, whether or not the other side lacks them too */
  lackedA: number[]
  lackedB: number[]
  /** Whether any measure has enough shared years to give a figure */
  usable: boolean
}

/** The overlap the heading states: from the measure with the most shared years (the first one, where several have as many) */
export function overlapOf(rollups: readonly MeasureRollup[], window: PeriodYears): Overlap {
  let best: MeasureRollup | undefined
  for (const rollup of rollups) {
    if (!best || rollup.sharedYears.length > best.sharedYears.length)
      best = rollup
  }
  return {
    window,
    years: periodLength(window),
    shared: best?.sharedYears.length ?? 0,
    lackedA: best?.a.lackedYears ?? [],
    lackedB: best?.b.lackedYears ?? [],
    usable: rollups.some(rollup => rollup.usable),
  }
}

/**
 * The monthly values of one side of one measure, from the groups `statistics` answered for a series (`by=year,month`, one value to a group): a
 * month is a number where its group is complete and has a mean, and null otherwise
 */
export function monthValuesOfGroups(groups: readonly { year: number, month: number, mean: number | null, complete: boolean }[]): Map<MonthKey, number | null> {
  const values = new Map<MonthKey, number | null>()
  for (const group of groups)
    values.set(monthKey(group.year, group.month), group.complete && group.mean !== null && Number.isFinite(group.mean) ? group.mean : null)
  return values
}
