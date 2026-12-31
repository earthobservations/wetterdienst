import type { Station } from '../../shared/types/api'
import { describe, expect, it } from 'vitest'
import { fullYearsInPeriod, listedNear, resolvePlace, resolveWeatherPlace } from '../../app/utils/compare-place'

// Which station stands for a place (GH-4826): the closest within 50 km that still reports and has 20 full years of the period

const NOW = Date.UTC(2026, 11, 17)
const PERIOD = { from: 1991, to: 2020 }
const station = (id: string, latitude: number, longitude: number, start: string | null, end: string | null = '2026-11-30T00:00:00+00:00'): Station => ({ station_id: id, name: id, region: null, latitude, longitude, elevation: 100, start_timestamp: start, end_timestamp: end })
// the place, and stations 5, 10 and 20 km north of it (a degree of latitude is 111 km)
const PLACE = { latitude: 48, longitude: 11 }
const at = (km: number) => 48 + km / 111.2

describe('the full years of a period that a record covers', () => {
  it('counts a year only where the record has it whole: it starts on 1 January and ends in December', () => {
    expect(fullYearsInPeriod(station('a', 0, 0, '1991-01-01T00:00:00+00:00'), PERIOD)).toBe(30)
    // a record that starts in June has no whole 1991
    expect(fullYearsInPeriod(station('a', 0, 0, '1991-06-01T00:00:00+00:00'), PERIOD)).toBe(29)
    expect(fullYearsInPeriod(station('a', 0, 0, '1954-06-01T00:00:00+00:00'), PERIOD)).toBe(30)
    expect(fullYearsInPeriod(station('a', 0, 0, '1980-01-01T00:00:00+00:00', '2010-06-30T00:00:00+00:00'), PERIOD)).toBe(19)
    expect(fullYearsInPeriod(station('a', 0, 0, '1980-01-01T00:00:00+00:00', '2010-12-31T00:00:00+00:00'), PERIOD)).toBe(20)
  })

  it('is none for a record outside the period, and counts a record with no end as running', () => {
    expect(fullYearsInPeriod(station('a', 0, 0, '2021-01-01T00:00:00+00:00'), PERIOD)).toBe(0)
    expect(fullYearsInPeriod(station('a', 0, 0, '1950-01-01T00:00:00+00:00', '1960-12-31T00:00:00+00:00'), PERIOD)).toBe(0)
    expect(fullYearsInPeriod(station('a', 0, 0, '2001-01-01T00:00:00+00:00', null), PERIOD)).toBe(20)
    expect(fullYearsInPeriod(station('a', 0, 0, null, null), PERIOD)).toBe(30)
  })
})

describe('the stations listed under a place', () => {
  const many = Array.from({ length: 8 }, (_, index) => station(`s${index}`, at(2 + index * 3), 11, index === 7 ? '1950-01-01T00:00:00+00:00' : '2015-01-01T00:00:00+00:00'))

  it('are the nearest five, and the station in use where it is farther (it is the one the page chose, so it is on the list)', () => {
    expect(listedNear(PLACE, many, [null], 5, NOW).map(entry => entry.station.station_id)).toEqual(['s0', 's1', 's2', 's3', 's4'])
    expect(listedNear(PLACE, many, ['s2'], 5, NOW).map(entry => entry.station.station_id)).toEqual(['s0', 's1', 's2', 's3', 's4'])
    const withUse = listedNear(PLACE, many, ['s7'], 5, NOW)
    expect(withUse.map(entry => entry.station.station_id)).toEqual(['s0', 's1', 's2', 's3', 's4', 's7'])
    // its height is against the closest station's, as for the others
    expect(withUse.at(-1)!.distanceKm).toBeGreaterThan(20)
    // the one the page chose for 1991-2020 is the eighth: the first with the years
    expect(resolvePlace(PLACE, many, PERIOD, NOW)!.station.station.station_id).toBe('s7')
  })

  it('keeps the station the page would choose on the list while the reader uses another, in the order of the distance', () => {
    const listed = listedNear(PLACE, many, ['s0', 's7'], 3, NOW).map(entry => entry.station.station_id)
    expect(listed).toEqual(['s0', 's1', 's2', 's7'])
  })

  it('has no station in use that is not one that reports', () => {
    expect(listedNear(PLACE, many, ['nobody'], 5, NOW)).toHaveLength(5)
  })
})

