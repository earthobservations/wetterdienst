import type { CompareMeasure } from '../../app/utils/compare-measures'
import type { MonthKey } from '../../app/utils/compare-rollup'
import { describe, expect, it } from 'vitest'
import { COMPARE_MEASURES } from '../../app/utils/compare-measures'
import { differenceOf, differencePairs, MIN_SHARED_YEARS, monthKey, monthValuesOfGroups, overlapOf, rollUp, rollUpAll, yearFigure } from '../../app/utils/compare-rollup'

// The roll-up of a comparison (GH-4826), worked out by hand: each case says what the numbers are and why. The page's
// rule is that a year counts with all twelve months present on both sides, that the year of a mean is the mean of
// the twelve monthly means (as DWD's annual values are made) and the year of a total their sum, that a figure is the mean over the years both
// have, that at least 20 shared years give a figure and fewer give none.

const measure = (id: string): CompareMeasure => COMPARE_MEASURES.find(entry => entry.id === id)!
const TEMPERATURE = measure('temperatureMean')
const PRECIPITATION = measure('precipitation')
const FROST = measure('frostDays')

/** The months of the years `from` to `to`, each as `value(year, month)`; a year in `lacking` has one month (July) missing, as a gap, and a year in `absent` has no group at all */
function side(from: number, to: number, value: (year: number, month: number) => number, lacking: number[] = [], absent: number[] = []): Map<MonthKey, number | null> {
  const months = new Map<MonthKey, number | null>()
  for (let year = from; year <= to; year++) {
    if (absent.includes(year))
      continue
    for (let month = 1; month <= 12; month++)
      months.set(monthKey(year, month), lacking.includes(year) && month === 7 ? null : value(year, month))
  }
  return months
}

const constant = (number: number) => () => number
const WINDOW = { from: 1991, to: 2020 }

const yearDifference = (rollup: MeasureRollup) => differenceOf(rollup.year, [0, 1])
const monthDifferences = (rollup: MeasureRollup) => Array.from({ length: 12 }, (_, month) => differenceOf(rollup.months.map(side => side[month]!), [0, 1]))

describe('the year of a measure from its twelve months', () => {
  it('is the mean of the twelve monthly means for a temperature, a month counting as much as any other: month n has the value n, so 6.5', () => {
    // DWD's own annual mean is this one, not the mean of the days (which would be 2382 / 365 = 6.526): checked against its annual values
    const months = Array.from({ length: 12 }, (_, index) => index + 1)
    expect(yearFigure(TEMPERATURE, months)).toBe(6.5)
  })

  it('adds the months of a total', () => {
    const months = [10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 110, 120]
    expect(yearFigure(PRECIPITATION, months)).toBe(780)
  })

  it('adds the days of a count of days like any total, a month with none being a month that was counted', () => {
    expect(yearFigure(FROST, [20, 18, 12, 3, 0, 0, 0, 0, 0, 2, 9, 17])).toBe(81)
  })
})

