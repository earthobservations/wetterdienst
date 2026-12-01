import type { IncomingMessage, Server, ServerResponse } from 'node:http'
import type { AddressInfo } from 'node:net'
import { createServer } from 'node:http'
import { createRequire } from 'node:module'
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { STRIPE_PALETTES, stripeColour } from '../../app/utils/stripes-look'
import * as ghcnStub from '../helpers/ghcn-stripes-stub'
import { recordOf, stripesAnswer } from '../helpers/stripes-answer'
import { ghcnAnnualAnswer, valuesAnswer } from '../helpers/stripes-backend'

// `GET /stripes.svg` (GH-4581), run for real on an h3 server with Nitro's auto-imports given as globals, and the backend a server of this
// test that answers as its generic API does: what a README's image proxy sees is read off a real response, and what the backend is asked
// is noted.
const nuxtRequire = createRequire(createRequire(import.meta.url).resolve('nuxt/package.json'))
const h3 = nuxtRequire('h3') as typeof import('h3')

const config = { apiBase: '' }
let backendServer: Server
const mounted: Server[] = []
let mount: (options?: { annual?: (...args: any[]) => Promise<unknown>, now?: () => Date, queue?: unknown }) => Promise<void>
let app: string
let backend: string
let closed: string

interface Seen { path: string, query: URLSearchParams }
const seen: Seen[] = []
let answer: ((request: IncomingMessage, response: ServerResponse, query: URLSearchParams) => void) | null = null

/** A station's years, as the generic API gives them: 1900 to 2020, one value that rises by 0.02 each year, the year 1950 with none (a gap) */
const FIRST = 1900
const LAST = 2020
const GAP = 1950
const RECORD = recordOf(FIRST, LAST, year => 8 + 0.02 * (year - FIRST), [GAP])
const YEARS = LAST - FIRST + 1
/** 10 px for each of the 121 years: the edge of year n is at 10 n, with no rounding to follow */
const WIDTH = 10 * YEARS

const STATION = { station_id: '02290', name: 'Hohenpeißenberg', region: 'Bayern', latitude: 47.8, longitude: 11.0, elevation: 977, start_timestamp: '1781-01-01T00:00:00.000000+00:00', end_timestamp: '2026-11-30T00:00:00.000000+00:00' }

function backendHandler(request: IncomingMessage, response: ServerResponse): void {
  const url = new URL(request.url ?? '/', 'http://backend')
  seen.push({ path: url.pathname, query: url.searchParams })
  const send = (status: number, body: unknown, type = 'application/json') => {
    response.writeHead(status, { 'content-type': type })
    response.end(typeof body === 'string' ? body : JSON.stringify(body))
  }
  if (answer) {
    answer(request, response, url.searchParams)
    return
  }
  respondDefault(url, send)
}

/** What the backend answers when a test says nothing else: DWD's annual values, the station list, and GHCN's days */
function respondDefault(url: URL, send: (status: number, body: unknown) => void): void {
  if (url.pathname === '/api/values' && url.searchParams.get('provider') === 'noaa') {
    const names = (url.searchParams.get('parameters') ?? '').split(',').map(parameter => parameter.split('/')[2]!)
    const rows = ghcnStub.stubRows().filter(row => names.includes(row.parameter)).map(row => ({ station_id: url.searchParams.get('stations'), resolution: 'daily', dataset: 'data', ...row }))
    send(200, { metadata: { provider: { name_local: 'NOAA', attribution: 'NOAA NCEI', license: { spdx_id: 'CC0-1.0', name: 'CC0', url: 'https://creativecommons.org/publicdomain/zero/1.0/' } }, parameters: names.map(name => ({ name, unit: name.startsWith('temperature') ? '°C' : 'mm' })), warnings: [] }, values: rows })
  }
  else if (url.pathname === '/api/values') {
    const precipitation = url.searchParams.get('parameters')!.includes('precipitation')
    send(200, valuesAnswer(RECORD, { parameter: precipitation ? 'precipitation_amount' : 'temperature_air_mean_2m', unit: precipitation ? 'mm' : '°C' }))
  }
  else if (url.pathname === '/api/stations') {
    send(200, { stations: [STATION] })
  }
  else {
    send(404, { type: 'urn:wetterdienst:problem:not-found', title: 'Not Found', status: 404, detail: 'Not Found' })
  }
}

async function raw(path: string, headers: Record<string, string> = {}) {
  const response = await fetch(`${app}${path}`, { headers })
  const text = await response.text()
  return { status: response.status, headers: response.headers, text }
}

/** The rectangles of a picture of stripes: where, how big and in which colour */
function rects(svg: string) {
  return [...svg.matchAll(/<rect x="(\d+)" y="(\d+)" width="(\d+)" height="(\d+)" fill="(#[0-9a-f]{6})"\/>/g)]
    .map(match => ({ x: Number(match[1]), y: Number(match[2]), width: Number(match[3]), height: Number(match[4]), fill: match[5]! }))
}

const listen = (server: Server) => new Promise<string>(resolve => server.listen(0, '127.0.0.1', () => resolve(`http://127.0.0.1:${(server.address() as AddressInfo).port}`)))
const close = (server: Server) => new Promise<void>(resolve => server.close(() => resolve()))

const QUERY = `/stripes.svg?station=02290&width=${WIDTH}&height=100`
/** The values read as a stripes picture, for the year `year`: its place and its colour as the stripes page has them */
function pageColour(year: number, kind: 'temperature' | 'precipitation' = 'temperature') {
  const { values } = stripesAnswer(RECORD)
  return stripeColour(kind, values.find(item => item.timestamp!.startsWith(String(year)))!.stripe_class!)
}

