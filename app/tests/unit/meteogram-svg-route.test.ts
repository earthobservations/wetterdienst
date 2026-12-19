import type { IncomingMessage, Server, ServerResponse } from 'node:http'
import type { AddressInfo } from 'node:net'
import { readFile } from 'node:fs/promises'
import { createServer } from 'node:http'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { STATIC_CHART_THEMES } from '../../app/utils/chart-theme'
import { meteogramValuesQuery } from '../../app/utils/meteogram'
import { FORECAST_UNITS, forecastValues } from '../helpers/meteogram-forecast'

// `GET /meteogram.svg` (GH-4583), run for real on an h3 server with Nitro's auto-imports given as globals, and the backend a server of this test that
// answers as its `/api/stations` and `/api/values` do: what a README's image proxy sees is read off a real response, and what the backend is asked is noted.
const nuxtRequire = createRequire(createRequire(import.meta.url).resolve('nuxt/package.json'))
const h3 = nuxtRequire('h3') as typeof import('h3')

const config = { apiBase: '' }
let backendServer: Server
const mounted: Server[] = []
let mount: (options?: { now?: () => Date, queue?: unknown, reader?: unknown, symbols?: unknown, drawQueue?: unknown, drawChart?: unknown }) => Promise<void>
let app: string
let backend: string
let closed: string

interface Seen { path: string, query: URLSearchParams, requestId: string | undefined }
const seen: Seen[] = []
type Answer = (request: IncomingMessage, response: ServerResponse, query: URLSearchParams) => void
let answer: Answer | null = null

/** The run of the fixture: MOSMIX-L's 03 UTC run, and the clock of the tests two hours after it */
const ISSUE = '2026-12-01T03:00:00+00:00'
const ISSUE_MS = Date.parse(ISSUE)
const HOUR = 3_600_000
const RUN = 6 * HOUR
const NOW = ISSUE_MS + 2 * HOUR
let clock = NOW
/** The next run's issue, which a later answer of the backend names */
const NEXT_ISSUE = '2026-12-01T09:00:00+00:00'

/** Hamburg-Fuhlsbüttel, as `/api/stations` lists it */
const STATION = { station_id: '10147', name: 'HAMBURG-FU.', latitude: 53.63, longitude: 10.0 }

/** What the backend is made to say; every test starts from the whole answer */
const state = {
  station: { ...STATION } as Record<string, unknown> | null,
  issue: ISSUE as string | null,
  stationWarnings: [] as Array<{ code: string }>,
  valuesWarnings: [] as Array<{ code: string }>,
  attribution: 'Source: Deutscher Wetterdienst' as unknown,
  license: { name: 'Creative Commons Attribution 4.0 International' } as unknown,
  rows: null as unknown[] | null,
  units: null as Record<string, string> | null,
}

// the forecast of the run: hourly from the hour after its issue, with a weather code, as MOSMIX-L has
const START = '2026-12-01T04:00:00+00:00'
const ROWS = (() => {
  const rows: unknown[] = forecastValues({ start: START, hours: 240 })
  const t0 = Date.parse(START)
  for (let h = 0; h <= 240; h++) {
    const rain = h >= 40 && h < 50
    rows.push({ station_id: '10384', resolution: 'hourly', dataset: 'large', parameter: 'weather_significant', timestamp: new Date(t0 + h * HOUR).toISOString().replace('Z', '+00:00'), value: rain ? 61 : h % 24 > 20 ? 0 : 3, quality_flags: null })
  }
  return rows
})()

function respond(response: ServerResponse, status: number, body: unknown, type = 'application/json') {
  response.writeHead(status, { 'content-type': type })
  response.end(typeof body === 'string' ? body : JSON.stringify(body))
}

function stationsAnswer() {
  return { metadata: { warnings: state.stationWarnings }, stations: state.station ? [state.station] : [] }
}

function valuesAnswer() {
  return {
    metadata: {
      data_updated_at: state.issue,
      provider: { attribution: state.attribution, license: state.license },
      parameters: [...Object.entries(state.units ?? FORECAST_UNITS), ['weather_significant', 'sign [0..95]']].map(([name, unit_symbol]) => ({ name, unit: 'unit', unit_symbol })),
      warnings: state.valuesWarnings,
    },
    values: state.rows ?? ROWS,
  }
}

function backendHandler(request: IncomingMessage, response: ServerResponse): void {
  const url = new URL(request.url ?? '/', 'http://backend')
  seen.push({ path: url.pathname, query: url.searchParams, requestId: request.headers['x-request-id'] as string | undefined })
  if (answer) {
    answer(request, response, url.searchParams)
    return
  }
  respondDefault(response, url)
}

function respondDefault(response: ServerResponse, url: URL): void {
  if (url.pathname === '/api/stations')
    respond(response, 200, stationsAnswer())
  else if (url.pathname === '/api/values')
    respond(response, 200, valuesAnswer())
  else
    respond(response, 404, { type: 'urn:wetterdienst:problem:not-found', title: 'Not Found', status: 404, detail: 'Not Found' })
}

const UNKNOWN = { metadata: { warnings: [{ code: 'unknown-station' }] }, stations: [] }

async function raw(path: string, headers: Record<string, string> = {}) {
  const response = await fetch(`${app}${path}`, { headers })
  const text = await response.text()
  return { status: response.status, headers: response.headers, text }
}

const listen = (server: Server) => new Promise<string>(resolve => server.listen(0, '127.0.0.1', () => resolve(`http://127.0.0.1:${(server.address() as AddressInfo).port}`)))
const close = (server: Server) => new Promise<void>(resolve => server.close(() => resolve()))

const reads = (path?: string) => seen.filter(read => path === undefined || read.path === `/api${path}`)
/** The files of the symbols, from the folder of the app, which the server reads from its bundle */
const symbolFiles = async (symbol: string, dark: boolean) => readFile(fileURLToPath(new URL(`../../public/yr-symbols/${dark ? 'darkmode' : 'lightmode'}/${symbol}.svg`, import.meta.url)), 'utf8')

/** A station of an id, for a test that needs many: the backend knows every id that is five digits */
const station = (index: number) => String(20000 + index)

/** The tags of a document are all closed in order, and an `&` begins an entity of the five XML has: the document is well-formed text */
function wellFormed(svg: string): boolean {
  if (/&(?!(?:amp|lt|gt|quot|apos);)/.test(svg))
    return false
  const stack: string[] = []
  for (const part of svg.split('<').slice(1)) {
    const tag = part.slice(0, part.indexOf('>'))
    const name = tag.replace(/^\//, '').split(/[\s/]/)[0]!
    if (tag.startsWith('!') || tag.endsWith('/'))
      continue
    if (tag.startsWith('/')) {
      if (stack.pop() !== name)
        return false
    }
    else {
      stack.push(name)
    }
  }
  return stack.length === 0
}

/** Whether every character of a text is one XML 1.0 allows in a document */
function onlyXmlChars(text: string): boolean {
  return Array.from(text).every((character) => {
    const code = character.codePointAt(0)!
    return code === 0x9 || code === 0xA || code === 0xD || (code >= 0x20 && code <= 0xD7FF && code !== 0x7F && !(code >= 0x80 && code <= 0x9F)) || (code >= 0xE000 && code <= 0xFFFD) || (code >= 0x10000 && code <= 0x10FFFF)
  })
}

const decode = (text: string | undefined) => text?.replaceAll('&lt;', '<').replaceAll('&gt;', '>').replaceAll('&quot;', '"').replaceAll('&apos;', '\'').replaceAll('&amp;', '&')
const titleOf = (svg: string) => decode(/<title id="title">([^<]*)<\/title>/.exec(svg)?.[1])
const descOf = (svg: string) => decode(/<desc id="desc">([^<]*)<\/desc>/.exec(svg)?.[1])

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
  const { meteogramSvgHandler } = await import('../../server/utils/meteogramSvg')
  const { createAnnualSource, ghcnAnnualHandler } = await import('../../server/utils/ghcnRoutes')
  const { backendReader } = await import('../../server/utils/ghcnStripes')
  backendServer = createServer(backendHandler)
  backend = await listen(backendServer)
  const deadServer = createServer()
  closed = await listen(deadServer)
  await close(deadServer)

  // each test has a route of its own, so that what one kept is not served to the next
  mount = async ({ now, queue, reader, symbols, drawQueue, drawChart } = {}) => {
    const router = h3.createApp()
    router.use('/meteogram.svg', meteogramSvgHandler({ now: now ?? (() => new Date(clock)), symbols: (symbols as never) ?? symbolFiles, ...(queue ? { queue: queue as never } : {}), ...(reader ? { reader: reader as never } : {}), ...(drawQueue ? { drawQueue: drawQueue as never } : {}), ...(drawChart ? { drawChart: drawChart as never } : {}) }))
    // the route of the map and the page, to see what the image's reads do to it
    router.use('/_ghcn/annual', ghcnAnnualHandler({ source: createAnnualSource({ reader: backendReader }) }))
    const server = createServer(h3.toNodeListener(router))
    mounted.push(server)
    app = await listen(server)
  }
})