describe('the roll-up of one measure over the years both sides have', () => {
  it('rolls up two complete records: every year shared, the year of a total is the sum, the difference A - B', () => {
    // A has 50 mm in every month (600 a year), B 40 (480 a year)
    const result = rollUp(PRECIPITATION, [side(1991, 2020, constant(50)), side(1991, 2020, constant(40))], WINDOW)
    expect(result.sharedYears).toHaveLength(30)
    expect(result.usable).toBe(true)
    expect(result.year).toEqual([600, 480])
    expect(result.months[0]!).toEqual(Array.from({ length: 12 }).fill(50))
    expect(result.months[1]!).toEqual(Array.from({ length: 12 }).fill(40))
    expect(monthDifferences(result)).toEqual(Array.from({ length: 12 }).fill(10))
    expect(result.sides[0]!).toEqual({ completeYears: result.sharedYears, lackedYears: [] })
    expect(result.sides[1]!.lackedYears).toEqual([])
  })

  it('makes the year of a temperature the mean of its months: 10 and 8 degrees in every month stay 10 and 8', () => {
    const result = rollUp(TEMPERATURE, [side(1991, 2020, constant(10)), side(1991, 2020, constant(8))], WINDOW)
    expect(result.year[0]).toBeCloseTo(10, 12)
    expect(result.year[1]).toBeCloseTo(8, 12)
    expect(yearDifference(result)).toBeCloseTo(2, 12)
  })

  it('leaves a year out of the year and of every month where one side lacks a month: the gap of B in 1999', () => {
    // A: 10 mm a month, but 100 in 1999; B: 10 mm a month, no value for July 1999. 1999 must not enter A's 29 other years.
    const a = side(1991, 2020, (year: number) => year === 1999 ? 100 : 10)
    const b = side(1991, 2020, constant(10), [1999])
    const result = rollUp(PRECIPITATION, [a, b], WINDOW)
    expect(result.sharedYears).toHaveLength(29)
    expect(result.sharedYears).not.toContain(1999)
    expect(result.sides[1]!.lackedYears).toEqual([1999])
    expect(result.sides[0]!.lackedYears).toEqual([])
    expect(result.year).toEqual([120, 120])
    // the same years for every month: July is the mean of the 29 years, not of the 30 that A has
    expect(result.months[0]![6]).toBe(10)
    expect(result.months[1]![6]).toBe(10)
  })

  it('takes a year with no group at all for a year that is lacking, as a station that starts in the middle of the window has', () => {
    // B starts in 2005 (no group before it): 16 shared years of 30, so there is no figure
    const result = rollUp(PRECIPITATION, [side(1991, 2020, constant(50)), side(2005, 2020, constant(40))], WINDOW)
    expect(result.sharedYears).toEqual(Array.from({ length: 16 }, (_, index) => 2005 + index))
    expect(result.sides[1]!.lackedYears).toEqual(Array.from({ length: 14 }, (_, index) => 1991 + index))
    expect(result.sides[0]!.lackedYears).toEqual([])
    expect(result.usable).toBe(false)
  })

  it('gives no figure for fewer than 20 shared years, says how many there are, and gives one for exactly 20', () => {
    expect(MIN_SHARED_YEARS).toBe(20)
    const few = rollUp(PRECIPITATION, [side(1991, 2020, constant(50)), side(2002, 2020, constant(40))], WINDOW)
    expect(few.sharedYears).toHaveLength(19)
    expect(few.usable).toBe(false)
    expect(few.year).toEqual([null, null])
    expect(few.months[0]!.every(month => month === null)).toBe(true)
    expect(monthDifferences(few).every(month => month === null)).toBe(true)
    const enough = rollUp(PRECIPITATION, [side(1991, 2020, constant(50)), side(2001, 2020, constant(40))], WINDOW)
    expect(enough.sharedYears).toHaveLength(20)
    expect(enough.usable).toBe(true)
    expect(enough.year).toEqual([600, 480])
  })

  it('counts a month with the value 0 as a value (no frost in July is a reading) and a null as a gap', () => {
    const frost = (year: number, month: number) => month >= 6 && month <= 8 ? 0 : 10 + (year % 2)
    const withZero = rollUp(FROST, [side(1991, 2020, frost), side(1991, 2020, frost)], WINDOW)
    expect(withZero.sharedYears).toHaveLength(30)
    // 9 months of 10 or 11 frost days, in every other year: the mean year is 9 * 10.5 = 94.5
    expect(withZero.year[0]).toBeCloseTo(94.5, 12)
    expect(withZero.months[0]![6]).toBe(0)
    const withGap = rollUp(FROST, [side(1991, 2020, frost, [2000]), side(1991, 2020, frost)], WINDOW)
    expect(withGap.sharedYears).toHaveLength(29)
  })

  it('works unequal completeness out: A lacks the first five years, B the last three, 22 are shared', () => {
    const a = side(1996, 2020, constant(50))
    const b = side(1991, 2017, constant(40))
    const result = rollUp(PRECIPITATION, [a, b], WINDOW)
    expect(result.sharedYears).toEqual(Array.from({ length: 22 }, (_, index) => 1996 + index))
    expect(result.sides[0]!.lackedYears).toEqual([1991, 1992, 1993, 1994, 1995])
    expect(result.sides[1]!.lackedYears).toEqual([2018, 2019, 2020])
    expect(result.usable).toBe(true)
  })

  it('makes the difference the mean of the yearly differences of the years both have', () => {
    // A: 20, 21, ... 49 mm a month by year (the year's total 12 * a), B: 10 a month: differences 12 * (a - 10)
    const a = side(1991, 2020, (year: number) => year - 1991 + 20)
    const b = side(1991, 2020, constant(10))
    const result = rollUp(PRECIPITATION, [a, b], WINDOW)
    const differences = Array.from({ length: 30 }, (_, index) => 12 * (index + 20 - 10))
    expect(yearDifference(result)).toBeCloseTo(differences.reduce((sum, value) => sum + value, 0) / 30, 9)
    // the month's figure is the mean of that month over the years: 20 .. 49 has the mean 34.5
    expect(result.months[0]![0]).toBeCloseTo(34.5, 12)
    expect(monthDifferences(result)[0]).toBeCloseTo(24.5, 12)
  })

  it('holds a window of its own: the years outside it are not read', () => {
    const result = rollUp(PRECIPITATION, [side(1961, 2020, constant(50)), side(1961, 2020, constant(40))], { from: 1991, to: 2010 })
    expect(result.sharedYears).toHaveLength(20)
    expect(result.sharedYears[0]).toBe(1991)
    expect(result.sharedYears.at(-1)).toBe(2010)
  })

  it('treats an answer with no months for a measure as a side that has none', () => {
    const result = rollUp(PRECIPITATION, [new Map(), side(1991, 2020, constant(40))], WINDOW)
    expect(result.sharedYears).toEqual([])
    expect(result.sides[0]!.lackedYears).toHaveLength(30)
    expect(result.usable).toBe(false)
  })

  it('treats a value that is not a finite number as a gap', () => {
    const a = side(1991, 2020, constant(50))
    a.set(monthKey(2000, 3), Number.NaN)
    const result = rollUp(PRECIPITATION, [a, side(1991, 2020, constant(40))], WINDOW)
    expect(result.sides[0]!.lackedYears).toEqual([2000])
  })
})

