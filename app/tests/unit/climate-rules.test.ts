import { describe, expect, it } from 'vitest'
import { annualOf, monthNormalOf, yearsNeeded, yearsOfReference } from '../../app/utils/climate-rules'

// The rules of normals the climate page applies in the browser (GH-4791), after WMO-No. 1203, section 4.4.

function years(from: number, to: number, value: (year: number) => number | null = () => 1) {
  return Array.from({ length: to - from + 1 }, (_, index) => ({ year: from + index, value: value(from + index) }))
}

describe('a normal', () => {
  it('needs 80 % of the years of its reference, and ten of a whole record', () => {
    expect(yearsNeeded('1991-2020')).toBe(24)
    expect(yearsNeeded('1961-1990')).toBe(24)
    expect(yearsNeeded('all')).toBe(10)
    expect(yearsOfReference('1961-1990')).toEqual([1961, 1990])
    expect(yearsOfReference('all')).toBeNull()
  })

  it('takes the complete values of the reference years alone', () => {
    const series = [...years(1981, 1990, () => 100), ...years(1991, 2020, year => year < 1997 ? null : 2), ...years(2021, 2026, () => 100)]
    expect(monthNormalOf(series, '1991-2020')).toEqual({ value: 2, years: 24 })
  })

  it('has none where a year is missing too many, and says how many there are', () => {
    expect(monthNormalOf(years(1998, 2020), '1991-2020')).toEqual({ value: null, years: 23 })
    expect(monthNormalOf(years(2000, 2008), 'all')).toEqual({ value: null, years: 9 })
    expect(monthNormalOf(years(2000, 2009), 'all')).toEqual({ value: 1, years: 10 })
  })
})

describe('the figure of a year', () => {
  const months = [31, 0, 31, 0, 31, 0, 31, 31, 0, 31, 0, 31].map(value => value === 31 ? 10 : 0)

  it('is the sum of the months', () => {
    expect(annualOf(Array.from<number>({ length: 12 }).fill(5), 'sum')).toBe(60)
  })

  it('weights a mean by the days of each month, February by 28.25 in a normal and by its own days in a year', () => {
    const february = Array.from({ length: 12 }, (_, index) => index === 1 ? 365 : 0)
    expect(annualOf(february, 'mean')).toBeCloseTo(365 * 28.25 / 365.25, 10)
    expect(annualOf(february, 'mean', 2024)).toBeCloseTo(365 * 29 / 366, 10)
    expect(annualOf(february, 'mean', 2025)).toBeCloseTo(28, 10)
    expect(annualOf(february, 'mean', 1900)).toBeCloseTo(28, 10)
    expect(annualOf(months, 'mean')).toBeCloseTo(10 * 7 * 31 / 365.25, 10)
  })

  it('is none where a month is missing', () => {
    expect(annualOf([null, ...Array.from<number>({ length: 11 }).fill(1)], 'sum')).toBeNull()
    expect(annualOf([1, 2, 3], 'mean')).toBeNull()
  })
})