describe('the station that stands for a place', () => {
  it('is the closest where its record covers enough of the period', () => {
    const result = resolvePlace(PLACE, [station('far', at(20), 11, '1950-01-01T00:00:00+00:00'), station('near', at(5), 11, '1950-01-01T00:00:00+00:00')], PERIOD, NOW)!
    expect(result.station.station.station_id).toBe('near')
    expect(result).toMatchObject({ enough: true, passedOver: false })
  })

  it('passes over a closer station whose record is too short, and names it', () => {
    const result = resolvePlace(PLACE, [station('short', at(5), 11, '2012-01-01T00:00:00+00:00'), station('long', at(20), 11, '1950-01-01T00:00:00+00:00')], PERIOD, NOW)!
    expect(result.station.station.station_id).toBe('long')
    expect(result.closest.station.station_id).toBe('short')
    expect(result).toMatchObject({ enough: true, passedOver: true })
  })

  it('takes the closest where none has enough years, and says that none has', () => {
    const result = resolvePlace(PLACE, [station('a', at(5), 11, '2012-01-01T00:00:00+00:00'), station('b', at(10), 11, '2015-01-01T00:00:00+00:00')], PERIOD, NOW)!
    expect(result.station.station.station_id).toBe('a')
    expect(result).toMatchObject({ enough: false, passedOver: false })
  })

  it('takes no station beyond 50 km, none that has stopped reporting, and none for a place with nothing near', () => {
    expect(resolvePlace(PLACE, [station('far', at(80), 11, '1950-01-01T00:00:00+00:00')], PERIOD, NOW)).toBeNull()
    const closed = station('closed', at(5), 11, '1950-01-01T00:00:00+00:00', '2010-12-31T00:00:00+00:00')
    expect(resolvePlace(PLACE, [closed], PERIOD, NOW)).toBeNull()
    expect(resolvePlace(PLACE, [closed, station('open', at(30), 11, '1950-01-01T00:00:00+00:00')], PERIOD, NOW)!.station.station.station_id).toBe('open')
    expect(resolvePlace(PLACE, [], PERIOD, NOW)).toBeNull()
  })

  it('takes the closest where the period ends in the running year: no station is at fault that fewer than 20 of its years are over', () => {
    // 2007-2026 has 19 years that are over (it is December 2026): the closest stands, whatever its record
    const stations = [station('short', at(5), 11, '2012-01-01T00:00:00+00:00'), station('long', at(20), 11, '1950-01-01T00:00:00+00:00')]
    const result = resolvePlace(PLACE, stations, { from: 2007, to: 2026 }, NOW)!
    expect(result.station.station.station_id).toBe('short')
    expect(result).toMatchObject({ enough: true, passedOver: false })
    // one year earlier the 20 years are over, and the record counts
    expect(resolvePlace(PLACE, stations, { from: 2006, to: 2025 }, NOW)!.station.station.station_id).toBe('long')
  })

  it('does not count the running year of a record with no end, and does not wait for the December of the year just over', () => {
    expect(fullYearsInPeriod(station('a', 0, 0, '2007-01-01T00:00:00+00:00', null), { from: 2006, to: 2026 }, NOW)).toBe(19)
    // it is the first days of January 2027 and the list still ends in November 2026: 2007-2026 has no 20 years whole, and no station is at fault
    const january = Date.UTC(2027, 0, 5)
    const stations = [station('short', at(5), 11, '2012-01-01T00:00:00+00:00', '2026-11-30T00:00:00+00:00'), station('long', at(20), 11, '1950-01-01T00:00:00+00:00', '2026-11-30T00:00:00+00:00')]
    expect(resolvePlace(PLACE, stations, { from: 2007, to: 2026 }, january)!.station.station.station_id).toBe('short')
  })

  it('follows the period: the same stations give another one for another years', () => {
    const stations = [station('new', at(5), 11, '2005-01-01T00:00:00+00:00'), station('old', at(20), 11, '1950-01-01T00:00:00+00:00', '1990-12-31T00:00:00+00:00'), station('both', at(30), 11, '1950-01-01T00:00:00+00:00')]
    expect(resolvePlace(PLACE, stations, { from: 2005, to: 2024 }, NOW)!.station.station.station_id).toBe('new')
    expect(resolvePlace(PLACE, stations, PERIOD, NOW)!.station.station.station_id).toBe('both')
  })
})

describe('the station that stands for a place or a position worldwide (GH-5367)', () => {
  // [kilometres north of the place, height, first year of the record, has a WMO number]
  type Row = [km: number, elevation: number | null, from: number, wmo: boolean]
  const list = (rows: Record<string, Row>) => Object.entries(rows).map(([id, [km, elevation, from, wmo]]) => ({ ...station(id, at(km), 11, `${from}-01-01T00:00:00+00:00`), elevation, wmo_id: wmo ? id : null }))

  it.each<[string, Record<string, Row>, string]>([
    ['the weather station within 150 m of the closest', { gauge: [1, 500, 1950, false], weather: [10, 640, 1950, true] }, 'weather'],
    ['the closest where the weather station is farther off in height', { gauge: [1, 500, 1950, false], weather: [10, 800, 1950, true] }, 'gauge'],
    ['the stand-in where it is nearer in height than the weather station', { recent: [1, 500, 2015, false], older: [4.3, 700, 1950, false], weather: [27, 2500, 1950, true] }, 'older'],
    ['the weather station where the stand-in is as far off', { recent: [1, 500, 2015, false], older: [4, 800, 1950, false], weather: [16, 790, 1950, true] }, 'weather'],
    ['the older gauge where the weather station has too short a record', { recent: [1, 100, 2015, false], older: [4, 100, 1950, false], weather: [16, 100, 2015, true] }, 'older'],
    ['a weather station with no height', { gauge: [1, 500, 1950, false], weather: [10, null, 1950, true] }, 'weather'],
    ['a weather station where the closest has no height', { gauge: [1, null, 1950, false], weather: [10, 2500, 1950, true] }, 'weather'],
    ['the closest where no weather station is in reach', { gauge: [1, 100, 1950, false], weather: [60, 100, 1950, true] }, 'gauge'],
    ['the closest of all where no record is long enough', { gauge: [1, 100, 2015, false], weather: [10, 100, 2015, true] }, 'gauge'],
  ])('takes %s', (_, rows, taken) => {
    expect(resolveWeatherPlace(PLACE, list(rows), PERIOD, NOW)?.station.station.station_id).toBe(taken)
  })

  it('takes none where no station is within reach', () => {
    expect(resolveWeatherPlace(PLACE, list({ weather: [60, 100, 1950, true] }), PERIOD, NOW)).toBeNull()
  })
})
