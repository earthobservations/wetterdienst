import type { StatisticsResponse } from '../../shared/types/api'
import { describe, expect, it } from 'vitest'
import { COMPARE_MEASURES } from '../../app/utils/compare-measures'
import { monthKey, rollUp } from '../../app/utils/compare-rollup'
import { fetchCompareRecords, fetchCompareStations, mergeRecords, recordsOfAnswer, statisticsQuery } from '../../app/utils/compare-source'
import { monthlyValue, statisticsAnswer } from '../helpers/compare-answer'

// What the comparison asks `statistics` and what it makes of the answer (GH-4826)

describe('the list of stations', () => {
  it('is the stations of the monthly indices, and says where DWD did not deliver a directory of it', async () => {
    const whole = await fetchCompareStations((async () => ({ stations: [{ station_id: '03379' }], metadata: { warnings: [] } })) as never)
    expect(whole).toEqual({ stations: [{ station_id: '03379' }], outage: false })
    let query: Record<string, string> = {}
    const partial = await fetchCompareStations((async (_url: string, options?: { query?: Record<string, string> }) => {
      query = options!.query!
      return { stations: [], metadata: { warnings: [{ code: 'file-skipped', message: 'x' }] } }
    }) as never)
    expect(partial).toEqual({ stations: [], outage: true })
    expect(query).toMatchObject({ provider: 'dwd', network: 'observation', parameters: 'monthly/climate_indices', all: 'true' })
  })

  it('is none, not an error, for an answer with no list', async () => {
    expect(await fetchCompareStations((async () => ({})) as never)).toEqual({ stations: [], outage: false })
  })
})

describe('the request', () => {
  it('asks for the seven monthly parameters of both stations, by year and month, as the mean of the one value of a month', () => {
    const query = statisticsQuery(['03379', '01975'], { from: 1991, to: 2020 })
    expect(query).toMatchObject({ provider: 'dwd', network: 'observation', stations: '03379,01975', timestamp: '1991/2020', aggregate: 'mean', by: 'year,month', format: 'json' })
    expect(query.parameters!.split(',')).toEqual([
      'monthly/climate_summary/temperature_air_mean_2m',
      'monthly/climate_summary/temperature_air_max_2m_mean',
      'monthly/climate_summary/temperature_air_min_2m_mean',
      'monthly/climate_summary/precipitation_amount',
      'monthly/climate_summary/sunshine_duration',
      'monthly/climate_indices/count_days_frost',
      'monthly/climate_indices/count_days_summer',
    ])
    // no `max_missing`: a month is complete or it is a gap
    expect(query).not.toHaveProperty('max_missing')
  })
})

describe('the answer', () => {
  const answer = statisticsAnswer(['03379', '01975'], { timestamp: '1991/2020', gaps: { '03379': [[1999, 7]] } })

  it('is the months of every measure of each station', () => {
    const records = recordsOfAnswer(answer, ['03379', '01975'])
    expect([...records.months.keys()].sort()).toEqual(['01975', '03379'])
    const temperature = records.months.get('03379')!.temperatureMean!
    expect(temperature.size).toBe(360)
    expect(temperature.get(monthKey(1991, 1))).toBe(monthlyValue('03379', COMPARE_MEASURES[0]!, 1991, 1))
    expect(records.units).toMatchObject({ temperatureMean: '°C', precipitation: 'mm', sunshine: 'h', frostDays: '-' })
    expect(records.names.get('01975')).toBe('Hamburg-Fuhlsbüttel')
    expect(records.provider).toMatchObject({ attribution: 'Source: Deutscher Wetterdienst' })
    expect(records.notRead).toEqual([])
  })

  it('has an incomplete group as a gap, which takes the year out of the roll-up of that measure for both sides', () => {
    const records = recordsOfAnswer(answer, ['03379', '01975'])
    expect(records.months.get('03379')!.precipitation!.get(monthKey(1999, 7))).toBeNull()
    const rollup = rollUp(COMPARE_MEASURES[3]!, [records.months.get('03379')!.precipitation!, records.months.get('01975')!.precipitation!], { from: 1991, to: 2020 })
    expect(rollup.sharedYears).toHaveLength(29)
    expect(rollup.sides.map(side => side.lackedYears)).toEqual([[1999], []])
  })

  it('leaves out a series of a parameter the page did not ask for', () => {
    const stray = { ...answer, series: [...answer.series, { station_id: '03379', name: 'x', resolution: 'monthly', dataset: 'climate_summary', parameter: 'wind_force_beaufort_mean', unit: 'beaufort', unit_symbol: 'bft', groups: [] }] } as unknown as StatisticsResponse
    expect(recordsOfAnswer(stray, ['03379']).months.get('03379')).not.toHaveProperty('wind_force_beaufort_mean')
  })

  it('has no months for a station the answer has no series of', () => {
    const records = recordsOfAnswer(statisticsAnswer(['03379'], { timestamp: '1991/2020' }), ['03379', '01975'])
    expect(records.months.has('01975')).toBe(false)
    // no timeout was told: the station has no rows, which is not a station that was not read
    expect(records.notRead).toEqual([])
  })
})

