import { describe, expect, it } from 'vitest'
import { CATALOGUE_TIMEOUT_MS, GHCN_LIST_TIMEOUT_MS, stationListTimeout } from '../../app/utils/within-deadline'

describe('how long a station list of /api/stations is waited for (GH-5137)', () => {
  it.each([
    ['noaa', 'ghcn', GHCN_LIST_TIMEOUT_MS],
    ['noaa', 'isd', CATALOGUE_TIMEOUT_MS],
    ['dwd', 'observation', CATALOGUE_TIMEOUT_MS],
  ])('%s/%s', (provider, network, expected) => {
    expect(stationListTimeout({ provider, network })).toBe(expected)
  })
})
