import type { Server } from 'node:http'
import type { AddressInfo } from 'node:net'
import { EventEmitter } from 'node:events'
import { createServer } from 'node:http'
import { createRequire } from 'node:module'
import { afterAll, beforeAll, describe, expect, it, vi } from 'vitest'
import { bucketOf, clientKey, createInFlightCounter, createRateLimiter, holdsSlot, IN_FLIGHT_RETRY_AFTER_SECONDS, isLimited, positiveInteger, RATE_LIMIT_DEFAULTS } from '../../server/utils/rateLimit'
import { requestIdOf } from '../../server/utils/requestId'

// The rate limit of the server (GH-3093): the table of what is counted, the clients told apart, and the
// middleware run for real, on an h3 server with the limit lowered through its runtime config, which is
// where `NUXT_RATE_LIMIT_*` puts it.

describe('what is counted', () => {
  it.each([
    '/api/values',
    '/api/v1/values?provider=dwd',
    '/api/stations',
    '/api/interpolate',
    '/api/summarize',
    // the app's own server's reads of the backend, which the stripes of GHCN daily are made from (GH-4258)
    '/_ghcn/annual?kind=temperature&station=USW00094728',
    '/_ghcn/stations',
    '/_ghcn/stations/',
    '/api/history',
    '/api/issues',
    // the app's own server's routes for GHCN daily (GH-4267): the first request after a restart costs the backend a 44 MB answer
    '/_ghcn/map-stations',
    '/_ghcn/map-stations?x=1',
    // the stations the search of the header finds by name (GH-3790), matched in the lists the server keeps
    '/_search/stations?q=hamburg',
    // the places by name, which the server asks Photon for (GH-3791): counted like the stations
    '/_search/places?q=bad%20t%C3%B6lz&lang=de',
    '/mcp',
    '/mcp/v1',
    '/mcp/v1/anything',
  ])('counts %s', (path) => {
    expect(isLimited(path)).toBe(true)
  })

  it.each([
    '/api/version',
    '/api/v1/version',
    '/api/settings',
    '/api/providers',
    '/api/coverage?provider=dwd',
    '/api/glossary',
    '/api/auth',
    '/api/health',
    '/api/version/',
  ])('leaves the catalogue route %s out', (path) => {
    expect(isLimited(path)).toBe(false)
  })

  it.each([
    '/',
    '/explorer',
    '/explorer?provider=dwd&network=observation',
    '/providers/dwd',
    '/docs',
    '/openapi.json',
    '/_nuxt/entry.js',
    '/_swagger-ui/swagger-ui-bundle.js',
    '/.well-known/oauth-protected-resource',
    '/apix',
    '/mcpx',
  ])('leaves the page or asset %s out', (path) => {
    expect(isLimited(path)).toBe(false)
  })

  it.each([
    // a route the backend gains later is counted until someone says it is cheap
    '/api/something-new',
    '/api/v2/version',
    // a catalogue route is exactly that route: nothing under it, nothing in front of it, nothing that reaches another
    '/api/version/extra',
    '/api/version/../values',
    '/api/%2e%2e/values',
    '/api/v1/../values',
    '/api//values',
    '/api/Version',
    '/api/vers%69on',
    '/api/..%2fversion',
    '/api',
    '/api/',
    '/api/v1',
    // not a path the server can place
    'api/version',
    '*',
  ])('counts %s, which is not a catalogue route spelled plainly', (path) => {
    expect(isLimited(path)).toBe(true)
  })
})

