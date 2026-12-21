import { describe, expect, it } from 'vitest'
import { RETRY_TRANSIENT } from '../../app/utils/fetch-retry'

// The one more try of a GET to the REST API (GH-4901): where the answer is a 429 that asks for a few seconds (the server's cap on
// requests under way), the try waits for them
function answered(status: number, retryAfter?: string) {
  return { response: { status, headers: new Headers(retryAfter === undefined ? {} : { 'retry-after': retryAfter }) } }
}

describe('the delay of the one more try', () => {
  it('waits the seconds a 429 asks for, when they are a few', () => {
    expect(RETRY_TRANSIENT.retryDelay(answered(429, '5'))).toBe(5000)
    expect(RETRY_TRANSIENT.retryDelay(answered(429, '10'))).toBe(10_000)
  })

  it.each([
    // the window of the rate limit: a second try does not wait that out, and is made at once as it was
    ['300'],
    ['11'],
    ['0'],
    ['soon'],
    [undefined],
  ])('does not wait for a 429 whose Retry-After is %j', (retryAfter) => {
    expect(RETRY_TRANSIENT.retryDelay(answered(429, retryAfter))).toBe(0)
  })

  it('does not wait for any other failure, whatever it says, nor without an answer', () => {
    for (const status of [408, 409, 425, 502, 503, 504])
      expect(RETRY_TRANSIENT.retryDelay(answered(status, '5')), String(status)).toBe(0)
    expect(RETRY_TRANSIENT.retryDelay({})).toBe(0)
  })
})
