import { describe, expect, it } from 'vitest'
import { OTHER_STATIONS, seriesOf, stationHeight, stationsOf, stationsRequest, takenAtAnyTime, takenOf, unnamedRequest, zeroedByRule } from '../../app/utils/explorer-estimate'
import { sharesOf } from '../../app/utils/live-estimate'

// What the Explorer's map of an interpolation or a summary works out (GH-5204)

const at = '2022-01-01T00:00:00+00:00'
const row = (value: number | null, ids: string[] | null, time = at) => ({ timestamp: time, resolution: 'daily', dataset: 'climate_summary', parameter: 'precipitation_amount', value, taken_station_ids: ids })
const point = { latitude: 50, longitude: 8.9 }
const station = (station_id: string, latitude: number, longitude: number, elevation: number | null = 100) => ({ station_id, name: `S${station_id}`, latitude, longitude, elevation })
const around = [station('a', 50.1, 8.9), station('b', 49.95, 9.0), station('c', 49.95, 8.8)]
const answer = (readings: (number | null)[], stations = around) => ({ stations, values: readings.map((value, i) => ({ station_id: stations[i]!.station_id, timestamp: at, value })) })

describe('the stations of an estimate', () => {
  it('are the ones the row names, none where it has no value', () => {
    expect(takenOf(row(1, ['a', 'b']))).toEqual(['a', 'b'])
    expect(takenOf(row(null, ['a']))).toEqual([])
    expect(takenOf({ ...row(1, null), taken_station_id: 'c' })).toEqual(['c'])
  })

  it('of other times are bounded', () => {
    const many = Array.from({ length: 20 }, (_, i) => row(1, [`s${i}`], `2022-01-${String(i + 1).padStart(2, '0')}T00:00:00+00:00`))
    expect(takenAtAnyTime(many)).toHaveLength(OTHER_STATIONS)
    // those of the times nearest the one without a value come first
    expect(takenAtAnyTime(many, many.length - 1)[0]).toBe(takenOf(many.at(-1)!)[0])
  })

  it('are in series of a parameter each, in time order', () => {
    const series = seriesOf([row(1, ['a'], '2022-01-02T00:00:00+00:00'), { ...row(2, ['a']), parameter: 'other' }, row(3, ['a'])])
    expect([...series.keys()]).toEqual(['daily/climate_summary/precipitation_amount', 'daily/climate_summary/other'])
    expect(series.get('daily/climate_summary/precipitation_amount')!.map(r => r.value)).toEqual([3, 1])
  })

  it('are asked for at the one time, with the names and units of the answer and nothing else of its query', () => {
    const query = { provider: 'dwd', network: 'observation', humanize: false, convert_units: true, unit_targets: '{}', latitude: 50, timestamp: '2022-01-01/2022-02-01', estimate_nearby_radius: 1 }
    expect(stationsRequest(query, row(1, ['a', 'b']), ['a', 'b'])).toEqual({
      path: '/api/values',
      query: { provider: 'dwd', network: 'observation', humanize: false, convert_units: true, unit_targets: '{}', parameters: 'daily/climate_summary/precipitation_amount', stations: 'a,b', timestamp: at, shape: 'long', min_coverage: 0, with_stations: true },
    })
  })

  it('are looked up by id where the readings name none of them', () => {
    const request = unnamedRequest({ provider: 'dwd', network: 'observation', humanize: true }, row(1, ['a', 'b']), ['a', 'b'], { stations: [around[0]!], values: [] })
    expect(request).toEqual({ path: '/api/stations', query: { provider: 'dwd', network: 'observation', parameters: 'daily/climate_summary/precipitation_amount', stations: 'b' } })
    expect(unnamedRequest({}, row(1, ['a']), ['a'], { stations: [around[0]!], values: [] })).toBeNull()
  })

  it('weighs a recorded answer of the backend so that the weighted readings give its value', () => {
    // `/api/interpolate` of dwd/observation, daily mean temperature of 2022-01-01 at 50.0, 8.9, and the readings and stations of `/api/values`
    const recorded = { ...row(10.0135, ['02480', '04411', '07341', '00917']), timestamp: '2022-01-01T00:00:00.000000+00:00' }
    const readings = { '00917': 8.9, '02480': 10.2, '04411': 10.2, '07341': 9.9 }
    const stations = stationsOf('interpolation', { latitude: 50, longitude: 8.9 }, recorded, recorded.taken_station_ids!, {
      stations: [
        { station_id: '00917', name: 'Darmstadt', latitude: 49.8809, longitude: 8.6779, elevation: 162 },
        { station_id: '02480', name: 'Kahl/Main', latitude: 50.0643, longitude: 8.993, elevation: 108 },
        { station_id: '04411', name: 'Schaafheim-Schlierbach', latitude: 49.9195, longitude: 8.9672, elevation: 155 },
        { station_id: '07341', name: 'Offenbach-Wetterpark', latitude: 50.09, longitude: 8.7862, elevation: 119 },
      ],
      values: Object.entries(readings).map(([station_id, value]) => ({ station_id, timestamp: recorded.timestamp, value })),
    })
    expect(stations.reduce((sum, s) => sum + s.weight! * s.reading!, 0)).toBeCloseTo(10.0135, 3)
    expect(stations.reduce((sum, s) => sum + s.weight!, 0)).toBeCloseTo(1, 10)
  })

  it('carry distance, height, reading and the weight the backend gives them', () => {
    const stations = stationsOf('interpolation', point, row(2, ['a', 'b', 'c']), ['a', 'b', 'c'], answer([1, 2, 3]))
    const shares = sharesOf(point, around.map(s => ({ id: s.station_id, ...s })))!
    for (const each of stations) {
      expect(each.weight).toBeCloseTo(shares.find(s => s.id === each.id)!.weight, 10)
      expect(each.taken).toBe(true)
    }
    expect(stations.map(s => s.distance)).toEqual(stations.map(s => s.distance).sort((a, b) => a! - b!))
    expect(stations.find(s => s.id === 'a')).toMatchObject({ reading: 1, elevation: 100, name: 'Sa' })
  })

  it('have no weights where a station has no position, or where the positions give one of them none', () => {
    const missing = stationsOf('interpolation', point, row(2, ['a', 'b', 'c', 'x']), ['a', 'b', 'c', 'x'], answer([1, 2, 3]))
    expect(missing.map(s => s.weight)).toEqual([null, null, null, null])
    // all on one side of the point, which they do not surround
    const aside = [station('a', 51, 8.9), station('b', 51.1, 9), station('c', 51.2, 8.8)]
    expect(stationsOf('interpolation', point, row(2, ['a', 'b', 'c']), ['a', 'b', 'c'], answer([1, 2, 3], aside)).map(s => s.weight)).toEqual([null, null, null])
  })

  it('give the one station that answers alone the whole weight', () => {
    expect(stationsOf('interpolation', point, row(2, ['a']), ['a'], answer([2]))[0]!.weight).toBe(1)
  })

  it('give no weight in a summary, whose station states its distance, and leave a missing height out', () => {
    const [only] = stationsOf('summary', point, { ...row(2, null), taken_station_id: 'a', distance: 11.11 }, ['a'], answer([2], [station('a', 50.1, 8.9, -999)]))
    expect(only).toMatchObject({ weight: null, distance: 11.11, elevation: null, taken: true })
  })

  it('are not taken at a time without a value', () => {
    const stations = stationsOf('interpolation', point, row(null, []), ['a', 'b'], answer([1, null]))
    expect(stations.map(s => [s.taken, s.weight])).toEqual([[false, null], [false, null]])
  })

  it('tell an estimate of 0 by the rule for rain from a plain 0', () => {
    const taken = (readings: number[]) => stationsOf('interpolation', point, row(0, ['a', 'b', 'c']), ['a', 'b', 'c'], answer(readings))
    expect(zeroedByRule('interpolation', row(0, ['a', 'b', 'c']), taken([0, 0, 1]))).toBe(true)
    expect(zeroedByRule('interpolation', row(0, ['a', 'b', 'c']), taken([0, 0, 0]))).toBe(false)
    expect(zeroedByRule('interpolation', row(0, ['a', 'b', 'c']), taken([-1, 0, 1]))).toBe(false)
    expect(zeroedByRule('summary', row(0, ['a']), taken([0, 0, 1]))).toBe(false)
    // a temperature brought to 0 by its height: all the weight recorded something
    expect(zeroedByRule('interpolation', row(0, ['a', 'b', 'c']), taken([0.8, 1, 1.3]))).toBe(false)
  })
})

describe('a height of a station list', () => {
  it('is none where it is a code for missing, and 0 only for the sources that mean unknown by it', () => {
    expect(stationHeight(-999)).toBeNull()
    expect(stationHeight(0, 'dwd/observation')).toBe(0)
    expect(stationHeight(0, 'noaa/ghcn')).toBeNull()
  })
})
