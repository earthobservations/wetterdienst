import type { H3Event } from 'h3'
import { Readable } from 'node:stream'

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
   * How long the socket of the client may take nothing of the answer before the client is given up, in milliseconds. With the body
   * piped with backpressure, a client that asked and does not read holds the request to the backend open (a place of its 20, and of the
   * client's cap on requests in flight) where the buffering `sendProxy` freed it by taking the whole body into memory.
   *
   * The socket takes what it is handed in steps: Node hands it the next chunk when the kernel has accepted the one before, which is
   * up to about 1.8 MB on Linux (590 KB on macOS). A client that reads slower than that per `stalledAfterMs` looks like one that
   * reads nothing: at the default, about 6 KB/s.
   */
  stalledAfterMs?: number
  /** Names the request in the server log when the answer breaks off, e.g. `Request 1f2e to the backend for /values` */
  label?: string
  /** Whether a backend that cannot be reached, or breaks off before its answer, is logged here (with its cause): false for a caller that logs the 502 it answers itself */
  logFailure?: boolean
}

/** What a client whose socket takes nothing is given before it is let go, unless the caller says: five minutes, which is also what undici gives a body */
export const STALLED_AFTER_MS = 300_000

// Characters a status message may not hold (h3's `sanitizeStatusMessage`)
const DISALLOWED_STATUS_CHARS = /[^\t\u0020-\u007E\u0080-\u00FF]/g

// What describes the backend and is the backend's to own, not this origin's: a cookie would land scoped to the
// app's origin instead of the backend's (a session boundary not to move by accident), `alt-svc` would advertise
// HTTP/3 on the app's behalf, and there is no reason to tell clients which server stack sits behind the proxy.
// `content-encoding` and `content-length` are of the body as the backend sent it, which `fetch` has decoded.
const NOT_RELAYED = new Set(['set-cookie', 'alt-svc', 'server', 'content-encoding', 'content-length'])

/** The body as a stream that is read as the client takes it, and gives the request to the backend up when it is destroyed */
function readable(reader: ReadableStreamDefaultReader<Uint8Array>, first: Uint8Array): Readable {
  return Readable.from((async function* () {
    try {
      yield first
      for (let part = await reader.read(); !part.done; part = await reader.read())
        yield part.value
    }
    finally {
      await reader.cancel().catch(() => {})
    }
  })(), { objectMode: false })
}

/**
 * Relays the answer of the backend to the client, as it arrives and no faster than the client reads it.
 *
 * The request to the backend is aborted when the client's connection closes before the answer is complete, before
 * the headers or during the body: that is no fault of the server and nothing is logged. A backend that cannot be
 * reached, or whose answer breaks off before the first byte of it has been sent to the client, throws a 502 (the
 * `/api` handler answers it as a problem, h3 answers it for the others). A backend whose answer breaks off after that ends the client's connection without
 * the end of the body, so that the transfer visibly broke and a truncated body never reads as a complete one, and
 * is logged.
 *
 * @param event The request
 * @param target The URL to fetch from the backend
 * @param options What to ask the backend, and how to name the request in the log
 * @returns The response of the event: h3 takes it as the answer being done, whatever way it ended
 */
export async function streamProxy(event: H3Event, target: string, options: StreamProxyOptions = {}): Promise<unknown> {
  const res = event.node.res
  // a client that left before this ran (an upload it did not finish): there is nobody to ask the backend for
  if (res.destroyed || res.closed || res.writableEnded)
    return res
  const controller = new AbortController()
  let clientGone = false
  let bodyError: unknown
  // 'close' comes once, when the response is done or the connection is gone; only the second is a client that left.
  // A response that is destroyed after the backend's body failed closes as well, and that is not a client.
  function onClose(): void {
    if (!res.writableFinished && bodyError === undefined) {
      clientGone = true
      controller.abort()
    }
  }
  res.once('close', onClose)
  const relayed: string[] = []
  try {
    let response: Response
    // nothing is set on the response until the first part of the body is in hand: a backend that fails before it is answered as
    // one that cannot be reached, with nothing of the answer that did not come
    const unreachable = (error: unknown): never => {
      if (options.logFailure !== false)
        console.error(`${options.label ?? `Request to ${target}`}: the backend could not be reached, or broke off before its answer:`, error)
      throw createError({ status: 502, statusMessage: 'Bad Gateway', cause: error })
    }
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
      return unreachable(error)
    }
    const reader = response.body?.getReader()
    let first: ReadableStreamReadResult<Uint8Array> | undefined
    if (reader) {
      try {
        first = await reader.read()
      }
      catch (error) {
        if (clientGone)
          return res
        return unreachable(error)
      }
    }
    if (clientGone) {
      await reader?.cancel().catch(() => {})
      return res
    }
    res.statusCode = response.status
    res.statusMessage = response.statusText.replace(DISALLOWED_STATUS_CHARS, '')
    for (const [name, value] of response.headers) {
      if (!NOT_RELAYED.has(name)) {
        res.setHeader(name, value)
        relayed.push(name)
      }
    }
    if (!reader || !first || first.done) {
      res.end()
      return res
    }
    const body = readable(reader, first.value)
    const stalledAfter = options.stalledAfterMs ?? STALLED_AFTER_MS
    let stalledSince: number | undefined
    let bytesBefore = -1
    // the socket takes nothing of what it was handed (`writableNeedDrain`, or the end of the body it has not finished with) and has not moved since the last look
    const watchdog = setInterval(() => {
      const bytes = res.socket?.bytesWritten ?? 0
      if ((res.writableNeedDrain || (res.writableEnded && !res.writableFinished)) && bytes === bytesBefore) {
        stalledSince ??= Date.now()
        if (Date.now() - stalledSince >= stalledAfter) {
          console.warn(`${options.label ?? `Request to ${target}`}: the client took nothing of the answer for ${Math.round(stalledAfter / 1000)} seconds and was let go.`)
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
    // `pipe`, not `pipeline`: when the body fails, `pipeline` destroys the response before this can answer a 502 in its place,
    // and a response that is no socket (a request the server makes to itself) is destroyed without a word to it. `pipe` waits for
    // the socket as `pipeline` does, and leaves the response alone. It is done when the response is, when the connection is gone,
    // or when the body fails.
    const done = new Promise<void>((resolve, reject) => {
      body.once('error', (error) => {
        bodyError ??= error
        reject(error)
      })
      res.once('finish', resolve)
      res.once('close', () => {
        body.destroy()
        resolve()
      })
      // a write that fails shows as 'close' as well; this only keeps `pipe` from rethrowing it
      res.once('error', () => resolve())
    })
    body.pipe(res)
    try {
      await done
    }
    catch (error) {
      if (!clientGone) {
        if (!res.headersSent) {
          // Nothing has reached the client yet (the first part is being written, or the response is no socket, as for a request the
          // server makes to itself, which never says it has sent anything, and whose first chunk stays in its body): it is answered
          // as a backend that could not be reached is, not with the headers of the answer that did not come
          for (const name of relayed)
            res.removeHeader(name)
          res.statusMessage = ''
          body.destroy()
          return unreachable(error)
        }
        // The status line is out, so the failure cannot be reported as an error: the socket is destroyed, which
        // leaves the transfer broken for the client, where an end of the body would leave a truncated 200 that
        // reads as complete (or, for a chunked body, hangs until the client times out).
        console.error(`${options.label ?? `Request to ${target}`}: the backend's answer broke off:`, error)
        body.destroy()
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
