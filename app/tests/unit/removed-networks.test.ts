import { describe, expect, it } from 'vitest'
import { isRemovedNetwork } from '../../shared/utils/removed-networks'

describe('isRemovedNetwork', () => {
  it.each([['wsv', 'pegel'], ['ea', 'hydrology'], ['eaufrance', 'hubeau'], ['imgw', 'hydrology']])('knows %s/%s', (provider, network) => {
    expect(isRemovedNetwork(provider, network)).toBe(true)
  })

  it.each(['wsv', 'ea', 'eaufrance'])('knows the provider %s alone', (provider) => {
    expect(isRemovedNetwork(provider)).toBe(true)
  })

  it.each([['imgw', 'meteorology'], ['imgw', undefined], ['dwd', 'observation'], [undefined, undefined], ['nowhere', 'hydrology']])('leaves %s/%s alone', (provider, network) => {
    expect(isRemovedNetwork(provider, network)).toBe(false)
  })
})