describe('whose requests they are', () => {
  it('is the address of the connection unless a header is named', () => {
    expect(clientKey('203.0.113.7', '', '198.51.100.1')).toBe('203.0.113.7')
    expect(clientKey('203.0.113.7', '', undefined)).toBe('203.0.113.7')
  })

  it('reads the named header from its end, the address the nearest proxy saw', () => {
    expect(clientKey('10.0.0.1', 'x-forwarded-for', '198.51.100.1')).toBe('198.51.100.1')
    expect(clientKey('10.0.0.1', 'x-forwarded-for', '1.1.1.1, 2.2.2.2,  198.51.100.9')).toBe('198.51.100.9')
  })

  it('falls back to the connection for a header that is not there, or says nothing', () => {
    expect(clientKey('10.0.0.1', 'x-forwarded-for', undefined)).toBe('10.0.0.1')
    expect(clientKey('10.0.0.1', 'x-forwarded-for', '')).toBe('10.0.0.1')
    expect(clientKey('10.0.0.1', 'x-forwarded-for', ' , ')).toBe('10.0.0.1')
    expect(clientKey(undefined, '', undefined)).toBe('unknown')
  })

  it('counts an IPv6 client by its /64, which is what one client holds, and an IPv4-mapped address as IPv4', () => {
    const key = clientKey('2001:db8:1:2:aaaa:bbbb:cccc:dddd', '', undefined)
    expect(key).toBe('2001:db8:1:2::/64')
    expect(clientKey('2001:0db8:0001:0002::1', '', undefined)).toBe(key)
    expect(clientKey('2001:db8:1:3::1', '', undefined)).not.toBe(key)
    expect(clientKey('::ffff:203.0.113.7', '', undefined)).toBe('203.0.113.7')
    expect(clientKey('::1', '', undefined)).toBe('0:0:0:0::/64')
    expect(clientKey('fe80::1%en0', '', undefined)).toBe('fe80:0:0:0::/64')
  })
})

describe('the count', () => {
  it('lets a key have its tokens in a window, then refuses until the window is over', () => {
    const limiter = createRateLimiter()
    const results = [0, 1, 2, 3].map(i => limiter.take('a', 3, 1000, 100 + i))
    expect(results.map(r => r.allowed)).toEqual([true, true, true, false])
    expect(results.map(r => r.remaining)).toEqual([2, 1, 0, 0])
    expect(results[3]!.resetAt).toBe(1100)
    expect(limiter.take('a', 3, 1000, 1099).allowed).toBe(false)
    expect(limiter.take('a', 3, 1000, 1100)).toMatchObject({ allowed: true, remaining: 2, resetAt: 2100 })
  })

  it('counts a key by itself', () => {
    const limiter = createRateLimiter()
    limiter.take('a', 1, 1000, 0)
    expect(limiter.take('a', 1, 1000, 1).allowed).toBe(false)
    expect(limiter.take('b', 1, 1000, 1).allowed).toBe(true)
  })

  it('gives a request back in the window it was counted in, and no more than were counted', () => {
    const limiter = createRateLimiter()
    limiter.take('a', 2, 1000, 0)
    limiter.take('a', 2, 1000, 1)
    limiter.refund('a', 2)
    expect(limiter.take('a', 2, 1000, 3)).toMatchObject({ allowed: true, remaining: 0 })
    // a window that is over has nothing to give back to, and a key never seen nothing
    limiter.refund('a', 1500)
    limiter.refund('never', 0)
    expect(limiter.take('a', 2, 1000, 1500)).toMatchObject({ allowed: true, remaining: 1 })
    expect(limiter.take('b', 2, 1000, 0).remaining).toBe(1)
  })

  it('forgets a client whose window is over, so the table does not grow with the clients it has seen', () => {
    const limiter = createRateLimiter()
    for (let i = 0; i < 50; i++)
      limiter.take(`client-${i}`, 5, 1000, 0)
    expect(limiter.size).toBe(50)
    limiter.take('late', 5, 1000, 5000)
    expect(limiter.size).toBe(1)
  })

  it.each([
    ['300', 7, 300],
    [300, 7, 300],
    ['5', 7, 5],
    ['0', 7, 7],
    ['-1', 7, 7],
    ['1.5', 7, 7],
    ['many', 7, 7],
    [undefined, 7, 7],
    [Number.NaN, 7, 7],
  ])('reads %j from the config as a whole number of at least one, else the default', (value, fallback, expected) => {
    expect(positiveInteger(value, fallback)).toBe(expected)
  })

  it('counts the images of the radar\'s frames in a bucket of their own, and every other counted route in the shared one (GH-3788)', () => {
    for (const path of ['/api/radar/frame?product=rv&time=x&run=y', '/api/v1/radar/frame', '/api/radar/frame/'])
      expect(bucketOf(path), path).toBe('frames')
    for (const path of ['/api/radar/frames', '/api/values', '/api/radar/frame/../values', '/api/radar/frame/x', '/mcp', '/api/v1/storm-cells'])
      expect(bucketOf(path), path).toBe('shared')
    for (const path of ['/api/version', '/', '/explorer', '/_nuxt/entry.js'])
      expect(bucketOf(path), path).toBeNull()
  })

  it('is 300 requests in 300 seconds, and 12 under way at once, unless set', () => {
    expect(RATE_LIMIT_DEFAULTS).toEqual({ tokens: 300, windowSeconds: 300, frameTokens: 1000, inFlight: 12 })
  })
})

