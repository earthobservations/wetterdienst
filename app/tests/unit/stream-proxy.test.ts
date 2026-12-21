import type { IncomingMessage, Server, ServerResponse } from 'node:http'
import type { AddressInfo, Socket } from 'node:net'
import { Buffer } from 'node:buffer'
import { createServer, request as httpRequest } from 'node:http'
import { createRequire } from 'node:module'
import { connect } from 'node:net'
import process from 'node:process'
import { setTimeout as sleep } from 'node:timers/promises'
import { gzipSync } from 'node:zlib'
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'

// `streamProxy` (GH-4900) run for real, behind the `/api` catch-all and the `/mcp` handler, against a backend of this
// test that serves what the real one does: a large `values` answer, a problem, a stream that stays open. What
// the clients see is read off real sockets: a client that never reads is a raw socket that sends the request and
// then says nothing.
const nuxtRequire = createRequire(createRequire(import.meta.url).resolve('nuxt/package.json'))
const h3 = nuxtRequire('h3') as typeof import('h3')

const servers: Server[] = []
const sockets = new Set<Socket>()
const config = { apiBase: '' }
let app: string
let backendOrigin: string

// what the backend saw of the requests of a test
const seen = {
  /** bytes the backend handed to its socket, per path */
  written: new Map<string, number>(),
  /** the paths whose request was cut before the backend was done: the connection closed under it */
  aborted: new Set<string>(),
  /** the paths the backend answered completely */
  finished: new Set<string>(),
  /** the paths the backend was asked for */
  asked: new Set<string>(),
}

const CHUNK = Buffer.alloc(64 * 1024, 'a')
const MEGABYTE = 1024 * 1024

function listen(server: Server): Promise<string> {
  server.on('connection', (socket) => {
    sockets.add(socket)
    socket.on('close', () => sockets.delete(socket))
  })
  return new Promise(resolve => server.listen(0, '127.0.0.1', () => resolve(`http://127.0.0.1:${(server.address() as AddressInfo).port}`)))
}

// the backend notes whether it was left alone to finish, or the connection closed under it
function watch(path: string, response: ServerResponse): void {
  seen.asked.add(path)
  response.on('finish', () => seen.finished.add(path))
  response.on('close', () => {
    if (!response.writableFinished)
      seen.aborted.add(path)
  })
}

// `size` megabytes, written the way a well-behaved server does: as the socket takes them (it waits for 'drain')
function bigBody(path: string, size: number, response: ServerResponse): void {
  response.writeHead(200, { 'content-type': 'text/csv' })
  let left = size * MEGABYTE
  function write(): void {
    while (left > 0 && !response.destroyed) {
      left -= CHUNK.length
      seen.written.set(path, (seen.written.get(path) ?? 0) + CHUNK.length)
      if (!response.write(CHUNK))
        return void response.once('drain', write)
    }
    if (!response.destroyed)
      response.end()
  }
  write()
}

