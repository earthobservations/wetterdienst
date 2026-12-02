import type { AnnualKind } from './ghcnAnnual'
import type { BackendRead } from './ghcnStripes'
import { useApiBase } from './apiBase'
import { backendReader, GHCN_TTL_MS, GHCN_UNIT_TYPE, MIRROR_TTL_MS, readFromMirror, readGhcnAnnual, readGhcnStations, UpstreamProblem } from './ghcnStripes'
import { requestIdOf } from './requestId'
import { AbortedError, createLimiter, QueueFullError, QueueTimeoutError, TtlCache } from './ttlCache'

// The two routes of the app's own server that the climate stripes of NOAA's GHCN daily are made from (GH-4258). They are not
// under `/api`, which the app proxies to the backend as it is (`server/api/[...].get.ts`): what they answer is the app's own,
// calculated from what the backend's generic API answers.
//
// - `GET /_ghcn/annual?kind=temperature&station=USW00094728&unit_targets={"temperature":"degree_celsius"}`: the annual values
//   of a station, built from its daily ones by the WMO rules. The backend's warnings come with it (`metadata.warnings`, as the generic
//   API gives them): `source-fallback` says the days were read from the mirror of NOAA's data on AWS, which may end earlier, and
//   that answer is kept for 5 minutes in the server and by a browser, not 12 hours and an hour (GH-4390).
// - `GET /_ghcn/stations?kind=temperature`: the stations that have a record long enough for stripes of the kind and still report,
//   made of the lists the backend gives for each element of the kind.
//
// Both keep what they worked out for `GHCN_TTL_MS` in the memory of the process; see `ttlCache.ts` for the bounds. Both count
// against the rate limit of the server (`server/utils/rateLimit.ts`), as each is a read of the backend.

type Reader = (apiBase: string, requestId: string, signal?: AbortSignal) => BackendRead

/** How many stations' years the server keeps: a station's are a few kilobytes, so about 10 MB at most */
const ANNUAL_ENTRIES = 1000
/** How many reads of the backend run side by side: a station's days are up to 25 MB of JSON, and a list of GHCN stations 8 to 21 MB */
const CONCURRENT_READS = 4
/** How many reads may wait for their turn: a read is up to 25 MB of JSON, so the ones waiting hold a client each and nothing else; one more is a 503 */
const MAX_WAITING_READS = 16
/** How long a read may wait for its turn, in milliseconds, before it is a 503 and its place is given up */
const MAX_WAIT_MS = 30_000
/** What a refused read is told to wait, in seconds */
const BUSY_RETRY_AFTER_SECONDS = 10
/** What a browser keeps an answer for: the listing and a station's years change, at the soonest, with the night's files of NOAA */
const BROWSER_MAX_AGE_SECONDS = 3600
/**
 * What a browser keeps an answer read from the mirror of NOAA's data for (GH-4390): as long as the server does (`MIRROR_TTL_MS`). The
 * record that ends early is therefore gone from the server's memory 5 minutes after it was read, and from a browser's cache 10 at the
 * latest (a browser may be given it at the end of the 5), where an answer of NCEI is held for 12 hours and an hour.
 */
const MIRROR_MAX_AGE_SECONDS = MIRROR_TTL_MS / 1000

const KINDS: readonly string[] = ['temperature', 'precipitation']
/** An id of GHCN, which is letters, digits, `-` and `_`, as `USW00094728`, `CMU55-00161` and `GLUHALLEY-2` are */
const STATION_ID = /^[\w.-]{1,40}$/
const UNIT_NAME = /^[a-z][a-z_]{0,39}$/i

interface ParameterError {
  loc: string[]
  msg: string
}

function invalid(errors: ParameterError[]): UpstreamProblem {
  return new UpstreamProblem(422, {
    type: 'urn:wetterdienst:problem:invalid-parameters',
    title: 'Unprocessable Content',
    status: 422,
    detail: errors.map(error => `${error.loc.slice(1).join('.')}: ${error.msg}`).join('\n'),
    errors,
  })
}

/** What a request for the stations names: the kind, or the 422 that says what is wrong with it */
export function parseKindQuery(query: Record<string, unknown>): { kind: AnnualKind } {
  const kind = typeof query.kind === 'string' ? query.kind : ''
  if (!KINDS.includes(kind))
    throw invalid([{ loc: ['query', 'kind'], msg: kind ? `Input should be 'temperature' or 'precipitation'` : 'Field required' }])
  return { kind: kind as AnnualKind }
}

