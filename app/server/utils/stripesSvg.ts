import type { StripesFetch, StripesSource } from '../../app/utils/stripes-source'
import type { StripesKind, StripesStation, StripesValuesResponse } from '../../shared/types/api'
import type { AnnualSource, ReadQueue } from './ghcnRoutes'
import type { BackendRead } from './ghcnStripes'
import { createHash } from 'node:crypto'
import { checkStripesWindow, StripesRefusedError } from '../../app/utils/stripes-scale'
import { DWD_STRIPES_PARAMETER, fetchStripes } from '../../app/utils/stripes-source'
import { DEFAULT_HEIGHT, DEFAULT_WIDTH, MAX_HEIGHT, MAX_LABEL_LENGTH, MAX_WIDTH, MIN_HEIGHT, MIN_WIDTH, stripesErrorSvg, stripesSvg, tidyText } from '../../app/utils/stripes-svg'
import { stripesUnitTargets } from '../../app/utils/unit-targets'
import { useApiBase } from './apiBase'
import { busyProblem, parseAnnualQuery, sharedAnnualSource } from './ghcnRoutes'
import { backendReader, GHCN_TTL_MS, UpstreamProblem } from './ghcnStripes'
import { requestIdOf } from './requestId'
import { AbortedError, createLimiter, TtlCache } from './ttlCache'

// `GET /stripes.svg` (GH-4581): the climate stripes of a station as an SVG image, for a place that can show an image and not a page: the
// README, a blog, a chat. The same stripes as the stripes page, not a second implementation of them: the years are `fetchStripes`
// (`app/utils/stripes-source.ts`: the annual values of the API, or of `/_ghcn/annual` for NOAA's GHCN daily, the reference and the classes
// of `stripes-scale.ts`), the document `stripesSvg` (`app/utils/stripes-svg.ts`: the page's colours and edges), and this file reads the
// backend as the page's browser would, from the server.
//
// What the picture is of, as the stripes page's link says it:
//   provider, network  `dwd` and `observation` (the default), or `noaa` and `ghcn`: the two sources the page offers
//   kind               `temperature` (the default) or `precipitation`
//   station            DWD's number (`02290`) or the id of a station of GHCN daily (`GME00102292`); the only one that is required
//   start_year, end_year  the window of years, both inclusive; the colours are the whole record's whatever the window. Without an
//                      `end_year` the window ends with the last complete year (the year before this one), so a picture follows the data
//                      as the years end and shows no running year (a partial year is no stripe)
// and how it is drawn: `width` and `height` (px, 1600 by 200 by default) and `label`, a line under the stripes.
//
// A GitHub README shows an image through its image proxy (camo), which asks for the address again now and then, and so does every viewer
// of any page that has the image. So the answer carries a day's `Cache-Control` and an `ETag` (a conditional request is a 304), and
// the server keeps what it read for `GHCN_TTL_MS`, at most `STRIPES_MEMO_ENTRIES` answers of the backend: a station's years are read once for any
// number of askers, and for any window and size of them. Only an answer that is data is kept (`stripesAnswerIsUsable`): one that says a listing of the
// provider was skipped, that the station is unknown, or that has no rows is an outage or an absence that may pass, and the next request reads again; a station
// that is not there is remembered for `STRIPES_ERROR_MAX_AGE_SECONDS` only (`absentStations`), which is how a loop over ids costs the backend one read each, not more. Where the stripes cannot be made the answer is a small SVG that says so, with
// the status of the failure; it is no broken image, and it is kept for a short time or not at all (`STRIPES_ERROR_MAX_AGE_SECONDS`).
//
// The route is not counted by the limit per client (`server/utils/rateLimit.ts`): a refusal would be a 429 with a JSON body where an
// image stands, and an address in a README is asked for by GitHub's proxy for everyone who reads it. What a client can cost the backend is
// bounded otherwise: the reads of this route wait in a queue of their own, a small one (`STRIPES_CONCURRENT_READS` running, `STRIPES_MAX_WAITING_READS`
// waiting; one more is a 503 with a `Retry-After`), apart from the queue of the `/_ghcn` routes and the map, so that a client that asks for many
// stations can starve this route and no other. The picture is an image: it carries a policy that lets nothing run in it, and `nosniff`.

