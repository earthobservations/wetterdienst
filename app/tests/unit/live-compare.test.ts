import type { LiveRequest, LiveStation, ValuesAnswer } from '../../app/utils/live-estimate'
import { describe, expect, it } from 'vitest'
import { compare, compareRequest, daysOf, differenceText, meanDifference, occurrenceRule, occurrenceThreshold, reduceToHeight } from '../../app/utils/live-compare'
import cases from '../fixtures/live-compare.json'

// The comparison of the live example (GH-5196) works out in the browser what the backend gives with a station left out. `live-compare.json` holds
// what `get_interpolated_df` gave on real DWD data with that station out of the station list (`scripts/record-live-compare.py`).

interface Case {
  name: string
  request: LiveRequest
  station: LiveStation
  query: Record<string, string>
  answer: ValuesAnswer
  expected: { date: string, value: number | null, taken: string[] }[]
}

const recorded = cases as unknown as Case[]
const named = (name: string) => recorded.find(c => c.name === name)!
const run = (c: Case) => compare(c.request, c.station, c.answer)!

describe('the comparison of a station against the backend', () => {
  it.each(recorded)('$name', ({ request, station, answer, expected, query }) => {
    // the radius of one case is widened, so that pressure has stations around it
    expect(compareRequest(request)).toEqual({ path: '/api/values', query: { ...query, distance: '40' } })
    const { estimates } = compare(request, station, answer)!.data
    expect(estimates.map(row => row.date)).toEqual(daysOf(request.start, request.end))
    // the backend gives no rows at all where it has no station to read
    const wanted = new Map(expected.map(row => [row.date, row]))
    for (const row of estimates) {
      const backend = wanted.get(row.date)
      expect([row.date, row.taken.toSorted()]).toEqual([row.date, backend?.taken.toSorted() ?? []])
      if (!backend || backend.value === null)
        expect(row.value).toBeNull()
      else
        expect(row.value).toBeCloseTo(backend.value, 3)
    }
  })

  it('holds cases of each rule', () => {
    expect(new Set(run(named('Offenbach with a neighbour\'s gap')).data.estimates.map(row => row.taken.join())).size).toBeGreaterThan(1)
    const rain = named('Frankfurt airport, rain')
    const read = run(rain)
    // days on which something fell at a station that took part, and the estimate is 0
    const dry = read.data.estimates.filter(row => row.value === 0 && row.taken.some(id => (read.data.readings[id]?.[row.date] ?? 0) > 0))
    expect(dry.length).toBeGreaterThan(0)
  })

  it('leaves out the station, and names it as such', () => {
    const { data, station } = run(named('Offenbach near Frankfurt'))
    expect(data.leftOut).toEqual([station.id])
    expect(data.stations[0]).toMatchObject({ id: station.id, distance: 0 })
    expect(data.estimates.every(row => !row.taken.includes(station.id))).toBe(true)
  })
})

const DAY = '2022-01-01'
const AT: LiveStation = { id: 'a', name: 'At', latitude: 50, longitude: 9, elevation: 100, distance: 0 }
const REQUEST: LiveRequest = { mode: 'interpolation', parameter: 'temperature_air_mean_2m', latitude: 50, longitude: 9, elevation: null, start: DAY, end: DAY }
function row(id: string, latitude: number, longitude: number, distance: number, name = id) {
  return { station_id: id, name, latitude, longitude, elevation: 100, distance, start_timestamp: '2000-01-01T00:00:00+00:00', end_timestamp: '2026-01-01T00:00:00+00:00' }
}
const AROUND = [row('n', 50.1, 9, 11), row('se', 49.95, 9.1, 9), row('sw', 49.95, 8.9, 9)]
function answered(stations = AROUND, values: Record<string, number> = { a: 4, n: 1, se: 2, sw: 3 }, extra: Partial<ValuesAnswer> = {}): ValuesAnswer {
  return { stations, values: Object.entries(values).map(([station_id, value]) => ({ station_id, timestamp: DAY, value })), ...extra }
}
const estimateOf = (answer: ValuesAnswer, request = REQUEST) => compare(request, AT, answer)!.data.estimates[0]!

