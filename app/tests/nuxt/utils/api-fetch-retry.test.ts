import { registerEndpoint } from '@nuxt/test-utils/runtime'
import { setResponseHeader, setResponseStatus } from 'h3'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { API_FETCH } from '../../../app/utils/api-answer'

// What `$fetch` with the options of the REST API does with an error that is asked for once more (GH-4960): the same rule as the plain
// `fetch` reads, here through ofetch's own retry, so that the hook that turns it off is shown to work there and not only in its own test
describe('a $fetch of the REST API that asks once more', () => {
  let calls: number
  // what the endpoint answers to the requests it gets, in order
  let answers: Array<{ status: number, retryAfter?: string }>

  beforeEach(() => {
    calls = 0
    answers = []
    registerEndpoint('/api/stations', (event) => {
      calls++
      const { status, retryAfter } = answers.shift()!
      setResponseStatus(event, status)
      if (retryAfter !== undefined)
        setResponseHeader(event, 'retry-after', Number(retryAfter))
      return status === 200 ? { stations: [] } : { detail: 'x' }
    })
  })
  afterEach(() => {
    vi.useRealTimers()
  })

  it.each([
    [503, undefined],
    [502, '30'],
    [429, undefined],
  ])('asks once more at once for a %i with Retry-After %j', async (status, retryAfter) => {
    answers = [{ status, retryAfter }, { status: 200 }]
    await expect($fetch('/api/stations', { ...API_FETCH })).resolves.toEqual({ stations: [] })
    expect(calls).toBe(2)
  })

  it.each([
    [503, '30'],
    [503, '11'],
    [429, '60'],
    [504, undefined],
  ])('fails at once, with the answer, for a %i with Retry-After %j', async (status, retryAfter) => {
    answers = [{ status, retryAfter }, { status: 200 }]
    await expect($fetch('/api/stations', { ...API_FETCH })).rejects.toMatchObject({ statusCode: status, data: { detail: 'x' } })
    expect(calls).toBe(1)
  })

  it.each([429, 503])('waits the 1 second a %i asks for, and asks once more', async (status) => {
    answers = [{ status, retryAfter: '1' }, { status: 200 }]
    const started = Date.now()
    await expect($fetch('/api/stations', { ...API_FETCH })).resolves.toEqual({ stations: [] })
    expect(calls).toBe(2)
    expect(Date.now() - started).toBeGreaterThanOrEqual(900)
  })
})
