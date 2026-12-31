import type { CompareFetch } from '../../app/utils/compare-source'
import { describe, expect, it } from 'vitest'
import { estimateId, estimateOfAnswer, estimateQuery, fetchSideRecords, nearbyStation, stationLimitOf, warnsOfHeights } from '../../app/utils/compare-estimate'
import { monthKey } from '../../app/utils/compare-rollup'
import { interpolateAnswer, statisticsAnswer } from '../helpers/compare-answer'

// A place compared by an estimate (GH-5424): what the server is asked, and what is made of its answer

const PERIOD = { from: 1991, to: 2020 }
const ID = estimateId({ latitude: 54.323, longitude: 10.139 })
const asked = (options: Parameters<typeof interpolateAnswer>[1] = {}) => estimateOfAnswer(interpolateAnswer(estimateQuery(ID, PERIOD), options), PERIOD)

describe('the request of an estimate', () => {
  it('asks for the values of the climate summary at the place, up to 80 km, with no height and no count of days', () => {
    const query = estimateQuery(ID, PERIOD)
    expect(ID).toBe('estimate_54.3230_10.1390')
    expect(query).toMatchObject({ latitude: '54.3230', longitude: '10.1390', timestamp: '1991/2020', format: 'geojson', estimate_radius_smooth: '80', estimate_radius_patchy: '40' })
    expect(query).not.toHaveProperty('elevation')
    expect(query.parameters!.split(',')).toEqual(['temperature_air_mean_2m', 'temperature_air_max_2m_mean', 'temperature_air_min_2m_mean', 'precipitation_amount', 'sunshine_duration'].map(name => `monthly/climate_summary/${name}`))
  })
})

describe('the answer of an estimate', () => {
  it('has the months of each value, the stations used with their months, and their heights', () => {
    const { months, facts } = asked()
    expect(Object.keys(months)).toEqual(['temperatureMean', 'temperatureMax', 'temperatureMin', 'precipitation', 'sunshine'])
    expect(months.temperatureMean!.get(monthKey(1991, 1))).toBeTypeOf('number')
    expect(facts.stations.map(station => [station.name, station.months])).toEqual([['Nord', 360], ['Ost', 360], ['Süd', 360]])
    expect(facts.heights).toEqual([20, 90])
    expect(facts.completeYears).toBe(30)
    expect(facts.empty).toBe(false)
  })

  it('is empty where no month has a value', () => {
    const { months, facts } = asked({ empty: true })
    expect(months).toEqual({})
    expect(facts).toMatchObject({ empty: true, completeYears: 0, stations: [], heights: null })
  })

  it('counts the years in which every month has a value', () => {
    expect(asked({ years: [2000, 2009] }).facts.completeYears).toBe(10)
  })

  it('warns of heights more than 300 m apart, and finds a station within 1 km', () => {
    expect(warnsOfHeights([10, 310])).toBe(false)
    expect(warnsOfHeights([10, 311])).toBe(true)
    expect(warnsOfHeights(null)).toBe(false)
    expect(nearbyStation(asked({ distance: 1 }).facts.stations)?.name).toBe('Nord')
    expect(nearbyStation(asked({ distance: 1.1 }).facts.stations)).toBeNull()
  })
})

describe('the records of the sides', () => {
  const calls: string[] = []
  const fetch = (async (url: string, options?: { query?: Record<string, string> }) => {
    calls.push(url)
    return url === '/api/statistics' ? statisticsAnswer(options!.query!.stations!.split(','), { timestamp: options!.query!.timestamp! }) : interpolateAnswer(options!.query!, { empty: options!.query!.latitude === '55.0000' })
  }) as CompareFetch

  it('reads the stations by statistics and each estimate by itself, and no statistics where there is no station', async () => {
    const read = await fetchSideRecords(fetch, ['01975', ID], PERIOD)
    expect(calls.sort()).toEqual(['/api/interpolate', '/api/statistics'])
    expect([...read.months.keys()].sort()).toEqual(['01975', ID])
    expect(read.estimates!.get(ID)!.stations).toHaveLength(3)

    calls.length = 0
    const none = estimateId({ latitude: 55, longitude: 8.3 })
    const alone = await fetchSideRecords(fetch, [none], PERIOD)
    expect(calls).toEqual(['/api/interpolate'])
    expect(alone.months.size).toBe(0)
    expect(alone.estimates!.get(none)!.empty).toBe(true)
    expect(alone.provider?.attribution).toBe('Source: Deutscher Wetterdienst')
  })
})

describe('an estimate the server did not make or made in part', () => {
  const refusal = { statusCode: 400, data: { limit: 'stations', maximum: 100, requested: 108 } }

  it('is no failure where it reaches more stations than the server allows: the stations are read, and the estimate says why it has none', async () => {
    const fetch = (async (url: string, options?: { query?: Record<string, string> }) => {
      if (url === '/api/interpolate')
        throw refusal
      return statisticsAnswer(options!.query!.stations!.split(','), { timestamp: options!.query!.timestamp! })
    }) as CompareFetch
    const read = await fetchSideRecords(fetch, ['01975', ID], PERIOD)
    expect([...read.months.keys()]).toEqual(['01975'])
    expect(read.estimates!.get(ID)).toMatchObject({ empty: true, tooMany: { count: 108, maximum: 100 } })
  })

  it('is thrown for any other failure', async () => {
    expect(stationLimitOf({ statusCode: 500 })).toBeNull()
    expect(stationLimitOf({ statusCode: 400, data: { limit: 'files', maximum: 1, requested: 2 } })).toBeNull()
    await expect(fetchSideRecords((async () => {
      throw new Error('down')
    }) as CompareFetch, [ID], PERIOD)).rejects.toThrow('down')
  })

  it('says where the server left source data out', () => {
    const answer = interpolateAnswer(estimateQuery(ID, PERIOD))
    answer.metadata.warnings = [{ code: 'source-data-left-out', message: 'a file' }] as typeof answer.metadata.warnings
    expect(estimateOfAnswer(answer, PERIOD).facts.leftOut).toBe(true)
    expect(asked().facts.leftOut).toBeUndefined()
  })
})