beforeAll(async () => {
  for (const [name, value] of Object.entries({
    defineEventHandler: h3.defineEventHandler,
    getQuery: h3.getQuery,
    getRequestHeader: h3.getRequestHeader,
    setResponseStatus: h3.setResponseStatus,
    setResponseHeader: h3.setResponseHeader,
    useRuntimeConfig: () => config,
  }))
    vi.stubGlobal(name, value)
  const { stripesSvgHandler } = await import('../../server/utils/stripesSvg')
  const { createAnnualSource, ghcnAnnualHandler } = await import('../../server/utils/ghcnRoutes')
  const { backendReader } = await import('../../server/utils/ghcnStripes')
  backendServer = createServer(backendHandler)
  backend = await listen(backendServer)
  const deadServer = createServer()
  closed = await listen(deadServer)
  await close(deadServer)

  // each test has a route of its own, so that what one cached is not served to the next
  mount = async ({ annual, now, queue } = {}) => {
    const router = h3.createApp()
    const source = annual as never ?? createAnnualSource({ reader: backendReader })
    router.use('/stripes.svg', stripesSvgHandler({ annual: source, ...(now ? { now } : {}), ...(queue ? { queue: queue as never } : {}) }))
    // the route of the map and the page, on the same source, to see what the picture's reads do to it
    router.use('/_ghcn/annual', ghcnAnnualHandler({ source }))
    const server = createServer(h3.toNodeListener(router))
    mounted.push(server)
    app = await listen(server)
  }
})

beforeEach(async () => {
  seen.length = 0
  answer = null
  config.apiBase = `${backend}/api`
  await mount()
})

afterEach(async () => {
  await Promise.all(mounted.splice(0).map(close))
})

afterAll(async () => {
  vi.unstubAllGlobals()
  // a read the app gave up (a client that left) may still be open at the backend
  backendServer.closeAllConnections()
  await close(backendServer)
})

describe('the picture of a station', () => {
  it('is an SVG with a rectangle for each year with a value, in the stripes page\'s colour for the class of the year', async () => {
    const { status, text, headers } = await raw(QUERY)

    expect(status).toBe(200)
    expect(headers.get('content-type')).toBe('image/svg+xml; charset=utf-8')
    expect(text).toMatch(/^<svg xmlns="http:\/\/www\.w3\.org\/2000\/svg" width="1210" height="100" viewBox="0 0 1210 100"/)
    const drawn = rects(text)
    // 121 years, one of them a gap
    expect(drawn).toHaveLength(YEARS - 1)
    expect(drawn.every(rect => rect.y === 0 && rect.height === 100 && rect.width === 10)).toBe(true)
    drawn.forEach((rect) => {
      const year = FIRST + rect.x / 10
      expect(rect.fill, `the colour of ${year}`).toBe(pageColour(year))
    })
    // the coldest year is the first class, the warmest the last
    expect(drawn[0]).toEqual({ x: 0, y: 0, width: 10, height: 100, fill: STRIPE_PALETTES.temperature[0] })
    // the warmest, 2020, is 0.7 degrees over the 1971-2000 mean, 1.2 standard deviations of 1901-2000: the 12th class, the fourth of the red ones
    expect(drawn.at(-1)).toEqual({ x: 1200, y: 0, width: 10, height: 100, fill: STRIPE_PALETTES.temperature[11] })
    // the year with no value is a gap, with no stripe in its place
    expect(drawn.map(rect => rect.x)).not.toContain((GAP - FIRST) * 10)
    // the colours are of the whole record's reference, which is what the page's are
    expect(new Set(drawn.map(rect => rect.fill)).size).toBeGreaterThan(8)
  })

  it('names the station and the years for a reader who does not see the colours', async () => {
    const { text } = await raw(QUERY)

    expect(text).toContain('<title id="title">Climate stripes of Hohenpeißenberg (02290): mean air temperature of each year, 1900 to 2020</title>')
    expect(text).toContain('<desc id="desc">One stripe for each year; blue stripes are years colder than the reference mean, red ones warmer, relative to the mean of 1971 to 2000.')
    expect(text).toContain('Source: Deutscher Wetterdienst (Creative Commons Attribution 4.0 International).</desc>')
    expect(text).toContain('role="img"')
  })

  it('has precipitation in the palette of the page\'s precipitation stripes, read from the annual precipitation', async () => {
    const { text } = await raw(`${QUERY}&kind=precipitation`)

    const drawn = rects(text)
    expect(drawn[0]!.fill).toBe(STRIPE_PALETTES.precipitation[0])
    expect(drawn.at(-1)!.fill).toBe(pageColour(LAST, 'precipitation'))
    const values = seen.find(read => read.path === '/api/values')!
    expect(values.query.get('parameters')).toBe('annual/precipitation_more/precipitation_amount')
    expect(text).toContain('precipitation of each year')
    expect(text).toContain('brown stripes are years drier')
  })

  it('reads the annual values of the station as the page does: the historical period, one row for each reading, in the unit of the kind', async () => {
    await raw(QUERY)

    const values = seen.find(read => read.path === '/api/values')!
    expect(Object.fromEntries(values.query)).toMatchObject({
      provider: 'dwd',
      network: 'observation',
      parameters: 'annual/climate_summary/temperature_air_mean_2m',
      periods: 'historical',
      stations: '02290',
      shape: 'long',
      skip_empty: 'false',
    })
    expect(JSON.parse(values.query.get('unit_targets')!)).toMatchObject({ temperature: 'degree_celsius' })
  })

  it('pads a number of fewer than five digits, as DWD writes it', async () => {
    await raw('/stripes.svg?station=2290')

    expect(seen.find(read => read.path === '/api/values')!.query.get('stations')).toBe('02290')
  })

  it('draws the years of a window with the colours the whole record gives them, and no other', async () => {
    const whole = rects((await raw(QUERY)).text)
    const { text } = await raw(`/stripes.svg?station=02290&width=300&height=100&start_year=1990&end_year=2019`)

    const windowed = rects(text)
    expect(windowed).toHaveLength(30)
    windowed.forEach((rect, index) => {
      expect(rect.x).toBe(10 * index)
      expect(rect.fill, `the colour of ${1990 + index}`).toBe(whole.find(other => other.x === (1990 - FIRST + index) * 10)!.fill)
    })
    expect(text).toContain('1990 to 2019')
  })

  it('writes a label under the stripes, which take the rest of the height, and nothing the label holds is taken for markup', async () => {
    const { text } = await raw(`${QUERY}&label=${encodeURIComponent('<b>Hohenpeißenberg</b> & "friends"')}`)

    expect(text).toContain('&lt;b&gt;Hohenpeißenberg&lt;/b&gt; &amp; &quot;friends&quot;</text>')
    expect(text).not.toContain('<b>')
    // a fifth of the height, 20 px, is the label's
    expect(rects(text)[0]!.height).toBe(80)
    expect(text).toContain('prefers-color-scheme:dark')
    // the picture without a label has no text and no style
    const plain = (await raw(QUERY)).text
    expect(plain).not.toContain('<text')
    expect(plain).not.toContain('<style')
  })

  it('draws no stripe of a record that is too short, and says so', async () => {
    answer = (_request, response) => {
      response.writeHead(200, { 'content-type': 'application/json' })
      response.end(JSON.stringify(valuesAnswer(recordOf(2000, 2004, () => 9))))
    }
    const { status, text } = await raw(QUERY)

    expect(status).toBe(400)
    expect(text).toContain('Climate stripes unavailable')
    expect(text).toContain('record is too short')
  })
})

