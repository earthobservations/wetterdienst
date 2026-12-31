import type { CompareMeasure, MeasureId } from './compare-measures'
import { measuresOf } from './compare-measures'

// The roll-up of a comparison of two to four stations (GH-4826, GH-4871): from the monthly values of each side to a month and a year over the years that
// all have. Pure: numbers in, numbers out, no request and no text, so that every rule of it is held by a test that works a case out by hand.
//
// The rule that a value is paired is the backend's own, which the page asks `statistics` for (`by=year,month`, `max_missing=0`): a group
// that is `complete` rests on the month's one value, and a month is a number only where it is complete. A month that is not a number is a gap,
// and a month that the answer has no group for (before the station's first value or after its last) is one too.
//
//   - A year counts with all twelve months present on every side. A year in which any side lacks a month is left out of the year and of
//     every month of the roll-up of that measure, so the twelve months and the year rest on the same years (stricter than WMO-No. 1203 allows
//     for a normal; easy to say, and the count is shown).
//   - The year of a mean (a temperature) is the mean of its twelve monthly means, a month counting as much as any other, which is how DWD makes its
//     own annual values (checked against them: within the rounding of a month, 0.005 K, for München-Stadt and Hamburg-Fuhlsbüttel 1991 to 2020); the
//     year of a total (precipitation, sunshine, the frost and summer days) is the sum of its twelve months.
//   - The figure of a side is the mean of that yearly figure over the shared years, and a month's figure the mean of that month over the same
//     years. A difference is one of those figures minus another, made from the numbers before they are rounded, so it is the mean of the yearly
//     differences of the years all have (which sides it is taken between is `differencePairs`).
//   - A measure with fewer than `MIN_SHARED_YEARS` shared years has no figures: it is said, not hidden, and no number is made of fewer years.

/** The fewest years all sides must have for a figure to be given (the number of years of a climate normal's usable record) */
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
  /** The years of the window in which this side has all twelve months, whatever the others have */
  completeYears: number[]
  /** The years of the window in which it lacks a month (the others may have them) */
  lackedYears: number[]
}

export interface MeasureRollup {
  measure: MeasureId
  window: PeriodYears
  /** The years of the window all sides have all twelve months of: what every figure rests on */
  sharedYears: number[]
  /** In the order of the sides, as are `year` and `months` */
  sides: SideRollup[]
  /** Whether there are `MIN_SHARED_YEARS` shared years or more: with fewer no figure is given */
  usable: boolean
  /** The figure of each side for the year; null where the measure is not usable */
  year: (number | null)[]
  /** The figure of each side for each of the twelve months (January first); all null where the measure is not usable */
  months: (number | null)[][]
  /** GHCN only, for each of the twelve months: the years in which each side has a valid month (by side), and those in which all have */
  sideMonthYears?: number[][]
  commonMonthYears?: number[]
  /** GHCN only: the years a month needs */
  needed?: number
  /** By side, whether the measure cannot be estimated and the side is an estimate (GH-5424): it takes no part and has no figure */
  notEstimated?: boolean[]
}

/** Which sides a difference is taken between, as `[minuend, subtrahend]` indices: every other side minus the reference, which is its difference from it (GH-4871) */
export function differencePairs(count: number, reference = 0): [number, number][] {
  return Array.from({ length: count }, (_, index) => index).filter(index => index !== reference).map(index => [index, reference] as [number, number])
}

