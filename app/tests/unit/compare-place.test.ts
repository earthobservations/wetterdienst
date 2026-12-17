import type { Station } from '../../shared/types/api'
import { describe, expect, it } from 'vitest'
import { fullYearsInPeriod, resolvePlace } from '../../app/utils/compare-place'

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

  it('follows the period: the same stations give another one for another years', () => {
    const stations = [station('new', at(5), 11, '2005-01-01T00:00:00+00:00'), station('old', at(20), 11, '1950-01-01T00:00:00+00:00', '1990-12-31T00:00:00+00:00'), station('both', at(30), 11, '1950-01-01T00:00:00+00:00')]
    expect(resolvePlace(PLACE, stations, { from: 2005, to: 2024 }, NOW)!.station.station.station_id).toBe('new')
    expect(resolvePlace(PLACE, stations, PERIOD, NOW)!.station.station.station_id).toBe('both')
  })
})