describe('the headers', () => {
  it('let GitHub\'s image proxy and a browser keep the picture for a day, and carry an ETag', async () => {
    const { headers } = await raw(QUERY, { 'x-request-id': 'my-request' })

    expect(headers.get('cache-control')).toBe('public, max-age=86400')
    expect(headers.get('etag')).toMatch(/^"[\w-]{27}"$/)
    expect(headers.get('x-request-id')).toBe('my-request')
  })

  it('give the same ETag to the same picture, and another to another', async () => {
    const first = (await raw(QUERY)).headers.get('etag')
    const again = (await raw(QUERY)).headers.get('etag')
    const other = (await raw(`${QUERY}&label=x`)).headers.get('etag')

    expect(again).toBe(first)
    expect(other).not.toBe(first)
  })

  it('answer a request that holds the ETag with a 304 and no body, still with the headers of the picture', async () => {
    const etag = (await raw(QUERY)).headers.get('etag')!
    for (const header of [etag, `W/${etag}`, `"other", ${etag}`, '*']) {
      const { status, text, headers } = await raw(QUERY, { 'if-none-match': header })
      expect(status, header).toBe(304)
      expect(text).toBe('')
      expect(headers.get('etag')).toBe(etag)
      expect(headers.get('cache-control')).toBe('public, max-age=86400')
    }
    expect((await raw(QUERY, { 'if-none-match': '"stale"' })).status).toBe(200)
  })
})

describe('the server\'s memory', () => {
  it('reads a station once for any number of askers, windows, sizes and labels', async () => {
    await Promise.all([raw(QUERY), raw(QUERY), raw(`${QUERY}&label=a`)])
    await raw(`/stripes.svg?station=02290&width=500&height=50&start_year=1950&end_year=2000`)

    expect(seen.filter(read => read.path === '/api/values')).toHaveLength(1)
    expect(seen.filter(read => read.path === '/api/stations')).toHaveLength(1)
  })

  it('reads another station, another kind and another source again', async () => {
    await raw(QUERY)
    await raw('/stripes.svg?station=00044')
    await raw(`${QUERY}&kind=precipitation`)

    expect(seen.filter(read => read.path === '/api/values')).toHaveLength(3)
  })

  it('keeps a bounded number of answers: the least recently used goes first', async () => {
    const { STRIPES_MEMO_ENTRIES } = await import('../../server/utils/stripesSvg')
    for (let id = 0; id < STRIPES_MEMO_ENTRIES / 2 + 5; id++)
      await raw(`/stripes.svg?station=${String(id).padStart(5, '0')}`)
    const reads = seen.length
    // the first station is no longer held, the last one is
    await raw(`/stripes.svg?station=${String(STRIPES_MEMO_ENTRIES / 2 + 4).padStart(5, '0')}`)
    expect(seen).toHaveLength(reads)
    await raw('/stripes.svg?station=00000')
    expect(seen.length).toBeGreaterThan(reads)
  })

  it('keeps no failure: the next request asks the backend again', async () => {
    answer = (_request, response) => {
      response.writeHead(500, { 'content-type': 'application/json' })
      response.end(JSON.stringify({ type: 'urn:wetterdienst:problem:internal', title: 'Internal Server Error', status: 500, detail: 'boom' }))
    }
    expect((await raw(QUERY)).status).toBe(500)
    answer = null
    expect((await raw(QUERY)).status).toBe(200)
  })
})

