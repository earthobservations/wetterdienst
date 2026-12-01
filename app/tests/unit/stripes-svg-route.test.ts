import type { IncomingMessage, Server, ServerResponse } from 'node:http'
import type { AddressInfo } from 'node:net'
import { createServer } from 'node:http'
import { createRequire } from 'node:module'
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { STRIPE_PALETTES, stripeColour } from '../../app/utils/stripes-look'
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
let mount: (options?: { annual?: (...args: any[]) => Promise<unknown> }) => Promise<void>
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
  if (url.pathname === '/api/values') {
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
  const { createAnnualSource } = await import('../../server/utils/ghcnRoutes')
  const { backendReader } = await import('../../server/utils/ghcnStripes')
  backendServer = createServer(backendHandler)
  backend = await listen(backendServer)
  const deadServer = createServer()
  closed = await listen(deadServer)
  await close(deadServer)

  // each test has a route of its own, so that what one cached is not served to the next
  mount = async ({ annual } = {}) => {
    const router = h3.createApp()
    router.use('/stripes.svg', stripesSvgHandler({ annual: annual as never ?? createAnnualSource({ reader: backendReader }) }))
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
    expect(annual.mock.calls[0]).toEqual([`${backend}/api`, expect.any(String), { kind: 'temperature', station: 'GM000010147', unitTargets: { temperature: 'degree_celsius' } }, expect.any(AbortSignal)])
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