describe('what holds a place of the backend (GH-4901)', () => {
  it.each([
    ['GET', '/api/values?provider=dwd'],
    ['GET', '/api/v1/stations'],
    ['GET', '/api/radar/frames'],
    ['GET', '/api/storm-cells'],
    ['GET', '/_ghcn/annual?kind=temperature&station=USW00094728'],
    ['GET', '/_ghcn/map-stations'],
    // a request of the MCP transport that is answered, and ends
    ['POST', '/mcp/v1'],
    ['POST', '/mcp'],
    ['DELETE', '/mcp/v1'],
  ])('counts %s %s', (method, path) => {
    expect(holdsSlot(method, path)).toBe(true)
  })

  it.each([
    // the stream that the server writes to as long as the client stays: it would use up a place for ever
    ['GET', '/mcp/v1'],
    ['GET', '/mcp'],
    // the frame images have a bucket of their own: one page of the Radar asks for 3 at a time, and the tool is open for as long as the reader looks
    ['GET', '/api/radar/frame?product=rv'],
    ['GET', '/api/v1/radar/frame'],
    // the search reads the lists the server keeps, and Photon
    ['GET', '/_search/stations?q=hamburg'],
    ['GET', '/_search/places?q=kiel'],
    // the catalogue routes and the pages are not counted at all
    ['GET', '/api/version'],
    ['GET', '/api/providers'],
    ['GET', '/explorer'],
    ['GET', '/_nuxt/entry.js'],
  ])('does not count %s %s', (method, path) => {
    expect(holdsSlot(method, path)).toBe(false)
  })
})

describe('the count of the requests under way', () => {
  it('gives a client its places up to the cap, and the next one is refused until one is given back', () => {
    const counter = createInFlightCounter()
    const places = [counter.acquire('a', 3), counter.acquire('a', 3), counter.acquire('a', 3)]

    expect(places.every(place => typeof place === 'function')).toBe(true)
    expect(counter.held('a')).toBe(3)
    expect(counter.acquire('a', 3)).toBeNull()
    places[1]!()
    expect(counter.held('a')).toBe(2)
    expect(counter.acquire('a', 3)).toBeTypeOf('function')
  })

  it('counts each client by itself', () => {
    const counter = createInFlightCounter()
    counter.acquire('a', 1)

    expect(counter.acquire('a', 1)).toBeNull()
    expect(counter.acquire('b', 1)).toBeTypeOf('function')
  })

  it('gives a place back once: a second call of the same function takes none from another request of the client', () => {
    const counter = createInFlightCounter()
    const first = counter.acquire('a', 2)!
    counter.acquire('a', 2)
    first()
    first()
    first()

    expect(counter.held('a')).toBe(1)
  })

  it('keeps no entry of a client that has nothing under way', () => {
    const counter = createInFlightCounter()
    const places = Array.from({ length: 1000 }, (_, index) => counter.acquire(`client-${index % 100}`, 20)!)

    expect(counter.size).toBe(100)
    for (const release of places)
      release()
    expect(counter.size).toBe(0)
    expect(counter.held('client-1')).toBe(0)
  })
})

// The middleware as Nitro runs it: h3's own functions are its auto-imports, and so are the utilities.
const nuxtRequire = createRequire(createRequire(import.meta.url).resolve('nuxt/package.json'))
const h3 = nuxtRequire('h3') as typeof import('h3')

const config = {
  rateLimit: { enabled: true, tokens: 3, windowSeconds: 300, frameTokens: 1000, inFlight: 2, clientIpHeader: '' as string },
}
const servers: Server[] = []
let app: string
// the requests of `/slow` that are under way, each ended by calling it
const held: Array<() => void> = []
let middlewareHandler: (event: unknown) => unknown

function raw(path: string, headers: Record<string, string> = {}) {
  return fetch(`${app}${path}`, { headers })
}