describe('which stations count', () => {
  it('leaves out a station within 1 km and one of the same name, and names them', () => {
    const near = row('near', 50.004, 9, 0.5)
    const twin = row('twin', 50.05, 9, 5, 'At')
    const comparison = compare(REQUEST, AT, answered([...AROUND, near, twin], { a: 4, n: 1, se: 2, sw: 3, near: 50, twin: 60 }))!
    expect(comparison.alsoLeftOut.map(s => s.id)).toEqual(['near', 'twin'])
    expect(comparison.data.estimates[0]!.taken.toSorted()).toEqual(['n', 'se', 'sw'])
  })

  it('leaves out a reading a check flags suspect, and one outside the days the station is listed for', () => {
    const flagged = answered()
    flagged.values.find(v => v.station_id === 'n')!.quality_flags = 'suspect:range'
    expect(estimateOf(flagged)).toMatchObject({ value: null, taken: [] })
    const ended = AROUND.map(s => s.station_id === 'n' ? { ...s, end_timestamp: '2021-12-29T00:00:00+00:00' } : s)
    expect(estimateOf(answered(ended)).value).toBeNull()
    // two days after the end of its list a station may still report
    const lagging = AROUND.map(s => s.station_id === 'n' ? { ...s, end_timestamp: '2021-12-30T00:00:00+00:00' } : s)
    expect(estimateOf(answered(lagging)).value).not.toBeNull()
  })

  it('counts a station from the first day of its list, and leaves out one just inside 1 km', () => {
    const from = (start_timestamp: string) => AROUND.map(s => s.station_id === 'n' ? { ...s, start_timestamp } : s)
    expect(estimateOf(answered(from('2022-01-01T00:00:00+00:00'))).value).not.toBeNull()
    expect(estimateOf(answered(from('2022-01-02T00:00:00+00:00'))).value).toBeNull()
    const near = compare(REQUEST, { ...AT, distance: 12 }, answered([...AROUND, row('near', 50.008, 9, 0.95)]))!
    expect(near.alsoLeftOut.map(s => s.id)).toEqual(['near'])
    expect(near.data.stations[0]!.distance).toBe(0)
  })

  it('does not count a day whose reading of the station compared is suspect', () => {
    const answer = answered()
    answer.values.find(v => v.station_id === 'a')!.quality_flags = 'suspect:stuck'
    const comparison = compare(REQUEST, AT, answer)!
    expect(comparison.suspect).toEqual([DAY])
    expect(meanDifference(comparison)).toBeNull()
  })

  it('leaves out a station of unknown height where a height is given', () => {
    const unknown = AROUND.map(s => s.station_id === 'n' ? { ...s, elevation: null } : s)
    expect(estimateOf(answered(unknown as never)).value).not.toBeNull()
    expect(estimateOf(answered(unknown as never), { ...REQUEST, elevation: 100 }).value).toBeNull()
  })

  it.each(['file-skipped', 'timeout-partial', 'rows-capped', 'answer-truncated'])('gives no comparison of an answer that says %s', (code) => {
    expect(compare(REQUEST, AT, answered(AROUND, undefined, { metadata: { warnings: [{ code }] } }))).toBeNull()
  })

  it('takes an answer that only names the stations outside the window', () => {
    expect(compare(REQUEST, AT, answered(AROUND, undefined, { metadata: { warnings: [{ code: 'stations-outside-window' }] } }))).not.toBeNull()
  })
})

describe('the height and the zero rule', () => {
  it('brings temperature by the lapse rate and pressure by the barometric formula', () => {
    expect(reduceToHeight('temperature_air_mean_2m', 10, 100, 1100)).toBeCloseTo(3.5, 10)
    expect(reduceToHeight('pressure_air_site_mean', 1000, 0, 0)).toBe(1000)
    expect(reduceToHeight('pressure_air_site_mean', 1000, -600, 0)).toBeNull()
    expect(reduceToHeight('precipitation_amount', 5, null, 800)).toBe(5)
  })

  it('asks less of the weight below a day', () => {
    const parts = [{ value: 1, weight: 0.4 }, { value: 0, weight: 0.6 }]
    expect(occurrenceRule('precipitation_amount', 0.4, parts, 'hourly')).toBe(0.4)
    expect(occurrenceRule('precipitation_amount', 0.4, parts, 'daily')).toBe(0)
    expect(occurrenceThreshold('10_minutes')).toBe(0.3)
    expect(occurrenceThreshold('monthly')).toBe(0.5)
  })

  it('answers 0 where less than half of the weight recorded something', () => {
    const parts = [{ value: 1, weight: 0.4 }, { value: 0, weight: 0.6 }]
    expect(occurrenceRule('precipitation_amount', 0.4, parts)).toBe(0)
    expect(occurrenceRule('temperature_air_mean_2m', 0.4, parts)).toBe(0.4)
    expect(occurrenceRule('precipitation_amount', 0.5, [{ value: 1, weight: 0.5 }, { value: 0, weight: 0.5 }])).toBe(0.5)
  })
})

describe('the difference', () => {
  it('is the mean absolute one over the days with both', () => {
    const request = { ...REQUEST, end: '2022-01-03' }
    const answer = answered()
    answer.values.push(...['n', 'se', 'sw'].map(station_id => ({ station_id, timestamp: '2022-01-02', value: 2 })))
    answer.values.push({ station_id: 'a', timestamp: '2022-01-03', value: 9 })
    const comparison = compare(request, AT, answer)!
    const difference = meanDifference(comparison)!
    expect(difference.days).toBe(1)
    expect(difference.mean).toBeCloseTo(Math.abs(comparison.data.estimates[0]!.value! - 4), 10)
    expect(differenceText(difference, '°C')).toMatch(/^\d+\.\d °C off on average$/)
    expect(differenceText({ mean: 0.01, days: 1 }, 'mm')).toBe('less than 0.1 mm off on average')
    expect(differenceText({ mean: 0, days: 1 }, 'mm')).toBe('0.0 mm off on average')
  })
})