/** How long a browser and a proxy may keep the picture of a station: a day, as the annual values change with the year that ends and the corrections of the provider */
export const STRIPES_MAX_AGE_SECONDS = 24 * 60 * 60
/** How long a picture that says the stripes cannot be made is kept: not for long, since a station that is not found yet may be, and an outage ends; none for a failure that is the server's */
export const STRIPES_ERROR_MAX_AGE_SECONDS = 300
/** How many answers of the backend the server keeps: a station's annual values are tens of kilobytes (DWD's, with the metadata of the answer), so up to a few MB */
export const STRIPES_MEMO_ENTRIES = 200
/** How many reads of the backend this route runs side by side, and how many wait for their turn (30 seconds at the most), apart from the queue of the `/_ghcn` routes */
export const STRIPES_CONCURRENT_READS = 2
export const STRIPES_MAX_WAITING_READS = 8
const STRIPES_MAX_WAIT_MS = 30_000
/** What a browser keeps the picture of a station's remembered absence for is `STRIPES_ERROR_MAX_AGE_SECONDS`; this many stations are remembered */
const UNKNOWN_ENTRIES = 500
/** What an image may do: nothing; its own style attributes are inline */
export const STRIPES_IMAGE_CSP = 'default-src \'none\'; style-src \'unsafe-inline\''

const KINDS: readonly StripesKind[] = ['temperature', 'precipitation']
/** DWD's station numbers are five digits; one with fewer is padded, as the API reads it */
const DWD_STATION = /^\d{1,5}$/
/** An id of GHCN daily: letters, digits, `-`, `_` and `.` */
const GHCN_STATION = /^[\w.-]{1,40}$/

/** What a request for the picture names, once it is read */
export interface StripesSvgRequest {
  source: StripesSource
  kind: StripesKind
  station: string
  startYear: number | null
  endYear: number | null
  width: number
  height: number
  label: string
}

/** The one string of a query value (`?a=1&a=2` is the first), else undefined */
function textOf(value: unknown): string | undefined {
  const first = Array.isArray(value) ? value[0] : value
  return typeof first === 'string' ? first : undefined
}

function refuse(parameter: string, msg: string): never {
  throw new StripesRefusedError(422, `${parameter}: ${msg}`, [{ loc: ['query', parameter], msg }])
}

/** A whole number in `[min, max]`, or the default where the parameter is not there; anything else is refused */
function integerOf(query: Record<string, unknown>, parameter: string, fallback: number | null, min: number, max: number): number | null {
  const text = textOf(query[parameter])
  if (text === undefined || text === '')
    return fallback
  if (!/^-?\d{1,6}$/.test(text.trim()) || Number(text) < min || Number(text) > max)
    refuse(parameter, `Input should be a whole number from ${min} to ${max}`)
  return Number(text)
}

/** The size the request names, where it is one: the size of the image that tells a failure, so that it takes the place of the stripes */
export function stripesSvgSize(query: Record<string, unknown>): { width: number, height: number } {
  const size = (parameter: string, fallback: number, min: number, max: number) => {
    const text = textOf(query[parameter])
    const number = text !== undefined && /^\d{1,6}$/.test(text.trim()) ? Number(text) : Number.NaN
    return number >= min && number <= max ? number : fallback
  }
  return { width: size('width', DEFAULT_WIDTH, MIN_WIDTH, MAX_WIDTH), height: size('height', DEFAULT_HEIGHT, MIN_HEIGHT, MAX_HEIGHT) }
}

/**
 * What a request names, as the stripes page's link does: the source (`provider` and `network`), the kind, the station and the window,
 * and the size and the label of the picture.
 *
 * @param query - The query of the request
 * @throws {StripesRefusedError} A 422 that names the parameter that is wrong
 */
export function parseStripesSvgQuery(query: Record<string, unknown>): StripesSvgRequest {
  const provider = textOf(query.provider) || 'dwd'
  const network = textOf(query.network) || (provider === 'noaa' ? 'ghcn' : 'observation')
  const source: StripesSource | undefined = provider === 'dwd' && network === 'observation' ? 'dwd' : provider === 'noaa' && network === 'ghcn' ? 'ghcn' : undefined
  if (!source)
    refuse(provider === 'dwd' || provider === 'noaa' ? 'network' : 'provider', 'Input should be provider=dwd with network=observation, or provider=noaa with network=ghcn')
  const kind = textOf(query.kind) || 'temperature'
  if (!KINDS.includes(kind as StripesKind))
    refuse('kind', 'Input should be \'temperature\' or \'precipitation\'')
  const given = (textOf(query.station) ?? '').trim()
  if (!given)
    refuse('station', 'Field required')
  if (!(source === 'dwd' ? DWD_STATION : GHCN_STATION).test(given))
    refuse('station', source === 'dwd' ? 'Input should be the number of a station of DWD, up to five digits' : 'Input should be the id of a station of GHCN daily')
  const startYear = integerOf(query, 'start_year', null, 1, 9999)
  const endYear = integerOf(query, 'end_year', null, 1, 9999)
  // a window whose end does not follow its start is refused before anything is read, as the page's own check does
  checkStripesWindow(startYear, endYear)
  const label = textOf(query.label) ?? ''
  if ([...label].length > MAX_LABEL_LENGTH * 4)
    refuse('label', `Input should be at most ${MAX_LABEL_LENGTH} characters`)
  return {
    source: source!,
    kind: kind as StripesKind,
    station: source === 'dwd' ? given.padStart(5, '0') : given,
    startYear,
    endYear,
    width: integerOf(query, 'width', DEFAULT_WIDTH, MIN_WIDTH, MAX_WIDTH)!,
    height: integerOf(query, 'height', DEFAULT_HEIGHT, MIN_HEIGHT, MAX_HEIGHT)!,
    label: tidyText(label, MAX_LABEL_LENGTH),
  }
}