describe('a station of NOAA\'s GHCN daily', () => {
  it('is read from the annual values the app\'s server calculates, for the kind and the unit of the page, and drawn as DWD\'s', async () => {
    const annual = vi.fn(async (..._args: unknown[]) => ghcnAnnualAnswer(RECORD, { stationId: 'GM000010147', method: 'midrange' }))
    await mount({ annual })
    const { status, text } = await raw(`/stripes.svg?provider=noaa&network=ghcn&station=GM000010147&width=${WIDTH}&height=100`)

    expect(status).toBe(200)
    expect(annual).toHaveBeenCalledTimes(1)
    expect(annual.mock.calls[0]).toEqual([`${backend}/api`, expect.any(String), { kind: 'temperature', station: 'GM000010147', unitTargets: { temperature: 'degree_celsius' } }, expect.any(AbortSignal), expect.any(Function)])
    const drawn = rects(text)
    expect(drawn).toHaveLength(YEARS - 1)
    drawn.forEach(rect => expect(rect.fill).toBe(pageColour(FIRST + rect.x / 10)))
  })

  it('takes the network of GHCN from the provider alone', async () => {
    const annual = vi.fn(async (..._args: unknown[]) => ghcnAnnualAnswer(RECORD))
    await mount({ annual })

    expect((await raw('/stripes.svg?provider=noaa&station=GM000010147')).status).toBe(200)
    expect(annual).toHaveBeenCalledTimes(1)
  })

  it('does not read DWD\'s station number as an id of GHCN, nor the other way round', async () => {
    expect((await raw('/stripes.svg?station=GM000010147')).status).toBe(422)
    const annual = vi.fn(async (..._args: unknown[]) => ghcnAnnualAnswer(RECORD))
    await mount({ annual })
    expect((await raw('/stripes.svg?provider=noaa&network=ghcn&station=02290')).status).toBe(200)
    expect(annual.mock.calls[0]![2]).toMatchObject({ station: '02290' })
  })
})

/** A picture that says the stripes could not be made: its status, and what it says */
async function failure(path: string, status: number) {
  const { status: got, text, headers } = await raw(path)
  expect(got).toBe(status)
  expect(headers.get('content-type')).toBe('image/svg+xml; charset=utf-8')
  expect(text).toMatch(/^<svg xmlns=/)
  expect(text).toContain('Climate stripes unavailable')
  return { text, headers }
}

describe('where the stripes cannot be made', () => {
  it('answers a station that is not there with a 404 and a picture that says so, kept for 5 minutes', async () => {
    answer = (_request, response) => {
      response.writeHead(200, { 'content-type': 'application/json' })
      response.end(JSON.stringify({ metadata: { warnings: [{ code: 'unknown-station', message: 'none' }] }, values: [] }))
    }
    const { text, headers } = await failure('/stripes.svg?station=99999&width=640&height=80', 404)

    expect(text).toContain('No station with this id')
    // the place the stripes would have taken
    expect(text).toContain('width="640" height="80"')
    expect(headers.get('cache-control')).toBe('public, max-age=300')
    expect(headers.get('etag')).toBeNull()
  })

  it('answers a station of DWD whose listing the lookup went without with a 502, which is asked for again', async () => {
    answer = (_request, response) => {
      response.writeHead(200, { 'content-type': 'application/json' })
      response.end(JSON.stringify({ metadata: { warnings: [{ code: 'unknown-station', message: 'none' }, { code: 'file-skipped', message: 'skipped' }] }, values: [] }))
    }
    const { headers } = await failure('/stripes.svg?station=02290', 502)

    expect(headers.get('cache-control')).toBe('no-store')
    expect(headers.get('retry-after')).toBe('30')
  })

  it('answers a failure of the backend with the status it has and a picture, not kept', async () => {
    answer = (_request, response) => {
      response.writeHead(503, { 'content-type': 'application/problem+json', 'retry-after': '12' })
      response.end(JSON.stringify({ type: 'urn:wetterdienst:problem:upstream-failed', title: 'Bad Gateway', status: 503, detail: 'The provider is down.' }))
    }
    const { text, headers } = await failure('/stripes.svg?station=02290', 503)

    expect(text).toContain('try again later')
    expect(headers.get('cache-control')).toBe('no-store')
  })

  it('answers a backend that cannot be reached with a 502 and a picture', async () => {
    config.apiBase = `${closed}/api`
    const { headers } = await failure('/stripes.svg?station=02290', 502)

    expect(headers.get('cache-control')).toBe('no-store')
  })

  it('answers a backend that answers a web page with a 502 and a picture, as an outage never reads as no data', async () => {
    answer = (_request, response) => {
      response.writeHead(200, { 'content-type': 'text/html' })
      response.end('<html>Error</html>')
    }
    await failure('/stripes.svg?station=02290', 502)
  })

  it.each([
    ['station=', 'station'],
    ['', 'station'],
    ['station=abcdef', 'station'],
    ['station=1234567', 'station'],
    ['station=02290&kind=wind', 'kind'],
    ['station=02290&provider=dwd&network=mosmix', 'network'],
    ['station=02290&provider=metno', 'provider'],
    ['station=02290&width=99', 'width'],
    ['station=02290&width=4001', 'width'],
    ['station=02290&height=19', 'height'],
    ['station=02290&height=wide', 'height'],
    ['station=02290&start_year=abc', 'start_year'],
    ['station=02290&start_year=2000&end_year=2000', 'end_year'],
    ['station=02290&start_year=2000&end_year=1990', 'end_year'],
    [`station=02290&label=${'x'.repeat(600)}`, 'label'],
  ])('answers /stripes.svg?%s with a 422 and a picture, asking the backend nothing', async (query, parameter) => {
    const { text } = await failure(`/stripes.svg?${query}`, 422)

    // the picture names the parameter that is wrong, not what was written in it
    expect(text).toContain(`Invalid parameter: ${parameter}`)
    expect(seen).toHaveLength(0)
  })

  it('writes no value of the request into the picture of a failure', async () => {
    const { text } = await failure(`/stripes.svg?station=${encodeURIComponent('<script>alert(1)</script>')}&kind=%3Csvg%3E&width=640&height=80`, 422)

    expect(text).not.toContain('script')
    expect(text).not.toContain('alert')
    expect(text.match(/<svg/g)).toHaveLength(1)
  })

  it('draws the failure at the default size where the size asked for is none', async () => {
    const { text } = await failure('/stripes.svg?station=x&width=99999&height=abc', 422)

    expect(text).toContain('width="1600" height="200"')
  })
})

