// The rate limit of the app's server (GH-3093): what it counts, how it counts, and whose requests they are.
// The pure parts live here so a test can read them without a server; `server/middleware/rate-limit.ts`
// is the part that talks to h3.

/**
 * The default limit, the one place it is written: 300 requests in 300 seconds for each client, that is
 * 60 a minute. An operator changes it at run time with `NUXT_RATE_LIMIT_TOKENS` and
 * `NUXT_RATE_LIMIT_WINDOW_SECONDS` (`runtimeConfig.rateLimit` in `nuxt.config.ts` reads these). The images of the radar's
 * frames (`radar/frame`, GH-3788) have a bucket of their own, `frameTokens` in the same window: one page of the Radar tool asks for
 * 49 of them, which the browser then keeps for an hour, and a loop that was refused its frames would be broken.
 *
 * `inFlight` is how many requests that wait for the backend one client may have under way at once (GH-4901, `NUXT_RATE_LIMIT_IN_FLIGHT`).
 * The backend has 20 places for them (`WD_RESTAPI_MAX_CONCURRENT`), for everyone, and a request holds one for as long as it is under way: a minute, where a provider is slow.
 * The number is what the app's own pages ask for at once when they are loaded, as measured by loading each against a backend that answers every request after
 * 400 ms (GH-4938): no page has more than 5 counted requests under way (the Forecast with its UV and pollen: the lists of stations, the issues, the `values` of the
 * forecast and the snow), and two tabs of the Forecast opened at the same moment 10. 12 holds two such tabs with a few requests besides, and leaves the backend 8 of
 * its 20 places for the others: a client that holds all of its 12 leaves room for one more client, not for two (their requests past the 20 are refused by the backend
 * with a 503). A third tab opened in the same moment can meet the cap, whose 429 the reads wait out and ask once more (`fetch-retry.ts`).
 * The radar's frame images, the search of the header and the stream of `/mcp` are not counted (`holdsSlot`); the frames are 5 at a time (`PRELOAD_CONCURRENCY`).
 */
export const RATE_LIMIT_DEFAULTS = { tokens: 300, windowSeconds: 300, frameTokens: 1000, inFlight: 12 } as const

/** What a client that is refused for having too many requests under way is told to wait, in seconds: most requests end within one or two */
export const IN_FLIGHT_RETRY_AFTER_SECONDS = 5

/**
 * What the app serves from the catalogue of the backend: small, the same for every caller, and asked for
 * by every page it shows. They are not counted. Everything else under `/api` and `/mcp` is, which makes a
 * route the backend gains later limited until someone decides it is cheap.
 */
const CATALOGUE_ROUTES: ReadonlySet<string> = new Set(['version', 'settings', 'providers', 'coverage', 'glossary', 'auth', 'health'])

/**
 * Whether a request is counted against the limit of its client.
 *
 * The pages, the assets, the documentation (`/docs`) and the proxied `/openapi.json` are not. Under `/api` (and its pinned
 * `/api/v1`) and `/mcp` every route is, but the catalogue ones, and so is every route of `/_ghcn`, the app's own server's routes for
 * NOAA's GHCN daily: the list of its stations for the map (GH-4267), the annual values of its stripes and the list of the stations
 * of its stripes (GH-4258), which read the backend's stations and days, and of `/_search`, the stations and the places the search of the header
 * finds by name (GH-3790), which match the lists that the server keeps and ask Photon. The path is read as the router reads it, as
 * written: only a catalogue route spelled exactly, with nothing in front of it or behind it (a single trailing
 * slash aside), is left out. `/api/version/../values` is not `version`: the proxy resolves it to a route of
 * its own, which this does not know, and what is not known is counted.
 *
 * @param path The request's path and query, as `event.path`
 * @returns True if the request counts against the limit
 */
