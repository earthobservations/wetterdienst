import { registerEndpoint } from '@nuxt/test-utils/runtime'
import { setResponseStatus } from 'h3'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { clearNuxtState } from '#imports'
import { limitsOf, useServerLimits, useServerLimitsKnown } from '~/composables/useServerLimits'
import { SERVER_LIMITS_STATE } from '../fixtures/state'

const DEFAULTS = { max_rows: 500_000, max_stations: 100, max_stream_rows: 10_000_000, max_files: 1000 }

afterEach(() => clearNuxtState(SERVER_LIMITS_STATE))

describe('limitsOf', () => {
  it('takes the limits the server reports, 0 being none', () => {
    expect(limitsOf({ version: '1', limits: { max_stations: 50, max_rows: 0, max_stream_rows: 2_000_000, timeout: 60 } }))
      .toEqual({ max_rows: 0, max_stations: 50, max_stream_rows: 2_000_000, max_files: 1000 })
  })

  it.each([
    ['a server that reports none', { version: '1' }],
    ['no answer', null],
    ['an answer that is no object', 'ok'],
    ['limits that are no numbers', { limits: { max_rows: '500', max_stations: null, max_stream_rows: -1, max_files: 1.5 } }],
    ['limits that are no whole numbers', { limits: { max_rows: 1.5, max_stations: Number.NaN } }],
  ])('keeps the documented defaults for %s', (_name, answer) => {
    expect(limitsOf(answer)).toEqual(DEFAULTS)
  })
})

describe('useServerLimits', () => {
  it('starts at the documented defaults and takes the server\'s once it has answered', async () => {
    registerEndpoint('/api/version', () => ({ version: '1', limits: { max_rows: 1000, max_stations: 5, max_stream_rows: 0 } }))
    const limits = useServerLimits()
    expect(limits.value).toEqual(DEFAULTS)
    expect(useServerLimitsKnown().value).toBe(false)
    await vi.waitFor(() => expect(limits.value).toEqual({ max_rows: 1000, max_stations: 5, max_stream_rows: 0, max_files: 1000 }))
  })

  it('does not take the defaults for the server\'s where the server has not answered', async () => {
    registerEndpoint('/api/version', (event) => {
      setResponseStatus(event, 404)
      return {}
    })
    useServerLimits()
    await new Promise(resolve => setTimeout(resolve, 50))
    expect(useServerLimitsKnown().value).toBe(false)
  })
})