function backend(request: IncomingMessage, response: ServerResponse): void {
  const path = (request.url ?? '').split('?')[0]!
  watch(path, response)
  const route = path.replace(/^\/api/, '')
  if (route === '/big') {
    bigBody(path, 256, response)
  }
  else if (route === '/data') {
    response.writeHead(200, {
      'content-type': 'application/json',
      'content-disposition': 'attachment; filename="values.json"',
      'cache-control': 'public, max-age=60',
      'etag': '"abc"',
      'x-request-id': String(request.headers['x-request-id']),
      'x-wetterdienst-license': 'CC-BY-4.0',
      'x-wetterdienst-attribution': 'DWD',
      'x-ratelimit-limit': '5',
      'retry-after': '3',
      'server': 'uvicorn',
      'set-cookie': 'session=1',
      'alt-svc': 'h3=":443"',
    })
    response.end('{"values":[1,2,3]}')
  }
  else if (route === '/gzip') {
    const body = gzipSync('x'.repeat(10_000))
    response.writeHead(200, { 'content-type': 'text/plain', 'content-encoding': 'gzip', 'content-length': body.length })
    response.end(body)
  }
  else if (route === '/empty') {
    response.writeHead(204)
    response.end()
  }
  else if (route === '/problem') {
    response.writeHead(422, { 'content-type': 'application/problem+json' })
    response.end('{"type":"urn:wetterdienst:problem:validation","status":422}')
  }
  else if (route === '/ndjson') {
    // a line every 40 ms: a stream is relayed as it arrives
    response.writeHead(200, { 'content-type': 'application/x-ndjson' })
    let n = 0
    const timer = setInterval(() => {
      response.write(`{"n":${n}}\n`)
      if (++n === 5) {
        clearInterval(timer)
        response.end()
      }
    }, 40)
    response.on('close', () => clearInterval(timer))
  }
  else if (route === '/slow-headers') {
    // never answers: it waits for the client to leave
  }
  else if (route === '/long') {
    // some bytes, then more for as long as the client stays
    response.writeHead(200, { 'content-type': 'text/csv' })
    response.write('first,piece\n')
    const timer = setInterval(() => response.write('more\n'), 25)
    response.on('close', () => clearInterval(timer))
  }
  else if (route === '/quiet') {
    // a piece, a silence of several allowances, the rest: a stream that waits for something to say
    response.writeHead(200, { 'content-type': 'text/event-stream' })
    response.write('first;')
    setTimeout(() => response.end('second'), 1200)
  }
  else if (route === '/headers-only') {
    // the headers, and then nothing for as long as the client stays: what an idle stream of /mcp is
    response.writeHead(200, { 'content-type': 'text/event-stream' })
    response.flushHeaders()
  }
  else if (route === '/dies-early') {
    // the headers of a good answer, then nothing: the connection is cut before the first byte of the body
    response.writeHead(200, { 'content-type': 'text/csv', 'etag': '"gone"', 'x-wetterdienst-license': 'CC-BY-4.0' })
    response.flushHeaders()
    setTimeout(() => request.socket.destroy(), 50)
  }
  else if (route === '/broken') {
    // the backend dies in the middle of its answer: the connection is cut with the body not done
    response.writeHead(200, { 'content-type': 'text/csv' })
    response.write('first,piece\n')
    setTimeout(() => request.socket.destroy(), 50)
  }
  else if (path === '/mcp/v1') {
    response.writeHead(200, { 'content-type': 'text/event-stream', 'cache-control': 'no-cache' })
    let n = 0
    // events that come as the server has them, and then the stream stays open until the client leaves
    const timer = setInterval(() => response.write(`event: message\ndata: ${n++}\n\n`), 60)
    response.on('close', () => clearInterval(timer))
  }
  else {
    response.writeHead(404)
    response.end()
  }
}

const unhandled: unknown[] = []
const onUnhandled = (reason: unknown): void => void unhandled.push(reason)

beforeAll(async () => {
  for (const [name, value] of Object.entries({
    createError: h3.createError,
    defineEventHandler: h3.defineEventHandler,
    getQuery: h3.getQuery,
    getRequestHeader: h3.getRequestHeader,
    setResponseHeader: h3.setResponseHeader,
    setResponseStatus: h3.setResponseStatus,
    useRuntimeConfig: () => config,
  }))
    vi.stubGlobal(name, value)
  const { default: apiHandler } = await import('../../server/api/[...].get')
  const { mcpProxyHandler } = await import('../../server/utils/mcpProxy')
  const router = h3.createApp()
  // as Nitro routes them: the path is left whole for the handler
  const mcp = mcpProxyHandler()
  router.use(h3.defineEventHandler(event => event.path.startsWith('/mcp') ? mcp(event) : apiHandler(event)))
  const proxy = createServer(h3.toNodeListener(router))
  const stub = createServer(backend)
  servers.push(proxy, stub)
  app = await listen(proxy)
  backendOrigin = await listen(stub)
  config.apiBase = `${backendOrigin}/api`
  process.on('unhandledRejection', onUnhandled)
})

beforeEach(() => {
  seen.written.clear()
  seen.aborted.clear()
  seen.finished.clear()
  seen.asked.clear()
  unhandled.length = 0
  vi.spyOn(console, 'error').mockImplementation(() => {})
  vi.spyOn(console, 'warn').mockImplementation(() => {})
})

afterEach(() => {
  vi.restoreAllMocks()
})

