import type { Badge, BadgeFacts, BadgePlace } from '../../app/utils/warnings-badge'
import type { ReadQueue } from './ghcnRoutes'
import type { BackendRead } from './ghcnStripes'
import type { ImageEvent } from './imageRoute'
import { tidyText } from '../../app/utils/svg-text'
import { badgeFactsOf, badgeSvg, coastalAreasOf, failureBadge, MAX_BADGE_LABEL, outsideBadge, placeInCoverage, warningsBadge, withCoastalWaters } from '../../app/utils/warnings-badge'
import { useApiBase } from './apiBase'
import { busyProblem } from './ghcnRoutes'
import { backendReader, UpstreamProblem } from './ghcnStripes'
import { closedBy, expectObject, ifNoneMatchHits, imageEtag, queryText, setImageHeaders } from './imageRoute'
import { requestIdOf } from './requestId'
import { AbortedError, createLimiter, TtlCache } from './ttlCache'

// `GET /warnings.svg` (GH-4582): DWD's warnings for a place as a badge in the style of shields.io, for a place that can show an image and not a
// page or a script: a README, a wiki, a status page, an e-mail. The warnings are the backend's `alerts` (`/api/alerts`, the community product),
// asked with the same rules as the API's: a point (`lat` and `lon`), a name as `alerts` takes it (`name`), or both, and the language of DWD's texts
// (`language`). The badge itself is `app/utils/warnings-badge.ts`: green for no warning, otherwise the count and the highest level in DWD's colour
// and in a word. This file reads the backend as the stripes' route does, from the server, and answers as it does: an image that nothing runs
// in, an `ETag` and a 304, an own queue, a memory of what was read, and a small image for every failure. It differs where the data does.
//
// What the badge is of:
//   lat, lon   a point, both or none, as the API's latitude and longitude (a point is the reliable way to ask about one place); rounded to 4
//              decimals (11 m), which is what the memory of the server is keyed by and what the backend is asked
//   name       an area of this name or a warn cell id, DWD's German names, as `alerts` takes it
//   language   `en` (the default), `de`, `es`, `fr` or `mul`: the language of DWD's names of the events, in the description; the words of the badge are English
//   label      the left part, where the place is not what it should say (up to 32 characters)
// A point outside the box of DWD's network (`placeInCoverage`) is answered "Germany only" and the backend is not asked; inside it the backend is always
// asked, and what Germany's border is decides only the colour of a point that nothing matched (`pointZone`).
//
// Warnings change within minutes, and DWD's snapshot is renewed every 5: the server keeps what it read of a place for 5 minutes and no longer, so
// that any number of views of one badge ask the backend once (at most `WARNINGS_MEMO_ENTRIES` places), and the answer carries an `ETag` (a
// conditional request is a 304) and `Cache-Control: public, max-age=` what is left of those 5 minutes (`remainingSeconds`), so that a badge is never
// held by a browser beyond the life of the answer it was made from: at most 5 minutes of the backend's own snapshot (it keeps one 5 minutes), 5 of the
// server's memory, and the browser's share of the same 5, which is 10 minutes in all behind the backend's snapshot, where a fixed 300 s after the 5 of the
// memory made it 15. What is kept is the facts of the answer (the warnings without their outlines, which are most of its size), and only an
// answer that is whole (`BadgeFacts.complete`: one that says a part of the data was skipped is told as a 502 and `no-store`, and read again); a failure is kept by nobody.
// The body holds nothing that changes without the warnings (the time it shows is DWD's last issue, not the moment of the reading), so that the
// ETag is the same until they change. Where the badge cannot be made it is a grey one that says so, with the status of the failure and
// `Cache-Control: no-store` (a wrong request, a 422, is kept for 5 minutes: it stays wrong).
//
// The route is not counted by the limit per client (`server/utils/rateLimit.ts`), as the stripes' is: a 429 would be a JSON body where an image
// stands. What a client can cost the backend is bounded otherwise: the reads wait in a queue of their own, a small one (`WARNINGS_CONCURRENT_READS`
// running, `WARNINGS_MAX_WAITING_READS` waiting; one more is a 503 with a `Retry-After`), apart from the queue of the stripes' route and of the
// `/_ghcn` routes, so that a client that asks for many places starves this route and no other.

