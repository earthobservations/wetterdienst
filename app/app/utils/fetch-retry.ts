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
 * It is for the requests that use these options (`API_FETCH`): the reads of the Forecast, the map forecast and the widget are plain `fetch`es (GH-4943).
 */
function retryDelay(context: { response?: { status: number, headers: { get: (name: string) => string | null } } }): number {
  if (context.response?.status !== 429)
    return 0
  const seconds = Number(context.response.headers.get('retry-after'))
  return Number.isFinite(seconds) && seconds >= 1 && seconds <= MAX_RETRY_AFTER_SECONDS ? seconds * 1000 : 0
}
