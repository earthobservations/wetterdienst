import { describe, expect, it } from 'vitest'
import {
  dayView,
  estimateRequest,
  firstDayOf,
  hullOf,
  liveData,
  liveExplorerAddress,
  readForm,
  readingPoints,
  sharesOf,
  toUtm,
  utmZone,
  valuesRequest,
  weightText,
} from '../../app/utils/live-estimate'
import { colorOf, pathOf } from '../../app/utils/live-estimate-marks'

// The live example of interpolation and summary (GH-5175): what it asks, and the weights it works out from the stations' positions, which is
// held to the backend's projection (`utm.from_latlon`) and to the values the backend answered (`live-estimate-example.test.ts`).

describe('utm', () => {
  // `utm.from_latlon` of the backend's environment
  it.each([
    [50, 8.9, 32, 492833.293, 5538635.494],
    [49.8809, 8.6779, 32, 476859.079, 5525438.498],
    [-33.9, 151.2, 56, 333568.941, 6247473.337],
    [60.4, 5.3, 32, 296191.547, 6701684.476],
    [0.1, -0.1, 30, 822835.705, 11067.274],
    [70, 179.9, 60, 610660.465, 7768505.453],
  ])('places %f, %f as the backend does', (latitude, longitude, zone, easting, northing) => {
    expect(utmZone(latitude, longitude)).toBe(zone)
    const [x, y] = toUtm(latitude, longitude, zone)
    expect(x).toBeCloseTo(easting, 2)
    expect(y).toBeCloseTo(northing, 2)
  })
})

const at = (id: string, latitude: number, longitude: number) => ({ id, latitude, longitude })

describe('the weights of stations across the equator from the point', () => {
  // `natural_neighbour_weights` of the backend, every station placed in the point's zone and hemisphere (`utm.from_latlon` forced to them)
  const around = [at('0', 0.2, 36.8), at('1', -0.15, 36.6), at('2', -0.15, 37.05), at('3', -0.02, 36.85)]
  it.each([
    [0.05, [0.35103, 0.052377, 0.003213, 0.59338]],
    [-0.05, [0.010486, 0.175938, 0.07256, 0.741016]],
  ])('are the backend\'s for a point at %f', (latitude, expected) => {
    const shares = sharesOf({ latitude, longitude: 36.82 }, around)!
    shares.forEach((share, index) => expect(share.weight).toBeCloseTo(expected[index]!, 5))
  })
})
const POINT = { latitude: 50, longitude: 9 }

describe('sharesOf', () => {
  const weights = (stations: ReturnType<typeof at>[], point = POINT) => Object.fromEntries(sharesOf(point, stations)!.map(s => [s.id, s.weight]))

  // the same positions and weights as `natural_neighbour_weights` of the backend gives (`tests/core/test_natural_neighbour.py` holds that one)
  it('gives the weights of the backend', () => {
    const found = weights([at('a', 50.1, 9), at('b', 49.95, 9.1), at('c', 49.95, 8.9), at('d', 50.05, 9.15)])
    for (const [id, weight] of Object.entries({ a: 0.28546875, b: 0.26806864, c: 0.37501619, d: 0.07144642 }))
      expect(found[id]).toBeCloseTo(weight, 6)
    expect(Object.values(found).reduce((sum, weight) => sum + weight, 0)).toBeCloseTo(1, 9)
  })

  it('splits evenly among stations on a circle around the point', () => {
    const found = weights([at('n', 50.1, 9), at('s', 49.9, 9), at('e', 50, 9.1553), at('w', 50, 8.8447)])
    for (const weight of Object.values(found))
      expect(weight).toBeCloseTo(0.25, 2)
  })

  it('gives a station that answers alone the whole weight', () => {
    expect(weights([at('a', 50.001, 9)])).toEqual({ a: 1 })
  })

  it('claims nothing where the stations do not surround the point', () => {
    expect(sharesOf({ latitude: 52, longitude: 9 }, [at('a', 50.1, 9), at('b', 49.95, 9.1), at('c', 49.95, 8.9)])).toBeNull()
    expect(sharesOf(POINT, [])).toBeNull()
  })
})

const REQUEST = { mode: 'interpolation', parameter: 'temperature_air_mean_2m', latitude: 50, longitude: 8.9, elevation: null, start: '2022-01-01', end: '2022-01-31' } as const

describe('the requests', () => {
  it('asks for the estimate, then the readings of the stations it took', () => {
    expect(estimateRequest(REQUEST).path).toBe('/api/interpolate')
    expect(estimateRequest(REQUEST).query).toMatchObject({ parameters: 'daily/climate_summary/temperature_air_mean_2m', timestamp: '2022-01-01/2022-01-31', with_stations: 'true' })
    expect(estimateRequest(REQUEST).query).not.toHaveProperty('elevation')
    expect(estimateRequest({ ...REQUEST, elevation: 0 }).query.elevation).toBe('0')
    expect(valuesRequest(REQUEST, ['1', '2']).query.stations).toBe('1,2')
  })

  it('asks a summary for the nearest stations to the point', () => {
    const request = { ...REQUEST, mode: 'summary' } as const
    expect(estimateRequest(request).path).toBe('/api/summarize')
    expect(valuesRequest(request, []).query).toMatchObject({ latitude: '50', longitude: '8.9', rank: '5' })
    expect(valuesRequest(request, []).query).not.toHaveProperty('stations')
  })

  it('opens the same request in the Explorer', () => {
    const query = new URL(liveExplorerAddress({ ...REQUEST, elevation: 120 }), 'http://x').searchParams
    expect(Object.fromEntries(query)).toEqual({
      provider: 'dwd',
      network: 'observation',
      resolution: 'daily',
      dataset: 'climate_summary',
      parameters: 'temperature_air_mean_2m',
      mode: 'interpolation',
      interpolationSource: 'manual',
      lat: '50',
      lon: '8.9',
      elevation: '120',
      startDate: '2022-01-01',
      endDate: '2022-01-31',
    })
  })
})