/** What a request for the annual values names, or the 422 that says what is wrong with it */
export function parseAnnualQuery(query: Record<string, unknown>): { kind: AnnualKind, station: string, unitTargets?: Record<string, string> } {
  const errors: ParameterError[] = []
  const kind = typeof query.kind === 'string' ? query.kind : ''
  const station = typeof query.station === 'string' ? query.station : ''
  if (!KINDS.includes(kind))
    errors.push({ loc: ['query', 'kind'], msg: kind ? `Input should be 'temperature' or 'precipitation'` : 'Field required' })
  if (!station)
    errors.push({ loc: ['query', 'station'], msg: 'Field required' })
  else if (!STATION_ID.test(station))
    errors.push({ loc: ['query', 'station'], msg: 'Input should be the id of a station of GHCN daily' })
  let unit: string | undefined
  if (query.unit_targets !== undefined && query.unit_targets !== '') {
    try {
      const parsed = JSON.parse(String(query.unit_targets)) as unknown
      const entries = parsed && typeof parsed === 'object' && !Array.isArray(parsed) ? Object.entries(parsed) : null
      const wanted = GHCN_UNIT_TYPE[kind as AnnualKind]
      if (!entries || entries.some(([type, name]) => type !== wanted || typeof name !== 'string' || !UNIT_NAME.test(name)))
        errors.push({ loc: ['query', 'unit_targets'], msg: `Input should be a mapping of ${wanted ? `'${wanted}'` : 'the quantity'} to a unit name` })
      else
        unit = entries[0]?.[1] as string | undefined
    }
    catch {
      errors.push({ loc: ['query', 'unit_targets'], msg: 'Input should be a valid JSON object' })
    }
  }
  if (errors.length)
    throw invalid(errors)
  return { kind: kind as AnnualKind, station, ...(unit ? { unitTargets: { [GHCN_UNIT_TYPE[kind as AnnualKind]]: unit } } : {}) }
}

interface Handlers {
  /** Reads the backend, as `backendReader` does; the tests give another */
  reader?: Reader
}

/** Answers a failure as the proxy of `/api` answers one: the problem, its status, and the request's id */
function answerProblem(event: Parameters<Parameters<typeof defineEventHandler>[0]>[0], raised: unknown, requestId: string): unknown {
  // the client has gone: nobody is left to tell
  if (raised instanceof AbortedError)
    return undefined
  // the queue of reads is full, or the read waited too long: the server is busy, which passes
  const failure = busyProblem(raised) ?? raised
  if (!(failure instanceof UpstreamProblem))
    throw failure
  const problem = { instance: `urn:wetterdienst:request:${requestId}`, request_id: requestId, ...failure.problem }
  setResponseStatus(event, failure.status)
  setResponseHeader(event, 'content-type', 'application/problem+json')
  setResponseHeader(event, 'x-request-id', requestId)
  if (failure.retryAfter)
    setResponseHeader(event, 'retry-after', failure.retryAfter)
  return problem
}

function allowBrowserToKeep(event: Parameters<Parameters<typeof defineEventHandler>[0]>[0], requestId: string, maxAge = BROWSER_MAX_AGE_SECONDS) {
  setResponseHeader(event, 'cache-control', `public, max-age=${maxAge}`)
  setResponseHeader(event, 'x-request-id', requestId)
}

/** Aborts where the client closes the connection before the answer is sent: the reads it alone waits for are given up */
function closedBy(event: Parameters<Parameters<typeof defineEventHandler>[0]>[0]): AbortSignal {
  const controller = new AbortController()
  event.node.res.once('close', () => {
    if (!event.node.res.writableEnded)
      controller.abort()
  })
  return controller.signal
}

/**
 * The queue of reads of the backend, one for the process: the annual values and the lists of stations are read through it, so at
 * most `CONCURRENT_READS` run at once across both routes. It cannot deadlock: a read holds a place only while it runs, and no read
 * waits for another (a list is read in turns, each one asking for its own place, and an annual read waits for nothing).
 */
const limit = createLimiter(CONCURRENT_READS, { maxWaiting: MAX_WAITING_READS, maxWaitMs: MAX_WAIT_MS })