/** The status and the words of a failure, as the picture that stands for the stripes tells them */
export interface StripesSvgFailure {
  status: number
  /** The second line of the picture */
  detail: string
  retryAfter?: number
}

/**
 * Why the stripes could not be made, as a status and a few words that name no value of the request: a refusal of the stripes (`StripesRefusedError`:
 * no such station, a record too short, a window that is none), a problem of the backend or of the server (`UpstreamProblem`), or a queue that is full.
 */
export function stripesSvgFailure(raised: unknown): StripesSvgFailure | undefined {
  const failure = busyProblem(raised) ?? raised
  if (failure instanceof StripesRefusedError) {
    if (failure.statusCode === 404)
      return { status: 404, detail: 'No station with this id' }
    if (failure.statusCode === 502)
      return { status: 502, detail: 'The provider\'s station list is incomplete, try again later', retryAfter: 30 }
    if (failure.reason === 'record-too-short')
      return { status: 400, detail: 'The station\'s record is too short for stripes' }
    if (failure.reason === 'window-too-short')
      return { status: 400, detail: 'Fewer than two years with data in this window' }
    // the name of the parameter that is wrong, which is one of the route's own, never what the request wrote in it
    const parameter = failure.data.errors?.[0]?.loc[1]
    return { status: failure.statusCode, detail: failure.statusCode === 422 ? `Invalid parameter: ${parameter ?? 'request'}` : 'No stripes can be made for this request' }
  }
  if (failure instanceof UpstreamProblem) {
    if (failure.status === 404)
      return { status: 404, detail: 'No station with this id' }
    const waiting = failure.status === 503 || failure.status === 504 || failure.status === 429
    return { status: failure.status, detail: waiting ? 'The data is not available just now, try again later' : 'The data provider could not be reached', ...(failure.retryAfter ? { retryAfter: failure.retryAfter } : {}) }
  }
  return undefined
}

/**
 * Whether an answer of the backend is data worth keeping for hours: a body with rows, that does not say a listing of the provider was skipped
 * (`file-skipped`: DWD's server did not list a directory) or that the station is unknown (`unknown-station`, which for a station that exists is the same
 * outage). Anything else (no rows, a `null` body, a page that is no answer) is passed on to the asker and read again by the next.
 */
export function stripesAnswerIsUsable(answer: unknown): boolean {
  if (!answer || typeof answer !== 'object')
    return false
  const body = answer as { values?: unknown, stations?: unknown, metadata?: { warnings?: unknown } }
  const warnings = Array.isArray(body.metadata?.warnings) ? body.metadata.warnings as Array<{ code?: unknown } | null> : []
  if (warnings.some(warning => warning?.code === 'file-skipped' || warning?.code === 'unknown-station'))
    return false
  const rows = 'values' in body ? body.values : body.stations
  return Array.isArray(rows) && rows.length > 0
}

/** The last year that is complete: the one before the year of `now`, in UTC */
export function stripesLastCompleteYear(now: Date): number {
  return now.getUTCFullYear() - 1
}

/** The failure of something that was not expected, as a 502: logged with the request's id, and nothing of it is written into the image */
function unexpected(raised: unknown, requestId: string): StripesSvgFailure {
  console.error(`Request ${requestId} for /stripes.svg failed unexpectedly:`, raised)
  return { status: 502, detail: 'The data provider answered something unexpected', retryAfter: 30 }
}

