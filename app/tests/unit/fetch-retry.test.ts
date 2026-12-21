import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { fetchRetrying, RETRY_TRANSIENT } from '../../app/utils/fetch-retry'

// The one more try of a GET to the REST API (GH-4901, GH-4960): where the answer is a 429 or a 503 that asks for a few seconds (the
// server's cap on requests under way, the backend's busy answer), the try waits for them; one that asks for more, and a 504, is not made
function answered(status: number, retryAfter?: string) {
  return { response: { status, headers: new Headers(retryAfter === undefined ? {} : { 'retry-after': retryAfter }) } }
}

/** What ofetch hands the hook of an answer that is an error: the answer and the options of this request, which the hook may change */
function failedWith(status: number, retryAfter?: string) {
  return { ...answered(status, retryAfter), options: { retry: undefined as number | false | undefined } }
}

describe('the delay of the one more try', () => {
  it.each([429, 503])('waits the seconds a %i asks for, when they are a few', (status) => {
    expect(RETRY_TRANSIENT.retryDelay(answered(status, '1'))).toBe(1000)
    expect(RETRY_TRANSIENT.retryDelay(answered(status, '5'))).toBe(5000)
    expect(RETRY_TRANSIENT.retryDelay(answered(status, '10'))).toBe(10_000)
  })

  it.each([
    // no wait for these: the long ones are not asked again at all (below), the others are asked at once
    ['300'],
    ['11'],
    ['0'],
    ['soon'],
    [undefined],
  ])('does not wait for a 429 or 503 whose Retry-After is %j', (retryAfter) => {
    expect(RETRY_TRANSIENT.retryDelay(answered(429, retryAfter))).toBe(0)
    expect(RETRY_TRANSIENT.retryDelay(answered(503, retryAfter))).toBe(0)
  })

  it('does not wait for any other failure, whatever it says, nor without an answer', () => {
    for (const status of [408, 409, 425, 502, 504])
      expect(RETRY_TRANSIENT.retryDelay(answered(status, '5')), String(status)).toBe(0)
    expect(RETRY_TRANSIENT.retryDelay({})).toBe(0)
  })
})

describe('which answers are asked for once more', () => {
  it('lists the statuses that are, without the 504 and the 500', () => {
    expect(RETRY_TRANSIENT.retryStatusCodes).toEqual([408, 409, 425, 429, 502, 503])
  })

  it.each([
    [429, '11'],
    [429, '300'],
    [503, '11'],
    [503, '30'],
  ])('turns the retry off for a %i with Retry-After %j: the page shows the answer it has', (status, retryAfter) => {
    const context = failedWith(status, retryAfter)
    RETRY_TRANSIENT.onResponseError(context)
    expect(context.options.retry).toBe(false)
  })

  it.each([
    [429, '1'],
    [429, '10'],
    [503, '1'],
    [503, '10'],
    [429, undefined],
    [503, undefined],
    [503, '0'],
    [503, 'Wed, 21 Oct 2026 07:28:00 GMT'],
    [502, undefined],
    [502, '30'],
    [408, '30'],
    // not in the list of statuses at all, so ofetch does not ask again whatever the hook says
    [504, undefined],
  ])('leaves the retry for a %i with Retry-After %j', (status, retryAfter) => {
    const context = failedWith(status, retryAfter)
    RETRY_TRANSIENT.onResponseError(context)
    expect(context.options.retry).toBeUndefined()
  })

  it('leaves a request that no answer came to alone', () => {
    const context = { options: { retry: undefined as number | false | undefined } }
    RETRY_TRANSIENT.onResponseError(context)
    expect(context.options.retry).toBeUndefined()
  })
})