/** How long a browser and a proxy may keep a badge, and the server a place's answer: the snapshot of DWD is renewed every 5 minutes */
export const WARNINGS_MAX_AGE_SECONDS = 300
/** How long a badge of a place outside Germany is kept: the answer does not change with the warnings */
export const WARNINGS_OUTSIDE_MAX_AGE_SECONDS = 3600
/** How long a badge that says the request is wrong is kept: it stays wrong, and a fix of the address is seen soon */
export const WARNINGS_REFUSED_MAX_AGE_SECONDS = 300
/** How many places the server keeps the facts of: some hundred bytes each (a warning is a level, two times and a name) */
export const WARNINGS_MEMO_ENTRIES = 500
/** How many coastal-water areas' warnings the server keeps: 8 areas in each of the 5 languages */
export const WARNINGS_AREA_MEMO_ENTRIES = 40
/** How many reads of the backend this route runs side by side, and how many wait for their turn (30 seconds at the most) */
export const WARNINGS_CONCURRENT_READS = 2
export const WARNINGS_MAX_WAITING_READS = 8
const WARNINGS_MAX_WAIT_MS = 30_000

const LANGUAGES = ['de', 'en', 'es', 'fr', 'mul'] as const
type Language = typeof LANGUAGES[number]
/** A coordinate: a sign, up to three digits and a fraction of any length (a client's own float, `53.550000000000004`, is one); the range is checked as a number */
const COORDINATE = /^-?\d{1,3}(?:\.\d+)?$/
/** The longest name the route reads; the backend matches words, and no area of DWD's has a name this long */
const MAX_NAME_LENGTH = 100

/** What a request for the badge names, once it is read */
export interface WarningsBadgeRequest extends BadgePlace {
  language: Language
}

/** A request that is wrong, as a 422 that names the parameter and says what to do, never what the request wrote */
export class WarningsRefusedError extends Error {
  parameter: string
  detail: string

  constructor(parameter: string, detail: string) {
    super(`${parameter}: ${detail}`)
    this.name = 'WarningsRefusedError'
    this.parameter = parameter
    this.detail = detail
  }
}

function refuse(parameter: string, detail = `Invalid parameter: ${parameter}`): never {
  throw new WarningsRefusedError(parameter, detail)
}

/** A coordinate of the query in `[-limit, limit]`, rounded to 4 decimals, or undefined where it is not given; anything else is refused */
function coordinateOf(query: Record<string, unknown>, parameter: 'lat' | 'lon', limit: number): number | undefined {
  const text = queryText(query[parameter])?.trim()
  if (text === undefined || text === '')
    return undefined
  const number = Number(text)
  if (!COORDINATE.test(text) || Math.abs(number) > limit)
    refuse(parameter)
  // -0 is 0: a key and a request that read the same
  return Math.round(number * 1e4) / 1e4 + 0
}

/**
 * What a request names: the place (a point, a name, or both), the language of DWD's texts, and the label.
 *
 * @param query - The query of the request
 * @throws {WarningsRefusedError} A 422 that names the parameter that is wrong
 */
export function parseWarningsQuery(query: Record<string, unknown>): WarningsBadgeRequest {
  const latitude = coordinateOf(query, 'lat', 90)
  const longitude = coordinateOf(query, 'lon', 180)
  if ((latitude === undefined) !== (longitude === undefined))
    refuse(latitude === undefined ? 'lat' : 'lon', 'Give lat and lon together')
  const rawName = queryText(query.name) ?? ''
  if ([...rawName].length > MAX_NAME_LENGTH)
    refuse('name', `Input should be at most ${MAX_NAME_LENGTH} characters`)
  const name = tidyText(rawName, MAX_NAME_LENGTH)
  if (latitude === undefined && !name)
    refuse('lat', 'Give lat and lon, or name')
  const language = queryText(query.language) || 'en'
  if (!LANGUAGES.includes(language as Language))
    refuse('language')
  const label = queryText(query.label) ?? ''
  if ([...label].length > MAX_BADGE_LABEL * 4)
    refuse('label', `Input should be at most ${MAX_BADGE_LABEL} characters`)
  return {
    ...(latitude !== undefined ? { latitude, longitude } : {}),
    ...(name ? { name } : {}),
    language: language as Language,
    label: tidyText(label, MAX_BADGE_LABEL),
  }
}

/** The status and the words of a failure, as the grey badge tells them */
export interface WarningsFailure {
  status: number
  /** The right part of the badge */
  value: string
  /** The description */
  detail: string
  retryAfter?: number
}

const TRY_LATER = 'The warnings of DWD are not available just now, try again later.'

/** The backend's answer says that a part of the data was skipped: it may leave out a warning, so it is no answer */
export class IncompleteAnswerError extends Error {
  constructor() {
    super('The answer for the warnings is incomplete.')
    this.name = 'IncompleteAnswerError'
  }
}

/** What the memory keeps of an answer: its facts, and when they were read */
interface ReadFacts {
  facts: BadgeFacts
  readAt: number
}