export function isLimited(path: string): boolean {
  if (!path.startsWith('/'))
    return true
  const pathname = path.split('?')[0]!.replace(/(?<=.)\/$/, '')
  const [, first, ...rest] = pathname.split('/')
  // the routes of the app's own server that read the backend and work on it (`/_ghcn/*`: map-stations, annual and stations; `/_search/*`: the stations the search finds)
  if (first === 'mcp' || first === '_ghcn' || first === '_search')
    return true
  if (first !== 'api')
    return false
  const route = rest[0] === 'v1' ? rest.slice(1) : rest
  return !(route.length === 1 && CATALOGUE_ROUTES.has(route[0]!))
}

/** IPv6 addresses are limited by their /64: a client holds that many, and the limit is for the client */
function ipv6Prefix(address: string): string | undefined {
  const bare = address.split('%')[0]!.toLowerCase()
  const mapped = bare.match(/^(?:::ffff:|::)(\d{1,3}(?:\.\d{1,3}){3})$/)
  if (mapped)
    return mapped[1]
  if (!bare.includes(':'))
    return undefined
  const [head, tail, ...more] = bare.split('::')
  if (more.length > 0)
    return undefined
  const groups = head ? head.split(':') : []
  const rest = tail === undefined ? [] : tail ? tail.split(':') : []
  const missing = 8 - groups.length - rest.length
  if (tail === undefined ? groups.length !== 8 : missing < 0)
    return undefined
  const all = [...groups, ...Array.from<string>({ length: tail === undefined ? 0 : missing }).fill('0'), ...rest]
  return `${all.slice(0, 4).map(group => group.replace(/^0+(?=.)/, '')).join(':')}::/64`
}

/**
 * The key a request is counted under: the address of its client.
 *
 * By default that is the address of the connection. A header is read only when the operator names one
 * (`trustedHeader`, `NUXT_RATE_LIMIT_CLIENT_IP_HEADER`), because any client can write any header: a proxy
 * that overwrites it makes the header the truth, and one that does not makes it the client's choice. A
 * list (`x-forwarded-for`) is read from its end, the address the nearest proxy saw. A header that is not
 * there or says nothing falls back to the connection.
 *
 * @param socketAddress The address of the connection, as the server sees it
 * @param trustedHeader The name of the header the deployment's proxy sets, or empty
 * @param headerValue That header's value in the request
 * @returns The key to count the request under
 */
export function clientKey(socketAddress: string | undefined, trustedHeader: string, headerValue: string | undefined): string {
  const named = trustedHeader ? headerValue?.split(',').at(-1)?.trim() : undefined
  const address = named || socketAddress || 'unknown'
  return ipv6Prefix(address) ?? address
}

export interface RateLimitResult {
  allowed: boolean
  /** Requests left in this window, after this one */
  remaining: number
  /** When the window ends, in milliseconds since the epoch */
  resetAt: number
}

interface Bucket { used: number, resetAt: number }

/** What the table of clients may hold: a client that is not seen again is dropped when its window is over */
const MAX_CLIENTS = 100_000

/**
 * Counts requests per key in fixed windows, in memory: one process, which is how the app runs.
 *
 * @returns A limiter whose `take` counts one request
 */
export function createRateLimiter() {
  const buckets = new Map<string, Bucket>()
  let nextSweep = 0
  return {
    take(key: string, tokens: number, windowMs: number, now = Date.now()): RateLimitResult {
      if (now >= nextSweep || buckets.size > MAX_CLIENTS) {
        for (const [other, bucket] of buckets) {
          if (bucket.resetAt <= now)
            buckets.delete(other)
        }
        // still over the cap with every window open: the oldest clients go first
        for (const other of buckets.keys()) {
          if (buckets.size <= MAX_CLIENTS)
            break
          buckets.delete(other)
        }
        nextSweep = now + windowMs
      }
      let bucket = buckets.get(key)
      if (!bucket || bucket.resetAt <= now) {
        bucket = { used: 0, resetAt: now + windowMs }
        buckets.set(key, bucket)
      }
      if (bucket.used >= tokens)
        return { allowed: false, remaining: 0, resetAt: bucket.resetAt }
      bucket.used += 1
      return { allowed: true, remaining: tokens - bucket.used, resetAt: bucket.resetAt }
    },
    /** Gives back the request `take` counted for `key`, in the window it was counted in (a request that was refused for another reason) */
    refund(key: string, now = Date.now()): void {
      const bucket = buckets.get(key)
      if (bucket && bucket.resetAt > now && bucket.used > 0)
        bucket.used -= 1
    },
    get size() {
      return buckets.size
    },
  }
}

