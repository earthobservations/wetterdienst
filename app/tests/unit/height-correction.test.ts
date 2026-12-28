import { describe, expect, it } from 'vitest'
import { broughtTo, heightCorrection } from '../../app/utils/height-correction'

describe('the correction of a reading for height', () => {
  it('is a rate per metre in the unit of the values', () => {
    expect(heightCorrection('temperature_air_mean_2m', '°C')).toEqual({ kind: 'rate', perMetre: 0.0065 })
    expect(heightCorrection('temperature_air_mean_2m', '°F')).toEqual({ kind: 'rate', perMetre: 0.0065 * 1.8 })
    expect(broughtTo(heightCorrection('temperature_dew_point_2m', 'K')!, 280, 100, 600)).toBeCloseTo(279, 10)
  })

  it('is a factor for a pressure at the station, in any unit', () => {
    const by = heightCorrection('pressure_air_site', 'Pa')!
    // the backend's `standard_station_pressure(800) / standard_station_pressure(100)`
    expect(broughtTo(by, 1000, 100, 800)).toBeCloseTo(1000 * ((1 - 2.25577e-5 * 800) / (1 - 2.25577e-5 * 100)) ** 5.25588, 4)
  })

  it('is none for a quantity that does not fall with height, or a unit with no step known', () => {
    expect(heightCorrection('precipitation_amount', 'mm')).toBeNull()
    expect(heightCorrection('temperature_air_2m', '°R')).toBeNull()
  })
})

describe('a reading brought to nothing', () => {
  it('is 0, without the remainder of the floating point or a minus', () => {
    const value = broughtTo({ kind: 'rate', perMetre: 0.0065 }, 14.3, 0, 2200)
    expect(Object.is(value, 0)).toBe(true)
  })
})
