import type { IncomingMessage, Server, ServerResponse } from 'node:http'
import type { AddressInfo } from 'node:net'
import { Buffer } from 'node:buffer'
import { createServer, request as httpRequest } from 'node:http'
import { createRequire } from 'node:module'
import { afterAll, beforeAll, describe, expect, it, vi } from 'vitest'

// The `/mcp` proxy (`server/utils/mcpProxy.ts`) run for real against a backend of this test, which answers with
// what it was sent. The client's credentials are none of the backend's business (GH-3095), and the headers
// the transport itself uses have to get through.
const nuxtRequire = createRequire(createRequire(import.meta.url).resolve('nuxt/package.json'))
const h3 = nuxtRequire('h3') as typeof import('h3')

const servers: Server[] = []
// the paths the backend was asked for
const asked: string[] = []
const finishFailures: Error[] = []
const config = { apiBase: '' }
let app: string

function backend(request: IncomingMessage, response: ServerResponse): void {
  asked.push(request.url ?? '')
  const chunks: Buffer[] = []
  request.on('data', chunk => chunks.push(chunk))
  request.on('end', () => {
    response.writeHead(200, {
      'content-type': 'application/json',
      'mcp-session-id': 'backend-session',
      'server': 'uvicorn',
      'set-cookie': 'session=1',
      'alt-svc': 'h3=":443"',
    })
    response.end(JSON.stringify({ method: request.method, url: request.url, headers: request.headers, body: Buffer.concat(chunks).toString() }))
  })
}

function listen(server: Server): Promise<string> {
  return new Promise(resolve => server.listen(0, '127.0.0.1', () => resolve(`http://127.0.0.1:${(server.address() as AddressInfo).port}`)))
}

beforeAll(async () => {
  for (const [name, value] of Object.entries({
    defineEventHandler: h3.defineEventHandler,
    getRequestHeader: h3.getRequestHeader,
    readRawBody: h3.readRawBody,
    createError: h3.createError,
    setResponseHeader: h3.setResponseHeader,
    setResponseStatus: h3.setResponseStatus,
    useRuntimeConfig: () => config,
  }))
    vi.stubGlobal(name, value)
  const { mcpProxyHandler } = await import('../../server/utils/mcpProxy')
  const router = h3.createApp()
  // What nitro's graceful shutdown does for every response (`res.on('finish', () => { req.socket._isIdle = true })`),
  // which throws on a request that was destroyed (its socket is null): the failures are kept here
  router.use(h3.defineEventHandler((event) => {
    event.node.res.on('finish', () => {
      try {
        (event.node.req.socket as unknown as { _isIdle: boolean })._isIdle = true
      }
      catch (failure) {
        finishFailures.push(failure as Error)
      }
    })
  }))
  router.use(mcpProxyHandler())
  const proxy = createServer(h3.toNodeListener(router))
  const stub = createServer(backend)
  servers.push(proxy, stub)
  app = await listen(proxy)
  config.apiBase = `${await listen(stub)}/api`
})

afterAll(async () => {
  vi.unstubAllGlobals()
  // a connection that a failing test left open would keep `close` waiting
  for (const server of servers)
    server.closeAllConnections()
  await Promise.all(servers.map(server => new Promise(resolve => server.close(resolve))))
})

async function sent(init: RequestInit & { headers?: Record<string, string> }, path = '/mcp/v1') {
  const response = await fetch(`${app}${path}`, init)
  return { response, ...(await response.json() as { method: string, url: string, headers: Record<string, string>, body: string }) }
}

