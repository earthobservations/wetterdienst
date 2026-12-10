import type { Station } from '../../shared/types/api'
import { describe, expect, it } from 'vitest'
import { mergeStations } from '../../app/utils/query-tables'

// The stations of the lists of several datasets as one (GH-4554), and what a later list adds to a station the first has (GH-4713)

const station = (fields: Record<string, unknown>) => ({ station_id: '01975', name: 'Hamburg-Fuhlsbüttel', region: 'Hamburg', latitude: 53.63, longitude: 9.99, elevation: 11, start_timestamp: '1891-01-01T00:00:00+00:00', end_timestamp: null, ...fields }) as unknown as Station

describe('mergeStations', () => {
  it('has a station of two lists once, in the order the lists come', () => {
    const merged = mergeStations([
      [station({ station_id: 'a', resolution: 'daily' }), station({ station_id: 'b', resolution: 'daily' })],
      [station({ station_id: 'b', resolution: 'hourly' }), station({ station_id: 'c', resolution: 'hourly' })],
    ])
    expect(merged.map(row => row.station_id)).toEqual(['a', 'b', 'c'])
    expect((merged[1] as unknown as Record<string, unknown>).resolution).toBe('daily')
  })

  it('fills an id the first copy lacks from a later list, and keeps what the first has', () => {
    const first = station({ wmo_id: null, wigos_id: '', icao_id: 'EDDH' })
    const merged = mergeStations([[first], [station({ wmo_id: '10147', wigos_id: '0-20000-0-10147', icao_id: 'XXXX' })]])
    expect(merged).toHaveLength(1)
    expect(merged[0]).toMatchObject({ wmo_id: '10147', wigos_id: '0-20000-0-10147', icao_id: 'EDDH' })
  })

  it('fills a field the first copy has no key for, and from the first later list that has it', () => {
    const merged = mergeStations([
      [station({ station_id: 'a' })],
      [station({ station_id: 'a', wmo_id: null, region: null })],
      [station({ station_id: 'a', wmo_id: '1', region: 'Hessen' })],
      [station({ station_id: 'a', wmo_id: '2' })],
    ])
    expect(merged[0]).toMatchObject({ wmo_id: '1', region: 'Hamburg' })
    const bare = mergeStations([[station({ region: null })], [station({ region: 'Hessen' })]])
    expect(bare[0]!.region).toBe('Hessen')
  })

  it('leaves the lists as they are: the row it fills is a copy', () => {
    const first = station({ wmo_id: null })
    const later = station({ wmo_id: '10147' })
    const merged = mergeStations([[first], [later]])
    expect(merged[0]).not.toBe(first)
    expect((first as unknown as Record<string, unknown>).wmo_id).toBeNull()
    expect(mergeStations([[first], [station({ wmo_id: null })]])[0]).toBe(first)
  })

  it('does not fill what the list says of its record: the first copy\'s span, dataset and resolution stand', () => {
    const merged = mergeStations([
      [station({ resolution: 'daily', dataset: null, end_timestamp: null, start_timestamp: null })],
      [station({ resolution: 'hourly', dataset: 'air_temperature', end_timestamp: '2020-01-01T00:00:00+00:00', start_timestamp: '1950-01-01T00:00:00+00:00' })],
    ])
    expect(merged[0]).toMatchObject({ resolution: 'daily', dataset: null, end_timestamp: null, start_timestamp: null })
  })

  it('fills the position as a whole: the point of one list is not mixed with another\'s', () => {
    const mixed = mergeStations([[station({ latitude: null })], [station({ latitude: 53.63, longitude: 10.01 })]])
    expect(mixed[0]).toMatchObject({ latitude: null, longitude: 9.99 })
    const none = mergeStations([[station({ latitude: null, longitude: null })], [station({ latitude: 53.63, longitude: 10.01 })]])
    expect(none[0]).toMatchObject({ latitude: 53.63, longitude: 10.01 })
  })
})