/** The answer of the backend that says DWD's server went without a listing: an outage, which passes */
const OUTAGE = { metadata: { warnings: [{ code: 'unknown-station', message: 'none' }, { code: 'file-skipped', message: 'skipped' }] }, values: [] }

function answerWith(status: number, body: unknown) {
  answer = (_request, response) => {
    response.writeHead(status, { 'content-type': 'application/json' })
    response.end(JSON.stringify(body))
  }
}

describe('what the server keeps (GH-4581, the review of the first version)', () => {
  it.each([
    ['an outage that lists no directory', OUTAGE],
    ['an answer with no rows', { metadata: { warnings: [{ code: 'file-skipped', message: 'skipped' }] }, values: [] }],
    ['an answer with no rows and no warning', { metadata: { warnings: [] }, values: [] }],
  ])('does not keep %s: the next request reads the backend again, and is the picture once it has recovered', async (_name, outage) => {
    answerWith(200, outage)
    const failed = await raw(QUERY)
    expect(failed.status).toBeGreaterThanOrEqual(400)
    expect(failed.headers.get('cache-control')).not.toContain('max-age=86400')
    const reads = seen.length

    answer = null
    const recovered = await raw(QUERY)

    expect(recovered.status).toBe(200)
    expect(seen.length).toBeGreaterThan(reads)
    expect(rects(recovered.text)).toHaveLength(YEARS - 1)
  })

  it('does not keep a station list with no station: the name is asked for again', async () => {
    answer = (_request, response, query) => {
      response.writeHead(200, { 'content-type': 'application/json' })
      response.end(JSON.stringify(response.req.url?.includes('/api/stations') ? { stations: [] } : valuesAnswer(RECORD)))
      void query
    }
    expect((await raw(QUERY)).text).toContain('Climate stripes of 02290: ')
    answer = null
    expect((await raw(QUERY)).text).toContain('Climate stripes of Hohenpeißenberg (02290)')
  })

  it('keeps data: a station is read once, though the next request is for another window', async () => {
    await raw(QUERY)
    const reads = seen.length
    await raw(`${QUERY}&start_year=1950`)
    expect(seen).toHaveLength(reads)
  })

  it('remembers a station that is not there for 5 minutes, so that a loop over ids costs the backend one read each, and asks again after them', async () => {
    vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-12-01T10:00:00Z') })
    try {
      await mount()
      answerWith(200, { metadata: { warnings: [{ code: 'unknown-station', message: 'none' }] }, values: [] })
      expect((await raw('/stripes.svg?station=99999')).status).toBe(404)
      const reads = seen.length
      expect((await raw('/stripes.svg?station=99999&width=500&label=x')).status).toBe(404)
      expect((await raw('/stripes.svg?station=99999')).status).toBe(404)
      expect(seen).toHaveLength(reads)
      // another station is asked for
      expect((await raw('/stripes.svg?station=99998')).status).toBe(404)
      expect(seen.length).toBeGreaterThan(reads)
      // it appears in the list after the 5 minutes
      answer = null
      vi.setSystemTime(new Date('2026-12-01T10:05:01Z'))
      expect((await raw('/stripes.svg?station=99999')).status).toBe(200)
    }
    finally {
      vi.useRealTimers()
    }
  })

  it('remembers a station that is not there for the kind that was asked for only: DWD lists other stations for the precipitation than for the temperature', async () => {
    // 00048 has an annual precipitation and no annual temperature
    answer = (request, response) => {
      const url = new URL(request.url ?? '/', 'http://backend')
      response.writeHead(200, { 'content-type': 'application/json' })
      const precipitation = url.searchParams.get('parameters')!.includes('precipitation')
      if (url.pathname === '/api/stations')
        response.end(JSON.stringify({ stations: [{ ...STATION, station_id: '00048' }] }))
      else if (precipitation)
        response.end(JSON.stringify(valuesAnswer(RECORD, { parameter: 'precipitation_amount', unit: 'mm' })))
      else
        response.end(JSON.stringify({ metadata: { warnings: [{ code: 'unknown-station', message: 'none' }] }, values: [] }))
    }
    expect((await raw('/stripes.svg?station=00048&kind=temperature')).status).toBe(404)
    const reads = seen.length

    // the precipitation of the same station is read, and is a picture
    expect((await raw('/stripes.svg?station=00048&kind=precipitation')).status).toBe(200)
    expect(seen.length).toBeGreaterThan(reads)
    // the temperature stays not found, from the memory of that kind
    const again = seen.length
    expect((await raw('/stripes.svg?station=00048&kind=temperature&width=500')).status).toBe(404)
    expect(seen).toHaveLength(again)
  })

  it('remembers it the other way round too: a precipitation that is not there leaves the temperature of the station to be read', async () => {
    answer = (request, response) => {
      const url = new URL(request.url ?? '/', 'http://backend')
      response.writeHead(200, { 'content-type': 'application/json' })
      const precipitation = url.searchParams.get('parameters')!.includes('precipitation')
      if (url.pathname === '/api/stations')
        response.end(JSON.stringify({ stations: [{ ...STATION, station_id: '00049' }] }))
      else if (precipitation)
        response.end(JSON.stringify({ metadata: { warnings: [{ code: 'unknown-station', message: 'none' }] }, values: [] }))
      else
        response.end(JSON.stringify(valuesAnswer(RECORD)))
    }
    expect((await raw('/stripes.svg?station=00049&kind=precipitation')).status).toBe(404)
    const reads = seen.length
    expect((await raw('/stripes.svg?station=00049&kind=temperature')).status).toBe(200)
    expect(seen.length).toBeGreaterThan(reads)
  })

  it('answers a body that is no answer (null, a number, a list) as a 502 image, never the JSON of an error, and keeps none of it', async () => {
    for (const body of [null, 7, [], 'text']) {
      answerWith(200, body)
      const { status, text, headers } = await raw(QUERY)
      expect(status, JSON.stringify(body)).toBe(502)
      expect(headers.get('content-type')).toBe('image/svg+xml; charset=utf-8')
      expect(headers.get('cache-control')).toBe('no-store')
      expect(text).toMatch(/^<svg xmlns=/)
      expect(text).toContain('Climate stripes unavailable')
    }
    answer = null
    expect((await raw(QUERY)).status).toBe(200)
  })
})