/**
 * Why the badge could not be made, as a status and a few words that name no value of the request: a request that is wrong, a problem of the
 * backend or of the server, or a queue that is full. A refusal of the backend that is not a lack of time (a 4xx but 429) is not the client's
 * (the route has checked what it sends), so it is a 502.
 */
export function warningsFailure(raised: unknown): WarningsFailure | undefined {
  if (raised instanceof WarningsRefusedError)
    return { status: 422, value: 'invalid request', detail: raised.detail }
  if (raised instanceof IncompleteAnswerError)
    return { status: 502, value: 'unavailable', detail: 'The warnings of DWD were read incompletely, try again later.', retryAfter: 30 }
  const failure = busyProblem(raised) ?? raised
  if (failure instanceof UpstreamProblem) {
    if (failure.status === 429 || failure.status === 503 || failure.status === 504)
      return { status: failure.status, value: 'unavailable', detail: TRY_LATER, retryAfter: failure.retryAfter ?? 30 }
    return { status: 502, value: 'unavailable', detail: 'The warnings of DWD could not be read.', retryAfter: failure.retryAfter ?? 30 }
  }
  return undefined
}

/** The failure of something that was not expected, as a 502: logged with the request's id, and nothing of it is written into the badge */
function unexpected(raised: unknown, requestId: string): WarningsFailure {
  console.error(`Request ${requestId} for /warnings.svg failed unexpectedly:`, raised)
  return { status: 502, value: 'unavailable', detail: 'The data provider answered something unexpected.', retryAfter: 30 }
}

interface Handlers {
  /** Reads the backend, as `backendReader` does; the tests give another */
  reader?: (apiBase: string, requestId: string, signal?: AbortSignal) => BackendRead
  /** The queue this route's reads wait in; the tests give a smaller or a larger one */
  queue?: ReadQueue
  /** The clock, which decides which warning is over and how long an answer is kept; the tests move it */
  now?: () => Date
}

/** The key of what the backend is asked: the same place, in the same language, is one read */
function memoKey(request: WarningsBadgeRequest): string {
  return JSON.stringify([request.latitude ?? null, request.longitude ?? null, request.name ?? null, request.language])
}

/** The query the backend takes: the community product, as the app's page asks for it */
function backendQuery(request: WarningsBadgeRequest): Record<string, string> {
  return {
    granularity: 'community',
    language: request.language,
    ...(request.latitude !== undefined ? { latitude: String(request.latitude), longitude: String(request.longitude) } : {}),
    ...(request.name ? { name: request.name } : {}),
  }
}

/** The query for the warnings issued for one coastal-water area: by its warn cell id (nine digits, which the backend matches exactly and no other area carries) */
function coastalQuery(request: WarningsBadgeRequest, areaId: string): Record<string, string> {
  return { granularity: 'community', language: request.language, name: areaId }
}

/**
 * What is left of the 5 minutes the server keeps an answer read at `readAt`, in whole seconds, from 0 to 300: a browser keeps the badge for that and
 * no longer, so a badge is at most 10 minutes behind the backend's snapshot. A clock that went backwards does not give more than the 5 minutes, one that
 * is past the answer's life (it is read again then) does not give less than 0.
 */
export function remainingSeconds(readAt: number, nowMs: number): number {
  const left = Math.floor((readAt + WARNINGS_MAX_AGE_SECONDS * 1000 - nowMs) / 1000)
  return Math.min(WARNINGS_MAX_AGE_SECONDS, Math.max(0, left))
}