/** What the backend answered, if it is a JSON object: a `null`, a number or a list is no answer of its generic API, and is told as a failure of the provider's side, never as no data */
function expectObject(answer: unknown, url: string): Record<string, unknown> {
  if (!answer || typeof answer !== 'object' || Array.isArray(answer))
    throw new UpstreamProblem(502, { type: 'urn:wetterdienst:problem:upstream-failed', title: 'Bad Gateway', status: 502, detail: `The backend answered ${url} with something that is no answer.` }, 30)
  return answer as Record<string, unknown>
}

type EventOf = Parameters<Parameters<typeof defineEventHandler>[0]>[0]

/** Aborts where the client closes the connection before the answer is sent: the reads that only it waits for are given up */
function closedBy(event: EventOf): AbortSignal {
  const controller = new AbortController()
  event.node.res.once('close', () => {
    if (!event.node.res.writableEnded)
      controller.abort()
  })
  return controller.signal
}

/** The strong validator of a body: the same picture has the same ETag, on any process */
export function stripesSvgEtag(body: string): string {
  return `"${createHash('sha256').update(body).digest('base64url').slice(0, 27)}"`
}

/** Whether the request's `If-None-Match` names `etag` (a list of them, weak ones too, or `*`) */
export function ifNoneMatchHits(header: string | undefined, etag: string): boolean {
  if (!header)
    return false
  return header.split(',').some(candidate => candidate.trim() === '*' || candidate.trim().replace(/^W\//, '') === etag)
}

interface Handlers {
  /** Reads the backend, as `backendReader` does; the tests give another */
  reader?: (apiBase: string, requestId: string, signal?: AbortSignal) => BackendRead
  /** Reads the annual values of GHCN daily; the app's is shared with `/_ghcn/annual` */
  annual?: AnnualSource
  /** The queue this route's reads wait in; the tests give a smaller or a larger one */
  queue?: ReadQueue
  /** The clock, which sets the last complete year; the tests move it */
  now?: () => Date
}

/** The name of the station, as the stations of the API list it (the stripes page's own lookup of a station by its id) */
function stationQuery(request: StripesSvgRequest): Record<string, string> {
  return request.source === 'ghcn'
    ? { provider: 'noaa', network: 'ghcn', parameters: 'daily/data', stations: request.station }
    : { provider: 'dwd', network: 'observation', parameters: DWD_STRIPES_PARAMETER[request.kind], periods: 'historical', stations: request.station }
}

/** The handler of `GET /stripes.svg` */
export function stripesSvgHandler({
  reader = backendReader,
  annual = sharedAnnualSource,
  queue = createLimiter(STRIPES_CONCURRENT_READS, { maxWaiting: STRIPES_MAX_WAITING_READS, maxWaitMs: STRIPES_MAX_WAIT_MS }),
  now = () => new Date(),
}: Handlers = {}) {
  // what the backend answered, for any number of pictures of the station (any window, size and label): the expensive part. Only data is kept
  const memo = new TtlCache<unknown>({ ttlMs: GHCN_TTL_MS, maxEntries: STRIPES_MEMO_ENTRIES, ttlOf: answer => stripesAnswerIsUsable(answer) ? GHCN_TTL_MS : 0 })
  // the stations that were not found, for a few minutes: the answer for a station that is not there is no data, and is asked for again until then
  const absentStations = new TtlCache<true>({ ttlMs: STRIPES_ERROR_MAX_AGE_SECONDS * 1000, maxEntries: UNKNOWN_ENTRIES })

  function fetchFor(apiBase: string, requestId: string, signal: AbortSignal): StripesFetch {
    return async <T>(url: string, options?: { query?: Record<string, string> }): Promise<T> => {
      const query = options?.query ?? {}
      if (url === '/_ghcn/annual') {
        const { kind, station, unitTargets } = parseAnnualQuery(query)
        return await annual(apiBase, requestId, { kind, station, unitTargets }, signal, queue) as T
      }
      if (url !== '/api/values' && url !== '/api/stations')
        throw new Error(`The stripes asked for ${url}, which this route does not read.`)
      const key = `${url}?${new URLSearchParams(Object.entries(query).sort(([a], [b]) => a < b ? -1 : 1))}`
      return await memo.get(key, abort => queue(async () => expectObject(await reader(apiBase, requestId, abort)(url.slice('/api'.length), query), url), abort), signal) as T
    }
  }

  /** The station as the list has it, or one that has only its id where the list does not give it (it only names the picture) */
  async function stationOf(request: StripesSvgRequest, fetch: StripesFetch): Promise<StripesStation | undefined> {
    try {
      const answer = await fetch<{ stations?: StripesStation[] }>('/api/stations', { query: stationQuery(request) })
      return answer.stations?.[0]
    }
    catch (failure) {
      // the client has gone or the server is busy: that is no lookup's to hide; any other failure leaves the picture without the name, and the stripes' own read says what is wrong
      if (failure instanceof AbortedError || busyProblem(failure))
        throw failure
      return undefined
    }
  }

  /** The headers every answer has: an image that nothing may run in, that a browser does not take for anything else */
  function imageHeaders(event: EventOf, requestId: string) {
    setResponseHeader(event, 'content-type', 'image/svg+xml; charset=utf-8')
    setResponseHeader(event, 'content-security-policy', STRIPES_IMAGE_CSP)
    setResponseHeader(event, 'x-content-type-options', 'nosniff')
    setResponseHeader(event, 'x-request-id', requestId)
  }

  function sendFailure(event: EventOf, requestId: string, failure: StripesSvgFailure, size: { width: number, height: number }): string {
    setResponseStatus(event, failure.status)
    imageHeaders(event, requestId)
    // a wrong request stays wrong and a station that is not there is told for a while; what is the server's or the provider's to answer is asked again
    setResponseHeader(event, 'cache-control', failure.status < 500 && failure.status !== 429 ? `public, max-age=${STRIPES_ERROR_MAX_AGE_SECONDS}` : 'no-store')
    if (failure.retryAfter)
      setResponseHeader(event, 'retry-after', failure.retryAfter)
    return stripesErrorSvg({ ...size, detail: failure.detail })
  }

  return defineEventHandler(async (event) => {
    const requestId = requestIdOf(getRequestHeader(event, 'x-request-id'))
    const query = getQuery(event)
    const size = stripesSvgSize(query)
    const closed = closedBy(event)
    try {
      const request = parseStripesSvgQuery(query)
      // the kind is in the key: a station that has no annual temperature may have an annual precipitation (DWD's two datasets list different stations)
      const absent = `${request.source}|${request.kind}|${request.station}`
      if (absentStations.has(absent))
        throw new StripesRefusedError(404, `No station with a station_id similar to '${request.station}' found`)
      const fetch = fetchFor(useApiBase(), requestId, closed)
      // without an `end_year` the stripes end with the last complete year: a running year is no stripe, whatever the source holds of it
      const last = stripesLastCompleteYear(now())
      if (request.endYear === null && request.startYear !== null && request.startYear >= last)
        throw new StripesRefusedError(400, `At least two years with data are required to create climate stripes; start_year ${request.startYear} is not before the last complete year`, undefined, 'window-too-short')
      let data: StripesValuesResponse
      let station: StripesStation | undefined
      try {
        [data, station] = await Promise.all([
          fetchStripes(fetch, {
            source: request.source,
            kind: request.kind,
            station: { station_id: request.station, name: request.station },
            startYear: request.startYear,
            endYear: request.endYear ?? last,
            unitTargets: stripesUnitTargets(request.kind, {}),
          }),
          stationOf(request, fetch),
        ])
      }
      catch (notRead) {
        // a station the backend does not know is remembered for a few minutes (a 404, not a 502 of a listing that went without)
        if (notRead instanceof StripesRefusedError ? notRead.statusCode === 404 : notRead instanceof UpstreamProblem && notRead.status === 404)
          await absentStations.get(absent, async () => true)
        throw notRead
      }
      const named: StripesValuesResponse = station?.name ? { ...data, series: { ...data.series, station: { ...data.series.station, name: station.name } } } : data
      const body = stripesSvg(named, { kind: request.kind, width: request.width, height: request.height, label: request.label })
      if (!body)
        return sendFailure(event, requestId, { status: 400, detail: 'Fewer than two years with data in this window' }, size)
      const etag = stripesSvgEtag(body)
      setResponseHeader(event, 'etag', etag)
      setResponseHeader(event, 'cache-control', `public, max-age=${STRIPES_MAX_AGE_SECONDS}`)
      imageHeaders(event, requestId)
      if (ifNoneMatchHits(getRequestHeader(event, 'if-none-match'), etag)) {
        setResponseStatus(event, 304)
        return ''
      }
      return body
    }
    catch (raised) {
      // the client has gone: nobody is left to tell
      if (raised instanceof AbortedError)
        return undefined
      // anything that is not a failure this route knows is the backend's answer being something it was not (a body with no values, a page): a 502 that is
      // asked again, as an image, never the JSON of an error where an image stands
      const failure = stripesSvgFailure(raised) ?? unexpected(raised, requestId)
      return sendFailure(event, requestId, failure, size)
    }
  })
}