describe('the window without an end_year', () => {
  /** The record of the station to 2021, which the year of the test's clock is still running in */
  const RUNNING = recordOf(FIRST, 2021, year => 8 + 0.02 * (year - FIRST), [GAP])

  function recordAnswer() {
    answer = (_request, response) => {
      response.writeHead(200, { 'content-type': 'application/json' })
      response.end(JSON.stringify(response.req.url?.includes('/api/stations') ? { stations: [STATION] } : valuesAnswer(RUNNING)))
    }
  }

  it('ends with the last complete year, the one before this year: a running year with a value is no stripe', async () => {
    await mount({ now: () => new Date('2021-06-15T00:00:00Z') })
    recordAnswer()
    const open = rects((await raw(`/stripes.svg?station=02290&width=1210&height=100`)).text)
    // 1900 to 2020, 121 years of 10 px, one blank
    expect(open.at(-1)).toMatchObject({ x: 1200 })
    expect(open).toHaveLength(YEARS - 1)
    // end_year says so for itself: the running year is drawn where it is asked for
    const asked = rects((await raw(`/stripes.svg?station=02290&width=1220&height=100&end_year=2021`)).text)
    expect(asked.at(-1)).toMatchObject({ x: 1210 })
    expect(asked).toHaveLength(YEARS)
  })

  it('has the colours of the whole record whichever end it has', async () => {
    await mount({ now: () => new Date('2021-06-15T00:00:00Z') })
    recordAnswer()
    const open = rects((await raw(`/stripes.svg?station=02290&width=1210&height=100`)).text)
    const asked = rects((await raw(`/stripes.svg?station=02290&width=1220&height=100&end_year=2021`)).text)
    expect(open.map(rect => rect.fill)).toEqual(asked.slice(0, open.length).map(rect => rect.fill))
  })

  it('follows the data as a year ends: the year after, the last stripe is the year that has just ended', async () => {
    await mount({ now: () => new Date('2022-01-02T00:00:00Z') })
    recordAnswer()
    const { text } = await raw('/stripes.svg?station=02290&width=1220&height=100')

    expect(rects(text).at(-1)).toMatchObject({ x: 1210 })
    expect(text).toContain('1900 to 2021')
  })

  it('stops where the record does where that is before the last complete year', async () => {
    await mount({ now: () => new Date('2040-01-01T00:00:00Z') })
    const { text } = await raw(QUERY)

    expect(text).toContain('1900 to 2020')
  })

  it('refuses a start_year that is not before the last complete year, as a window with fewer than two years', async () => {
    await mount({ now: () => new Date('2021-06-15T00:00:00Z') })
    const { status, text } = await raw('/stripes.svg?station=02290&start_year=2020')

    expect(status).toBe(400)
    expect(text).toContain('Fewer than two years with data in this window')
    expect(seen).toHaveLength(0)
  })

  it('takes an end_year that is asked for as it is', async () => {
    await mount({ now: () => new Date('2021-06-15T00:00:00Z') })
    const { text } = await raw('/stripes.svg?station=02290&start_year=1990&end_year=2000&width=110&height=100')

    expect(rects(text)).toHaveLength(11)
  })
})