/** The handler of `GET /warnings.svg` */
export function warningsBadgeHandler({
  reader = backendReader,
  queue = createLimiter(WARNINGS_CONCURRENT_READS, { maxWaiting: WARNINGS_MAX_WAITING_READS, maxWaitMs: WARNINGS_MAX_WAIT_MS }),
  now = () => new Date(),
}: Handlers = {}) {
  // what the backend answered for a place: the facts and when they were read, kept for 5 minutes; an answer that is not whole is no answer (it throws), so nothing else is stored
  const memo = new TtlCache<ReadFacts>({ ttlMs: WARNINGS_MAX_AGE_SECONDS * 1000, maxEntries: WARNINGS_MEMO_ENTRIES, now: () => now().getTime() })

  // what the backend answered for the warnings issued for one coastal-water area (GH-4589), by its warn cell and the language: the same for every point in the
  // area, so that any number of points in it ask the backend once for 5 minutes, with the rules of the memo of the places
  const areaMemo = new TtlCache<ReadFacts>({ ttlMs: WARNINGS_MAX_AGE_SECONDS * 1000, maxEntries: WARNINGS_AREA_MEMO_ENTRIES, now: () => now().getTime() })

  /** One read of `/api/alerts`, in a place of the queue of its own, as the facts of the answer: an answer that is no answer or not whole is a failure and is kept by nobody */
  function readFacts(apiBase: string, request: WarningsBadgeRequest, requestId: string, query: Record<string, string>, abort: AbortSignal): Promise<ReadFacts> {
    return queue(async () => {
      const answer = expectObject(await reader(apiBase, requestId, abort)('/alerts', query), '/api/alerts')
      let facts: BadgeFacts
      try {
        facts = badgeFactsOf(answer, request.language)
      }
      catch (notAnswer) {
        if (!(notAnswer instanceof TypeError))
          throw notAnswer
        // an object with no list of warnings is no answer of `alerts`: the provider's side, never "no warning"
        throw new UpstreamProblem(502, { type: 'urn:wetterdienst:problem:upstream-failed', title: 'Bad Gateway', status: 502, detail: 'The backend answered /api/alerts with something that is no answer.' }, 30)
      }
      // an answer that says a part of it was skipped may leave out a warning: it is drawn as no answer, never as a calm one, and is read again
      if (!facts.complete)
        throw new IncompleteAnswerError()
      return { facts, readAt: now().getTime() }
    }, abort)
  }

  /**
   * The facts of a place: the read for it and, for a point in DWD's outline of a coastal water (GH-4589), the read of each of its areas by their warn cell, whose
   * warnings have no polygon, so that the read for the point cannot find them. Every read has a place of the queue of its own, and none holds one while it waits
   * for another (a read that held its place and waited for the next would deadlock with the queue's two places taken by two points); the reads of a point run side
   * by side, as many at a time as the queue lets, which is two, so that a corner of three areas is two rounds and not four. The point's read and each area's are
   * kept apart, so that the next point in the area asks for its own read alone.
   */
  async function factsOf(request: WarningsBadgeRequest, requestId: string, signal: AbortSignal): Promise<ReadFacts> {
    const apiBase = useApiBase()
    const areas = coastalAreasOf(request)
    const [point, ...byArea] = await Promise.all([
      memo.get(memoKey(request), abort => readFacts(apiBase, request, requestId, backendQuery(request), abort), signal),
      ...areas.map(area => areaMemo.get(JSON.stringify([area.id, request.language]), abort => readFacts(apiBase, request, requestId, coastalQuery(request, area.id), abort), signal)),
    ])
    if (areas.length === 0)
      return point!
    // the badge is no older than its oldest read
    return {
      facts: withCoastalWaters(point!.facts, areas.map((area, index) => ({ id: area.id, facts: byArea[index]!.facts }))),
      readAt: Math.min(point!.readAt, ...byArea.map(read => read.readAt)),
    }
  }

  function send(event: ImageEvent, requestId: string, badge: Badge, maxAge: number): string {
    const body = badgeSvg(badge)
    const etag = imageEtag(body)
    setResponseHeader(event, 'etag', etag)
    setResponseHeader(event, 'cache-control', `public, max-age=${maxAge}`)
    setImageHeaders(event, requestId)
    if (ifNoneMatchHits(getRequestHeader(event, 'if-none-match'), etag)) {
      setResponseStatus(event, 304)
      return ''
    }
    return body
  }

  function sendFailure(event: ImageEvent, requestId: string, failure: WarningsFailure): string {
    setResponseStatus(event, failure.status)
    setImageHeaders(event, requestId)
    setResponseHeader(event, 'cache-control', failure.status === 422 ? `public, max-age=${WARNINGS_REFUSED_MAX_AGE_SECONDS}` : 'no-store')
    if (failure.retryAfter)
      setResponseHeader(event, 'retry-after', failure.retryAfter)
    return badgeSvg(failureBadge(failure.value, failure.detail))
  }

  return defineEventHandler(async (event) => {
    const requestId = requestIdOf(getRequestHeader(event, 'x-request-id'))
    const closed = closedBy(event)
    try {
      const request = parseWarningsQuery(getQuery(event))
      // DWD warns for Germany and the sea round it: for a point outside the box of its network no source of warnings covers it, which needs no read
      if (!placeInCoverage(request))
        return send(event, requestId, outsideBadge(request), WARNINGS_OUTSIDE_MAX_AGE_SECONDS)
      const read = await factsOf(request, requestId, closed)
      return send(event, requestId, warningsBadge(read.facts, request, now().getTime()), remainingSeconds(read.readAt, now().getTime()))
    }
    catch (raised) {
      // the client has gone: nobody is left to tell
      if (raised instanceof AbortedError)
        return undefined
      // anything that is not a failure this route knows is the backend's answer being something it was not: a 502 that is asked again, as an image,
      // never the JSON of an error where an image stands
      return sendFailure(event, requestId, warningsFailure(raised) ?? unexpected(raised, requestId))
    }
  })
}