/** A positive whole number from the runtime config (an environment variable arrives as text), else the default */
export function positiveInteger(value: unknown, fallback: number): number {
  const number = Number(value)
  return Number.isInteger(number) && number >= 1 ? number : fallback
}

/** The bucket a counted request goes into: the images of the radar's frames have their own (GH-3788), every other counted route shares one */
export type LimitBucket = 'frames' | 'shared'

/**
 * Which bucket a request is counted in, or null where it is not counted at all (`isLimited`). `radar/frame` is read as `isLimited`
 * reads a catalogue route: exactly, under `/api` or `/api/v1`, so `/api/radar/frame/../values` is the shared bucket's.
 *
 * @param path The request's path and query, as `event.path`
 * @returns The bucket, or null
 */
export function bucketOf(path: string): LimitBucket | null {
  if (!isLimited(path))
    return null
  const pathname = path.split('?')[0]!.replace(/(?<=.)\/$/, '')
  const [, first, ...rest] = pathname.split('/')
  const route = first === 'api' && rest[0] === 'v1' ? rest.slice(1) : rest
  return first === 'api' && route.length === 2 && route[0] === 'radar' && route[1] === 'frame' ? 'frames' : 'shared'
}

/**
 * Whether a request holds one of the backend's places for as long as it is under way, which is what the cap on a client's requests in
 * flight counts (GH-4901). That is every counted route of `/api` but the radar's frame images (a bucket of their own, small
 * pictures that the backend keeps, which one page asks for 5 of at a time), the routes of `/_ghcn`, which read the backend, and the
 * requests of `/mcp` that are answered and end (`POST`, `DELETE`). Not `GET /mcp`, which opens the stream that the server writes to when
 * it has something to say, and stays open as long as the client does: a client with a stream open would have a place of its
 * cap for ever. Not `/_search` either, which reads the lists the server keeps and asks Photon, and asks nothing of the backend, nor a catalogue
 * route or a page.
 *
 * @param method The request's method
 * @param path The request's path and query, as `event.path`
 * @returns True if the request counts against the client's cap on requests in flight
 */
export function holdsSlot(method: string, path: string): boolean {
  if (bucketOf(path) !== 'shared')
    return false
  const first = path.split('?')[0]!.split('/')[1]
  return first === 'api' || first === '_ghcn' || (first === 'mcp' && method !== 'GET')
}

/**
 * Counts the requests of each client that are under way, in memory (one process, as the limiter above).
 *
 * @returns A counter whose `acquire` takes a place or says there is none
 */
export function createInFlightCounter() {
  const counts = new Map<string, number>()
  return {
    /**
     * Takes a place for `key`, if it has fewer than `cap` under way.
     *
     * @param key The client
     * @param cap The most requests the client may have under way
     * @returns The function that gives the place back, or null if the client has `cap` under way. It gives it back once: another call does nothing.
     */
    acquire(key: string, cap: number): (() => void) | null {
      const held = counts.get(key) ?? 0
      if (held >= cap)
        return null
      counts.set(key, held + 1)
      let released = false
      return () => {
        if (released)
          return
        released = true
        const left = (counts.get(key) ?? 1) - 1
        if (left > 0)
          counts.set(key, left)
        else
          counts.delete(key)
      }
    },
    /** How many requests of `key` are under way */
    held(key: string): number {
      return counts.get(key) ?? 0
    },
    /** How many clients have a request under way: the table does not keep the ones that have none */
    get size() {
      return counts.size
    },
  }
}