describe('what is in the picture of what the backend wrote', () => {
  const HOSTILE = '</title><script>alert(1)</script>]]>&"\'<!-- \u0001\u0008\u000B￾￿\uD800 \u0085 end'
  /** Whether every character of the text is one XML allows in a document (`Char`), a lone surrogate being none */
  const onlyXmlChars = (text: string) => Array.from(text).every((character) => {
    const code = character.codePointAt(0)!
    return code === 0x9 || code === 0xA || code === 0xD || (code >= 0x20 && code <= 0xD7FF) || (code >= 0xE000 && code <= 0xFFFD) || (code >= 0x10000 && code <= 0x10FFFF)
  })

  function hostile() {
    answer = (request, response) => {
      response.writeHead(200, { 'content-type': 'application/json' })
      if (request.url?.includes('/api/stations')) {
        response.end(JSON.stringify({ stations: [{ ...STATION, name: `Name ${HOSTILE}` }] }))
        return
      }
      const body = valuesAnswer(RECORD, { provider: { attribution: `Source ${HOSTILE}`, license: { name: `Licence ${HOSTILE}`, url: 'x', spdx_id: 'x' } } })
      response.end(JSON.stringify(body))
    }
  }

  it('is written as text: the title and the description hold what the backend wrote, escaped, and nothing opens a tag', async () => {
    hostile()
    const { status, text } = await raw(QUERY)

    expect(status).toBe(200)
    expect(text).not.toContain('<script')
    expect(text).not.toContain('</title><script')
    expect(text).not.toContain('<!--')
    expect(text.match(/<title/g)).toHaveLength(1)
    expect(text.match(/<desc/g)).toHaveLength(1)
    expect(text).toContain('<title id="title">Climate stripes of Name &lt;/title&gt;&lt;script&gt;alert(1)&lt;/script&gt;]]&gt;&amp;&quot;&apos;&lt;!-- ')
    expect(text).toContain('Source &lt;/title&gt;&lt;script&gt;alert(1)&lt;/script&gt;]]&gt;&amp;&quot;&apos;&lt;!-- ')
    expect(text).toContain('(Licence &lt;/title&gt;')
  })

  it('holds no character XML does not allow (controls, U+FFFE, U+FFFF, a lone surrogate): the document is well-formed', async () => {
    hostile()
    const { text } = await raw(`${QUERY}&label=${encodeURIComponent(`label ${HOSTILE.replace('\uD800', '')}`)}`)

    expect(onlyXmlChars(text)).toBe(true)
    // the text around them is kept
    expect(text).toContain(' end (02290): ')
    expect(text).toContain('label ')
  })

  it('does the same for the failure image, whose detail is the route\'s own, and for a label that is all controls', async () => {
    const { text } = await raw('/stripes.svg?station=02290&label=%01%02%03')

    expect(onlyXmlChars(text)).toBe(true)
    expect(text).not.toContain('<text')
  })
})

describe('the headers of an image', () => {
  it.each([
    ['the picture', QUERY, 200],
    ['a failure', '/stripes.svg?station=02290&kind=wind', 422],
  ])('are a policy that lets nothing run in %s, and nosniff', async (_name, path, status) => {
    const { headers, status: got } = await raw(path)

    expect(got).toBe(status)
    expect(headers.get('content-security-policy')).toBe('default-src \'none\'; style-src \'unsafe-inline\'')
    expect(headers.get('x-content-type-options')).toBe('nosniff')
  })

  it('are on a 304 too', async () => {
    const etag = (await raw(QUERY)).headers.get('etag')!
    const { status, headers } = await raw(QUERY, { 'if-none-match': etag })

    expect(status).toBe(304)
    expect(headers.get('content-security-policy')).toBe('default-src \'none\'; style-src \'unsafe-inline\'')
    expect(headers.get('x-content-type-options')).toBe('nosniff')
  })
})

