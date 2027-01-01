import type { StatisticsResponse } from '../../shared/types/api'
import { describe, expect, it } from 'vitest'
import { monthlyPrecipitationQuery, monthlyTemperatureQuery, normalsOf, readMonths } from '../../app/utils/climate-model'

// What the climate page asks `statistics` for and what it makes of the answers (GH-4791).

interface Group { year: number, month: number, value: number | null, complete?: boolean, searched?: number }
function answer(series: Record<string, Group[]>, key: 'mean' | 'sum' = 'mean') {
  return {
    series: Object.entries(series).map(([parameter, groups]) => ({
      parameter,
      groups: groups.map(({ year, month, value, complete = true, searched = 30 }) => ({ year, month, complete, searched, [key]: value })),
    })),
  } as unknown as StatisticsResponse
}

describe('the queries', () => {
  it('asks the mean of each month of a year with the completeness of a normal, and the sum of the rain with no gap allowed', () => {
    const temperature = monthlyTemperatureQuery('dwd', '01975')
    expect(temperature).toMatchObject({ provider: 'dwd', network: 'observation', stations: '01975', aggregate: 'mean', by: 'year,month', max_missing: '10', max_missing_run: '4' })
    expect(temperature.parameters!.split(',')).toEqual(['min', 'mean', 'max'].map(kind => `daily/climate_summary/temperature_air_${kind}_2m`))
    expect(temperature.timestamp).toBeUndefined()
    const rain = monthlyPrecipitationQuery('dwd', '01975')
    expect(rain).toMatchObject({ parameters: 'daily/climate_summary/precipitation_amount', aggregate: 'sum' })
    expect(rain.max_missing).toBeUndefined()
  })

  it('asks GHCN for maximum and minimum over a window, without what NOAA flags', () => {
    const query = monthlyTemperatureQuery('ghcn', 'USW00094728')
    expect(query).toMatchObject({ provider: 'noaa', network: 'ghcn', plausibility_source: 'hard' })
    expect(query.parameters!.split(',')).toEqual(['daily/data/temperature_air_min_2m', 'daily/data/temperature_air_max_2m'])
    expect(query.timestamp).toMatch(/^1700-01-01\/\d{4}-12-31$/)
  })
})

describe('the months', () => {
  const rain = answer({ precipitation_amount: [{ year: 2000, month: 1, value: 50 }, { year: 2000, month: 2, value: 7, complete: false }] }, 'sum')

  it('keeps the complete groups, and leaves out a month of the running year that has not come', () => {
    const year = new Date().getUTCFullYear()
    const temperature = answer({ temperature_air_mean_2m: [{ year: 2000, month: 1, value: 2 }, { year, month: 12, value: null, complete: false, searched: 0 }] })
    const { series, method } = readMonths('dwd', temperature, rain)
    expect(method).toBe('daily')
    expect(series.mean).toEqual([{ year: 2000, month: 1, value: 2 }])
    expect(series.precipitation).toEqual([{ year: 2000, month: 1, value: 50 }, { year: 2000, month: 2, value: null }])
  })

  it('has the midpoint of maximum and minimum for GHCN, and none where one of them is missing', () => {
    const temperature = answer({
      temperature_air_max_2m: [{ year: 2000, month: 1, value: 10 }, { year: 2000, month: 2, value: 12 }],
      temperature_air_min_2m: [{ year: 2000, month: 1, value: 4 }],
    })
    const { series, method } = readMonths('ghcn', temperature, rain)
    expect(method).toBe('midpoint')
    expect(series.mean.map(one => one.value)).toEqual([7, null])
  })

  it('takes the daily means of a GHCN station with neither', () => {
    const { series, method } = readMonths('ghcn', answer({}), rain, answer({ temperature_air_mean_2m: [{ year: 2000, month: 1, value: 3 }] }))
    expect(method).toBe('daily')
    expect(series.mean.map(one => one.value)).toEqual([3])
  })

  it('makes a normal of each calendar month', () => {
    const groups = Array.from({ length: 30 }, (_, index) => [{ year: 1991 + index, month: 1, value: 1 }, { year: 1991 + index, month: 7, value: index < 20 ? 20 : null }]).flat()
    const normals = normalsOf(readMonths('dwd', answer({ temperature_air_mean_2m: groups }), rain), '1991-2020')
    expect(normals.mean).toHaveLength(12)
    expect(normals.mean[0]).toEqual({ value: 1, years: 30 })
    expect(normals.mean[6]).toEqual({ value: null, years: 20 })
    expect(normals.mean[1]).toEqual({ value: null, years: 0 })
  })
})

describe('a month whose readings the server cannot count', () => {
  it('is none of a normal', () => {
    const temperature = { series: [{ parameter: 'temperature_air_mean_2m', groups: [{ year: 2000, month: 1, mean: 3, complete: true, searched: 1, expected: null }] }] } as unknown as StatisticsResponse
    expect(readMonths('dwd', temperature, answer({})).series.mean.map(one => one.value)).toEqual([null])
  })
})