/** A difference of two figures, null where either is missing */
export function differenceOf(values: readonly (number | null)[], [minuend, subtrahend]: readonly [number, number]): number | null {
  const a = values[minuend]
  const b = values[subtrahend]
  return a === null || a === undefined || b === null || b === undefined ? null : a - b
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

/** The roll-up of one measure over a window, from the monthly values of each side */
export function rollUp(measure: CompareMeasure, values: readonly MonthValues[], window: PeriodYears): MeasureRollup {
  const sides: SideRollup[] = values.map(() => ({ completeYears: [], lackedYears: [] }))
  /** The twelve months of each side, for each year all have */
  const shared: { year: number, sides: number[][] }[] = []
  for (let year = window.from; year <= window.to; year++) {
    const months = values.map(side => twelveMonths(side, year))
    months.forEach((found, index) => (found ? sides[index]!.completeYears : sides[index]!.lackedYears).push(year))
    if (months.every(found => found !== null))
      shared.push({ year, sides: months as number[][] })
  }
  const usable = shared.length >= MIN_SHARED_YEARS
  return {
    measure: measure.id,
    window,
    sharedYears: shared.map(entry => entry.year),
    sides,
    usable,
    year: values.map((_, side) => usable ? mean(shared.map(entry => yearFigure(measure, entry.sides[side]!))) : null),
    months: values.map((_, side) => Array.from({ length: 12 }, (_, month) => usable ? mean(shared.map(entry => entry.sides[side]![month]!)) : null)),
  }
}

/** The share of the years of the period that a month's average needs (WMO-No. 1203, 4.4.2) */
export const GHCN_YEARS_SHARE = 0.8

export const ghcnYearsNeeded = (window: PeriodYears): number => Math.ceil(periodLength(window) * GHCN_YEARS_SHARE)

/**
 * The roll-up of the months made from GHCN's daily values (GH-5367), by WMO-No. 1203: a month's figure is the mean of that month over the years in
 * which every side has a valid one, which must be 80 % of the period's, and the year's figure is made from the twelve monthly figures, not from single years
 */
export function rollUpGhcn(measure: CompareMeasure, values: readonly MonthValues[], window: PeriodYears): MeasureRollup {
  const needed = ghcnYearsNeeded(window)
  const years = Array.from({ length: periodLength(window) }, (_, index) => window.from + index)
  const has = (side: MonthValues, year: number, month: number) => Number.isFinite(side.get(monthKey(year, month)))
  const sideMonthYears = values.map(side => Array.from({ length: 12 }, (_, month) => years.filter(year => has(side, year, month + 1)).length))
  const common = Array.from({ length: 12 }, (_, month) => years.filter(year => values.every(side => has(side, year, month + 1))))
  const months = values.map(side => common.map((found, month) => found.length >= needed ? mean(found.map(year => side.get(monthKey(year, month + 1))!)) : null))
  const usable = common.every(found => found.length >= needed)
  return {
    measure: measure.id,
    window,
    sharedYears: years.filter(year => common.some(found => found.includes(year))),
    sides: values.map(() => ({ completeYears: [], lackedYears: [] })),
    usable,
    year: months.map(side => usable ? yearFigure(measure, side as number[]) : null),
    months,
    sideMonthYears,
    commonMonthYears: common.map(found => found.length),
    needed,
  }
}

/** One side of a comparison, as the roll-up reads it: its months of every measure */
export type SideMonths = Partial<Record<MeasureId, MonthValues>>

const NO_MONTHS: MonthValues = new Map()

/** The roll-up of every measure of the page, in its order */
export function rollUpAll(sides: readonly SideMonths[], window: PeriodYears, source: 'dwd' | 'ghcn' = 'dwd', estimated: readonly boolean[] = []): MeasureRollup[] {
  const roll = source === 'ghcn' ? rollUpGhcn : rollUp
  return measuresOf(source).map((measure) => {
    const values = sides.map(side => side[measure.id] ?? NO_MONTHS)
    // the counts of days are not estimated: the figures of the stations rest on the stations alone, and an estimate has none
    return measure.dataset === 'climate_indices' && estimated.some(Boolean)
      ? rollUpWithout(measure, values, window, sides.map((_, index) => !!estimated[index]))
      : roll(measure, values, window)
  })
}

/** The roll-up of the sides that are not left out, with null and no years for those that are */
function rollUpWithout(measure: CompareMeasure, values: readonly MonthValues[], window: PeriodYears, leftOut: boolean[]): MeasureRollup {
  const kept = values.filter((_, index) => !leftOut[index])
  const rolled = kept.length ? rollUp(measure, kept, window) : null
  let at = 0
  const place = <T>(found: readonly T[] | undefined, without: () => T): T[] => {
    at = 0
    return leftOut.map(out => out || !found ? without() : found[at++]!)
  }
  return {
    measure: measure.id,
    window,
    sharedYears: rolled?.sharedYears ?? [],
    usable: rolled?.usable ?? false,
    sides: place(rolled?.sides, () => ({ completeYears: [], lackedYears: [] })),
    year: place(rolled?.year, () => null),
    months: place(rolled?.months, () => Array.from<number | null>({ length: 12 }).fill(null)),
    notEstimated: leftOut,
  }
}

/** What the heading of a comparison says of the years: the measure that has the most shared years stands for the rest */
export interface Overlap {
  window: PeriodYears
  /** How many years the window has */
  years: number
  /** The most years any measure has in common (the heading's count) */
  shared: number
  /** By side, the years of the window the measure that has the most lacks on it, whether or not another side lacks them too */
  lacked: number[][]
  /** Whether any measure has enough shared years to give a figure */
  usable: boolean
}

/** The overlap the heading states: from the measure with the most shared years (the first one, where several have as many) */
export function overlapOf(rollups: readonly MeasureRollup[], window: PeriodYears): Overlap {
  let best: MeasureRollup | undefined
  // a measure an estimate takes no part in says nothing of the years the sides have in common (GH-5424): only where no other is left
  const shared = rollups.filter(rollup => !rollup.notEstimated)
  const counted = shared.length ? shared : rollups
  for (const rollup of counted) {
    if (!best || rollup.sharedYears.length > best.sharedYears.length)
      best = rollup
  }
  return {
    window,
    years: periodLength(window),
    shared: best?.sharedYears.length ?? 0,
    lacked: best?.sides.map(side => side.lackedYears) ?? [],
    usable: counted.some(rollup => rollup.usable),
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