describe('the queue of the route', () => {
  /** The reads of the backend of DWD that wait for the test to answer them */
  let held: Array<() => void> = []

  function holdDwd() {
    held = []
    answer = (request, response, query) => {
      const url = new URL(request.url ?? '/', 'http://backend')
      const send = (status: number, body: unknown) => {
        response.writeHead(status, { 'content-type': 'application/json' })
        response.end(JSON.stringify(body))
      }
      if (query.get('provider') === 'dwd')
        held.push(() => respondDefault(url, send))
      else
        respondDefault(url, send)
    }
  }

  /** Answers what is held, and what then comes to be, until `done` */
  function release<T>(done: Promise<T>): Promise<T> {
    answer = null
    const timer = setInterval(() => held.splice(0).forEach(answerHeld => answerHeld()), 10)
    return done.finally(() => clearInterval(timer))
  }

  it('is a small one of its own: a client that asks for many stations gets the 503 image with a Retry-After, and the annual values of GHCN are still answered', async () => {
    holdDwd()
    const pending = Array.from({ length: 30 }, (_, index) => raw(`/stripes.svg?station=${String(100 + index).padStart(5, '0')}`))
    await vi.waitFor(() => expect(held.length).toBeGreaterThanOrEqual(2))
    // the picture's reads that wait: 2 run and 8 wait, the others are refused at once
    const refused = (await Promise.all(pending.map(read => Promise.race([read, new Promise<null>(resolve => setTimeout(resolve, 300, null))])))).filter(Boolean)
    expect(refused.length).toBeGreaterThanOrEqual(15)
    for (const result of refused) {
      expect(result!.status).toBe(503)
      expect(result!.headers.get('retry-after')).toBe('10')
      expect(result!.headers.get('cache-control')).toBe('no-store')
      expect(result!.headers.get('content-type')).toBe('image/svg+xml; charset=utf-8')
      expect(result!.text).toContain('try again later')
    }

    // the queue of the map and the page has all its places
    const ghcn = await raw('/_ghcn/annual?kind=temperature&station=USW00000001')
    expect(ghcn.status).toBe(200)
    expect(JSON.parse(ghcn.text).series.station_id).toBe('USW00000001')
    // the picture of a station of GHCN waits in the route's queue as well: it is the picture's own, whatever it reads
    expect((await raw('/stripes.svg?provider=noaa&station=USW00000002')).status).toBe(503)

    const all = await release(Promise.all(pending))
    expect(all.some(result => result.status === 200)).toBe(true)
  })

  it('refuses the name\'s lookup too where the queue is full, instead of drawing the picture without the name', async () => {
    // the years of the station are held (the answer for the list of stations has none, so it is not), and the queue is filled with other stations
    answer = (request, response) => {
      response.writeHead(200, { 'content-type': 'application/json' })
      response.end(JSON.stringify(request.url?.includes('/api/stations') ? { stations: [] } : valuesAnswer(RECORD)))
    }
    expect((await raw(QUERY)).status).toBe(200)
    const reads = seen.length

    holdDwd()
    const others = Array.from({ length: 12 }, (_, index) => raw(`/stripes.svg?station=${String(200 + index).padStart(5, '0')}`))
    await vi.waitFor(() => expect(held.length).toBeGreaterThanOrEqual(2))
    await new Promise(resolve => setTimeout(resolve, 100))
    const { status, headers } = await raw(QUERY)

    // the years come from the memory, the name is a read that finds no place
    expect(status).toBe(503)
    expect(headers.get('retry-after')).toBe('10')
    expect(seen.length).toBeGreaterThan(reads)
    await release(Promise.all(others))
  })

  it('has a queue the tests may give: a read waits for its turn in it', async () => {
    const { createLimiter } = await import('../../server/utils/ttlCache')
    const queue = createLimiter(1, { maxWaiting: 0 })
    await mount({ queue })
    holdDwd()
    const first = raw('/stripes.svg?station=00001')
    await vi.waitFor(() => expect(held.length).toBe(1))
    // one place, and none to wait in: the second read of the same request (the name) and any other request are refused
    expect((await raw('/stripes.svg?station=00002')).status).toBe(503)
    await release(first)
  })

  it('runs 2 reads at once and lets 8 wait: of 11 concurrent reads the 11th is refused with the 503 image, and 2 are at the backend', async () => {
    // the names of 11 stations are held in memory, their years are not: each request is one read
    answer = (request, response) => {
      response.writeHead(200, { 'content-type': 'application/json' })
      response.end(JSON.stringify(request.url?.includes('/api/stations') ? { stations: [STATION] } : OUTAGE))
    }
    const ids = Array.from({ length: 11 }, (_, index) => String(300 + index).padStart(5, '0'))
    for (const id of ids)
      expect((await raw(`/stripes.svg?station=${id}`)).status).toBe(502)

    holdDwd()
    const settled: Array<{ id: string, status: number, retryAfter: string | null }> = []
    const pending = ids.map(id => raw(`/stripes.svg?station=${id}`).then((result) => {
      settled.push({ id, status: result.status, retryAfter: result.headers.get('retry-after') })
      return result
    }))
    await vi.waitFor(() => expect(settled).toHaveLength(1))
    await new Promise(resolve => setTimeout(resolve, 150))

    // only the 11th read found no place; 2 of the 10 others run, and 8 wait
    expect(settled).toEqual([{ id: ids[10], status: 503, retryAfter: '10' }])
    expect(held).toHaveLength(2)
    await release(Promise.all(pending))
  })

  it('answers a failure of its own that it does not know (here an answer of GHCN that is not what the route reads) as a 502 image, never JSON, kept by nobody', async () => {
    const log = vi.spyOn(console, 'error').mockImplementation(() => {})
    try {
      await mount({ annual: async () => ({ metadata: {}, series: {}, values: 7 }) })
      const { status, text, headers } = await raw('/stripes.svg?provider=noaa&station=USW00000001', { 'x-request-id': 'unexpected-1' })

      expect(status).toBe(502)
      expect(headers.get('content-type')).toBe('image/svg+xml; charset=utf-8')
      expect(headers.get('cache-control')).toBe('no-store')
      expect(headers.get('retry-after')).toBe('30')
      expect(text).toMatch(/^<svg xmlns=/)
      expect(text).toContain('something unexpected')
      // what went wrong is in the log, with the request's id, and in no part of the image
      expect(log.mock.calls.flat().some(argument => String(argument).includes('unexpected-1'))).toBe(true)
      expect(text).not.toContain('TypeError')
    }
    finally {
      log.mockRestore()
    }
  })
})

describe('the last complete year at the turn of a year, wherever the server is', () => {
  const OLD_TZ = process.env.TZ
  afterEach(() => {
    if (OLD_TZ === undefined)
      delete process.env.TZ
    else
      process.env.TZ = OLD_TZ
  })

  /** A zone 13 hours east of UTC: where it is already 1 January 2027 while it is 31 December 2026 in UTC */
  function inAuckland() {
    process.env.TZ = 'Pacific/Auckland'
    // the test means nothing where the zone did not change, so it says so
    expect(new Date('2026-12-31T23:30:00Z').getFullYear(), 'the process did not take the zone').toBe(2027)
  }

  it('is the year before the year in UTC, not the year before the one on the local clock', async () => {
    const { stripesLastCompleteYear } = await import('../../server/utils/stripesSvg')
    inAuckland()

    expect(stripesLastCompleteYear(new Date('2026-12-31T23:30:00Z'))).toBe(2025)
    expect(stripesLastCompleteYear(new Date('2027-01-01T00:00:00Z'))).toBe(2026)
  })

  it('ends the picture of a station with it: 2025 at 23:30 UTC on 31 December 2026, though the record holds 2026', async () => {
    inAuckland()
    await mount({ now: () => new Date('2026-12-31T23:30:00Z') })
    const record = recordOf(FIRST, 2026, year => 8 + 0.02 * (year - FIRST), [GAP])
    answer = (request, response) => {
      response.writeHead(200, { 'content-type': 'application/json' })
      response.end(JSON.stringify(request.url?.includes('/api/stations') ? { stations: [STATION] } : valuesAnswer(record)))
    }
    const { text } = await raw('/stripes.svg?station=02290&width=1260&height=100')

    expect(text).toContain('1900 to 2025')
    expect(rects(text).at(-1)).toMatchObject({ x: 1250 })
  })
})
