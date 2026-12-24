import type { DataSettings } from '../../app/types/data-settings.type'
import { describe, expect, it } from 'vitest'
import { addressSettings, settingsAddress } from '../../app/utils/explorer-address'

const DEFAULTS: DataSettings = {
  shape: 'long',
  skipEmpty: false,
  skipThreshold: 0.95,
  skipCriteria: 'min',
  dropNulls: true,
  useNearbyStationDistance: 1,
  stationDistanceHomogeneous: 40,
  stationDistanceHeterogeneous: 20,
  useStationDistancePerParameter: {},
  minGainOfValuePairs: 0.1,
  numAdditionalStations: 3,
}
const PARAMETERS = ['temperature_air_mean_2m', 'precipitation_amount']

// key, a value off the default, its text in the address, and texts no link is read with
const SETTINGS: [keyof DataSettings, unknown, string, string[]][] = [
  ['skipThreshold', 0.5, '0.5', ['', '0', '1.5', '-1', 'half', '0.5x', 'Infinity', 'NaN']],
  ['skipCriteria', 'max', 'max', ['', 'median', 'MIN']],
  ['useNearbyStationDistance', 0, '0', ['', '-1', '2km', 'Infinity']],
  ['stationDistanceHomogeneous', 10, '10', ['', '-1', '201', '10km', 'Infinity']],
  ['stationDistanceHeterogeneous', 200, '200', ['', '-1', '201', 'abc']],
  ['minGainOfValuePairs', 0.25, '0.25', ['', '0', '-0.1', '2', 'x']],
  ['numAdditionalStations', 0, '0', ['', '-1', '1.5', '21', 'x']],
  ['useStationDistancePerParameter', { precipitation_amount: 10, temperature_air_mean_2m: 55.5 }, 'precipitation_amount:10,temperature_air_mean_2m:55.5', ['', ':10', 'precipitation_amount', 'precipitation_amount:', 'precipitation_amount:-1', 'precipitation_amount:201', 'precipitation_amount:1:2', 'no_such_parameter:10', '__proto__:10', 'wind_speed:10']],
]

describe('the settings in the Explorer\'s address (GH-4842)', () => {
  it.each(SETTINGS)('writes %s where it differs, reads it back, and leaves the default out', (key, value, text, malformed) => {
    const name = key === 'useStationDistancePerParameter' ? 'stationDistancePerParameter' : key
    const changed = { ...DEFAULTS, [key]: value }
    const written = settingsAddress(changed, DEFAULTS, PARAMETERS)
    expect(written).toEqual({ [name]: text })
    expect(addressSettings(written, PARAMETERS)).toEqual({ [key]: value })
    // a repeated key: the first one
    expect(addressSettings({ [name]: [text, 'x'] }, PARAMETERS)).toEqual({ [key]: value })
    expect(settingsAddress(DEFAULTS, DEFAULTS, PARAMETERS)).toEqual({})
    for (const bad of malformed)
      expect(addressSettings({ [name]: bad }, PARAMETERS), `${name}=${bad}`).toEqual({})
  })

  it('writes what differs from the server\'s own, not from wetterdienst\'s', () => {
    const server = { ...DEFAULTS, stationDistanceHomogeneous: 60 }
    expect(settingsAddress(server, server, PARAMETERS)).toEqual({})
    expect(settingsAddress(DEFAULTS, server, PARAMETERS)).toEqual({ stationDistanceHomogeneous: '40' })
  })

  it('writes a pinned setting though it equals the default', () => {
    expect(settingsAddress(DEFAULTS, DEFAULTS, PARAMETERS, key => key === 'skipThreshold' || key === 'skipCriteria'))
      .toEqual({ skipThreshold: '0.95', skipCriteria: 'min' })
  })

  it('writes no number for a box that is cleared or a radius held as infinite', () => {
    const settings = { ...DEFAULTS, skipThreshold: Number.NaN, numAdditionalStations: undefined as unknown as number, stationDistanceHomogeneous: Number.POSITIVE_INFINITY, useStationDistancePerParameter: { precipitation_amount: Number.NaN } }
    expect(settingsAddress(settings, DEFAULTS, PARAMETERS)).toEqual({})
  })

  it('writes and reads a radius of a selected parameter alone, whatever its case', () => {
    const settings = { ...DEFAULTS, useStationDistancePerParameter: { Precipitation_Amount: 5, precip: 7 } }
    expect(settingsAddress(settings, DEFAULTS, PARAMETERS)).toEqual({ stationDistancePerParameter: 'Precipitation_Amount:5' })
    expect(addressSettings({ stationDistancePerParameter: 'precip:7,Precipitation_Amount:5' }, PARAMETERS))
      .toEqual({ useStationDistancePerParameter: { Precipitation_Amount: 5 } })
  })
})