beforeAll(async () => {
  for (const [name, value] of Object.entries({
    defineEventHandler: h3.defineEventHandler,
    getRequestIP: h3.getRequestIP,
    getRequestHeader: h3.getRequestHeader,
    setResponseHeader: h3.setResponseHeader,
    setResponseStatus: h3.setResponseStatus,
    useRuntimeConfig: () => config,
    createRateLimiter,
    createInFlightCounter,
    holdsSlot,
    IN_FLIGHT_RETRY_AFTER_SECONDS,
    isLimited,
    bucketOf,
    clientKey,
    positiveInteger,
    RATE_LIMIT_DEFAULTS,
    requestIdOf,
  }))
    vi.stubGlobal(name, value)
  const { default: middleware } = await import('../../server/middleware/rate-limit')
  middlewareHandler = middleware as unknown as (event: unknown) => unknown
  const router = h3.createApp()
  router.use(middleware)
  // `/slow` is a request that stays under way until the test lets it go (`hold`); `/fails` is one that ends with an error
  router.use(h3.defineEventHandler(async (event) => {
    if (event.path.includes('slow'))
      await new Promise<void>(resolve => held.push(resolve))
    if (event.path.includes('/fails'))
      throw new Error('the backend failed')
    return { ok: true }
  }))
  const server = createServer(h3.toNodeListener(router))
  servers.push(server)
  app = await new Promise<string>(resolve => server.listen(0, '127.0.0.1', () => resolve(`http://127.0.0.1:${(server.address() as AddressInfo).port}`)))
})

afterAll(async () => {
  vi.unstubAllGlobals()
  await Promise.all(servers.map(server => new Promise(resolve => server.close(resolve))))
})

// each test is a client of its own, by the header the middleware is told to read
let clients = 0
function newClient() {
  config.rateLimit.clientIpHeader = 'x-test-client'
  return { 'x-test-client': `198.51.100.${++clients}` }
}