afterAll(async () => {
  process.off('unhandledRejection', onUnhandled)
  vi.unstubAllGlobals()
  for (const socket of sockets)
    socket.destroy()
  await Promise.all(servers.map(server => new Promise(resolve => server.close(resolve))))
})

// Waits until `condition` holds, for at most `ms`; the check of a test, which names what it waited for
async function until(condition: () => boolean, ms = 3000): Promise<void> {
  const end = Date.now() + ms
  while (!condition() && Date.now() < end)
    await sleep(10)
}

// a client that sends its request and never reads the answer
function silentClient(path: string): Promise<Socket> {
  return new Promise((resolve) => {
    const { port } = new URL(app)
    const socket = connect(Number(port), '127.0.0.1', () => {
      socket.pause()
      socket.write(`GET ${path} HTTP/1.1\r\nHost: localhost\r\n\r\n`)
      resolve(socket)
    })
    socket.on('error', () => {})
  })
}

describe('a client that asks and does not read (GH-4900)', () => {
  it('holds the backend at the socket buffers: the server keeps no more of the answer than it can hand over', async () => {
    const client = await silentClient('/api/big')
    // the backend writes as the proxy takes the answer: with a client that reads nothing, it must stop
    await until(() => (seen.written.get('/api/big') ?? 0) > 0)
    await sleep(1500)
    const first = seen.written.get('/api/big') ?? 0
    await sleep(1000)
    const second = seen.written.get('/api/big') ?? 0

    // the answer is 256 MB: the old relay took all of it in a few hundred ms, whatever the client did
    expect(second).toBeLessThan(64 * MEGABYTE)
    // and it is stalled, not slowly creeping on
    expect(second - first).toBeLessThan(MEGABYTE)
    expect(seen.finished.has('/api/big')).toBe(false)
    client.destroy()
  })

  it('aborts the request to the backend when that client goes away, and logs nothing of it', async () => {
    const client = await silentClient('/api/big')
    await until(() => (seen.written.get('/api/big') ?? 0) > 0)
    await sleep(200)
    client.destroy()
    await until(() => seen.aborted.has('/api/big'))

    expect(seen.aborted.has('/api/big')).toBe(true)
    expect(console.error).not.toHaveBeenCalled()
    await sleep(100)
    expect(unhandled).toEqual([])
  })
})

describe('a client that stays and reads nothing', () => {
  async function proxyWith(path: string, stalledAfterMs: number) {
    const { streamProxy } = await import('../../server/utils/streamProxy')
    const router = h3.createApp()
    router.use(h3.defineEventHandler(event => streamProxy(event, `${backendOrigin}${path}`, { stalledAfterMs })))
    const server = createServer(h3.toNodeListener(router))
    servers.push(server)
    return listen(server)
  }

  it('is given up after the time it is allowed, so that it does not hold the request to the backend for ever, and the log says so', async () => {
    const base = await proxyWith('/api/big', 400)
    const client = await new Promise<Socket>((resolve) => {
      const socket = connect(Number(new URL(base).port), '127.0.0.1', () => {
        socket.pause()
        socket.write('GET / HTTP/1.1\r\nHost: localhost\r\n\r\n')
        resolve(socket)
      })
      socket.on('error', () => {})
    })
    await until(() => seen.aborted.has('/api/big'), 6000)

    expect(seen.aborted.has('/api/big')).toBe(true)
    expect(console.error).not.toHaveBeenCalled()
    expect(vi.mocked(console.warn)).toHaveBeenCalledTimes(1)
    expect(String(vi.mocked(console.warn).mock.calls[0]![0])).toContain('let go')
    client.destroy()
  })

  it('does not give up a stream that is quiet: nothing to hand over is not a client that takes nothing', async () => {
    // the backend is silent for four times the allowance, and the client is waiting for it
    const base = await proxyWith('/api/quiet', 300)

    expect(await (await fetch(base)).text()).toBe('first;second')
    expect(vi.mocked(console.warn)).not.toHaveBeenCalled()
  })

  it('gives up a client that takes nothing of the end of the answer as well: the body is handed over and the socket has not taken it', async () => {
    const { streamProxy } = await import('../../server/utils/streamProxy')
    const router = h3.createApp()
    router.use(h3.defineEventHandler((event) => {
      // After its last write the response is `writableEnded` and no longer `writableNeedDrain`, whatever the kernel has taken of it:
      // the state is made here, as the sizes that bring a real socket there depend on its buffers
      const res = event.node.res
      let wrote = false
      const write = res.write.bind(res) as (...args: unknown[]) => boolean
      res.write = ((...args: unknown[]) => {
        wrote = true
        return write(...args)
      }) as typeof res.write
      Object.defineProperty(res, 'writableEnded', { get: () => wrote })
      Object.defineProperty(res, 'writableNeedDrain', { get: () => false })
      return streamProxy(event, `${backendOrigin}/api/big`, { stalledAfterMs: 400 })
    }))
    const server = createServer(h3.toNodeListener(router))
    servers.push(server)
    const base = await listen(server)
    const client = await new Promise<Socket>((resolve) => {
      const socket = connect(Number(new URL(base).port), '127.0.0.1', () => {
        socket.pause()
        socket.write('GET / HTTP/1.1\r\nHost: localhost\r\n\r\n')
        resolve(socket)
      })
      socket.on('error', () => {})
    })
    await until(() => seen.aborted.has('/api/big'), 6000)

    expect(seen.aborted.has('/api/big')).toBe(true)
    expect(vi.mocked(console.warn)).toHaveBeenCalledTimes(1)
    client.destroy()
  })
})

