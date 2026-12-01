import { createHash } from 'node:crypto'
import { UpstreamProblem } from './ghcnStripes'

// What the routes of the app's server that answer an image (`/stripes.svg`, GH-4581, and `/warnings.svg`, GH-4582) have in common: an image
// that nothing runs in, a validator for it, and the reading of a query and of what the backend answered. The queue, the memory of the
// server and what a failure is told as are each route's own.

/** What an image may do: nothing; its own style attributes are inline */
export const IMAGE_CSP = 'default-src \'none\'; style-src \'unsafe-inline\''

export type ImageEvent = Parameters<Parameters<typeof defineEventHandler>[0]>[0]

/** The one string of a query value (`?a=1&a=2` is the first), else undefined */
export function queryText(value: unknown): string | undefined {
  const first = Array.isArray(value) ? value[0] : value
  return typeof first === 'string' ? first : undefined
}

/** Aborts where the client closes the connection before the answer is sent: the reads that only it waits for are given up */
export function closedBy(event: ImageEvent): AbortSignal {
  const controller = new AbortController()
  event.node.res.once('close', () => {
    if (!event.node.res.writableEnded)
      controller.abort()
  })
  return controller.signal
}

/** The strong validator of a body: the same picture has the same ETag, on any process */
export function imageEtag(body: string): string {
  return `"${createHash('sha256').update(body).digest('base64url').slice(0, 27)}"`
}

/** Whether the request's `If-None-Match` names `etag` (a list of them, weak ones too, or `*`) */
export function ifNoneMatchHits(header: string | undefined, etag: string): boolean {
  if (!header)
    return false
  return header.split(',').some(candidate => candidate.trim() === '*' || candidate.trim().replace(/^W\//, '') === etag)
}

/** The headers every answer of an image has, a failure and a 304 too: an image that nothing may run in, that a browser does not take for anything else */
export function setImageHeaders(event: ImageEvent, requestId: string): void {
  setResponseHeader(event, 'content-type', 'image/svg+xml; charset=utf-8')
  setResponseHeader(event, 'content-security-policy', IMAGE_CSP)
  setResponseHeader(event, 'x-content-type-options', 'nosniff')
  setResponseHeader(event, 'x-request-id', requestId)
}

/** What the backend answered, if it is a JSON object: a `null`, a number or a list is no answer of its generic API, and is told as a failure of the provider's side, never as no data */
export function expectObject(answer: unknown, url: string): Record<string, unknown> {
  if (!answer || typeof answer !== 'object' || Array.isArray(answer))
    throw new UpstreamProblem(502, { type: 'urn:wetterdienst:problem:upstream-failed', title: 'Bad Gateway', status: 502, detail: `The backend answered ${url} with something that is no answer.` }, 30)
  return answer as Record<string, unknown>
}