/** Reads a station's annual values, from the memory of the process or from the backend: what `GET /_ghcn/annual` answers, and the stripes of `/stripes.svg` are made of */
export type AnnualSource = (apiBase: string, requestId: string, request: { kind: AnnualKind, station: string, unitTargets?: Record<string, string> }, signal?: AbortSignal, queue?: ReadQueue) => Promise<GhcnAnnualAnswer>

/** A queue the reads of the backend wait in (`createLimiter`): the process's own, or one of a route that must not take the places of the others (`/stripes.svg`, GH-4581) */
export type ReadQueue = ReturnType<typeof createLimiter>

/**
 * The reading of a station's annual values with the cache of them, at most `ANNUAL_ENTRIES` for `GHCN_TTL_MS`, and the queue of reads `limit`.
 * One source is shared by `GET /_ghcn/annual` and `GET /stripes.svg` (`sharedAnnualSource`), so a station read for the one is not read again for the other.
 */
export function createAnnualSource({ reader = backendReader }: Handlers = {}): AnnualSource {
  // an answer read from the mirror (the `source-fallback` warning it carries) is held for 5 minutes, not 12 hours: the record of the
  // mirror may end months early, and the full one is wanted back when NCEI is (GH-4390)
  const cache = new TtlCache<GhcnAnnualAnswer>({ ttlMs: GHCN_TTL_MS, maxEntries: ANNUAL_ENTRIES, ttlOf: answer => readFromMirror(answer) ? MIRROR_TTL_MS : GHCN_TTL_MS })
  // a read the cache does not hold waits in `queue`: the process's own unless the asker brings another, whose reads are then none of this one's places
  return (apiBase, requestId, { kind, station, unitTargets }, signal, queue = limit) => {
    const key = [kind, station, JSON.stringify(unitTargets ?? {})].join('|')
    return cache.get(key, abort => queue(() => readGhcnAnnual(reader(apiBase, requestId, abort), { kind, station, unitTargets }), abort), signal)
  }
}

/** The source of the process, which the two routes of the app are given (a handler made without one has a cache of its own, as the tests make them) */
export const sharedAnnualSource: AnnualSource = createAnnualSource()

/** The 503 problem a refused read is told as, for the routes that answer a failure in their own way */
export function busyProblem(raised: unknown): UpstreamProblem | undefined {
  return raised instanceof QueueFullError || raised instanceof QueueTimeoutError
    ? new UpstreamProblem(503, { type: 'urn:wetterdienst:problem:server-busy', title: 'Service Unavailable', status: 503, detail: 'The server is busy reading other stations. Try again in a moment.' }, BUSY_RETRY_AFTER_SECONDS)
    : undefined
}

/** The handler of `GET /_ghcn/annual` */
export function ghcnAnnualHandler({ reader, source = createAnnualSource({ reader }) }: Handlers & { source?: AnnualSource } = {}) {
  return defineEventHandler(async (event) => {
    const requestId = requestIdOf(getRequestHeader(event, 'x-request-id'))
    const closed = closedBy(event)
    try {
      const request = parseAnnualQuery(getQuery(event))
      const answer = await source(useApiBase(), requestId, request, closed)
      allowBrowserToKeep(event, requestId, readFromMirror(answer) ? MIRROR_MAX_AGE_SECONDS : BROWSER_MAX_AGE_SECONDS)
      return answer
    }
    catch (failure) {
      return answerProblem(event, failure, requestId)
    }
  })
}

/** The handler of `GET /_ghcn/stations?kind=temperature` */
export function ghcnStationsHandler({ reader = backendReader }: Handlers = {}) {
  // one list for each kind, which is read as one list of each element it is made of, one after another
  const cache = new TtlCache<Station[]>({ ttlMs: GHCN_TTL_MS, maxEntries: KINDS.length })
  return defineEventHandler(async (event) => {
    const requestId = requestIdOf(getRequestHeader(event, 'x-request-id'))
    const closed = closedBy(event)
    try {
      const { kind } = parseKindQuery(getQuery(event))
      const apiBase = useApiBase()
      const stations = await cache.get(kind, (signal) => {
        const read = reader(apiBase, requestId, signal)
        // each read of a list waits for its turn, so the lists of a kind are never read side by side, and the queue is the annual values' too
        return readGhcnStations((path, query) => limit(() => read(path, query), signal), kind)
      }, closed)
      allowBrowserToKeep(event, requestId)
      return { stations }
    }
    catch (failure) {
      return answerProblem(event, failure, requestId)
    }
  })
}