// The plain `fetch` reads of `/api/values` (GH-4943): the same one more try, with the same statuses and the same wait as the requests of `$fetch`
describe('a plain fetch that asks once more', () => {
  const answer = (status: number, retryAfter?: string) => new Response(status === 200 ? '{}' : '{"detail":"x"}', { status, headers: retryAfter === undefined ? {} : { 'retry-after': retryAfter } })
  let calls: Array<RequestInit | undefined>
  let answers: Response[]

  beforeEach(() => {
    vi.useFakeTimers()
    calls = []
    answers = []
    vi.stubGlobal('fetch', vi.fn(async (_input: string, init?: RequestInit) => {
      calls.push(init)
      return answers.shift()!
    }))
  })
  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('makes one request for an answer that is not to be asked again, whatever its status', async () => {
    for (const status of [200, 400, 404, 422, 500]) {
      calls = []
      answers = [answer(status)]
      expect((await fetchRetrying('/api/values')).status).toBe(status)
      expect(calls, String(status)).toHaveLength(1)
    }
  })

  it.each([429, 503])('waits the few seconds a %i asks for, and then asks once more', async (status) => {
    answers = [answer(status, '5'), answer(200)]
    const result = fetchRetrying('/api/values')
    await vi.advanceTimersByTimeAsync(4999)
    expect(calls).toHaveLength(1)
    await vi.advanceTimersByTimeAsync(1)
    expect((await result).status).toBe(200)
    expect(calls).toHaveLength(2)
  })

  it.each([
    [429, '0'],
    [429, 'soon'],
    [429, undefined],
    [503, '0'],
    [503, 'soon'],
    [503, undefined],
  ])('asks once more at once for a %i with Retry-After %j', async (status, retryAfter) => {
    answers = [answer(status, retryAfter), answer(200)]
    // no timer is advanced: a wait would never end
    expect((await fetchRetrying('/api/values')).status).toBe(200)
    expect(calls).toHaveLength(2)
  })

  it.each([
    [429, '11'],
    [429, '300'],
    [503, '11'],
    [503, '30'],
    [504, undefined],
    [504, '5'],
  ])('asks no more for a %i with Retry-After %j, and hands on that answer at once for the page to show', async (status, retryAfter) => {
    answers = [answer(status, retryAfter), answer(200)]
    const result = await fetchRetrying('/api/values')
    expect(result.status).toBe(status)
    expect(await result.json()).toEqual({ detail: 'x' })
    expect(calls).toHaveLength(1)
  })

  it.each([408, 409, 425, 502])('asks once more at once for a %i, whatever its Retry-After says, as the requests of $fetch do', async (status) => {
    answers = [answer(status, '5'), answer(200)]
    expect((await fetchRetrying('/api/values')).status).toBe(200)
    expect(calls).toHaveLength(2)
  })

  it('asks only once more, and hands on the answer of the second request, whatever it is', async () => {
    answers = [answer(429, '2'), answer(429, '2'), answer(200)]
    const result = fetchRetrying('/api/values')
    await vi.advanceTimersByTimeAsync(60_000)
    const second = await result
    expect(second.status).toBe(429)
    expect(await second.json()).toEqual({ detail: 'x' })
    expect(calls).toHaveLength(2)
    expect(answers).toHaveLength(1)
  })

  it('ends the wait with the abort, as fetch fails for one, and asks no more', async () => {
    answers = [answer(429, '5'), answer(200)]
    const controller = new AbortController()
    const result = fetchRetrying('/api/values', { signal: controller.signal })
    const failed = result.catch((error: Error) => error)
    await vi.advanceTimersByTimeAsync(2000)
    controller.abort()
    expect(await failed).toMatchObject({ name: 'AbortError' })
    await vi.advanceTimersByTimeAsync(60_000)
    expect(calls).toHaveLength(1)
  })

  it('asks no more where the signal aborted while the first request was under way', async () => {
    answers = [answer(503), answer(200)]
    const controller = new AbortController()
    ;(globalThis.fetch as ReturnType<typeof vi.fn>).mockImplementationOnce(async () => {
      controller.abort()
      return answer(503)
    })
    await expect(fetchRetrying('/api/values', { signal: controller.signal })).rejects.toMatchObject({ name: 'AbortError' })
    expect(globalThis.fetch).toHaveBeenCalledTimes(1)
  })

  it('asks no more where the answer is no longer wanted when the wait is over, and says so as an abort', async () => {
    answers = [answer(429, '3'), answer(200)]
    let wanted = true
    const failed = fetchRetrying('/api/values', { wanted: () => wanted }).catch((error: Error) => error)
    await vi.advanceTimersByTimeAsync(1000)
    wanted = false
    await vi.advanceTimersByTimeAsync(2000)
    expect(await failed).toMatchObject({ name: 'AbortError' })
    expect(calls).toHaveLength(1)
  })

  it('does not ask `wanted` of a request that is not asked again, and does not hand it to fetch', async () => {
    answers = [answer(200)]
    const wanted = vi.fn(() => true)
    await fetchRetrying('/api/values', { wanted, headers: { accept: 'application/json' } })
    expect(wanted).not.toHaveBeenCalled()
    expect(calls[0]).toEqual({ headers: { accept: 'application/json' } })
  })

  it('does not ask again for a request no answer came to', async () => {
    ;(globalThis.fetch as ReturnType<typeof vi.fn>).mockRejectedValueOnce(new TypeError('Failed to fetch'))
    await expect(fetchRetrying('/api/values')).rejects.toThrow('Failed to fetch')
    expect(globalThis.fetch).toHaveBeenCalledTimes(1)
  })

  it('gives the connection of the answer it does not use back', async () => {
    const first = answer(429, '1')
    const cancel = vi.spyOn(first.body!, 'cancel')
    answers = [first, answer(200)]
    const result = fetchRetrying('/api/values')
    await vi.advanceTimersByTimeAsync(1000)
    await result
    expect(cancel).toHaveBeenCalled()
  })
})
