/**
 * The failures a GET to the REST API is asked for once more, as options for useFetch or $fetch.
 *
 * ofetch asks a failed GET once more by default, on a 408, 409, 425, 429, 500, 502, 503 or 504.
 * This is that list without the 500: the REST API answers a failure on its or the source's side
 * with a 500, where asking again doubles the work behind it and fails the same way. A 502, as a
 * proxy or the app's own server gives where the backend cannot be reached, a 503 or 504 from a
 * proxy and a 408, 409, 425 or 429 keep the one retry ofetch gives them, which recovers a failure
 * that passes.
 *
 * ofetch 1.5.1 counts a request no answer came to, one the browser's connection dropped, as a 500,
 * so it is not asked again either.
 */
export const RETRY_TRANSIENT = { retryStatusCodes: [408, 409, 425, 429, 502, 503, 504], retryDelay }

/** The longest `Retry-After` of a 429 that is waited for: a longer one is the window of the rate limit, which a second try does not wait out */
const MAX_RETRY_AFTER_SECONDS = 10

/**
 * How long ofetch waits before the one more try, in milliseconds: nothing, but for a 429 that says to come back in a few seconds
 * (the server's cap on requests under way, GH-4901, `Retry-After: 5`), which is waited for: an immediate try meets the same
 * requests still under way and is refused again, so the page that was refused would show an error where it would have been served.
 * It is for the requests that use these options (`API_FETCH`); the plain `fetch` reads of `/api/values` (the Forecast, its snow, the map forecast, the widget, UV and pollen)
 * go through {@link fetchRetrying}, which asks the same questions of the same lists.
 */
function retryDelay(context: { response?: { status: number, headers: { get: (name: string) => string | null } } }): number {
  if (context.response?.status !== 429)
    return 0
  const seconds = Number(context.response.headers.get('retry-after'))
  return Number.isFinite(seconds) && seconds >= 1 && seconds <= MAX_RETRY_AFTER_SECONDS ? seconds * 1000 : 0
}

/** What a caller may tell {@link fetchRetrying} beside the `RequestInit` of a `fetch`: whether the answer is still wanted when the wait is over */
export interface RetryingInit extends RequestInit {
  /** Asked after the wait and before the one more try: false (the caller has moved on to another ticket) ends it with an abort and no request */
  wanted?: () => boolean
}

/** What a request that is given up fails with: the same error `fetch` rejects with when its signal aborts, so that a caller reads one thing */
function abortOf(signal?: AbortSignal | null): unknown {
  return signal?.aborted && signal.reason !== undefined ? signal.reason : new DOMException('The operation was aborted.', 'AbortError')
}

/** Waits `ms`, or ends with the abort of `signal` at once */
function waitFor(ms: number, signal?: AbortSignal | null): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted)
      return reject(abortOf(signal))
    let timer: ReturnType<typeof setTimeout> | undefined
    const onAbort = () => {
      clearTimeout(timer)
      reject(abortOf(signal))
    }
    timer = setTimeout(() => {
      signal?.removeEventListener('abort', onAbort)
      resolve()
    }, ms)
    signal?.addEventListener('abort', onAbort, { once: true })
  })
}

/**
 * A plain `fetch` of the REST API with the one more try {@link RETRY_TRANSIENT} gives the requests of `$fetch` and `useFetch` (GH-4943): an
 * answer whose status is one of its `retryStatusCodes` is asked for once more, after the wait its `retryDelay` says (the `Retry-After` of a
 * 429 that asks for 1 to 10 seconds, else none), and the answer of the second request is the result, whatever it is. Both come from
 * `RETRY_TRANSIENT`, so the plain reads and the others cannot drift apart. A request that no answer came to (the connection dropped) is not
 * asked again, as ofetch does not ask it.
 *
 * The wait ends at once with the abort of `init.signal`, and the second request is not made when the signal has aborted or `wanted` says the
 * answer is no longer wanted: the caller's ticket or abort check, which must not be paid for by a request. Either fails as `fetch` does for an
 * abort, with an `AbortError` that a caller that gave the request up ignores.
 *
 * @param input The address
 * @param init What `fetch` takes, and `wanted`
 * @returns The answer of the request, or of the second one
 */
export async function fetchRetrying(input: string, init: RetryingInit = {}): Promise<Response> {
  const { wanted, ...request } = init
  const first = await fetch(input, request)
  if (!RETRY_TRANSIENT.retryStatusCodes.includes(first.status))
    return first
  const delay = RETRY_TRANSIENT.retryDelay({ response: first })
  // the answer that is not used gives its connection back
  try {
    void first.body?.cancel().catch(() => {})
  }
  catch {
    // a body that is locked or gone has nothing to give back
  }
  if (delay > 0)
    await waitFor(delay, request.signal)
  if (request.signal?.aborted || wanted?.() === false)
    throw abortOf(request.signal)
  return fetch(input, request)
}
