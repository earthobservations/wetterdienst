import type { H3Event } from 'h3'
import type { ReadableStream as WebReadableStream } from 'node:stream/web'
import { Readable } from 'node:stream'
import { pipeline } from 'node:stream/promises'

// What the app's three proxies (`/api`, `/mcp`, and the backend's `/openapi.json`) share: the backend's answer
// relayed to the client as it arrives (GH-4900).
//
// h3's `sendProxy` did this with `for await (const chunk of response.body) res.write(chunk)`. That loop ignores the
// return value of `write`, so a client that asked and did not read made the server hold the whole body (a
// `values` answer of 90 MB: 52 MB of RSS to 369 MB), and it passed no `AbortSignal`, so a client that went away
// left the backend working for nobody. Here the body is piped with backpressure, and the request to the backend is
// aborted when the connection of the client closes before the answer is done.

export interface StreamProxyOptions {
  /** Headers of the request to the backend */
  headers?: Record<string, string>
  /** Method, body and the like of the request to the backend */
  fetchOptions?: RequestInit
  /** `fetch`, where the caller looks at the answer before it is relayed; `globalThis.fetch` where none is given */
  fetch?: typeof globalThis.fetch
  /**
   * How long the client may take nothing of the answer before it is given up, in milliseconds: it asked, and it does not read. With the
   * body piped with backpressure, such a client holds the request to the backend open (a place of its 32, and of the client's cap
   * on requests in flight) where the buffering `sendProxy` freed it by taking the whole body into memory. A client that reads, however
   * slowly, never waits this long for the socket to take a chunk.
   */
  stalledAfterMs?: number
  /** Names the request in the server log when the answer breaks off, e.g. `Request 1f2e to the backend for /values` */
  label?: string
}

/** What a client that reads nothing is given before it is let go, unless the caller says: no stream that is read stands still for that long */
export const STALLED_AFTER_MS = 120_000

// Characters a status message may not hold (h3's `sanitizeStatusMessage`)
const DISALLOWED_STATUS_CHARS = /[^\t\u0020-\u007E\u0080-\u00FF]/g

// What describes the backend and is the backend's to own, not this origin's: a cookie would land scoped to the
// app's origin instead of the backend's (a session boundary not to move by accident), `alt-svc` would advertise
// HTTP/3 on the app's behalf, and there is no reason to tell clients which server stack sits behind the proxy.
// `content-encoding` and `content-length` are of the body as the backend sent it, which `fetch` has decoded.
const NOT_RELAYED = new Set(['set-cookie', 'alt-svc', 'server', 'content-encoding', 'content-length'])

/**
 * Relays the answer of the backend to the client, as it arrives and no faster than the client reads it.
 *
 * The request to the backend is aborted when the client's connection closes before the answer is complete, before
 * the headers or during the body: that is no fault of the server and nothing is logged. A backend that cannot be
 * reached throws a 502 (nothing has been sent yet, the caller answers a problem). A backend whose answer breaks off
 * during the body ends the client's connection without the end of the body, so that the transfer visibly broke and
 * a truncated body never reads as a complete one, and is logged.
 *
 * @param event The request
 * @param target The URL to fetch from the backend
 * @param options What to ask the backend, and how to name the request in the log
 * @returns The response of the event: h3 takes it as the answer being done, whatever way it ended
 */
export async function streamProxy(event: H3Event, target: string, options: StreamProxyOptions = {}): Promise<unknown> {
  const res = event.node.res
  const controller = new AbortController()
  let clientGone = false
  let bodyError: unknown
  // 'close' comes once, when the response is done or the connection is gone; only the second is a client that left.
  // A response that `pipeline` destroys after the backend's body failed closes as well, and that is not a client.
  function onClose(): void {
    if (!res.writableFinished && bodyError === undefined) {
      clientGone = true
      controller.abort()
    }
  }
  res.once('close', onClose)
  try {
    let response: Response
    try {
      response = await (options.fetch ?? globalThis.fetch)(target, {
        headers: options.headers,
        ...options.fetchOptions,
        signal: controller.signal,
      })
    }
    catch (error) {
      if (clientGone)
        return res
      throw createError({ status: 502, statusMessage: 'Bad Gateway', cause: error })
    }
    if (clientGone) {
      await response.body?.cancel().catch(() => {})
      return res
    }
    res.statusCode = response.status
    res.statusMessage = response.statusText.replace(DISALLOWED_STATUS_CHARS, '')
    for (const [name, value] of response.headers) {
      if (!NOT_RELAYED.has(name))
        res.setHeader(name, value)
    }
    if (!response.body) {
      res.end()
      return res
    }
    const body = Readable.fromWeb(response.body as unknown as WebReadableStream)
    body.once('error', (error) => {
      bodyError ??= error
    })
    const stalledAfter = options.stalledAfterMs ?? STALLED_AFTER_MS
    let stalledSince: number | undefined
    let bytesBefore = -1
    // a response the socket does not take (`writableNeedDrain`) and that has not moved since the last look
    const watchdog = setInterval(() => {
      const bytes = res.socket?.bytesWritten ?? 0
      if (res.writableNeedDrain && bytes === bytesBefore) {
        stalledSince ??= Date.now()
        if (Date.now() - stalledSince >= stalledAfter) {
          clientGone = true
          controller.abort()
          res.destroy()
        }
      }
      else {
        stalledSince = undefined
      }
      bytesBefore = bytes
    }, Math.max(10, Math.min(5000, stalledAfter / 4)))
    try {
      await pipeline(body, res)
    }
    catch (error) {
      if (!clientGone) {
        // The status line is out, so the failure cannot be reported as an error: the socket is destroyed, which
        // leaves the transfer broken for the client, where an end of the body would leave a truncated 200 that
        // reads as complete (or, for a chunked body, hangs until the client times out).
        console.error(`${options.label ?? `Request to ${target}`}: the backend's answer broke off:`, error)
        res.destroy()
      }
    }
    finally {
      clearInterval(watchdog)
    }
    return res
  }
  finally {
    res.off('close', onClose)
  }
}