describe('readForm', () => {
  const form = { latitude: '50', longitude: '8.9', elevation: '', start: '2022-01-01', end: '2022-01-31' }
  const read = (changed: Partial<typeof form>, parameter: Parameters<typeof readForm>[2] = 'temperature_air_mean_2m') => readForm({ ...form, ...changed }, 'summary', parameter)

  it('reads a request', () => {
    expect(read({ elevation: '0' })).toEqual({ request: { ...REQUEST, mode: 'summary', elevation: 0 } })
  })

  it('reads three decimals that no thousands separator could mean', () => {
    expect(read({ elevation: '112.345' })).toEqual({ request: expect.objectContaining({ elevation: 112.345 }) })
    expect(read({ elevation: '0.125' })).toEqual({ request: expect.objectContaining({ elevation: 0.125 }) })
  })

  it('reads a decimal comma', () => {
    expect(read({ latitude: '50,1', elevation: '112,5' })).toEqual({ request: expect.objectContaining({ latitude: 50.1, elevation: 112.5 }) })
  })

  it.each([
    [{ latitude: '' }, 'latitude'],
    [{ latitude: '85' }, 'latitude'],
    [{ longitude: '181' }, 'longitude'],
    [{ elevation: '9001' }, 'height'],
    [{ elevation: 'x' }, 'height'],
    [{ elevation: '1,200' }, 'height'],
    [{ elevation: '1.200' }, 'height'],
    [{ start: '2022-02-30' }, 'first and the last day'],
    [{ end: '2021-12-31' }, 'before'],
    [{ end: '2022-02-01' }, '31 days'],
  ])('refuses %o', (changed, words) => {
    expect((read(changed) as { error: string }).error).toContain(words)
  })

  it('needs a height for station pressure, and takes none for precipitation', () => {
    expect(read({}, 'pressure_air_site_mean')).toHaveProperty('error')
    expect(read({ elevation: '100' }, 'precipitation_amount')).toEqual({ request: expect.objectContaining({ elevation: null }) })
  })
})

describe('liveData and dayView', () => {
  const data = liveData(
    {
      values: [
        { timestamp: '2022-01-01T00:00:00+00:00', value: 1, taken_station_id: 'far' },
        { timestamp: '2022-01-02T00:00:00+00:00', value: null, taken_station_id: null },
      ],
      stations: [{ station_id: 'far', name: 'Far', latitude: 50, longitude: 9.3, elevation: null, distance: 20 }],
    },
    {
      stations: [{ station_id: 'near', name: 'Near', latitude: 50, longitude: 9.1, elevation: 100, distance: 5 }],
      values: [{ station_id: 'far', timestamp: '2022-01-01T00:00:00+00:00', value: 1 }],
    },
  )

  it('lists the stations of both answers, nearest first', () => {
    expect(data.stations.map(s => s.id)).toEqual(['near', 'far'])
  })

  it('opens a summary on the first day another station is taken, not on a day with none', () => {
    const day = (n: number, value: number | null, id: string | null) => ({ timestamp: `2022-01-0${n}T00:00:00+00:00`, value, taken_station_id: id })
    const read = liveData({ values: [day(1, 1, 'near'), day(2, null, null), day(3, 2, 'far')] }, null)
    expect(firstDayOf(read, { ...REQUEST, mode: 'summary' })).toBe('2022-01-03')
  })

  it('tells the station a summary took, and none where there is no value', () => {
    const request = { ...REQUEST, mode: 'summary' } as const
    expect(dayView(data, request, '2022-01-01').rows.map(r => [r.station.id, r.role, r.value])).toEqual([['near', 'not taken', null], ['far', 'taken', 1]])
    expect(dayView(data, request, '2022-01-02').rows.every(r => !r.used)).toBe(true)
  })
})

describe('the stations\' marks', () => {
  it('give no two stations of an answer the same colour and shape, also past the six colours', () => {
    expect(new Set(Array.from({ length: 12 }, (_, slot) => `${colorOf(slot, false)} ${pathOf(slot)}`)).size).toBe(12)
  })
})

describe('readingPoints', () => {
  it('marks the readings that no line would show', () => {
    expect(readingPoints([3])).toEqual([{ value: 3, symbolSize: 7 }])
    expect(readingPoints([1, 2, null, 3, null, 4])).toEqual([1, 2, null, { value: 3, symbolSize: 7 }, null, { value: 4, symbolSize: 7 }])
  })
})

describe('a weight', () => {
  it('of a named station is not written as 0 %', () => {
    expect([weightText(0.254), weightText(0.004), weightText(0)]).toEqual(['25 %', '<\u00A01\u00A0%', '0 %'])
  })
})

describe('the area stations span (GH-5191)', () => {
  const at = (latitude: number, longitude: number) => ({ latitude, longitude })

  it('has the outer ones as corners, in turn', () => {
    expect(hullOf([at(0, 0), at(1, 1), at(0, 2), at(2, 2), at(2, 0)])).toEqual([at(0, 0), at(0, 2), at(2, 2), at(2, 0)])
  })

  it('is none for two stations or stations on a line', () => {
    expect(hullOf([at(0, 0), at(1, 1)])).toEqual([])
    expect(hullOf([at(0, 0), at(1, 1), at(2, 2)])).toEqual([])
  })
})
