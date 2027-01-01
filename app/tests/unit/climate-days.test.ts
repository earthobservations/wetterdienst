import type { StatisticsResponse } from '#shared/types/api'
import { describe, expect, it } from 'vitest'
import { averageDays, readThresholds, thresholdQueries } from '../../app/utils/climate-days'

// The days a year past a threshold (GH-4791): what is asked for, and what is made of the answers

const answer = (parameter: string, groups: object[]) => ({ series: [{ parameter, groups }] }) as unknown as StatisticsResponse
const full = (year: number, count: number) => ({ year, count, searched: 365, expected: 365, complete: true })

describe('the threshold days', () => {
  it('asks in four requests for the five thresholds of the DWD', () => {
    const queries = thresholdQueries('dwd', '01975')
    expect(queries.map(query => [query.filter, query.parameters!.split(',').map(one => one.split('/').at(-1))])).toEqual([
      ['value<0', ['temperature_air_min_2m', 'temperature_air_max_2m']],
      ['value>=25', ['temperature_air_max_2m']],
      ['value>=30', ['temperature_air_max_2m']],
      ['value>=20', ['temperature_air_min_2m']],
    ])
    expect(queries.every(query => query.aggregate === 'count' && query.by === 'year' && !query.max_missing)).toBe(true)
  })

  it('puts every year of the record in its place, and calls only a year with every day complete', () => {
    const empty = { year: 2003, count: 0, searched: 0, expected: 365, complete: false }
    const { summer, tropical } = readThresholds([
      answer('temperature_air_min_2m', []),
      answer('temperature_air_max_2m', [
        full(2000, 30),
        // 2001 is not in the answer
        { year: 2002, count: 4, searched: 100, expected: 365, complete: false },
        empty,
        { year: 2004, count: 7, searched: 300, expected: null, complete: true },
      ]),
    ])
    expect(summer.map(one => [one.year, one.count, one.complete])).toEqual([[2000, 30, true], [2001, null, false], [2002, 4, false], [2003, null, false], [2004, 7, false]])
    expect(tropical).toEqual([])
  })

  it('leaves a series without a value, and a running year that has none yet, out', () => {
    const now = new Date().getUTCFullYear()
    const { summer } = readThresholds([answer('x', []), answer('temperature_air_max_2m', [full(now - 1, 3), { year: now, count: 0, searched: 0, expected: 365, complete: false }])])
    expect(summer.map(one => one.year)).toEqual([now - 1])
    expect(readThresholds([answer('x', []), answer('temperature_air_max_2m', [{ year: 2000, count: 0, searched: 0, expected: 365, complete: false }])]).summer).toEqual([])
  })

  it('averages the complete years of the reference alone, and none where too few', () => {
    const years = Array.from({ length: 30 }, (_, index) => ({ year: 1991 + index, count: index < 6 ? 100 : 10, complete: index >= 6, searched: 365, expected: 365 }))
    expect(averageDays(years, '1991-2020')).toEqual({ value: 10, years: 24 })
    expect(averageDays(years.slice(0, 29), '1991-2020')).toEqual({ value: null, years: 23 })
  })
})