describe('the middleware', () => {
  it('counts the radar\'s frames apart from the other routes, with a larger limit of their own (GH-3788)', async () => {
    const client = newClient()
    config.rateLimit.frameTokens = 5
    // the shared bucket is used up: 3 requests, the fourth is refused
    for (let i = 0; i < 3; i++)
      expect((await raw('/api/values', client)).status).toBe(200)
    expect((await raw('/api/values', client)).status).toBe(429)
    // the frames are not refused for it, and have their own limit and their own headers
    const first = await raw('/api/radar/frame?product=rv', client)
    expect(first.status).toBe(200)
    expect(first.headers.get('x-ratelimit-limit')).toBe('5')
    expect(first.headers.get('x-ratelimit-remaining')).toBe('4')
    for (let i = 0; i < 4; i++)
      expect((await raw('/api/radar/frame?product=rv', client)).status).toBe(200)
    const refused = await raw('/api/radar/frame?product=rv', client)
    expect(refused.status).toBe(429)
    expect((await refused.json()).detail).toContain('radar images')
    // and the list of the frames is the shared bucket's, which is used up
    expect((await raw('/api/radar/frames', client)).status).toBe(429)
    config.rateLimit.frameTokens = 1000
  })

  it('lets a catalogue route and a page through however often they are asked for, while a values route is refused past the limit', async () => {
    const client = newClient()
    for (let i = 0; i < 10; i++) {
      expect((await raw('/api/version', client)).status).toBe(200)
      expect((await raw('/api/coverage', client)).status).toBe(200)
      expect((await raw('/explorer', client)).status).toBe(200)
    }
    const statuses = []
    for (let i = 0; i < 5; i++)
      statuses.push((await raw('/api/values?provider=dwd', client)).status)

    expect(statuses).toEqual([200, 200, 200, 429, 429])
  })

  it('counts the values, stations and MCP routes of a client together, and answers the first one refused with a problem and when to retry', async () => {
    const client = newClient()
    expect((await raw('/api/values', client)).status).toBe(200)
    expect((await raw('/api/stations', client)).status).toBe(200)
    expect((await raw('/mcp/v1', client)).status).toBe(200)
    const refused = await raw('/api/interpolate', { ...client, 'x-request-id': 'client-id.1' })

    expect(refused.status).toBe(429)
    expect(refused.headers.get('content-type')).toBe('application/problem+json')
    expect(Number(refused.headers.get('retry-after'))).toBeGreaterThan(0)
    expect(Number(refused.headers.get('retry-after'))).toBeLessThanOrEqual(300)
    expect(refused.headers.get('x-request-id')).toBe('client-id.1')
    expect(await refused.json()).toMatchObject({
      type: 'urn:wetterdienst:problem:rate-limited',
      title: 'Too Many Requests',
      status: 429,
      instance: 'urn:wetterdienst:request:client-id.1',
      request_id: 'client-id.1',
    })
  })

  it('sends the rate-limit headers with every counted answer, and none with an uncounted one', async () => {
    const client = newClient()
    const first = await raw('/api/values', client)
    const second = await raw('/api/values', client)

    expect(first.headers.get('x-ratelimit-limit')).toBe('3')
    expect(first.headers.get('x-ratelimit-remaining')).toBe('2')
    expect(second.headers.get('x-ratelimit-remaining')).toBe('1')
    expect(Number(first.headers.get('x-ratelimit-reset'))).toBeGreaterThan(Date.now() / 1000)
    const uncounted = await raw('/api/version', client)
    expect(uncounted.headers.get('x-ratelimit-limit')).toBeNull()
    expect(uncounted.headers.get('x-ratelimit-remaining')).toBeNull()
  })

  it('keeps one client\'s count from another\'s', async () => {
    const one = newClient()
    const other = newClient()
    for (let i = 0; i < 3; i++)
      await raw('/api/values', one)

    expect((await raw('/api/values', one)).status).toBe(429)
    expect((await raw('/api/values', other)).status).toBe(200)
  })

  it('ignores a header nobody was told to trust: a client cannot start a count of its own by writing one', async () => {
    config.rateLimit.clientIpHeader = ''
    const statuses = []
    for (let i = 0; i < 5; i++)
      statuses.push((await raw('/api/values', { 'x-forwarded-for': `203.0.113.${i + 1}`, 'x-test-client': `203.0.113.${i + 1}` })).status)

    // the connection is one address, whoever the headers say it is
    expect(statuses).toEqual([200, 200, 200, 429, 429])
  })

  it('reads the header the operator names, from its end', async () => {
    config.rateLimit.clientIpHeader = 'X-Forwarded-For'
    // the proxy appends the address it saw to what the client wrote: the client's own entries are not its count
    const behind = (spoofed: string) => ({ 'x-forwarded-for': `${spoofed}, 198.51.100.200` })
    for (let i = 0; i < 3; i++)
      expect((await raw('/api/values', behind(`10.0.0.${i}`))).status).toBe(200)

    expect((await raw('/api/values', behind('10.9.9.9'))).status).toBe(429)
    expect((await raw('/api/values', { 'x-forwarded-for': '198.51.100.201' })).status).toBe(200)
  })

  it('does nothing when the limit is switched off, as in the e2e suite\'s own build', async () => {
    const client = newClient()
    config.rateLimit.enabled = false
    try {
      for (let i = 0; i < 6; i++)
        expect((await raw('/api/values', client)).status).toBe(200)
      expect((await raw('/api/values', client)).headers.get('x-ratelimit-limit')).toBeNull()
    }
    finally {
      config.rateLimit.enabled = true
    }
  })

  it('takes the limit and the window from the config, falling back to the defaults for a value that is none', async () => {
    const client = newClient()
    config.rateLimit.tokens = 'not a number' as unknown as number
    try {
      const answer = await raw('/api/values', client)
      expect(answer.headers.get('x-ratelimit-limit')).toBe(String(RATE_LIMIT_DEFAULTS.tokens))
    }
    finally {
      config.rateLimit.tokens = 3
    }
  })

  it('does not count the preflight request of a browser', async () => {
    const client = newClient()
    for (let i = 0; i < 6; i++)
      expect((await fetch(`${app}/api/values`, { method: 'OPTIONS', headers: client })).headers.get('x-ratelimit-limit')).toBeNull()
  })
})

// A request that stays under way: the answer is not awaited, and the connection can be cut
function underWay(path: string, headers: Record<string, string>) {
  const controller = new AbortController()
  const answer = fetch(`${app}${path}`, { headers, signal: controller.signal }).catch(() => null)
  return { answer, leave: () => controller.abort() }
}

// Waits until `condition` holds; a test that waited in vain fails here, not three lines later
async function until(condition: () => boolean, ms = 2000): Promise<void> {
  const end = Date.now() + ms
  while (!condition() && Date.now() < end)
    await new Promise(resolve => setTimeout(resolve, 10))
  if (!condition())
    throw new Error('timed out waiting for the requests of the test to be under way')
}