describe('a client that was gone before the proxy ran', () => {
  it('is not answered, and the backend is not asked: a half-sent upload to /mcp is no request of the backend\'s', async () => {
    const { port } = new URL(app)
    const client = await new Promise<Socket>((resolve) => {
      const socket = connect(Number(port), '127.0.0.1', () => {
        socket.write('POST /mcp/v1 HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\nContent-Length: 1000\r\n\r\n{"jsonrpc')
        resolve(socket)
      })
      socket.on('error', () => {})
    })
    await sleep(100)
    client.destroy()
    await sleep(300)

    expect(seen.asked.has('/mcp/v1')).toBe(false)
    expect(console.error).not.toHaveBeenCalled()
    expect(unhandled).toEqual([])
  })
})

describe('a backend that breaks off before the first byte of its answer', () => {
  it('is answered as a backend that cannot be reached is: a 502 problem, without the headers of the answer that did not come', async () => {
    const response = await fetch(`${app}/api/dies-early`, { headers: { 'x-request-id': 'early-1' } })

    expect(response.status).toBe(502)
    // not the backend's 'OK', which the response had been given
    expect(response.statusText).toBe('Bad Gateway')
    expect(response.headers.get('content-type')).toBe('application/problem+json')
    expect(response.headers.get('etag')).toBeNull()
    expect(response.headers.get('x-wetterdienst-license')).toBeNull()
    expect(await response.json()).toMatchObject({ type: 'urn:wetterdienst:problem:backend-unreachable', status: 502, request_id: 'early-1' })
    // the /api handler logs its failure itself, and the proxy does not log it a second time
    expect(vi.mocked(console.error)).toHaveBeenCalledTimes(1)
  })

  it('is logged by the proxy where the caller does not log it itself: the /mcp proxy with the backend gone', async () => {
    const closed = createServer()
    const gone = await listen(closed)
    await new Promise(resolve => closed.close(resolve))
    const before = config.apiBase
    config.apiBase = `${gone}/api`
    try {
      const response = await fetch(`${app}/mcp/v1`, { method: 'POST', headers: { 'content-type': 'application/json' }, body: '{}' })

      expect(response.status).toBe(502)
      expect(vi.mocked(console.error)).toHaveBeenCalledTimes(1)
      expect(String(vi.mocked(console.error).mock.calls[0]![0])).toContain('/mcp/v1')
    }
    finally {
      config.apiBase = before
    }
  })
})