beforeEach(async () => {
  seen.length = 0
  answer = null
  clock = NOW
  Object.assign(state, { station: { ...STATION }, issue: ISSUE, stationWarnings: [], valuesWarnings: [], attribution: 'Source: Deutscher Wetterdienst', license: { name: 'Creative Commons Attribution 4.0 International' }, rows: null, units: null })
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

describe('the image of a station', () => {
  it('is an SVG that nothing runs in: the headers of an image, the request\'s id, an ETag, and a body that is well-formed text', async () => {
    const { status, headers, text } = await raw('/meteogram.svg?station=10147', { 'x-request-id': 'req-1' })

    expect(status).toBe(200)
    expect(headers.get('content-type')).toBe('image/svg+xml; charset=utf-8')
    expect(headers.get('content-security-policy')).toBe('default-src \'none\'; style-src \'unsafe-inline\'')
    expect(headers.get('x-content-type-options')).toBe('nosniff')
    expect(headers.get('x-request-id')).toBe('req-1')
    expect(headers.get('etag')).toMatch(/^"[\w-]{27}"$/)
    expect(text).toMatch(/^<svg xmlns="http:\/\/www\.w3\.org\/2000\/svg" /)
    expect(wellFormed(text)).toBe(true)
    expect(onlyXmlChars(text)).toBe(true)
    // nothing that loads, runs or points elsewhere
    expect(text).not.toMatch(/<script|<foreignObject|<image|<iframe|@import|javascript:|\son\w+=|href="(?!#)/i)
  })

  it('names the station, the run and the credits, in text and in its title and description', async () => {
    const { text } = await raw('/meteogram.svg?station=10147')

    expect(titleOf(text)).toBe('Forecast chart for HAMBURG-FU.')
    expect(text).toContain('>HAMBURG-FU.')
    expect(text).toContain('(10147)')
    // the credit line of the provider, as its answer says it, the product and the run (UTC, in the language's format), and Yr's credit that its licence asks for
    expect(text).toContain('Source: Deutscher Wetterdienst · DWD MOSMIX · Model run: 01/12/2026, 03:00 UTC')
    expect(text).toContain('Weather symbols © 2015 Yr/NRK, CC BY 4.0.')
    const description = descOf(text)!
    expect(description).toMatch(/^Forecast from \S+ \S+ to \S+ \S+\. Temperature from -?[\d.]+ to -?[\d.]+ °C\./)
    expect(description).toContain('Creative Commons Attribution 4.0 International')
    // the page's hint to a view that an image does not have is no part of it
    expect(description).not.toContain('table view')
  })

  it('asks the backend as the page does: the station in the dataset the chart is of, and the values of the chart\'s parameters, in the default units', async () => {
    await raw('/meteogram.svg?station=10147', { 'x-request-id': 'req-2' })

    expect(reads('/stations')).toHaveLength(1)
    expect(Object.fromEntries(reads('/stations')[0]!.query)).toEqual({ provider: 'dwd', network: 'mosmix', parameters: 'hourly/large', stations: '10147' })
    expect(reads('/values')).toHaveLength(1)
    expect(Object.fromEntries(reads('/values')[0]!.query)).toEqual(meteogramValuesQuery('10147', { units: {}, convertUnits: true }))
    // the id of the request goes on to the backend, as for the other image routes
    expect(reads().map(read => read.requestId)).toEqual(['req-2', 'req-2'])
  })

  it('draws the page\'s chart, at 800 px by 48 hours, in the light theme by default, with the symbols inline: one definition for each and one `<use>` for each hour that has it', async () => {
    const { text } = await raw('/meteogram.svg?station=10147')

    expect(text).toMatch(/<svg [^>]*width="800" height="\d+" viewBox="0 0 800 \d+"/)
    // the paper of the theme, and its text
    expect(text).toContain(`<rect width="800" height="`)
    expect(text).toContain(`fill="${STATIC_CHART_THEMES.light.paper}"`)
    const symbols = [...text.matchAll(/<symbol id="(wds-\w+)"/g)].map(match => match[1]!)
    const uses = [...text.matchAll(/<use href="#(wds-\w+)" xlink:href="#\1" x="[\d.]+" y="[\d.]+" width="30" height="30"\/>/g)].map(match => match[1]!)
    expect(symbols.length).toBeGreaterThan(0)
    expect(new Set(symbols).size).toBe(symbols.length)
    expect(uses.length).toBeGreaterThan(symbols.length)
    // every symbol that is placed is defined, and none is defined that is not placed
    expect([...new Set(uses)].sort()).toEqual([...symbols].sort())
    // nothing of ECharts that an image has no use for, and no address that would load a file
    expect(text).not.toContain('wetterdienst-symbol:')
    expect(text).not.toContain('ecmeta_')
    expect(text).not.toMatch(/\bzr\d+-|<style|class=/)
    // the ids of the symbols' own gradients are theirs
    const ids = [...text.matchAll(/\sid="([^"]+)"/g)].map(match => match[1]!)
    expect(new Set(ids).size).toBe(ids.length)
  })

  it('is the dark theme\'s where asked: the paper and the text of the page in dark, and the dark mode of Yr\'s symbols', async () => {
    const light = (await raw('/meteogram.svg?station=10147')).text
    const dark = (await raw('/meteogram.svg?station=10147&theme=dark')).text
    const paper = (svg: string) => /<\/defs><rect [^>]*fill="([^"]+)"/.exec(svg)?.[1]

    expect(paper(light)).toBe(STATIC_CHART_THEMES.light.paper)
    expect(paper(dark)).toBe(STATIC_CHART_THEMES.dark.paper)
    // the text of the dark page is on the grid lines and the labels of the chart, which ECharts writes without spaces
    expect(dark).toContain('rgb(220,227,238)')
    expect(light).toContain('rgb(30,43,66)')
    expect(dark).not.toContain('rgb(30,43,66)')
    // the symbols of the two modes are different files
    const symbolOf = (svg: string) => /<symbol id="wds-04"[^>]*>(.*?)<\/symbol>/.exec(svg)?.[1]
    expect(symbolOf(dark)).toBeDefined()
    expect(symbolOf(dark)).not.toBe(symbolOf(light))
  })

  it('takes the width, the hours, the language and the panels of the request, as the page does its horizon and panels', async () => {
    const wide = (await raw('/meteogram.svg?station=10147&width=1200&hours=240')).text
    const narrow = (await raw('/meteogram.svg?station=10147&width=400&hours=12')).text
    const german = (await raw('/meteogram.svg?station=10147&language=de')).text
    const one = (await raw('/meteogram.svg?station=10147&panels=temp')).text
    const height = (svg: string) => Number(/<svg [^>]*height="(\d+)"/.exec(svg)![1])
    const width = (svg: string) => Number(/<svg [^>]*width="(\d+)"/.exec(svg)![1])

    // the chart is as wide as the hours need, up to what was asked: 240 hours at 10 px an hour, and 12 hours at 22 px at most
    expect(width(wide)).toBe(1200)
    expect(width(narrow)).toBeLessThanOrEqual(400)
    expect(wide.length).toBeGreaterThan(narrow.length)
    // the words of the language: the run, the credits, the axis titles, the weekday and the date as it writes them
    expect(german).toContain('Modellauf')
    expect(german).toContain('Wettersymbole © 2015 Yr/NRK')
    expect(titleOf(german)).toContain('Vorhersage')
    expect(german).toContain('Wind')
    expect(german).not.toContain('Model run')
    // one panel is much lower than five
    expect(height(one)).toBeLessThan(height(wide) / 2)
    expect(one).not.toContain('>Pressure')
  })

  it('keeps an image for what it is made of: another theme, width, hours, language or panels is another image, never the one in the memory', async () => {
    const base = await raw('/meteogram.svg?station=10147')
    for (const query of ['theme=dark', 'width=500', 'hours=24', 'language=de', 'panels=temp', 'panels=temp,wind']) {
      const other = await raw(`/meteogram.svg?station=10147&${query}`)

      expect(other.status, query).toBe(200)
      expect(other.text, query).not.toBe(base.text)
      expect(other.headers.get('etag'), query).not.toBe(base.headers.get('etag'))
    }
    // and each is kept: asked again, the same, with no read of the backend
    const reads = seen.length
    for (const query of ['theme=dark', 'width=500', 'hours=24', 'language=de', 'panels=temp', 'panels=temp,wind'])
      expect((await raw(`/meteogram.svg?station=10147&${query}`)).status).toBe(200)
    expect(seen).toHaveLength(reads)
  })

  it('has the same body for the same request, however often and by whichever process it is drawn: the numbers of ECharts\' ids are not in it', async () => {
    const first = (await raw('/meteogram.svg?station=10147')).text
    await mount()
    const second = (await raw('/meteogram.svg?station=10147')).text
    // a third drawing in the first process, of another size, moves the counter of the charts it has made
    await raw('/meteogram.svg?station=10147&width=700')
    await mount()
    const third = (await raw('/meteogram.svg?station=10147')).text

    expect(second).toBe(first)
    expect(third).toBe(first)
    expect(reads('/values')).toHaveLength(3)
  })

  it('is a few kilobytes: the default image is 60 to 80 kB, and 240 hours at 1,400 px about 200 kB', async () => {
    const { text } = await raw('/meteogram.svg?station=10147')
    const long = (await raw('/meteogram.svg?station=10147&hours=240&width=1400')).text

    expect(text.length).toBeGreaterThan(30_000)
    expect(text.length).toBeLessThan(110_000)
    expect(long.length).toBeLessThan(260_000)
  })

  it('draws no moment "now": an image is the same until the next run, so no line of it moves, whatever the clock of the process or the server says', async () => {
    // the moment of the process is inside the run's hours, as the handler's own clock is: a line for either would be drawn
    vi.useFakeTimers({ toFake: ['Date'], now: Date.parse(START) + 10 * HOUR })
    try {
      const early = (await raw('/meteogram.svg?station=10147')).text
      clock += 3 * HOUR - 1000
      const later = (await raw('/meteogram.svg?station=10147')).text

      expect(later).toBe(early)
      // the orange line of the moment the page draws, as ECharts writes the colour
      expect(early).not.toContain('rgb(234,88,12)')
      expect(early).not.toContain('rgb(251,146,60)')
    }
    finally {
      vi.useRealTimers()
    }
  })

  it('draws the forecast of the answer: the chart\'s series, in the colours of its tones, each as a line or as bars', async () => {
    const { toneColor } = await import('../../app/utils/meteogram-option')
    const { text } = await raw('/meteogram.svg?station=10147')

    for (const tone of ['temp', 'tempMax', 'tempMin', 'dew', 'wind', 'gust', 'pressure', 'cloudTotal', 'cloudMid', 'cloudHigh'] as const)
      expect(text, tone).toContain(`stroke="${toneColor(tone, false)}"`)
    // the rain is bars
    expect(text).toContain(`fill="${toneColor('rain', false)}"`)
  })
})

describe('the run, the ETag and the cache headers', () => {
  const maxAge = (headers: Headers) => Number(/max-age=(\d+)/.exec(headers.get('cache-control')!)![1])

  it('lets a browser and a proxy keep the image until the next run is due, and not a second more', async () => {
    const { headers } = await raw('/meteogram.svg?station=10147')

    // the run was issued at 03:00, the next is due at 09:00, it is 05:00
    expect(headers.get('cache-control')).toBe(`public, max-age=${4 * 3600}`)
  })

  it('has what is left of the run\'s life on every answer from the memory, and a 304 too', async () => {
    const first = await raw('/meteogram.svg?station=10147')
    clock += 90 * 60 * 1000 + 400
    const second = await raw('/meteogram.svg?station=10147&theme=dark')
    const third = await raw('/meteogram.svg?station=10147', { 'if-none-match': first.headers.get('etag')! })

    expect(maxAge(first.headers)).toBe(14_400)
    expect(maxAge(second.headers)).toBe(14_400 - 5400 - 1)
    expect(third.status).toBe(304)
    expect(maxAge(third.headers)).toBe(14_400 - 5400 - 1)
    // never beyond the next run
    expect(clock + maxAge(second.headers) * 1000).toBeLessThanOrEqual(ISSUE_MS + RUN)
  })

  it('keeps the image for the run\'s life and asks the backend once for every view, size, theme and language between two runs', async () => {
    await raw('/meteogram.svg?station=10147')
    clock += 3 * HOUR
    await raw('/meteogram.svg?station=10147')
    await raw('/meteogram.svg?station=10147&theme=dark')
    await raw('/meteogram.svg?station=10147&width=500&hours=24&language=fr&panels=wind,temp')

    expect(reads('/stations')).toHaveLength(1)
    expect(reads('/values')).toHaveLength(1)
  })

  it('reads the backend again when the next run is due and gives the new run: another body, another ETag, and the run in the text', async () => {
    const first = await raw('/meteogram.svg?station=10147')
    clock = ISSUE_MS + RUN + 1000
    state.issue = NEXT_ISSUE
    const second = await raw('/meteogram.svg?station=10147')

    expect(reads('/values')).toHaveLength(2)
    expect(second.status).toBe(200)
    expect(second.headers.get('etag')).not.toBe(first.headers.get('etag'))
    expect(second.text).toContain('Model run: 01/12/2026, 09:00 UTC')
    // the new run's life: until 15:00, which is six hours from its issue less the second that has passed since the old one's end
    expect(maxAge(second.headers)).toBe(RUN / 1000 - 1)
    // a browser that holds the old ETag is given the new image, not a 304
    const revalidated = await raw('/meteogram.svg?station=10147', { 'if-none-match': first.headers.get('etag')! })
    expect(revalidated.status).toBe(200)
  })

  it('keeps an old run for 10 minutes only where the next is due and DWD has not published it: the backend is asked again then, and the image says the old run', async () => {
    const first = await raw('/meteogram.svg?station=10147')
    // 03:00 + 6 h + 1 minute: the next run is due, the backend still has the old
    clock = ISSUE_MS + RUN + 60_000
    const overdue = await raw('/meteogram.svg?station=10147')

    expect(reads('/values')).toHaveLength(2)
    expect(overdue.text).toContain('Model run: 01/12/2026, 03:00 UTC')
    expect(overdue.headers.get('etag')).toBe(first.headers.get('etag'))
    expect(maxAge(overdue.headers)).toBe(600)
    // asked again at once, from the memory: the 10 minutes are not over
    clock += 9 * 60_000
    await raw('/meteogram.svg?station=10147&theme=dark')
    expect(reads('/values')).toHaveLength(2)
    expect(maxAge((await raw('/meteogram.svg?station=10147')).headers)).toBe(60)
    clock += 61_000
    await raw('/meteogram.svg?station=10147')
    expect(reads('/values')).toHaveLength(3)
  })

  it('keeps a forecast whose answer names no run for 5 minutes, and says no run', async () => {
    state.issue = null
    const { headers, text } = await raw('/meteogram.svg?station=10147')

    expect(maxAge(headers)).toBe(300)
    expect(text).not.toContain('Model run')
    clock += 301_000
    await raw('/meteogram.svg?station=10147')
    expect(reads('/values')).toHaveLength(2)
  })

  it('does not trust a run that lies ahead of its clock for more than the 6 hours a run lasts', async () => {
    state.issue = new Date(NOW + 40 * HOUR).toISOString()
    const { headers } = await raw('/meteogram.svg?station=10147')

    expect(maxAge(headers)).toBe(RUN / 1000)
  })

  it('gives the same ETag to the same image and another to another, and a 304 where it is held, with the headers of the image', async () => {
    const light = await raw('/meteogram.svg?station=10147')
    const again = await raw('/meteogram.svg?station=10147')
    const dark = await raw('/meteogram.svg?station=10147&theme=dark')

    expect(again.headers.get('etag')).toBe(light.headers.get('etag'))
    expect(dark.headers.get('etag')).not.toBe(light.headers.get('etag'))
    const etag = light.headers.get('etag')!
    for (const header of [etag, `W/${etag}`, `"other", ${etag}`, '*']) {
      const held = await raw('/meteogram.svg?station=10147', { 'if-none-match': header })
      expect(held.status, header).toBe(304)
      expect(held.text).toBe('')
      expect(held.headers.get('etag')).toBe(etag)
      expect(held.headers.get('content-security-policy')).toBe('default-src \'none\'; style-src \'unsafe-inline\'')
      expect(held.headers.get('x-content-type-options')).toBe('nosniff')
    }
    const other = await raw('/meteogram.svg?station=10147', { 'if-none-match': '"something-else"' })
    expect(other.status).toBe(200)
  })
})

describe('what the request may be', () => {
  async function refused(path: string, parameter: string) {
    const result = await raw(path)
    expect(result.status, path).toBe(422)
    expect(result.headers.get('content-type')).toBe('image/svg+xml; charset=utf-8')
    // a wrong request stays wrong: kept for 5 minutes, and nothing is read for it
    expect(result.headers.get('cache-control')).toBe('public, max-age=300')
    expect(titleOf(result.text), path).toContain('Forecast unavailable')
    expect(result.text).toContain(parameter)
    expect(reads()).toHaveLength(0)
    return result
  }

  it.each([
    ['/meteogram.svg', 'station'],
    ['/meteogram.svg?station=', 'station'],
    ['/meteogram.svg?station=%20%20', 'station'],
    ['/meteogram.svg?station=10147/../x', 'station'],
    ['/meteogram.svg?station=1014 7', 'station'],
    ['/meteogram.svg?station=12345678901234567', 'station'],
    ['/meteogram.svg?station=10147&theme=blue', 'theme'],
    ['/meteogram.svg?station=10147&theme=DARK', 'theme'],
    ['/meteogram.svg?station=10147&width=319', 'width'],
    ['/meteogram.svg?station=10147&width=2401', 'width'],
    ['/meteogram.svg?station=10147&width=wide', 'width'],
    ['/meteogram.svg?station=10147&width=-5', 'width'],
    ['/meteogram.svg?station=10147&width=800.5', 'width'],
    ['/meteogram.svg?station=10147&hours=5', 'hours'],
    ['/meteogram.svg?station=10147&hours=265', 'hours'],
    ['/meteogram.svg?station=10147&hours=all', 'hours'],
    ['/meteogram.svg?station=10147&language=xx', 'language'],
    ['/meteogram.svg?station=10147&language=EN', 'language'],
    ['/meteogram.svg?station=10147&panels=snow', 'panels'],
    ['/meteogram.svg?station=10147&panels=temp,,wind', 'panels'],
    ['/meteogram.svg?station=10147&panels=temp,rain', 'panels'],
  ])('refuses %s with a 422 that names the parameter %s and reads nothing', async (path, parameter) => {
    await refused(path, parameter)
  })

  it('takes the bounds as they are: 320 and 2400 px, 6 and 264 hours, a station of one character and of sixteen', async () => {
    for (const query of ['width=320', 'width=2400', 'hours=6', 'hours=264', 'language=de-hh', 'language=lb', 'panels=cloud,pressure,precip,wind,temp'])
      expect((await raw(`/meteogram.svg?station=10147&${query}`)).status, query).toBe(200)
    for (const id of ['A', 'P0489', 'abc.def-1_2345'])
      expect((await raw(`/meteogram.svg?station=${id}`)).status, id).toBe(200)
  })

  it('writes no value of the request into the image of a refusal: the parameter, never what it held', async () => {
    const hostile = '<script>alert(1)</script>'
    for (const parameter of ['station', 'theme', 'width', 'hours', 'language', 'panels']) {
      const { text } = await raw(`/meteogram.svg?station=${parameter === 'station' ? encodeURIComponent(hostile) : '10147'}&${parameter === 'station' ? 'x' : parameter}=${encodeURIComponent(hostile)}`)
      expect(text, parameter).not.toContain('script')
      expect(text, parameter).not.toContain('alert')
      expect(wellFormed(text)).toBe(true)
    }
  })

  it('takes the first of a value given twice, as the other image routes do, and one key for a list written in another order', async () => {
    await raw('/meteogram.svg?station=10147&theme=dark&theme=light&panels=wind,temp')
    const same = await raw('/meteogram.svg?station=10147&theme=dark&panels=temp,wind')

    expect(same.status).toBe(200)
    expect(reads('/values')).toHaveLength(1)
    expect(same.text).toContain(`fill="${STATIC_CHART_THEMES.dark.paper}"`)
  })

  it('keeps one image for a list of panels written in any order, with a panel twice: the key is the panels in the page\'s order, once each, so the drawing is made once', async () => {
    const { drawForecastChart } = await import('../../server/utils/meteogramSvg')
    const drawn: string[] = []
    await mount({ drawChart: (forecast: never, request: { panels: string[] }) => {
      drawn.push(request.panels.join(','))
      return drawForecastChart(forecast, request as never)
    } })
    const first = await raw('/meteogram.svg?station=10147&panels=wind,temp')
    for (const list of ['temp,wind', 'wind,temp,wind', 'temp,temp,wind', ' wind , temp'])
      expect((await raw(`/meteogram.svg?station=10147&panels=${encodeURIComponent(list)}`)).text, list).toBe(first.text)

    expect(drawn).toEqual(['temp,wind'])
  })

  it('draws a failure at the width asked for where the width is valid, and at the default where it is not, in the theme asked for', async () => {
    const wide = await raw('/meteogram.svg?station=10147&width=1000&hours=1')
    const odd = await raw('/meteogram.svg?station=10147&width=3000&hours=1')
    const dark = await raw('/meteogram.svg?station=10147&width=500&hours=1&theme=dark')

    expect(wide.text).toMatch(/<svg [^>]*width="1000" height="240"/)
    expect(odd.text).toMatch(/<svg [^>]*width="800"/)
    expect(dark.text).toContain('fill="#161b22"')
    expect((await raw('/meteogram.svg?station=10147&hours=1&theme=blue')).text).toContain('fill="#f6f8fa"')
  })
})

describe('a station that is not there, and a backend that is not well', () => {
  async function failure(path: string, status: number) {
    const result = await raw(path)
    expect(result.status).toBe(status)
    expect(result.headers.get('content-type')).toBe('image/svg+xml; charset=utf-8')
    expect(result.headers.get('content-security-policy')).toBe('default-src \'none\'; style-src \'unsafe-inline\'')
    expect(result.headers.get('x-content-type-options')).toBe('nosniff')
    expect(result.headers.get('x-request-id')).toBeTruthy()
    expect(result.headers.get('etag')).toBeNull()
    expect(result.text).toMatch(/^<svg xmlns=/)
    expect(wellFormed(result.text)).toBe(true)
    expect(titleOf(result.text)).toMatch(/^Forecast unavailable: /)
    expect(result.text).not.toContain('<symbol')
    return result
  }

  const problem = (status: number) => ({ type: 'urn:wetterdienst:problem:x', title: 'x', status, detail: 'a detail' })

  it('answers a station the backend does not know with a 404 image that says so, kept for 5 minutes', async () => {
    state.station = null
    state.stationWarnings = [{ code: 'unknown-station' }]
    const { headers, text } = await failure('/meteogram.svg?station=99999', 404)

    expect(headers.get('cache-control')).toBe('public, max-age=300')
    expect(titleOf(text)).toBe('Forecast unavailable: No station with this id')
    expect(text).not.toContain('99999')
  })

  it('remembers a station that is not there for 5 minutes: a loop over ids costs the backend one read for each, not more', async () => {
    state.station = null
    state.stationWarnings = [{ code: 'unknown-station' }]
    await failure('/meteogram.svg?station=99999', 404)
    const first = reads().length
    await failure('/meteogram.svg?station=99999&theme=dark', 404)
    await failure('/meteogram.svg?station=99999&width=500', 404)

    expect(reads()).toHaveLength(first)
    // another station is another read
    await failure('/meteogram.svg?station=99998', 404)
    expect(reads().length).toBeGreaterThan(first)
    // and the memory is over after 5 minutes: a station the backend knows by then is drawn
    clock += 301_000
    state.station = { ...STATION }
    state.stationWarnings = []
    expect((await raw('/meteogram.svg?station=99999')).status).toBe(200)
  })

  it('remembers the absence of one station and no other: it is the station, and the dataset it was looked up in, that is absent', async () => {
    state.station = null
    state.stationWarnings = [{ code: 'unknown-station' }]
    await failure('/meteogram.svg?station=99999', 404)
    state.station = { ...STATION }
    state.stationWarnings = []

    expect((await raw('/meteogram.svg?station=10147')).status).toBe(200)
    // the one that was absent is still told so from the memory, and is asked of the backend no more
    const before = reads().length
    expect((await raw('/meteogram.svg?station=99999')).status).toBe(404)
    expect(reads()).toHaveLength(before)
  })

  it.each([
    [[{ code: 'file-skipped' }]],
    [[{ code: 'station-skipped' }]],
    [[]],
    [[{ code: 'unknown-station' }, { code: 'file-skipped' }]],
    [[{ code: 'unknown-station' }, { code: 'station-skipped' }]],
  ])('does not call a list of stations that is empty for another reason (%j) an absence: a 502, not remembered, and the next request reads again', async (warnings) => {
    state.station = null
    state.stationWarnings = warnings
    const { headers } = await failure('/meteogram.svg?station=10147', 502)

    expect(headers.get('cache-control')).toBe('no-store')
    expect(headers.get('retry-after')).toBe('30')
    state.station = { ...STATION }
    state.stationWarnings = []
    expect((await raw('/meteogram.svg?station=10147')).status).toBe(200)
  })

  it.each([
    [500, 502],
    [502, 502],
    [404, 502],
    [422, 502],
    [400, 502],
    [503, 503],
    [504, 504],
    [429, 429],
  ])('answers a backend that answers %i with %i and a failure image, not kept, asked again by the next', async (upstream, status) => {
    answer = (_request, response) => respond(response, upstream, problem(upstream))
    const { headers, text } = await failure('/meteogram.svg?station=10147', status)

    expect(headers.get('cache-control')).toBe('no-store')
    expect(headers.get('retry-after')).toBeTruthy()
    expect(text).toMatch(/could not be read|try again later/)
    await raw('/meteogram.svg?station=10147')
    expect(reads('/values').length).toBeGreaterThanOrEqual(2)
  })

  it('answers a backend that cannot be reached with a 502 image', async () => {
    config.apiBase = `${closed}/api`
    const { headers } = await failure('/meteogram.svg?station=10147', 502)

    expect(headers.get('cache-control')).toBe('no-store')
  })

  const OUTAGE_BODIES: Array<[string, Answer]> = [
    ['a 500', (_request, response) => respond(response, 500, problem(500))],
    ['a 503', (_request, response) => respond(response, 503, problem(503))],
    ['a web page', (_request, response) => respond(response, 200, '<html>Error</html>', 'text/html')],
    ['text that is no JSON', (_request, response) => respond(response, 200, 'oops', 'application/json')],
    ['null', (_request, response) => respond(response, 200, 'null')],
    ['a number', (_request, response) => respond(response, 200, '7')],
    ['a list', (_request, response) => respond(response, 200, '[]')],
    ['an object with no list of values or stations', (_request, response) => respond(response, 200, { metadata: {}, values: 'none', stations: 'none' })],
    ['an empty object', (_request, response) => respond(response, 200, {})],
  ]

  it.each(OUTAGE_BODIES)('does not keep %s (the review of the other image routes): an image that says so with a 5xx, and the next request reads again and is the recovered backend\'s', async (_name, broken) => {
    answer = broken
    const outage = await raw('/meteogram.svg?station=10147')
    expect(outage.status).toBeGreaterThanOrEqual(500)
    expect(outage.headers.get('cache-control')).toBe('no-store')
    expect(titleOf(outage.text)).toMatch(/^Forecast unavailable/)

    answer = null
    const recovered = await raw('/meteogram.svg?station=10147')
    expect(recovered.status).toBe(200)
    expect(titleOf(recovered.text)).toBe('Forecast chart for HAMBURG-FU.')
    // the recovered image is kept: the outage was not, and the recovery is
    await raw('/meteogram.svg?station=10147&theme=dark')
    const valuesReads = reads('/values').length
    await raw('/meteogram.svg?station=10147&theme=dark')
    expect(reads('/values')).toHaveLength(valuesReads)
  })

  it.each([
    ['file-skipped'],
    ['station-skipped'],
    ['unknown-station'],
    ['answer-truncated'],
    ['station-without-rows'],
  ])('does not draw an incomplete forecast (a `%s` of the backend): a 502 image, no-store, and read again', async (code) => {
    state.valuesWarnings = [{ code }]
    const first = await failure('/meteogram.svg?station=10147', 502)

    expect(first.headers.get('cache-control')).toBe('no-store')
    expect(first.text).toContain('could not be read')
    state.valuesWarnings = []
    expect((await raw('/meteogram.svg?station=10147')).status).toBe(200)
    expect(reads('/values')).toHaveLength(2)
  })

  it('draws a forecast whose answer says only what is normal: a parameter the source has no rows for, and readings that were a marker for a missing value', async () => {
    state.valuesWarnings = [{ code: 'parameter-without-rows' }, { code: 'missing-value-marker' }]

    expect((await raw('/meteogram.svg?station=10147')).status).toBe(200)
  })

  it.each([
    ['no values at all', []],
    ['values that hold no number', [{ station_id: '10147', parameter: 'temperature_air_2m', timestamp: '2026-12-01T04:00:00+00:00', value: null }]],
  ])('does not draw %s: a 502, not "no forecast", and not kept', async (_name, rows) => {
    state.rows = rows
    const first = await failure('/meteogram.svg?station=10147', 502)

    expect(first.headers.get('cache-control')).toBe('no-store')
    state.rows = null
    expect((await raw('/meteogram.svg?station=10147')).status).toBe(200)
  })

  it('does not keep a forecast that is over before it is stored: an answer of a run whose next is long due is kept for the 10 minutes and no more', async () => {
    clock = ISSUE_MS + 10 * RUN
    await raw('/meteogram.svg?station=10147')
    clock += 11 * 60_000
    await raw('/meteogram.svg?station=10147')

    expect(reads('/values')).toHaveLength(2)
  })

  it('tells nothing of the request in the image of a failure, a station that is hostile included', async () => {
    answer = (_request, response) => respond(response, 500, problem(500))
    const { text } = await failure(`/meteogram.svg?station=${encodeURIComponent('AB12')}&theme=dark`, 502)

    expect(text).not.toContain('AB12')
  })

  it('answers something it does not know as a 502 image, logged with the request\'s id, never the JSON of an error', async () => {
    const log = vi.spyOn(console, 'error').mockImplementation(() => {})
    try {
      await mount({ reader: () => async () => {
        throw new TypeError('nobody expected this')
      } })
      const { status, text, headers } = await raw('/meteogram.svg?station=10147', { 'x-request-id': 'unexpected-1' })

      expect(status).toBe(502)
      expect(headers.get('content-type')).toBe('image/svg+xml; charset=utf-8')
      expect(headers.get('cache-control')).toBe('no-store')
      expect(headers.get('retry-after')).toBe('30')
      expect(text).toMatch(/^<svg xmlns=/)
      expect(text).toContain('something unexpected')
      expect(log.mock.calls.flat().some(argument => String(argument).includes('unexpected-1'))).toBe(true)
      expect(text).not.toContain('TypeError')
      expect(text).not.toContain('nobody expected')
    }
    finally {
      log.mockRestore()
    }
  })

  it('answers a drawing that throws as a 502 image too: nothing of the chart\'s failure is written into it', async () => {
    const log = vi.spyOn(console, 'error').mockImplementation(() => {})
    try {
      await mount({ symbols: async () => {
        throw new RangeError('no symbols today')
      } })
      const { status, text } = await raw('/meteogram.svg?station=10147', { 'x-request-id': 'unexpected-2' })

      expect(status).toBe(502)
      expect(text).not.toContain('no symbols today')
      expect(log.mock.calls.flat().some(argument => String(argument).includes('unexpected-2'))).toBe(true)
    }
    finally {
      log.mockRestore()
    }
  })

  it('draws without the symbols where the server has none, and says so in its log: a forecast is no outage of its symbols', async () => {
    const log = vi.spyOn(console, 'error').mockImplementation(() => {})
    try {
      await mount({ symbols: async () => undefined })
      const { status, text } = await raw('/meteogram.svg?station=10147')

      expect(status).toBe(200)
      expect(text).not.toContain('<use')
      expect(text).not.toContain('wetterdienst-symbol:')
      expect(wellFormed(text)).toBe(true)
      expect(log.mock.calls.flat().some(argument => String(argument).includes('weather symbols'))).toBe(true)
    }
    finally {
      log.mockRestore()
    }
  })

  it('gives a read up where the client has gone: nothing is answered and the backend\'s reads are told to stop, nothing is kept', async () => {
    const aborted: string[] = []
    answer = (request) => {
      // never answered: the client leaves, and the reads of the server are aborted
      request.once('close', () => {
        aborted.push(request.url ?? '')
      })
    }
    const log = vi.spyOn(console, 'error').mockImplementation(() => {})
    const controller = new AbortController()
    const pending = fetch(`${app}/meteogram.svg?station=10147`, { signal: controller.signal }).catch(() => 'gone')
    await vi.waitFor(() => expect(reads()).toHaveLength(2))
    controller.abort()
    expect(await pending).toBe('gone')
    await vi.waitFor(() => expect(aborted).toHaveLength(2))
    // a client that has gone is no failure to log, nor to answer
    await new Promise(resolve => setTimeout(resolve, 50))
    expect(log.mock.calls.flat().some(argument => String(argument).includes('failed unexpectedly'))).toBe(false)
    log.mockRestore()
    // and nothing was kept
    answer = null
    expect((await raw('/meteogram.svg?station=10147')).status).toBe(200)
    expect(reads('/values')).toHaveLength(2)
  })

  it('stops the read of the values when the station is not there, so that its place of the queue is given up', async () => {
    let stopped = false
    answer = (request, response) => {
      if (request.url?.startsWith('/api/stations')) {
        respond(response, 200, UNKNOWN)
        return
      }
      request.once('close', () => {
        stopped = true
      })
    }
    expect((await raw('/meteogram.svg?station=99999')).status).toBe(404)
    await vi.waitFor(() => expect(stopped).toBe(true))
  })
})

describe('what is in the image of what the backend wrote', () => {
  const HOSTILE = 'a\u0000b\u0001c\u0007d\u000Be\u001Ff￾g￿h\u007Fi\u0085j'

  it('is written as text: the name, the credit line and the licence are escaped, and nothing opens a tag', async () => {
    state.station = { ...STATION, name: '<script>alert("x")</script> & \'Hamburg\' ]]> <!-- -->' }
    state.attribution = '<img src=x onerror=alert(1)> © "DWD" & Co'
    state.license = { name: '</desc><script>1</script>' }
    const { text } = await raw('/meteogram.svg?station=10147')

    expect(text).not.toContain('<script')
    expect(text).not.toContain('<img')
    expect(text).not.toContain('<!--')
    expect(text).not.toContain('</desc><script>')
    expect(wellFormed(text)).toBe(true)
    // the text is there, escaped
    expect(text).toContain('&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt; &amp; &apos;Hamburg&apos; ]]&gt;')
    expect(titleOf(text)).toBe('Forecast chart for <script>alert("x")</script> & \'Hamburg\' ]]> <!-- -->')
    expect(text).toContain('&lt;img src=x onerror=alert(1)&gt; © &quot;DWD&quot; &amp; Co')
    expect(descOf(text)).toContain('</desc><script>1</script>')
  })

  it('holds no character XML does not allow (controls, U+FFFE, U+FFFF, a lone surrogate, the C1 controls): the document is well-formed', async () => {
    state.station = { ...STATION, name: `n${HOSTILE.replace('\uD800', '')} end`, station_id: '10147' }
    state.attribution = `credit ${HOSTILE} end`
    const { text } = await raw('/meteogram.svg?station=10147')

    expect(onlyXmlChars(text)).toBe(true)
    expect(wellFormed(text)).toBe(true)
    // the text around them is kept
    expect(text).toContain('credit ')
    expect(text).toContain(' end')
  })

  it('takes a lone surrogate out of a station\'s name as well', async () => {
    state.station = { ...STATION, name: `lone\uD800surrogate` }
    const { text } = await raw('/meteogram.svg?station=10147')

    expect(onlyXmlChars(text)).toBe(true)
    expect(text).toContain('lonesurrogate')
  })

  it('reads a name that is a line: no newline or tab, and long names cut with an ellipsis within the image', async () => {
    state.station = { ...STATION, name: `${'Very long name '.repeat(30)}\n\tend` }
    const { text } = await raw('/meteogram.svg?station=10147')

    expect(titleOf(text)).toMatch(/…$/)
    expect(titleOf(text)!.length).toBeLessThan(100)
    expect(text).not.toMatch(/\n\s*end/)
  })

  it('names the station by its id where the list gives no name, and takes a name that is no text for none', async () => {
    state.station = { station_id: '10147', name: 42, latitude: 'north', longitude: null }
    const { status, text } = await raw('/meteogram.svg?station=10147')

    expect(status).toBe(200)
    expect(titleOf(text)).toBe('Forecast chart for 10147')
    // no position: the zone is UTC and there are no bands of daylight, and the chart is still drawn
    expect(text).toContain('Model run')
  })

  it('holds the units the backend names to the XML Char filter too: they reach the axes of the chart as ECharts writes them, so the document is filtered whole', async () => {
    state.units = { ...FORECAST_UNITS, temperature_air_2m: '°C\u0001', wind_speed: 'm\u0007/s\uFFFE' }
    const { status, text } = await raw('/meteogram.svg?station=10147')

    expect(status).toBe(200)
    expect(onlyXmlChars(text)).toBe(true)
    expect(wellFormed(text)).toBe(true)
    // the unit is there, with what XML does not allow left out
    expect(text).toContain('>°C<')
    expect(text).toContain('>m/s<')
  })

  it('draws in the units the answer reports and not in the canonical ones: a temperature in °F and a speed in km/h are the axes\' titles and the scale of the series', async () => {
    const canonical = (await raw('/meteogram.svg?station=10147&panels=temp,wind')).text
    await mount()
    state.units = { ...FORECAST_UNITS, temperature_air_2m: '°F', temperature_dew_point_2m: '°F', temperature_air_max_2m_last_12h: '°F', temperature_air_min_2m_last_12h: '°F', wind_speed: 'km/h', wind_gust_max_last_1h: 'km/h' }
    const converted = (await raw('/meteogram.svg?station=10147&panels=temp,wind')).text

    expect(canonical).toContain('>°C<')
    expect(canonical).toContain('>m/s<')
    expect(converted).toContain('>°F<')
    expect(converted).toContain('>km/h<')
    expect(converted).not.toContain('>°C<')
    expect(converted).not.toContain('>m/s<')
    expect(converted).not.toBe(canonical)
  })

  it('writes a station id of the backend\'s list as a line, cut: it is the backend\'s text, whatever the request asked for', async () => {
    state.station = { ...STATION, station_id: `${'X'.repeat(40)}\n\t` }
    const { text } = await raw('/meteogram.svg?station=10147')

    expect(text).toContain('(XXXXXXXXXXXXXXX…)')
    expect(text).not.toContain('XXXXXXXXXXXXXXXX')
  })

  it('credits DWD by the words the answer says, and by the default where it says none', async () => {
    state.attribution = undefined
    state.license = null
    const { text } = await raw('/meteogram.svg?station=10147')

    expect(text).toContain('Source: Deutscher Wetterdienst · DWD MOSMIX')
    expect(descOf(text)).not.toContain('Creative Commons')
  })

  it('writes the error image\'s words from the route alone, and holds them to XML too', async () => {
    const refused = await raw(`/meteogram.svg?station=10147&hours=${encodeURIComponent(HOSTILE)}`)

    expect(refused.status).toBe(422)
    expect(onlyXmlChars(refused.text)).toBe(true)
    expect(wellFormed(refused.text)).toBe(true)
  })
})

describe('the queue of the route', () => {
  /** The reads of the backend that wait for the test to answer them */
  let held: Array<() => void> = []

  /** Holds the reads the predicate says (every read of the backend by default) */
  function hold(path: string | ((url: URL) => boolean) = () => true) {
    held = []
    const matches = typeof path === 'string' ? (url: URL) => url.pathname === path : path
    answer = (request, response) => {
      const url = new URL(request.url ?? '/', 'http://backend')
      if (matches(url))
        held.push(() => respondDefault(response, url))
      else
        respondDefault(response, url)
    }
  }

  /** Answers what is held, and what then comes to be, until `done` */
  function release<T>(done: Promise<T>): Promise<T> {
    answer = null
    const timer = setInterval(() => held.splice(0).forEach(answerHeld => answerHeld()), 10)
    return done.finally(() => clearInterval(timer))
  }

  it('runs 2 reads at once and lets 32 wait: of 18 stations at once (two reads each) the 18th is refused with the 503 image, and 2 reads are at the backend', async () => {
    hold()
    const settled: Array<{ index: number, status: number, retryAfter: string | null, text: string }> = []
    const pending = Array.from({ length: 18 }, (_, index) => raw(`/meteogram.svg?station=${station(index)}`).then((result) => {
      settled.push({ index, status: result.status, retryAfter: result.headers.get('retry-after'), text: result.text })
      return result
    }))
    await vi.waitFor(() => expect(settled).toHaveLength(1))
    await new Promise(resolve => setTimeout(resolve, 150))

    // only the 18th found no place: of the 36 reads of the 18 stations 2 run and 32 wait, and the 2 of the 18th are refused. (Of its two reads the first would also fit were
    // 33 allowed to wait, and its second would not: the 18th is refused either way, so the limits themselves are held here)
    const { METEOGRAM_CONCURRENT_READS, METEOGRAM_MAX_WAITING_READS } = await import('../../server/utils/meteogramSvg')
    expect([METEOGRAM_CONCURRENT_READS, METEOGRAM_MAX_WAITING_READS]).toEqual([2, 32])
    expect(settled).toHaveLength(1)
    expect(settled[0]).toMatchObject({ index: 17, status: 503, retryAfter: '10' })
    expect(titleOf(settled[0]!.text)).toMatch(/^Forecast unavailable: The forecast is not available just now/)
    expect(held).toHaveLength(2)
    const done = await release(Promise.all(pending))
    expect(done.filter(result => result.status === 200)).toHaveLength(17)
    // the refused station is read when it is asked for again
    expect((await raw(`/meteogram.svg?station=${station(17)}`)).status).toBe(200)
  })

  it('answers a page that shows 12 different stations at once on a cold server: all 12 are drawn, none is refused', async () => {
    const results = await Promise.all(Array.from({ length: 12 }, (_, index) => raw(`/meteogram.svg?station=${station(index)}`)))

    expect(results.map(result => result.status)).toEqual(Array.from({ length: 12 }).fill(200))
    expect(reads('/stations')).toHaveLength(12)
    expect(reads('/values')).toHaveLength(12)
    // the backend never saw more than 2 reads at a time is held by the queue's own test; no image is the refusal's
    for (const result of results)
      expect(result.headers.get('cache-control')).toMatch(/^public, max-age=/)
  })

  it('gives each read a place of its own: with one place, an image\'s two reads run one after the other and the image is drawn, and no read holds a place while it waits for another', async () => {
    const { createLimiter } = await import('../../server/utils/ttlCache')
    await mount({ queue: createLimiter(1, { maxWaiting: 8 }) })
    const results = await Promise.all([0, 1, 2].map(index => raw(`/meteogram.svg?station=${station(index)}`)))

    expect(results.map(result => result.status)).toEqual([200, 200, 200])
    expect(reads('/values')).toHaveLength(3)
    expect(reads('/stations')).toHaveLength(3)
  })

  it('does not deadlock where two stations hold the two places of the queue: each of the four reads takes a place in turn', async () => {
    const { createLimiter } = await import('../../server/utils/ttlCache')
    await mount({ queue: createLimiter(2, { maxWaiting: 8 }) })
    hold('/api/stations')
    const pending = [raw(`/meteogram.svg?station=${station(1)}`), raw(`/meteogram.svg?station=${station(2)}`)]
    await vi.waitFor(() => expect(held).toHaveLength(2))
    const results = await release(Promise.all(pending))

    expect(results.map(result => result.status)).toEqual([200, 200])
  })

  it('is a small one of its own: a client that asks for many stations gets the 503 image, no-store and with a Retry-After, and a route with the queue of the process is still answered', async () => {
    hold(url => url.searchParams.get('provider') !== 'noaa')
    const pending = Array.from({ length: 30 }, (_, index) => raw(`/meteogram.svg?station=${station(index)}`))
    await vi.waitFor(() => expect(reads().length).toBeGreaterThanOrEqual(2))
    const refused = (await Promise.all(pending.map(read => Promise.race([read, new Promise<null>(resolve => setTimeout(resolve, 300, null))])))).filter(Boolean)
    expect(refused.length).toBeGreaterThanOrEqual(10)
    for (const result of refused) {
      expect(result!.status).toBe(503)
      expect(result!.headers.get('cache-control')).toBe('no-store')
      expect(result!.headers.get('retry-after')).toBe('10')
    }
    // `/_ghcn/annual` waits in the queue of the process, which none of this has used: its read reaches the backend (which has no GHCN values here: a problem, not a wait)
    const other = await raw('/_ghcn/annual?kind=temperature&station=USW00000001')
    expect(other.status).not.toBe(503)
    await release(Promise.all(pending))
  })

  it('is not starved by a route with the queue of the process: with its places held, the image is still read', async () => {
    // the reads of the stations of GHCN, which are the process's queue's
    hold(url => url.searchParams.get('provider') === 'noaa')
    // the queue of the process takes as many reads as it takes, and holds the rest
    const crowd = Array.from({ length: 12 }, (_, index) => raw(`/_ghcn/annual?kind=temperature&station=USW0000${String(index).padStart(4, '0')}`))
    await vi.waitFor(() => expect(held.length).toBeGreaterThanOrEqual(2))
    const imageAnswer = await Promise.race([raw('/meteogram.svg?station=10147'), new Promise<null>(resolve => setTimeout(resolve, 3000, null))])
    expect(imageAnswer?.status).toBe(200)
    await release(Promise.all(crowd))
  })

  it('has a queue the tests may give: a read waits for its turn in it', async () => {
    const { createLimiter } = await import('../../server/utils/ttlCache')
    await mount({ queue: createLimiter(1, { maxWaiting: 1 }) })
    hold()
    const first = raw(`/meteogram.svg?station=${station(1)}`)
    await vi.waitFor(() => expect(held.length).toBe(1))
    // the other station's reads are refused at once, there being no place to wait in
    expect((await raw(`/meteogram.svg?station=${station(2)}`)).status).toBe(503)
    await release(first)
  })

  it('has a queue per handler: the place a handler holds is none of another\'s', async () => {
    const { meteogramSvgHandler } = await import('../../server/utils/meteogramSvg')
    const router = h3.createApp()
    router.use('/one', meteogramSvgHandler({ now: () => new Date(clock), symbols: symbolFiles }))
    router.use('/two', meteogramSvgHandler({ now: () => new Date(clock), symbols: symbolFiles }))
    const server = createServer(h3.toNodeListener(router))
    mounted.push(server)
    const url = await listen(server)
    hold()
    // fill the 34 places of the first handler and refuse one over; the second handler has all of its own
    const first = Array.from({ length: 18 }, (_, index) => fetch(`${url}/one?station=${station(index)}`).then(response => response.status))
    await vi.waitFor(async () => expect(await Promise.race([first[17], Promise.resolve(0)])).toBe(503))
    const second = fetch(`${url}/two?station=${station(20)}`).then(response => response.status)
    await vi.waitFor(() => expect(held.length).toBeGreaterThan(0))
    await release(Promise.all([...first, second]))
    expect(await second).toBe(200)
  })
})

describe('the queue of the drawings', () => {
  /** A drawing the test holds until it lets it go, and how many are under way and have been started */
  function held() {
    const gates: Array<() => void> = []
    const state = { running: 0, maxRunning: 0, started: 0 }
    return {
      state,
      release: () => gates.splice(0).forEach(open => open()),
      draw: async (forecast: never, request: never) => {
        const { drawForecastChart } = await import('../../server/utils/meteogramSvg')
        state.started++
        state.running++
        state.maxRunning = Math.max(state.maxRunning, state.running)
        try {
          await new Promise<void>(resolve => gates.push(resolve))
          return await drawForecastChart(forecast, request)
        }
        finally {
          state.running--
        }
      },
    }
  }
  const width = (index: number) => 400 + index

  it('draws one image at a time and lets 32 wait for their turn, for 10 seconds at the most', async () => {
    const { METEOGRAM_CONCURRENT_DRAWS, METEOGRAM_MAX_WAITING_DRAWS } = await import('../../server/utils/meteogramSvg')

    expect([METEOGRAM_CONCURRENT_DRAWS, METEOGRAM_MAX_WAITING_DRAWS]).toEqual([1, 32])
  })

  it('refuses the 34th of a flood of distinct images of a station that is kept with the 503 image, no-store and with a Retry-After, and has built nothing for the 9 that wait: only one drawing is under way', async () => {
    const gate = held()
    await mount({ drawChart: gate.draw })
    // the station is read and its first image drawn (by a test that lets it go at once), so that the flood has a forecast that is kept
    const primed = raw('/meteogram.svg?station=10147&width=800')
    await vi.waitFor(() => expect(gate.state.started).toBe(1))
    gate.release()
    expect((await primed).status).toBe(200)
    gate.state.started = 0

    const flood = Array.from({ length: 40 }, (_, index) => raw(`/meteogram.svg?station=10147&width=${width(index)}`))
    // the first is drawn, 32 wait, and the other 7 are refused at once
    const refused = await Promise.all(flood.slice(0).map(read => Promise.race([read, new Promise<null>(resolve => setTimeout(resolve, 500, null))]))).then(all => all.filter(Boolean))
    expect(refused).toHaveLength(7)
    for (const result of refused) {
      expect(result!.status).toBe(503)
      expect(result!.headers.get('cache-control')).toBe('no-store')
      expect(result!.headers.get('retry-after')).toBe('10')
      expect(titleOf(result!.text)).toMatch(/^Forecast unavailable: The forecast is not available just now/)
    }
    // one drawing started, and its model and option are the only ones: the others wait for their place before they build any
    expect(gate.state.started).toBe(1)
    expect(gate.state.running).toBe(1)
    // an image that is kept is served while the queue is full, and a request that is wrong, and the other routes, are answered
    expect((await raw('/meteogram.svg?station=10147&width=800')).status).toBe(200)
    expect((await raw('/meteogram.svg?station=!')).status).toBe(422)
    // the drawings go on one after the other
    const done: Array<{ status: number }> = []
    while (done.length < 33) {
      gate.release()
      await new Promise(resolve => setTimeout(resolve, 20))
      expect(gate.state.maxRunning).toBe(1)
      done.splice(0, done.length, ...(await Promise.all(flood.map(read => Promise.race([read, Promise.resolve(null)])))).filter((result): result is NonNullable<typeof result> => result !== null && result.status === 200))
    }
    expect(gate.state.maxRunning).toBe(1)
    expect(gate.state.started).toBe(33)
  })

  it('gives the event loop a turn in its place before it builds anything: what arrived while the drawing before it ran is taken in first, so that a full queue refuses and a cheap request is answered', async () => {
    const order: string[] = []
    const real = globalThis.setImmediate
    const spy = vi.spyOn(globalThis, 'setImmediate').mockImplementation(((callback: () => void, ...rest: unknown[]) => {
      order.push('turn')
      return (real as (...arguments_: unknown[]) => unknown)(callback, ...rest)
    }) as never)
    try {
      const { drawForecastChart } = await import('../../server/utils/meteogramSvg')
      const { createLimiter } = await import('../../server/utils/ttlCache')
      const queue = createLimiter(1, { maxWaiting: 8 })
      await mount({
        // the place of the queue is taken, and then the drawing begins
        drawQueue: <T>(work: () => Promise<T>, signal?: AbortSignal) => queue(() => {
          order.push('place')
          return work()
        }, signal),
        drawChart: (forecast: never, request: never) => {
          order.push('draw')
          return drawForecastChart(forecast, request)
        },
      })
      expect((await raw('/meteogram.svg?station=10147')).status).toBe(200)

      // between taking its place and building the model there is a turn of the event loop
      const between = order.slice(order.indexOf('place'), order.indexOf('draw'))
      expect(order.indexOf('place')).toBeGreaterThanOrEqual(0)
      expect(between).toContain('turn')
    }
    finally {
      spy.mockRestore()
    }
  })

  it('has its own queue for each handler, and does not take a place of the reads: a read is made while the drawing is held', async () => {
    const gate = held()
    await mount({ drawChart: gate.draw })
    const first = raw('/meteogram.svg?station=10147')
    await vi.waitFor(() => expect(gate.state.started).toBe(1))
    // another station is read while the first is being drawn
    const second = raw(`/meteogram.svg?station=${station(1)}`)
    await vi.waitFor(() => expect(reads('/values')).toHaveLength(2))
    gate.release()
    await vi.waitFor(() => expect(gate.state.started).toBe(2))
    gate.release()
    expect([(await first).status, (await second).status]).toEqual([200, 200])
  })

  it('gives a place up where the client has gone: the image of a request that waited and left is never drawn', async () => {
    const gate = held()
    await mount({ drawChart: gate.draw })
    const first = raw('/meteogram.svg?station=10147&width=801')
    await vi.waitFor(() => expect(gate.state.started).toBe(1))
    const controller = new AbortController()
    const left = fetch(`${app}/meteogram.svg?station=10147&width=802`, { signal: controller.signal }).catch(() => 'gone')
    // its forecast is the first's, which is being read or kept: it waits for the drawing's place
    await new Promise(resolve => setTimeout(resolve, 100))
    controller.abort()
    expect(await left).toBe('gone')
    await new Promise(resolve => setTimeout(resolve, 50))
    gate.release()
    expect((await first).status).toBe(200)
    await new Promise(resolve => setTimeout(resolve, 100))
    gate.release()
    expect(gate.state.started).toBe(1)
  })

  it('takes a queue the tests give: with no place to wait in, the second distinct image is refused while the first is drawn', async () => {
    const { createLimiter } = await import('../../server/utils/ttlCache')
    const gate = held()
    await mount({ drawChart: gate.draw, drawQueue: createLimiter(1, { maxWaiting: 0 }) })
    const first = raw('/meteogram.svg?station=10147&width=801')
    await vi.waitFor(() => expect(gate.state.started).toBe(1))
    expect((await raw('/meteogram.svg?station=10147&width=802')).status).toBe(503)
    gate.release()
    expect((await first).status).toBe(200)
  })
})

describe('the server\'s memory', () => {
  it('reads a station once for any number of askers at once, and for any size', async () => {
    await Promise.all([
      raw('/meteogram.svg?station=10147'),
      raw('/meteogram.svg?station=10147'),
      raw('/meteogram.svg?station=10147&theme=dark'),
      raw('/meteogram.svg?station=10147&width=500'),
    ])

    expect(reads('/stations')).toHaveLength(1)
    expect(reads('/values')).toHaveLength(1)
  })

  it('reads another station again', async () => {
    await raw('/meteogram.svg?station=10147')
    await raw('/meteogram.svg?station=10148')

    expect(reads('/values')).toHaveLength(2)
  })

  it('keeps exactly METEOGRAM_FORECAST_ENTRIES stations and drops the least recently used for the next one', { timeout: 60_000 }, async () => {
    const { METEOGRAM_FORECAST_ENTRIES } = await import('../../server/utils/meteogramSvg')
    for (let index = 0; index < METEOGRAM_FORECAST_ENTRIES; index++)
      await raw(`/meteogram.svg?station=${station(index)}&panels=temp&hours=6`)
    expect(reads('/values')).toHaveLength(METEOGRAM_FORECAST_ENTRIES)
    // the first is still there: a forecast of it for another image is no read
    await raw(`/meteogram.svg?station=${station(0)}&panels=wind&hours=6`)
    expect(reads('/values')).toHaveLength(METEOGRAM_FORECAST_ENTRIES)
    // one more pushes out the one used longest ago, which is the second
    await raw(`/meteogram.svg?station=${station(METEOGRAM_FORECAST_ENTRIES)}&panels=temp&hours=6`)
    await raw(`/meteogram.svg?station=${station(1)}&panels=wind&hours=6`)
    expect(reads('/values')).toHaveLength(METEOGRAM_FORECAST_ENTRIES + 2)
    await raw(`/meteogram.svg?station=${station(0)}&panels=cloud&hours=6`)
    expect(reads('/values')).toHaveLength(METEOGRAM_FORECAST_ENTRIES + 2)
  })

  it('keeps the images of the same station for the same time as the forecast: the ETag of a held image is the one of the memory until the run ends', async () => {
    const first = await raw('/meteogram.svg?station=10147')
    clock += 3 * HOUR
    const second = await raw('/meteogram.svg?station=10147')

    expect(second.text).toBe(first.text)
    expect(reads('/values')).toHaveLength(1)
  })
})

describe('the limit per client', () => {
  it('does not count the route: it is out of the paths the middleware counts', async () => {
    const { isLimited } = await import('../../server/utils/rateLimit')

    expect(isLimited('/meteogram.svg?station=10147')).toBe(false)
    expect(isLimited('/meteogram.svg')).toBe(false)
  })
})
