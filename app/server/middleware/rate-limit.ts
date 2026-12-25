import type { H3Event } from 'h3'

// Counts the requests that cost something (GH-3093): `values`, `stations`, `interpolate`, `summarize`,
// `history`, whatever else the backend serves but its catalogue, the `/mcp` proxy and the app's own `/_ghcn` routes, per client,
// and answers a 429 past the limit. The pages, the assets and the catalogue routes are not counted: an
// interactive session asks for those all the time. What is counted and how the client is told apart is in
// `~/server/utils/rateLimit`; the limit, its window and the header to read the client from are
// `runtimeConfig.rateLimit` (`nuxt.config.ts`), set at run time with `NUXT_RATE_LIMIT_*`.
//
// It also caps how many requests of a client are under way at once (`holdsSlot`, GH-4901): the backend has 20 places for
// everyone, and a client within its limit of 300 requests could still hold every one of them with requests that are slow.
// A request takes a place when it starts and gives it back when its response is done or its connection is gone, whichever way
// it ends: the answer, an error of the backend, a client that leaves.
//
// This replaces the limiter of nuxt-security (switched off in `nuxt.config.ts`), which counted every route
// in one bucket, and read the client from the leftmost `X-Forwarded-For` whoever sent it.
const limiter = createRateLimiter()
const inFlight = createInFlightCounter()

/** The 429 of either limit: one problem of one kind, which the pages show by its `detail`, with `Retry-After` and the id of the request */
function problem(event: H3Event, detail: string, retryAfter: number): ApiErrorResponse {
  const requestId = requestIdOf(getRequestHeader(event, 'x-request-id'))
  setResponseStatus(event, 429)
  setResponseHeader(event, 'content-type', 'application/problem+json')
  setResponseHeader(event, 'retry-after', retryAfter)
  setResponseHeader(event, 'x-request-id', requestId)
  return {
    type: 'urn:wetterdienst:problem:rate-limited',
    title: 'Too Many Requests',
    status: 429,
    detail,
    instance: `urn:wetterdienst:request:${requestId}`,
    request_id: requestId,
  }
}

export default defineEventHandler((event) => {
  const { rateLimit } = useRuntimeConfig(event)
  // the options request of a preflight carries no work
  const bucket = rateLimit.enabled && event.method !== 'OPTIONS' ? bucketOf(event.path) : null
  if (!bucket)
    return

  // the frames of the radar are counted in a bucket of their own, a larger one (GH-3788)
  const tokens = bucket === 'frames'
    ? positiveInteger(rateLimit.frameTokens, RATE_LIMIT_DEFAULTS.frameTokens)
    : positiveInteger(rateLimit.tokens, RATE_LIMIT_DEFAULTS.tokens)
  const windowMs = positiveInteger(rateLimit.windowSeconds, RATE_LIMIT_DEFAULTS.windowSeconds) * 1000
  const header = String(rateLimit.clientIpHeader ?? '').trim().toLowerCase()
  const key = clientKey(getRequestIP(event), header, header ? getRequestHeader(event, header) : undefined)

  const result = limiter.take(`${bucket}:${key}`, tokens, windowMs)
  setResponseHeader(event, 'x-ratelimit-limit', tokens)
  setResponseHeader(event, 'x-ratelimit-remaining', result.remaining)
  setResponseHeader(event, 'x-ratelimit-reset', Math.ceil(result.resetAt / 1000))
  if (result.allowed) {
    if (!holdsSlot(event.method, event.path))
      return
    const cap = positiveInteger(rateLimit.inFlight, RATE_LIMIT_DEFAULTS.inFlight)
    const release = inFlight.acquire(key, cap)
    if (release) {
      // 'close' comes for a response that is done and for one whose connection went; 'finish' is for a response that has no socket
      // to close (a request the server makes to itself). Whichever comes first gives the place back, and the other does nothing.
      const res = event.node.res
      res.once('close', release)
      res.once('finish', release)
      if (res.destroyed || res.writableEnded)
        release()
      return
    }
    // the request was not served: it does not use up one of the client's requests of the window, which a client that waits as it is told
    // (`Retry-After`) would otherwise be locked out by
    limiter.refund(`${bucket}:${key}`)
    setResponseHeader(event, 'x-ratelimit-remaining', result.remaining + 1)
    return problem(event, `This client has ${cap} requests under way already, which is as many as it may. Wait for one to finish, then try again.`, IN_FLIGHT_RETRY_AFTER_SECONDS)
  }

  // a problem of the kind the app answers elsewhere (docs/usage/restapi/errors.md, "Errors")
  const retryAfter = Math.max(1, Math.ceil((result.resetAt - Date.now()) / 1000))
  return problem(event, `This client sent more than ${tokens} requests for ${bucket === 'frames' ? 'radar images' : 'data'} in ${windowMs / 1000} seconds. Retry in ${retryAfter} seconds.`, retryAfter)
})