describe('a request the server makes to itself', () => {
  it('is answered, or fails, where the backend breaks off: a response that is no socket is never left waiting', async () => {
    // Nitro's own `$fetch` of a relative URL runs the handler on a mock of the response, whose `destroy` takes the listeners away
    const mock = createRequire(nuxtRequire.resolve('h3'))('node-mock-http') as { callNodeRequestHandler: (handler: unknown, options: { url: string }) => Promise<{ status: number }> }
    const router = h3.createApp()
    const { default: apiHandler } = await import('../../server/api/[...].get')
    router.use(apiHandler)
    const handler = h3.toNodeListener(router)
    const asked = (path: string) => Promise.race([
      mock.callNodeRequestHandler(handler, { url: path }).then((answer: { status: number }) => answer.status, () => 'rejected'),
      sleep(2000).then(() => 'hung'),
    ])

    // a good answer, then the break after the first chunk, and the break before it
    expect(await asked('/api/data')).toBe(200)
    expect(await asked('/api/broken')).not.toBe('hung')
    expect(await asked('/api/dies-early')).toBe(502)
  })
})

describe('a client that leaves', () => {
  it('while the first part of the answer is awaited: the backend is told, quietly (the stream of /mcp that has nothing to say yet)', async () => {
    const controller = new AbortController()
    const asked = fetch(`${app}/api/headers-only`, { signal: controller.signal }).catch(() => null)
    await until(() => seen.asked.has('/api/headers-only'))
    await sleep(100)
    controller.abort()
    await asked
    await until(() => seen.aborted.has('/api/headers-only'))

    expect(seen.aborted.has('/api/headers-only')).toBe(true)
    await sleep(100)
    expect(console.error).not.toHaveBeenCalled()
    expect(unhandled).toEqual([])
  })

  it('before the headers: the backend is told, and the server has no fault to log', async () => {
    const client = await silentClient('/api/slow-headers')
    await sleep(150)
    client.destroy()
    await until(() => seen.aborted.has('/api/slow-headers'))

    expect(seen.aborted.has('/api/slow-headers')).toBe(true)
    await sleep(100)
    expect(console.error).not.toHaveBeenCalled()
    expect(unhandled).toEqual([])
  })

  it('in the middle of the body: the backend is told, and the server has no fault to log', async () => {
    const controller = new AbortController()
    const response = await fetch(`${app}/api/long`, { signal: controller.signal })
    const reader = response.body!.getReader()
    expect(Buffer.from((await reader.read()).value!).toString()).toContain('first,piece')
    controller.abort()
    await reader.cancel().catch(() => {})
    await until(() => seen.aborted.has('/api/long'))

    expect(seen.aborted.has('/api/long')).toBe(true)
    await sleep(100)
    expect(console.error).not.toHaveBeenCalled()
    expect(unhandled).toEqual([])
  })

  it('from /mcp, which stays open: the backend is told as well', async () => {
    const controller = new AbortController()
    const response = await fetch(`${app}/mcp/v1`, { signal: controller.signal, headers: { accept: 'text/event-stream' } })
    const reader = response.body!.getReader()
    await reader.read()
    controller.abort()
    await reader.cancel().catch(() => {})
    await until(() => seen.aborted.has('/mcp/v1'))

    expect(seen.aborted.has('/mcp/v1')).toBe(true)
    expect(console.error).not.toHaveBeenCalled()
    expect(unhandled).toEqual([])
  })
})

describe('a backend that fails in the middle of its answer', () => {
  it('ends the connection of the client as broken, never as a complete answer, and logs it', async () => {
    const outcome = await new Promise<{ complete: boolean, error: boolean, text: string }>((resolve) => {
      const { port } = new URL(app)
      httpRequest({ host: '127.0.0.1', port, path: '/api/broken', agent: false }, (response) => {
        let text = ''
        let error = false
        response.on('data', chunk => text += chunk)
        response.on('error', () => {
          error = true
        })
        response.on('close', () => resolve({ complete: response.complete, error, text }))
      }).on('error', () => resolve({ complete: false, error: true, text: '' })).end()
    })

    expect(outcome.complete).toBe(false)
    expect(outcome.text).toBe('first,piece\n')
    // the server notes it as its own socket goes, which may be after the client's
    await until(() => vi.mocked(console.error).mock.calls.length > 0)
    const logged = vi.mocked(console.error).mock.calls.map(call => String(call[0]))
    expect(logged).toHaveLength(1)
    expect(logged[0]).toContain('/broken')
    expect(logged[0]).toContain('broke off')
  })
})

