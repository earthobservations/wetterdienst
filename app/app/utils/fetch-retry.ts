/** The longest `Retry-After` that is waited for: a longer one is a window or a busy backend that a second try does not wait out (GH-4960) */
const MAX_RETRY_AFTER_SECONDS = 10

/** The seconds a `Retry-After` of whole seconds names, or null where the answer names none (no header, or a date, which the app's own and the backend's never are) */
function retryAfterSeconds(response: { headers: { get: (name: string) => string | null } }): number | null {
  const header = response.headers.get('retry-after')
  if (header === null || header.trim() === '')
    return null
  const seconds = Number(header)
  return Number.isFinite(seconds) ? seconds : null
}

/**
 * Whether an answer of {@link RETRY_TRANSIENT}'s list is asked for once more (GH-4960): not a 429 or 503 whose `Retry-After` is more than
 * 10 seconds (the window of the rate limit, the backend's `server-busy`: an immediate second request adds load to what is busy and meets
 * the same refusal). Every other is: a 502 and a 503 or 429 without the header at once, a 503 or 429 that asks for 1 to 10 seconds after them.
 */
function worthAnotherTry(response: { status: number, headers: { get: (name: string) => string | null } }): boolean {
  if (response.status !== 429 && response.status !== 503)
    return true
  const seconds = retryAfterSeconds(response)
  return seconds === null || seconds <= MAX_RETRY_AFTER_SECONDS
}

/**
 * The failures a GET to the REST API is asked for once more, as options for useFetch or $fetch.
 *
 * ofetch asks a failed GET once more by default, on a 408, 409, 425, 429, 500, 502, 503 or 504.
 * This is that list without the 500: the REST API answers a failure on its or the source's side
 * with a 500, where asking again doubles the work behind it and fails the same way. A 502, as a
 * proxy or the app's own server gives where the backend cannot be reached, a 503 from a proxy
 * and a 408, 409 or 425 keep the one retry ofetch gives them, which recovers a failure that
 * passes. It is without the 504 as well (GH-4960): the backend answers one where the source took
 * longer than its limit, a second try takes as long, and the page would show nothing for two
 * minutes before its error.
 *
 * A 429 or 503 with a `Retry-After` of 1 to 10 seconds is waited out (`retryDelay`) and asked once more; one that asks for longer is
 * not asked again (`onResponseError` turns the retry off for that request), so the page shows its error at once, with the answer's own
 * `detail`. A 503 or 429 without the header is asked at once, as before.
 *
 * ofetch 1.5.1 counts a request no answer came to, one the browser's connection dropped, as a 500,
 * so it is not asked again either.
 */
export const RETRY_TRANSIENT = {
  retryStatusCodes: [408, 409, 425, 429, 502, 503],
  retryDelay,
  onResponseError: refuseAnotherTry,
}

/**
 * How long ofetch waits before the one more try, in milliseconds: nothing, but for a 429 or 503 that says to come back in a few seconds
 * (the server's cap on requests under way, GH-4901, `Retry-After: 5`), which is waited for: an immediate try meets the same
 * requests still under way and is refused again, so the page that was refused would show an error where it would have been served.
 * It is for the requests that use these options (`API_FETCH`); the plain `fetch` reads of `/api/values` (the Forecast, its snow, the map forecast, the widget, UV and pollen)
 * go through {@link fetchRetrying}, which asks the same questions of the same lists.
 */
function retryDelay(context: { response?: { status: number, headers: { get: (name: string) => string | null } } }): number {
  if (!context.response || (context.response.status !== 429 && context.response.status !== 503))
    return 0
  const seconds = retryAfterSeconds(context.response)
  return seconds !== null && seconds >= 1 && seconds <= MAX_RETRY_AFTER_SECONDS ? seconds * 1000 : 0
}

/** The hook of ofetch that runs when an answer is an error and before it decides on the one more try: no more try for an answer that is not worth one */
function refuseAnotherTry(context: { response?: { status: number, headers: { get: (name: string) => string | null } }, options: { retry?: number | false } }): void {
  if (context.response && !worthAnotherTry(context.response))
    context.options.retry = false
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
 * 429 or 503 that asks for 1 to 10 seconds, else none), and the answer of the second request is the result, whatever it is. An answer that
 * is not worth another try (a 504, a 429 or 503 that asks for more than 10 seconds) is the result at once, for the page to show (GH-4960).
 * All of it comes from `RETRY_TRANSIENT`, so the plain reads and the others cannot drift apart. A request that no answer came to (the connection dropped) is not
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
  if (!RETRY_TRANSIENT.retryStatusCodes.includes(first.status) || !worthAnotherTry(first))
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