describe('an answer that ran out of time', () => {
  it('names the stations it did not read, and is asked once more for exactly those', async () => {
    const asked: string[] = []
    const fetch = async (_url: string, options?: { query?: Record<string, string> }) => {
      const stations = options!.query!.stations!.split(',')
      asked.push(options!.query!.stations!)
      return statisticsAnswer(stations, { timestamp: '1991/2020', unread: asked.length === 1 ? ['01975'] : [] })
    }
    const records = await fetchCompareRecords(fetch as never, ['03379', '01975'], { from: 1991, to: 2020 })
    expect(asked).toEqual(['03379,01975', '01975'])
    expect([...records.months.keys()].sort()).toEqual(['01975', '03379'])
    expect(records.notRead).toEqual([])
  })

  it('keeps the station that did arrive where the second asking fails (the backend answers in part only after it read a station, so a station too slow alone is a 504), and asks no third time', async () => {
    const asked: string[] = []
    const fetch = async (_url: string, options?: { query?: Record<string, string> }) => {
      const stations = options!.query!.stations!.split(',')
      asked.push(options!.query!.stations!)
      if (asked.length > 1)
        throw new Error('Gateway Timeout')
      return statisticsAnswer(stations, { timestamp: '1991/2020', unread: ['01975'] })
    }
    const records = await fetchCompareRecords(fetch as never, ['03379', '01975'], { from: 1991, to: 2020 })
    expect(asked).toEqual(['03379,01975', '01975'])
    expect(records.months.has('03379')).toBe(true)
    expect(records.notRead).toEqual(['01975'])
  })

  it('fails where the first asking fails', async () => {
    const fetch = async () => {
      throw new Error('Bad Gateway')
    }
    await expect(fetchCompareRecords(fetch as never, ['03379', '01975'], { from: 1991, to: 2020 })).rejects.toThrow('Bad Gateway')
  })

  it('asks once for an answer that is whole', async () => {
    let asks = 0
    const fetch = async (_url: string, options?: { query?: Record<string, string> }) => {
      asks++
      return statisticsAnswer(options!.query!.stations!.split(','), { timestamp: '1991/2020' })
    }
    await fetchCompareRecords(fetch as never, ['03379', '01975'], { from: 1991, to: 2020 })
    expect(asks).toBe(1)
  })

  it('merges two reads', () => {
    const first = recordsOfAnswer(statisticsAnswer(['03379', '01975'], { timestamp: '1991/2020', unread: ['01975'] }), ['03379', '01975'])
    const later = recordsOfAnswer(statisticsAnswer(['01975'], { timestamp: '1991/2020' }), ['01975'])
    const merged = mergeRecords(first, later)
    expect(merged.months.size).toBe(2)
    expect(merged.notRead).toEqual([])
  })
})

describe('an answer of four stations that reads one more each time (GH-4871)', () => {
  const ids = ['03379', '01975', '00433', '05792']

  it('asks again for the ones not read while each asking reads another', async () => {
    const asked: string[] = []
    const records = await fetchCompareRecords((async (_url: string, options?: { query?: Record<string, string> }) => {
      const stations = options!.query!.stations!.split(',')
      asked.push(options!.query!.stations!)
      const answer = statisticsAnswer(stations, { timestamp: '1991/2020', unread: stations.slice(1) })
      return answer
    }) as CompareFetch, ids, { from: 1991, to: 2020 })
    expect(asked).toEqual(['03379,01975,00433,05792', '01975,00433,05792', '00433,05792', '05792'])
    expect(records.notRead).toEqual([])
    expect([...records.months.keys()].sort()).toEqual([...ids].sort())
  })

  it('stops where an asking reads nothing more', async () => {
    let calls = 0
    // the first asking reads one station, the second none
    const records = await fetchCompareRecords((async (_url: string, options?: { query?: Record<string, string> }) => {
      const stations = options!.query!.stations!.split(',')
      return statisticsAnswer(stations, { timestamp: '1991/2020', unread: ++calls === 1 ? stations.slice(1) : stations })
    }) as CompareFetch, ids, { from: 1991, to: 2020 })
    expect(calls).toBe(2)
    expect(records.notRead).toEqual(ids.slice(1))
  })
})