describe('the roll-up of every measure and the heading\'s overlap', () => {
  it('states the most shared years of any measure and the years it lacks', () => {
    // temperature is complete on both sides; the precipitation of B lacks 1999 and 2003
    const complete = side(1991, 2020, constant(10))
    const rollups = rollUpAll([
      { temperatureMean: complete, precipitation: complete },
      { temperatureMean: complete, precipitation: side(1991, 2020, constant(10), [1999, 2003]) },
    ], WINDOW)
    expect(rollups).toHaveLength(7)
    const overlap = overlapOf(rollups, WINDOW)
    expect(overlap.shared).toBe(30)
    expect(overlap.years).toBe(30)
    expect(overlap.lacked[0]).toEqual([])
    expect(overlap.lacked[1]).toEqual([])
    expect(overlap.usable).toBe(true)
    // the measures with no months at all share none
    expect(rollups.find(rollup => rollup.measure === 'sunshine')!.sharedYears).toEqual([])
    expect(rollups.find(rollup => rollup.measure === 'precipitation')!.sharedYears).toHaveLength(28)
  })

  it('names the lacking years of the measure that has the most, and is not usable where none has 20', () => {
    const rollups = rollUpAll([{ temperatureMean: side(1991, 2020, constant(10)) }, { temperatureMean: side(2008, 2020, constant(10)) }], WINDOW)
    const overlap = overlapOf(rollups, WINDOW)
    expect(overlap.shared).toBe(13)
    expect(overlap.lacked[1]).toHaveLength(17)
    expect(overlap.usable).toBe(false)
  })
})

describe('the monthly values of the groups of an answer', () => {
  it('takes a complete group\'s mean as the month and anything else as a gap', () => {
    const values = monthValuesOfGroups([
      { year: 2001, month: 1, mean: 3.5, complete: true },
      { year: 2001, month: 2, mean: null, complete: false },
      { year: 2001, month: 3, mean: 4, complete: false },
      { year: 2001, month: 4, mean: null, complete: true },
      { year: 2001, month: 5, mean: 0, complete: true },
    ])
    expect(values.get(monthKey(2001, 1))).toBe(3.5)
    expect(values.get(monthKey(2001, 2))).toBeNull()
    expect(values.get(monthKey(2001, 3))).toBeNull()
    expect(values.get(monthKey(2001, 4))).toBeNull()
    expect(values.get(monthKey(2001, 5))).toBe(0)
    expect(values.has(monthKey(2001, 6))).toBe(false)
  })
})

describe('the roll-up of more than two sides (GH-4871)', () => {
  it('counts a year only where every side has it, and keeps the sides in their order', () => {
    const rollup = rollUp(PRECIPITATION, [side(1991, 2020, constant(50)), side(1991, 2020, constant(40)), side(1991, 2020, constant(30), [1999]), side(1996, 2020, constant(20))], WINDOW)
    expect(rollup.sharedYears).toHaveLength(24)
    expect(rollup.year).toEqual([600, 480, 360, 240])
    expect(rollup.sides.map(entry => entry.lackedYears.length)).toEqual([0, 0, 1, 5])
  })

  it('takes a difference as A minus B with two sides, and as each other side minus the reference with more', () => {
    expect(differencePairs(2)).toEqual([[0, 1]])
    // the reference makes no difference to two sides
    expect(differencePairs(2, 1)).toEqual([[0, 1]])
    expect(differencePairs(3)).toEqual([[1, 0], [2, 0]])
    expect(differencePairs(4, 2)).toEqual([[0, 2], [1, 2], [3, 2]])
    expect(differenceOf([10, null, 4], [2, 0])).toBe(-6)
    expect(differenceOf([10, null, 4], [1, 0])).toBeNull()
  })
})