describe('the /mcp proxy and the client\'s request', () => {
  it('sends on neither the cookie nor the authorization of the client, nor anything else that is not the transport\'s', async () => {
    const { headers } = await sent({
      method: 'POST',
      body: '{}',
      headers: {
        'content-type': 'application/json',
        'cookie': 'session=secret',
        'authorization': 'Bearer secret',
        'proxy-authorization': 'Basic secret',
        'origin': 'https://some-page.example',
        'referer': 'https://some-page.example/x',
        'x-forwarded-for': '203.0.113.9',
        'x-api-key': 'secret',
      },
    })

    for (const name of ['cookie', 'authorization', 'proxy-authorization', 'origin', 'referer', 'x-forwarded-for', 'x-api-key'])
      expect(headers[name], name).toBeUndefined()
  })

  it('sends on what the transport uses: the session, the protocol version, the resumption point, the body\'s type and the request id', async () => {
    const { headers } = await sent({
      method: 'POST',
      body: '{}',
      headers: {
        'content-type': 'application/json',
        'mcp-session-id': 'abc',
        'mcp-protocol-version': '2025-06-18',
        'last-event-id': '7',
        'x-request-id': 'client-id.1',
      },
    })

    expect(headers).toMatchObject({
      'content-type': 'application/json',
      'mcp-session-id': 'abc',
      'mcp-protocol-version': '2025-06-18',
      'last-event-id': '7',
      'x-request-id': 'client-id.1',
    })
  })

  it('sends the method, the path with its query and the body as the client wrote them', async () => {
    const posted = await sent({ method: 'POST', body: '{"jsonrpc":"2.0"}', headers: { 'content-type': 'application/json' } }, '/mcp/v1?x=1')
    expect(posted).toMatchObject({ method: 'POST', url: '/mcp/v1?x=1', body: '{"jsonrpc":"2.0"}' })

    const deleted = await sent({ method: 'DELETE', headers: { 'mcp-session-id': 'abc' } })
    expect(deleted).toMatchObject({ method: 'DELETE', body: '' })

    expect((await sent({ method: 'GET' }, '/mcp')).method).toBe('GET')
  })

  it('gives the transport the Accept pair it needs where the client sends none, and keeps one that asks for the event stream', async () => {
    expect((await sent({ method: 'POST', body: '{}', headers: { accept: '*/*' } })).headers.accept).toBe('application/json, text/event-stream')
    expect((await sent({ method: 'GET', headers: { accept: 'text/event-stream' } })).headers.accept).toBe('text/event-stream')
  })
})

describe('the /mcp proxy and the answer of the backend', () => {
  it('passes on the session, and does not republish what describes the backend', async () => {
    const { response } = await sent({ method: 'POST', body: '{}' })

    expect(response.headers.get('mcp-session-id')).toBe('backend-session')
    expect(response.headers.get('server')).toBeNull()
    expect(response.headers.get('set-cookie')).toBeNull()
    expect(response.headers.get('alt-svc')).toBeNull()
  })
})

// What a client of a body in chunks got: the answer, or the closed connection. For an oversized chunked body the proxy
// answers 413 with `Connection: close` and does not read the rest, which is best effort (#4363): a client that is
// still writing when the socket closes gets EPIPE or ECONNRESET, and may never read the 413. Both are what the contract allows.
type ChunkedOutcome = { status: number, body: string } | { closed: string }

const CLOSED_BY_THE_PROXY = new Set(['EPIPE', 'ECONNRESET'])

// A request of a body in chunks of `chunk` bytes, with no `Content-Length` (so `Transfer-Encoding: chunked`) unless
// `declared` is given. `readNothing` is a client that never reads the answer (it can only learn of the 413 from the
// closed connection); `stopAfter` is one that writes that many bytes, then waits for the answer before it writes more.
// Any other error than a closed connection rejects, and so does a request with no outcome after `HANG_AFTER_MS`, so
// that a proxy that hangs is a named failure and leaves no socket open.
const HANG_AFTER_MS = 2000