describe('the cap on the requests of a client under way (GH-4901)', () => {
  // each test has the limit of the window out of the way: it is the cap that is tried
  beforeAll(() => {
    config.rateLimit.tokens = 1000
  })
  afterAll(() => {
    config.rateLimit.tokens = 3
    config.rateLimit.inFlight = 2
  })

  it('refuses the request past the cap with a 429 that says so, in the problem of the limit, and lets a request in once one is done', async () => {
    const client = newClient()
    const first = underWay('/api/values/slow', client)
    const second = underWay('/api/stations/slow', client)
    await until(() => held.length === 2)

    const refused = await raw('/api/values', { ...client, 'x-request-id': 'client-id.1' })
    expect(refused.status).toBe(429)
    expect(refused.headers.get('content-type')).toBe('application/problem+json')
    expect(refused.headers.get('retry-after')).toBe(String(IN_FLIGHT_RETRY_AFTER_SECONDS))
    expect(refused.headers.get('x-request-id')).toBe('client-id.1')
    // the headers of the limit are there as for any counted request
    expect(refused.headers.get('x-ratelimit-limit')).toBe('1000')
    expect(Number(refused.headers.get('x-ratelimit-reset'))).toBeGreaterThan(Date.now() / 1000)
    expect(await refused.json()).toMatchObject({
      type: 'urn:wetterdienst:problem:rate-limited',
      title: 'Too Many Requests',
      status: 429,
      detail: 'This client has 2 requests under way already, which is as many as it may. Wait for one to finish, then try again.',
      instance: 'urn:wetterdienst:request:client-id.1',
      request_id: 'client-id.1',
    })

    // one of the two ends: its place is the next request's
    held.shift()!()
    expect((await first.answer)?.status).toBe(200)
    expect((await raw('/api/values', client)).status).toBe(200)
    held.shift()!()
    await second.answer
  })

  it('does not count a request it refuses against the limit of the window: a client that waits as it is told is not locked out', async () => {
    const client = newClient()
    config.rateLimit.tokens = 6
    const first = underWay('/api/values/slow', client)
    const second = underWay('/api/stations/slow', client)
    await until(() => held.length === 2)
    // twenty refusals, which with the two requests under way would be more than the window's six
    let remaining = ''
    for (let i = 0; i < 20; i++) {
      const refused = await raw('/api/values', client)
      expect(refused.status).toBe(429)
      remaining = refused.headers.get('x-ratelimit-remaining')!
    }
    // the header says what is left: the two under way are all that were counted
    expect(remaining).toBe('4')
    held.splice(0).forEach(release => release())
    await Promise.all([first.answer, second.answer])

    expect((await raw('/api/values', client)).status).toBe(200)
    config.rateLimit.tokens = 1000
  })

  it('gives the place back for a request that ended in an error, and for one whose client left', async () => {
    const client = newClient()
    // more of each than the cap: a place that was kept would be refused
    for (let i = 0; i < 5; i++)
      expect((await raw('/api/values/fails', client)).status).toBe(500)
    for (let i = 0; i < 5; i++) {
      const gone = underWay('/api/values/slow', client)
      await until(() => held.length === 1)
      // a place that was kept by an earlier one would have refused this request: it never got to wait
      expect(held).toHaveLength(1)
      gone.leave()
      await gone.answer
      // the request still waits for the handler of this test: the connection is gone, and the place is free
      await new Promise(resolve => setTimeout(resolve, 30))
      held.shift()!()
    }

    expect((await raw('/api/values', client)).status).toBe(200)
    expect((await raw('/api/stations', client)).status).toBe(200)
    // and no request is left holding one
    const first = underWay('/api/values/slow', client)
    const second = underWay('/api/values/slow', client)
    await until(() => held.length === 2)
    expect((await raw('/api/values', client)).status).toBe(429)
    held.splice(0).forEach(release => release())
    await Promise.all([first.answer, second.answer])
  })

  it('counts the clients apart: one at its cap leaves the others their places', async () => {
    const one = newClient()
    const other = newClient()
    underWay('/api/values/slow', one)
    underWay('/api/values/slow', one)
    await until(() => held.length === 2)

    expect((await raw('/api/values', one)).status).toBe(429)
    expect((await raw('/api/values', other)).status).toBe(200)
    held.splice(0).forEach(release => release())
  })

  it('does not count the radar\'s frames, the search, the catalogue or the stream of /mcp, so that none of them uses up a place', async () => {
    const client = newClient()
    // a client with a stream of /mcp open, and frames and a search under way, as a Radar page and a header would have
    const open = [
      underWay('/mcp/v1/slow', client),
      underWay('/api/radar/frame?slow=1&product=rv', client),
      underWay('/api/radar/frame?slow=1&product=rv&time=2', client),
      underWay('/api/radar/frame?slow=1&product=rv&time=3', client),
      underWay('/_search/stations?slow=1&q=kiel', client),
    ]
    await until(() => held.length === 5)

    // and two of what counts fit, all the same: the cap is for what holds a place
    const counted = [underWay('/api/values/slow', client), underWay('/api/stations/slow', client)]
    await until(() => held.length === 7)
    expect((await raw('/api/values', client)).status).toBe(429)
    expect((await raw('/api/version', client)).status).toBe(200)
    expect((await raw('/api/radar/frame?product=rv', client)).status).toBe(200)
    held.splice(0).forEach(release => release())
    await Promise.all([...open, ...counted].map(request => request.answer))
  })

  it('counts a POST of /mcp, which is answered and ends', async () => {
    const client = newClient()
    const posts = [
      fetch(`${app}/mcp/v1/slow`, { method: 'POST', headers: client, body: '{}' }),
      fetch(`${app}/mcp/v1/slow`, { method: 'POST', headers: client, body: '{}' }),
    ]
    await until(() => held.length === 2)

    expect((await fetch(`${app}/mcp/v1`, { method: 'POST', headers: client, body: '{}' })).status).toBe(429)
    held.splice(0).forEach(release => release())
    await Promise.all(posts)
  })

  it('gives a place back for a response that only finishes, as a request the server makes to itself does: it has no socket to close', async () => {
    config.rateLimit.clientIpHeader = ''
    const statuses: unknown[] = []
    for (let i = 0; i < 6; i++) {
      const res = Object.assign(new EventEmitter(), { statusCode: 200, destroyed: false, writableEnded: false, setHeader: () => {} })
      const answer = middlewareHandler({ method: 'GET', path: '/api/values', context: {}, node: { req: { headers: {}, socket: { remoteAddress: '192.0.2.77' } }, res } })
      statuses.push(answer)
      res.emit('finish')
    }

    // undefined: let through; a problem would be an object
    expect(statuses).toEqual(Array.from({ length: 6 }).fill(undefined))
  })

  it('gives the place back at once for a response that is already gone when the request is taken', async () => {
    config.rateLimit.clientIpHeader = ''
    const answers: unknown[] = []
    for (let i = 0; i < 6; i++) {
      const res = Object.assign(new EventEmitter(), { statusCode: 200, destroyed: true, writableEnded: false, setHeader: () => {} })
      answers.push(middlewareHandler({ method: 'GET', path: '/api/values', context: {}, node: { req: { headers: {}, socket: { remoteAddress: '192.0.2.88' } }, res } }))
    }

    // more than the cap of two, none refused: a place that was never given back would be
    expect(answers).toEqual(Array.from({ length: 6 }).fill(undefined))
  })

  it('takes the cap from the config, and falls back to the default for a value that is none', async () => {
    const client = newClient()
    config.rateLimit.inFlight = 'not a number' as unknown as number
    try {
      const requests = Array.from({ length: RATE_LIMIT_DEFAULTS.inFlight }, () => underWay('/api/values/slow', client))
      await until(() => held.length === RATE_LIMIT_DEFAULTS.inFlight)

      expect((await raw('/api/values', client)).status).toBe(429)
      held.splice(0).forEach(release => release())
      await Promise.all(requests.map(request => request.answer))
    }
    finally {
      config.rateLimit.inFlight = 2
    }
  })

  it('is off where the limit is off', async () => {
    const client = newClient()
    config.rateLimit.enabled = false
    try {
      const requests = Array.from({ length: 4 }, () => underWay('/api/values/slow', client))
      await until(() => held.length === 4)

      expect((await raw('/api/values', client)).status).toBe(200)
      held.splice(0).forEach(release => release())
      await Promise.all(requests.map(request => request.answer))
    }
    finally {
      config.rateLimit.enabled = true
    }
  })
})
