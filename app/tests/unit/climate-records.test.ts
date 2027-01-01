import { afterEach, describe, expect, it, vi } from 'vitest'
import { readMonths } from '../../app/utils/climate-model'
import { annualValues, finished, leftOut, rankRecords, shownDifference, shownValue } from '../../app/utils/climate-records'

describe('the records of a station', () => {
  it('rounds as a number is written, so that equal values have equal differences', () => {
    expect(shownValue(-0.25, 1)).toBe(-0.3)
    expect(shownValue(2.5, 0)).toBe(3)
    // 10.04 and 9.96 both read 10.0, and 8.95 reads 9.0 (or 8.9): their differences to it are one
    expect(shownDifference(10.04, 8.96, 1)).toBe(shownDifference(9.96, 8.96, 1))
  })

  it('shares a rank between values that read the same, and keeps all that read as the fifth', () => {
    const items = [9, 8, 7, 6, 5.04, 4.96, 4].map((value, index) => ({ value, index }))
    const ranked = rankRecords(items, -1, 1)
    expect(ranked.map(one => one.rank)).toEqual([1, 2, 3, 4, 5, 5])
    // the earlier of two that read the same comes first
    expect(ranked.slice(4).map(one => one.item.index)).toEqual([4, 5])
    expect(rankRecords([{ value: null }, { value: 1 }], 1, 1)).toHaveLength(1)
  })

  it('makes no year without all its months, and counts no month still to come as a gap', () => {
    const months = Array.from({ length: 24 }, (_, index) => ({ year: 2025 + Math.floor(index / 12), month: index % 12 + 1, value: index < 12 ? 1 : index === 13 || index > 14 ? null : 2 }))
    const years = annualValues(months, 'sum')
    expect(years).toEqual([{ year: 2025, value: 12 }, { year: 2026, value: null }])
    // in March 2026: February is a gap, March and later are not over
    expect(leftOut(months, years, new Date(Date.UTC(2026, 2, 10)))).toEqual({ years: [], months: 1 })
    expect(leftOut(months, years, new Date(Date.UTC(2027, 0, 1)))).toEqual({ years: [2026], months: 10 })
  })

  it('ranks no month and no year that is still running', () => {
    const today = new Date(Date.UTC(2027, 0, 28))
    expect(finished([{ year: 2026, month: 12 }, { year: 2027, month: 1 }], today)).toEqual([{ year: 2026, month: 12 }])
    expect(finished([{ year: 2026 }, { year: 2027 }], today)).toEqual([{ year: 2026 }])
    expect(finished([{ year: 2027, month: 1 }, { year: 2027, month: 2 }], new Date(Date.UTC(2027, 1, 1)))).toEqual([{ year: 2027, month: 1 }])
  })

  it('counts a month of this year that is over and was wholly missed, as it is read from the answer', () => {
    vi.useFakeTimers({ now: Date.UTC(2026, 9, 15) })
    const groups = Array.from({ length: 22 }, (_, index) => {
      const [year, month] = [2025 + Math.floor(index / 12), index % 12 + 1]
      const missed = year === 2026 && month === 5
      // September is the last month there is; October is still running and has nothing yet
      return { year, month, sum: missed ? null : 1, searched: missed || (year === 2026 && month === 10) ? 0 : 30, expected: 30, complete: !missed && !(year === 2026 && month === 10) }
    })
    const answer = { series: [{ parameter: 'precipitation_amount', groups }] } as unknown as Parameters<typeof readMonths>[1]
    const months = readMonths('dwd', { series: [] } as unknown as Parameters<typeof readMonths>[1], answer).series.precipitation
    expect(months).toHaveLength(21)
    expect(leftOut(months, annualValues(months, 'sum'), new Date()).months).toBe(1)
  })

  it('keeps the midpoint months of GHCN where TAVG has none, so that what they lack is told', () => {
    const series = (parameter: string, years: number[]) => ({ parameter, groups: years.flatMap(year => Array.from({ length: 12 }, (_, index) => ({ year, month: index + 1, mean: 1, searched: 20, expected: 30, complete: false }))) })
    const temperature = { series: [series('temperature_air_max_2m', [2001]), series('temperature_air_min_2m', [2000, 2001])] } as unknown as Parameters<typeof readMonths>[1]
    const months = readMonths('ghcn', temperature, { series: [] } as unknown as Parameters<typeof readMonths>[1], { series: [] } as unknown as Parameters<typeof readMonths>[1])
    // no month has a mean: the page does not speak of midpoints
    expect(months.method).toBe('daily')
    expect(leftOut(months.series.mean, annualValues(months.series.mean, 'mean'), new Date(Date.UTC(2027, 0, 1)))).toEqual({ years: [2000, 2001], months: 24 })
  })

  afterEach(() => {
    vi.useRealTimers()
  })
})