function chunkedRequest(
  total: number,
  chunk: number,
  headers: Record<string, string> = {},
  { readNothing = false, stopAfter = Infinity }: { readNothing?: boolean, stopAfter?: number } = {},
): Promise<ChunkedOutcome> {
  return new Promise((resolve, reject) => {
    const { port } = new URL(app)
    const state: { finished: boolean, answered: boolean, hung?: ReturnType<typeof setTimeout> } = { finished: false, answered: false }
    const finish = (outcome: ChunkedOutcome): void => {
      if (state.finished)
        return
      state.finished = true
      clearTimeout(state.hung)
      resolve(outcome)
    }
    const request = httpRequest({ host: '127.0.0.1', port, path: '/mcp/v1', method: 'POST', headers: { 'content-type': 'application/json', ...headers } }, (response) => {
      state.answered = true
      let text = ''
      response.on('data', (part) => {
        text += part
      })
      response.on('end', () => {
        finish({ status: response.statusCode ?? 0, body: text })
        // a client that stopped writing does not wait for the proxy to close
        request.destroy()
      })
      response.on('error', error => finish({ closed: (error as NodeJS.ErrnoException).code ?? error.message }))
      response.on('aborted', () => finish({ closed: 'aborted' }))
    })
    state.hung = setTimeout(() => {
      if (state.finished)
        return
      state.finished = true
      request.destroy()
      reject(new Error(`chunkedRequest: no outcome after ${HANG_AFTER_MS} ms, the proxy neither answered nor closed the connection`))
    }, HANG_AFTER_MS)
    if (readNothing)
      request.on('socket', socket => socket.pause())
    request.on('error', (error: NodeJS.ErrnoException) => {
      if (state.finished)
        return
      // a 413 that is being read comes to its end first
      if (state.answered && CLOSED_BY_THE_PROXY.has(error.code ?? ''))
        return
      if (CLOSED_BY_THE_PROXY.has(error.code ?? ''))
        return finish({ closed: error.code as string })
      state.finished = true
      clearTimeout(state.hung)
      reject(error)
    })
    let written = 0
    const write = (): void => {
      while (written < total && written < stopAfter && !state.finished) {
        const size = Math.min(chunk, total - written, stopAfter - written)
        written += size
        if (!request.write(Buffer.alloc(size, 0x61)))
          return void request.once('drain', write)
      }
      if (!state.finished && written >= total)
        request.end()
    }
    write()
  })
}

// That the backend was not asked. A request that the proxy forwarded and did not await would reach the stub after the
// answer, so this waits a moment first; a fixed wait only narrows that window, it proves nothing.
async function expectBackendNotAsked(): Promise<void> {
  await new Promise(resolve => setTimeout(resolve, 50))
  expect(asked).toEqual([])
}

// An outcome that is the 413 problem of the proxy, which is what the client reads when it reads anything
function expectPayloadTooLarge(outcome: ChunkedOutcome): void {
  if ('closed' in outcome)
    return
  expect(outcome.status).toBe(413)
  expect(JSON.parse(outcome.body)).toMatchObject({ type: 'urn:wetterdienst:problem:payload-too-large', status: 413 })
}

describe('the /mcp proxy and the size of the body', () => {
  const limit = 4 * 1024 * 1024

  it('answers a declared body over the limit a 413 problem with the request id, without reading it or asking the backend', async () => {
    asked.length = 0
    // the body is never sent: the header alone is refused (a client that sent it would wait for nothing)
    const { status, body } = await rawRequest('/mcp/v1', 'POST', { 'content-type': 'application/json', 'content-length': String(limit + 1), 'x-request-id': 'big.1' })

    expect(status).toBe(413)
    expect(JSON.parse(body)).toMatchObject({ type: 'urn:wetterdienst:problem:payload-too-large', status: 413, request_id: 'big.1' })
    expect(asked).toEqual([])
  })

  it('answers a chunked body that passes the limit a 413, or closes the connection, and does not ask the backend', async () => {
    asked.length = 0
    const outcome = await chunkedRequest(limit + 64 * 1024, 64 * 1024)

    expectPayloadTooLarge(outcome)
    await expectBackendNotAsked()
  })

  it('closes the connection of a client that writes on and never reads, which is no failure of the proxy', async () => {
    asked.length = 0
    // far more than the limit, so that the client is still writing when the proxy closes, and it reads no 413
    const outcome = await chunkedRequest(limit * 8, 1024 * 1024, {}, { readNothing: true })

    // It shows that the proxy does not read the whole body before it closes; it does not bound how much it reads
    // (a limit of 16 MiB would pass), which the test of the client that stops one byte over the limit does.
    expect(outcome).toEqual({ closed: expect.stringMatching(/^(EPIPE|ECONNRESET)$/) })
    await expectBackendNotAsked()
  })

  it('answers a client that stops writing after the limit its 413, which it reads', async () => {
    asked.length = 0
    // It writes one byte more than the limit and waits for the answer. That byte is what the proxy refuses, so the
    // limit is pinned exactly: with a larger limit the proxy waits for more and the client gets no answer (the request
    // is destroyed after `HANG_AFTER_MS`). Writing a whole chunk over the limit would leave part of it unflushed when
    // the proxy closes, and that is written to a closed socket now and then (EPIPE).
    const outcome = await chunkedRequest(limit * 8, 64 * 1024, { 'x-request-id': 'chunked.1' }, { stopAfter: limit + 1 })

    expect(outcome).toMatchObject({ status: 413 })
    expect(JSON.parse((outcome as { body: string }).body)).toMatchObject({ type: 'urn:wetterdienst:problem:payload-too-large', status: 413, request_id: 'chunked.1' })
    await expectBackendNotAsked()
  })

  it('leaves the socket of an oversized chunked body in place, so that what runs when the response finishes does not throw', async () => {
    finishFailures.length = 0
    for (let i = 0; i < 5; i++)
      await chunkedRequest(limit + 64 * 1024, 64 * 1024).catch(() => undefined)
    // the `finish` events come after the answers
    await new Promise(resolve => setTimeout(resolve, 100))

    expect(finishFailures.map(failure => failure.message)).toEqual([])
  })

  it('passes a chunked body just under the limit, intact', async () => {
    const { status, body } = await chunkedRequest(limit - 1, 100_000) as { status: number, body: string }

    expect(status).toBe(200)
    expect(JSON.parse(body).body).toHaveLength(limit - 1)
  })

  it('passes a chunked body of exactly the limit, and a body that is not there', async () => {
    asked.length = 0
    const { status, body } = await chunkedRequest(limit, 64 * 1024) as { status: number, body: string }
    expect(status).toBe(200)
    expect(JSON.parse(body).body).toHaveLength(limit)

    expect((await sent({ method: 'POST' })).body).toBe('')
  })

  it('passes an initialize with its body intact', async () => {
    const initialize = JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'initialize', params: { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name: 't', version: '1' } } })
    const { response, body, headers } = await sent({ method: 'POST', body: initialize, headers: { 'content-type': 'application/json' } })

    expect(response.status).toBe(200)
    expect(body).toBe(initialize)
    expect(headers['content-length']).toBe(String(initialize.length))
  })
})