describe('what the client is answered', () => {
  it('relays status, the headers of the data and the body, and none that describe the backend', async () => {
    const response = await fetch(`${app}/api/data`, { headers: { 'x-request-id': 'req-1' } })

    expect(response.status).toBe(200)
    expect(await response.text()).toBe('{"values":[1,2,3]}')
    const headers = response.headers
    expect(headers.get('content-type')).toBe('application/json')
    expect(headers.get('content-disposition')).toBe('attachment; filename="values.json"')
    expect(headers.get('cache-control')).toBe('public, max-age=60')
    expect(headers.get('etag')).toBe('"abc"')
    expect(headers.get('x-request-id')).toBe('req-1')
    expect(headers.get('x-wetterdienst-license')).toBe('CC-BY-4.0')
    expect(headers.get('x-wetterdienst-attribution')).toBe('DWD')
    expect(headers.get('x-ratelimit-limit')).toBe('5')
    expect(headers.get('retry-after')).toBe('3')
    for (const name of ['server', 'set-cookie', 'alt-svc'])
      expect(headers.get(name), name).toBeNull()
  })

  it('relays an answer the backend compressed decoded, with neither its encoding nor its length', async () => {
    // `fetch` has decoded the body: the length and the encoding of the backend's bytes are no longer the body's
    const { status, headers, text } = await new Promise<{ status: number, headers: IncomingMessage['headers'], text: string }>((resolve) => {
      const { port } = new URL(app)
      httpRequest({ host: '127.0.0.1', port, path: '/api/gzip', headers: { 'accept-encoding': 'gzip' }, agent: false }, (response) => {
        let text = ''
        response.on('data', chunk => text += chunk)
        response.on('end', () => resolve({ status: response.statusCode!, headers: response.headers, text }))
      }).end()
    })

    expect(status).toBe(200)
    expect(text).toBe('x'.repeat(10_000))
    expect(headers['content-encoding']).toBeUndefined()
    expect(headers['content-length']).toBeUndefined()
    expect(headers['content-type']).toBe('text/plain')
  })

  it('relays the status and the problem of a failed request, and an answer with no body', async () => {
    const problem = await fetch(`${app}/api/problem`)
    expect(problem.status).toBe(422)
    expect(problem.headers.get('content-type')).toBe('application/problem+json')
    expect((await problem.json()).type).toBe('urn:wetterdienst:problem:validation')

    const empty = await fetch(`${app}/api/empty`)
    expect(empty.status).toBe(204)
    expect(await empty.text()).toBe('')
  })

  it('hands on a stream line by line, as the backend writes it', async () => {
    const response = await fetch(`${app}/api/ndjson`)
    const reader = response.body!.getReader()
    const arrivals: number[] = []
    const started = Date.now()
    let text = ''
    for (let part = await reader.read(); !part.done; part = await reader.read()) {
      arrivals.push(Date.now() - started)
      text += Buffer.from(part.value).toString()
    }

    expect(text.trim().split('\n')).toHaveLength(5)
    // the backend writes the five lines over 200 ms: they do not arrive together at the end
    expect(arrivals.length).toBeGreaterThan(2)
    expect(arrivals.at(-1)! - arrivals[0]!).toBeGreaterThan(80)
  })
})

describe('the /mcp stream', () => {
  it('arrives piece by piece and stays open, with no end the proxy put on it', async () => {
    const controller = new AbortController()
    const response = await fetch(`${app}/mcp/v1`, { signal: controller.signal, headers: { accept: 'text/event-stream' } })
    expect(response.headers.get('content-type')).toBe('text/event-stream')
    const reader = response.body!.getReader()
    const events: string[] = []
    const started = Date.now()
    const times: number[] = []
    while (events.length < 5) {
      const part = await reader.read()
      expect(part.done).toBe(false)
      events.push(Buffer.from(part.value!).toString())
      times.push(Date.now() - started)
    }
    controller.abort()
    await reader.cancel().catch(() => {})

    expect(events.join('')).toContain('data: 0')
    expect(events.join('')).toContain('data: 4')
    // five events 60 ms apart reach the client over 240 ms, not as one piece at the end
    expect(times.at(-1)! - times[0]!).toBeGreaterThan(120)
  })
})