// A request with the path as the client wrote it: `fetch` normalises `..` before it sends anything
function rawRequest(path: string, method = 'GET', headers: Record<string, string> = {}, body?: string): Promise<{ status: number, body: string }> {
  return new Promise((resolve, reject) => {
    const { port } = new URL(app)
    const request = httpRequest({ host: '127.0.0.1', port, path, method, headers }, (response) => {
      let text = ''
      response.on('data', (chunk) => {
        text += chunk
      })
      response.on('end', () => resolve({ status: response.statusCode ?? 0, body: text }))
    })
    request.on('error', reject)
    request.end(body)
  })
}

describe('the /mcp proxy and the path of the client', () => {
  it.each([
    '/mcp/../health',
    '/mcp/%2e%2e/health',
    '/mcp/%2E%2E/api/values',
    '/mcp/v1/../../openapi.json',
    '/mcp/./../docs',
    '/mcp/..',
    '/mcp/%2e%2e',
    '/mcp/../mcp2',
  ])('does not leave /mcp for %s, and answers it a 404 problem without asking the backend', async (path) => {
    asked.length = 0
    const { status, body } = await rawRequest(path)

    expect(status).toBe(404)
    expect(JSON.parse(body).type).toBe('urn:wetterdienst:problem:not-found')
    expect(asked).toEqual([])
  })

  it('answers a POST outside /mcp the same, whatever its body', async () => {
    asked.length = 0
    const { status } = await rawRequest('/mcp/../health', 'POST', { 'content-type': 'application/json' }, '{}')

    expect(status).toBe(404)
    expect(asked).toEqual([])
  })

  it('keeps a path that stays under /mcp, however it gets there', async () => {
    asked.length = 0
    const { status, body } = await rawRequest('/mcp/v2/../v1?x=1')

    expect(status).toBe(200)
    expect(JSON.parse(body).url).toBe('/mcp/v1?x=1')
  })

  it.each([
    ['/mcp', '/mcp'],
    ['/mcp/', '/mcp/'],
    ['/mcp/v1/', '/mcp/v1/'],
    ['/mcp/v1/./', '/mcp/v1/'],
    ['/mcp?x=1', '/mcp?x=1'],
  ])('sends %s on as %s', async (path, expected) => {
    const { status, body } = await rawRequest(path)

    expect(status).toBe(200)
    expect(JSON.parse(body).url).toBe(expected)
  })

  it('takes an encoded slash as a character of a segment, not as one that could leave /mcp', async () => {
    const { status, body } = await rawRequest('/mcp/..%2fhealth')

    expect(status).toBe(200)
    expect(JSON.parse(body).url).toMatch(/^\/mcp\/\.\.%2fhealth/i)
  })
})
