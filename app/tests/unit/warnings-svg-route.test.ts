import type { IncomingMessage, Server, ServerResponse } from 'node:http'
import type { AddressInfo } from 'node:net'
import { createServer } from 'node:http'
import { createRequire } from 'node:module'
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { BADGE_FILLS, LEVEL_FILLS } from '../../app/utils/warnings-badge'
import { ALERTS, alertsAnswer, emptyAlerts } from '../helpers/warnings-answer'

// `GET /warnings.svg` (GH-4582), run for real on an h3 server with Nitro's auto-imports given as globals, and the backend a server of this test that
// answers as its `/api/alerts` does: what a README's image proxy sees is read off a real response, and what the backend is asked is noted.
const nuxtRequire = createRequire(createRequire(import.meta.url).resolve('nuxt/package.json'))
const h3 = nuxtRequire('h3') as typeof import('h3')

const config = { apiBase: '' }
let backendServer: Server
const mounted: Server[] = []
let mount: (options?: { now?: () => Date, queue?: unknown, reader?: unknown }) => Promise<void>
let app: string
let backend: string
let closed: string

interface Seen { path: string, query: URLSearchParams }
const seen: Seen[] = []
type Answer = (request: IncomingMessage, response: ServerResponse, query: URLSearchParams) => void
let answer: Answer | null = null

type Fixture = typeof ALERTS[number]
/** The clock of the tests: the warnings of the fixture are relative to it */
const NOW = Date.parse('2026-12-01T12:00:00Z')
let clock = NOW
const [WIND, THUNDER, FOG, NEAR_GALE, PRELIMINARY, GLAZE] = [0, 1, 2, 3, 4, 5].map(index => ALERTS[index]!) as [Fixture, Fixture, Fixture, Fixture, Fixture, Fixture]
/** The point of the tests: Hamburg */
const POINT = 'lat=53.55&lon=9.99'

/** What the backend answers for a place, which it filters itself: the alerts the test names, the quiet day's where none */
let alerts: typeof ALERTS = []

function respond(response: ServerResponse, status: number, body: unknown, type = 'application/json') {
  response.writeHead(status, { 'content-type': type })
  response.end(typeof body === 'string' ? body : JSON.stringify(body))
}

function backendHandler(request: IncomingMessage, response: ServerResponse): void {
  const url = new URL(request.url ?? '/', 'http://backend')
  seen.push({ path: url.pathname, query: url.searchParams })
  if (answer) {
    answer(request, response, url.searchParams)
    return
  }
  respondDefault(response, url)
}

function respondDefault(response: ServerResponse, url: URL): void {
  if (url.pathname === '/api/alerts')
    respond(response, 200, alertsAnswer({ now: NOW, alerts, language: url.searchParams.get('language') ?? 'en' }))
  else
    respond(response, 404, { type: 'urn:wetterdienst:problem:not-found', title: 'Not Found', status: 404, detail: 'Not Found' })
}

async function raw(path: string, headers: Record<string, string> = {}) {
  const response = await fetch(`${app}${path}`, { headers })
  const text = await response.text()
  return { status: response.status, headers: response.headers, text }
}

/** The parts of a badge: what it says on the left and the right, the colours of its two parts, and the sentences */
const decode = (text: string | undefined) => text?.replaceAll('&lt;', '<').replaceAll('&gt;', '>').replaceAll('&quot;', '"').replaceAll('&apos;', '\'').replaceAll('&amp;', '&')

function badge(svg: string) {
  const texts = [...svg.matchAll(/<text [^>]*>([^<]*)<\/text>/g)].map(match => decode(match[1])!)
  const fills = [...svg.matchAll(/<rect [^>]*fill="(#[0-9a-f]{6})"/g)].map(match => match[1]!)
  return {
    label: texts[0],
    value: texts[1],
    labelFill: fills[0],
    fill: fills[1],
    title: decode(/<title id="title">([^<]*)<\/title>/.exec(svg)?.[1]),
    desc: decode(/<desc id="desc">([^<]*)<\/desc>/.exec(svg)?.[1]),
    ink: /<text [^>]*fill="(#[0-9a-f]{6})"[^>]*>[^<]*<\/text><\/g><\/svg>$/.exec(svg)?.[1],
  }
}

const listen = (server: Server) => new Promise<string>(resolve => server.listen(0, '127.0.0.1', () => resolve(`http://127.0.0.1:${(server.address() as AddressInfo).port}`)))
const close = (server: Server) => new Promise<void>(resolve => server.close(() => resolve()))

const reads = () => seen.filter(read => read.path === '/api/alerts')
/** A point in Germany for each index, so that a test that asks twice asks for two places and the server's memory does not answer the second */
const point = (index: number) => `lat=${(50 + index / 100).toFixed(2)}&lon=9`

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
  const { warningsBadgeHandler } = await import('../../server/utils/warningsBadge')
  const { createAnnualSource, ghcnAnnualHandler } = await import('../../server/utils/ghcnRoutes')
  const { backendReader } = await import('../../server/utils/ghcnStripes')
  backendServer = createServer(backendHandler)
  backend = await listen(backendServer)
  const deadServer = createServer()
  closed = await listen(deadServer)
  await close(deadServer)

  // each test has a route of its own, so that what one kept is not served to the next
  mount = async ({ now, queue, reader } = {}) => {
    const router = h3.createApp()
    router.use('/warnings.svg', warningsBadgeHandler({ now: now ?? (() => new Date(clock)), ...(queue ? { queue: queue as never } : {}), ...(reader ? { reader: reader as never } : {}) }))
    // the route of the map and the page, to see what the badge's reads do to it
    router.use('/_ghcn/annual', ghcnAnnualHandler({ source: createAnnualSource({ reader: backendReader }) }))
    const server = createServer(h3.toNodeListener(router))
    mounted.push(server)
    app = await listen(server)
  }
})

beforeEach(async () => {
  seen.length = 0
  answer = null
  alerts = []
  clock = NOW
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

describe('the badge of a point', () => {
  it('is green and says "no warnings" for a place no warning has an area for, with the point in the label', async () => {
    const { status, text, headers } = await raw(`/warnings.svg?${POINT}`)

    expect(status).toBe(200)
    expect(headers.get('content-type')).toBe('image/svg+xml; charset=utf-8')
    expect(text).toMatch(/^<svg xmlns="http:\/\/www\.w3\.org\/2000\/svg" width="\d+" height="20" viewBox="0 0 \d+ 20" role="img"/)
    const parts = badge(text)
    expect(parts.label).toBe('DWD · 53.55, 9.99')
    expect(parts.value).toBe('no warnings')
    expect(parts.fill).toBe(BADGE_FILLS.clear)
    expect(parts.title).toBe('DWD · 53.55, 9.99: no warnings')
    expect(parts.desc).toContain('No warning of DWD has an area that contains the point 53.55, 9.99.')
    // what it does not say: a warning that names only an area is not matched to a point, and DWD warns for Germany
    expect(parts.desc).toContain('Warnings that name only an area (the sea, a coast) are not matched to a point.')
    expect(parts.desc).toContain('cover Germany and the sea round its coast')
  })

  it('asks the backend for the community product, in English, with the point and nothing else', async () => {
    await raw(`/warnings.svg?${POINT}`)

    expect(reads()).toHaveLength(1)
    expect(Object.fromEntries(reads()[0]!.query)).toEqual({ granularity: 'community', language: 'en', latitude: '53.55', longitude: '9.99' })
  })

  it('counts the warnings of the answer and gives the highest level in DWD\'s colour and in a word', async () => {
    alerts = [FOG, WIND, THUNDER]
    const parts = badge((await raw(`/warnings.svg?${POINT}`)).text)

    expect(parts.value).toBe('3 warnings, red')
    expect(parts.fill).toBe(LEVEL_FILLS[3])
    expect(parts.title).toBe('DWD · 53.55, 9.99: 3 warnings, red')
    expect(parts.desc).toContain('DWD has 3 warnings for the point 53.55, 9.99: 3 in force, 0 announced.')
    expect(parts.desc).toContain('The highest level in force is 3 of 4 (red).')
    // the events in the language asked for, the most severe first, with the level
    expect(parts.desc).toContain('thunderstorm (level 3), wind gusts (level 2), fog (level 1).')
    expect(parts.desc).toContain('DWD last issued a warning at 2026-12-01 11:45 UTC.')
    expect(parts.desc).toContain('Source: Deutscher Wetterdienst (Creative Commons Attribution 4.0 International).')
  })

  it.each([
    [{ ...FOG }, '1 warning, yellow', 1],
    [{ ...WIND }, '1 warning, orange', 2],
    [{ ...THUNDER }, '1 warning, red', 3],
    [{ ...THUNDER, severity: 'Extreme' }, '1 warning, dark red', 4],
  ])('has the colour of the level of the highest warning: %#', async (alert, value, level) => {
    alerts = [alert as typeof FOG]
    const parts = badge((await raw(`/warnings.svg?${POINT}`)).text)

    expect(parts.value).toBe(value)
    expect(parts.fill).toBe(LEVEL_FILLS[level as 1])
  })

  it('writes the text in the ink that reads on the fill: dark on DWD\'s yellow and orange, white on its red and dark pink and on the green', async () => {
    let index = 0
    const ink = async (alert?: typeof FOG) => {
      alerts = alert ? [alert] : []
      return badge((await raw(`/warnings.svg?${point(index++)}`)).text).ink
    }
    expect(await ink(FOG)).toBe('#1f2328')
    expect(await ink(WIND)).toBe('#1f2328')
    expect(await ink(THUNDER)).toBe('#ffffff')
    expect(await ink({ ...THUNDER, severity: 'Extreme' })).toBe('#ffffff')
    expect(await ink()).toBe('#ffffff')
  })

  it('does not count a warning that is over, and counts one that is announced, which it says where none is in force', async () => {
    const over = { ...FOG, alert_id: 'over', onsetHours: -6, endHours: -1 }
    alerts = [over, GLAZE]
    const parts = badge((await raw(`/warnings.svg?${POINT}`)).text)

    // the glaze begins in 3 hours: announced, not in force; the fog ended an hour ago
    expect(parts.value).toBe('1 announced, red')
    expect(parts.desc).toContain('DWD has 1 warning for the point 53.55, 9.99: 0 in force, 1 announced.')
    expect(parts.desc).not.toContain('fog')
    // a warning that is in force too: the badge counts what is in force, with its colour, and tells the higher level that is announced
    alerts = [over, GLAZE, WIND]
    expect(badge((await raw(`/warnings.svg?${point(1)}`)).text).value).toBe('1 warning, orange · red announced')
  })

  it('reads the glaze that is announced, in force and over as the clock moves, the server asking the backend again after 5 minutes', async () => {
    alerts = [GLAZE]
    expect(badge((await raw(`/warnings.svg?${POINT}`)).text).value).toBe('1 announced, red')
    // 4 hours on the glaze (from +3 h to +9 h) is in force
    clock = NOW + 4 * 3_600_000
    expect(badge((await raw(`/warnings.svg?${POINT}`)).text).value).toBe('1 warning, red')
    // 10 hours on it is over
    clock = NOW + 10 * 3_600_000
    expect(badge((await raw(`/warnings.svg?${POINT}`)).text).value).toBe('no warnings')
    expect(reads()).toHaveLength(3)
  })

  it('judges what is in force at the moment it answers, not at the moment it read: a warning that ends inside the 5 minutes the read is kept is over', async () => {
    // it ends in 3 minutes
    alerts = [{ ...FOG, alert_id: 'short', endHours: 0.05 }]
    expect(badge((await raw(`/warnings.svg?${POINT}`)).text).value).toBe('1 warning, yellow')
    clock = NOW + 4 * 60_000
    expect(badge((await raw(`/warnings.svg?${POINT}`)).text).value).toBe('no warnings')
    expect(reads()).toHaveLength(1)
  })

  it('counts the preliminary information on severe weather apart: a badge of it alone says so, in its own colour, and no level is taken from it', async () => {
    alerts = [PRELIMINARY]
    let parts = badge((await raw(`/warnings.svg?${POINT}`)).text)

    expect(parts.value).toBe('preliminary info')
    expect(parts.fill).toBe(LEVEL_FILLS.preliminary)
    expect(parts.desc).toContain('preliminary information on severe weather')
    alerts = [PRELIMINARY, FOG]
    parts = badge((await raw(`/warnings.svg?${point(1)}`)).text)
    // the warning's yellow, and the preliminary information is told in the description
    expect(parts.value).toBe('1 warning, yellow')
    expect(parts.desc).toContain('Also 1 message of preliminary information on severe weather.')
  })

  it('names the level where DWD gives none: grey, "level n/a" in the value and "not given" in the description', async () => {
    alerts = [{ ...FOG, severity: 'Unknown' }]
    const parts = badge((await raw(`/warnings.svg?${POINT}`)).text)

    expect(parts.value).toBe('1 warning, level n/a')
    expect(parts.fill).toBe(LEVEL_FILLS.unknown)
    expect(parts.desc).toContain('The highest level in force: the level is not given.')
  })

  it('names at most six events and counts the others', async () => {
    alerts = Array.from({ length: 8 }, (_, index) => ({ ...WIND, alert_id: `wind-${index}` }))
    const { desc } = badge((await raw(`/warnings.svg?${POINT}`)).text)

    expect(desc!.match(/wind gusts/g)).toHaveLength(6)
    expect(desc).toContain('and 2 more.')
  })

  it.each([
    [6, 6, null],
    [7, 6, 'and 1 more.'],
  ])('names all of %i events up to six and says "and 1 more" for the seventh, no sooner', async (count, named, more) => {
    alerts = Array.from({ length: count }, (_, index) => ({ ...WIND, alert_id: `wind-${index}` }))
    const { desc } = badge((await raw(`/warnings.svg?${POINT}`)).text)

    expect(desc!.match(/wind gusts/g)).toHaveLength(named)
    if (more)
      expect(desc).toContain(more)
    else
      expect(desc).not.toContain(' more.')
  })

  it('counts the phases of the warnings and not of the preliminary information: a level 3 announced for later is "1 announced" though preliminary information is in force', async () => {
    alerts = [GLAZE, { ...PRELIMINARY, onsetHours: -1 }]
    const parts = badge((await raw(`/warnings.svg?${POINT}`)).text)

    expect(parts.value).toBe('1 announced, red')
    expect(parts.desc).toContain('DWD has 1 warning for the point 53.55, 9.99: 0 in force, 1 announced.')
    expect(parts.desc).toContain('Also 1 message of preliminary information on severe weather.')
  })

  it('says "1 in force, 0 announced" of one warning in force and a preliminary information, not 2 in force', async () => {
    alerts = [WIND, { ...PRELIMINARY, onsetHours: -1 }]
    const parts = badge((await raw(`/warnings.svg?${POINT}`)).text)

    expect(parts.value).toBe('1 warning, orange')
    expect(parts.desc).toContain('DWD has 1 warning for the point 53.55, 9.99: 1 in force, 0 announced.')
    // and announced preliminary information is no announced warning
    alerts = [WIND, PRELIMINARY]
    const later = badge((await raw(`/warnings.svg?${point(3)}`)).text)
    expect(later.desc).toContain('1 in force, 0 announced.')
  })

  it('tells the count in force with its highest colour, and a higher level that is announced after it, in a few words', async () => {
    alerts = [FOG, GLAZE]
    const parts = badge((await raw(`/warnings.svg?${POINT}`)).text)

    expect(parts.value).toBe('1 warning, yellow · red announced')
    // the fill is what is in force
    expect(parts.fill).toBe(LEVEL_FILLS[1])
    expect(parts.ink).toBe('#1f2328')
    expect(parts.title).toBe('DWD · 53.55, 9.99: 1 warning, yellow · red announced')
    expect(parts.desc).toContain('DWD has 2 warnings for the point 53.55, 9.99: 1 in force, 1 announced.')
    expect(parts.desc).toContain('The highest level in force is 1 of 4 (yellow). A higher level is announced: 3 of 4 (red).')
  })

  it('leaves an announced level that is not higher to the description: the value is the in-force count and colour alone', async () => {
    alerts = [THUNDER, { ...WIND, onsetHours: 1 }, { ...THUNDER, alert_id: 'later-red', onsetHours: 2 }]
    const parts = badge((await raw(`/warnings.svg?${POINT}`)).text)

    expect(parts.value).toBe('1 warning, red')
    expect(parts.desc).toContain('1 in force, 2 announced.')
    expect(parts.desc).not.toContain('A higher level is announced')
  })

  it('fits the longest value it can write: a hundred warnings in force at one level and a dark red announced, within the badge\'s limit', async () => {
    alerts = [...Array.from({ length: 100 }, (_, index) => ({ ...WIND, alert_id: `w-${index}` })), { ...THUNDER, severity: 'Extreme', onsetHours: 2, alert_id: 'x' }]
    const parts = badge((await raw(`/warnings.svg?${POINT}`)).text)

    expect(parts.value).toBe('100 warnings, orange · dark red announced')
    expect(parts.value!.endsWith('…')).toBe(false)
  })

  it('tells a warning of a language: the events are DWD\'s own words in the product asked for, the badge\'s are English', async () => {
    alerts = [THUNDER]
    const german = badge((await raw(`/warnings.svg?${POINT}&language=de`)).text)
    const multi = badge((await raw(`/warnings.svg?${POINT}&language=mul`)).text)

    expect(Object.fromEntries(reads()[0]!.query).language).toBe('de')
    expect(Object.fromEntries(reads()[1]!.query).language).toBe('mul')
    expect(german.desc).toContain('GEWITTER (level 3)')
    // `mul` writes the first block in German
    expect(multi.desc).toContain('GEWITTER (level 3)')
    expect(german.value).toBe('1 warning, red')
  })
})

describe('the badge of a name', () => {
  it('asks the backend for the name as `alerts` takes it, names the badge by it, and counts what the backend names', async () => {
    alerts = [THUNDER]
    const parts = badge((await raw('/warnings.svg?name=Hamburg')).text)

    expect(Object.fromEntries(reads()[0]!.query)).toEqual({ granularity: 'community', language: 'en', name: 'Hamburg' })
    expect(parts.label).toBe('DWD · Hamburg')
    expect(parts.value).toBe('1 warning, red')
    expect(parts.desc).toContain('for an area named \'Hamburg\'')
  })

  it('counts a warning for the sea, which has no polygon and which only a name finds', async () => {
    alerts = [NEAR_GALE]
    const parts = badge((await raw('/warnings.svg?name=Ostfriesische%20K%C3%BCste')).text)

    expect(parts.value).toBe('1 warning, yellow')
    expect(parts.desc).toContain('near gale (level 1)')
  })

  it('is blue and says "none found", never green, where no warning lists the name: a name that matches nothing is no all-clear', async () => {
    const parts = badge((await raw('/warnings.svg?name=Munich')).text)

    expect(parts.value).toBe('none found')
    expect(parts.fill).toBe(BADGE_FILLS.info)
    expect(parts.fill).not.toBe(BADGE_FILLS.clear)
    expect(parts.desc).toContain('No warning of DWD lists an area named \'Munich\'.')
    expect(parts.desc).toContain('this is no all-clear')
    expect(parts.desc).toContain('Ask by point')
  })

  it('is as careful with a point and a name together: both go to the backend, and none found is blue', async () => {
    const parts = badge((await raw(`/warnings.svg?${POINT}&name=Hamburg`)).text)

    expect(Object.fromEntries(reads()[0]!.query)).toEqual({ granularity: 'community', language: 'en', latitude: '53.55', longitude: '9.99', name: 'Hamburg' })
    expect(parts.label).toBe('DWD · Hamburg')
    expect(parts.value).toBe('none found')
    expect(parts.desc).toContain('the point 53.55, 9.99 and an area named \'Hamburg\'')
  })

  it('takes the label of the request in place of the place', async () => {
    const parts = badge((await raw(`/warnings.svg?${POINT}&label=${encodeURIComponent('Hamburg Hbf')}`)).text)

    expect(parts.label).toBe('Hamburg Hbf')
    expect(parts.title).toBe('Hamburg Hbf: no warnings')
  })
})

describe('a place outside Germany', () => {
  it.each([
    ['Paris', 'lat=48.85&lon=2.35'],
    ['Madrid', 'lat=40.4&lon=-3.7'],
    ['Reykjavik', 'lat=64.1&lon=-21.9'],
    ['the south', 'lat=-33.9&lon=151.2'],
    ['a point and a name', 'lat=48.85&lon=2.35&name=Hamburg'],
  ])('says that DWD\'s warnings do not cover %s and asks the backend nothing', async (_name, query) => {
    const { status, text, headers } = await raw(`/warnings.svg?${query}`)

    expect(status).toBe(200)
    const parts = badge(text)
    expect(parts.value).toBe('Germany only')
    expect(parts.fill).toBe(BADGE_FILLS.info)
    expect(parts.desc).toContain('DWD\'s warnings cover Germany only. No warnings source covers the point')
    expect(seen).toHaveLength(0)
    // the answer does not change with the warnings: kept longer
    expect(headers.get('cache-control')).toBe('public, max-age=3600')
    expect(headers.get('etag')).toMatch(/^"[\w-]{27}"$/)
  })

  const NEIGHBOURS = [
    ['Amsterdam', 'lat=52.37&lon=4.9'],
    ['Brussels', 'lat=50.85&lon=4.35'],
    ['Copenhagen', 'lat=55.68&lon=12.57'],
    ['Prague, which the box holds', 'lat=50.08&lon=14.43'],
    ['Zürich', 'lat=47.37&lon=8.54'],
    ['Strasbourg', 'lat=48.58&lon=7.75'],
    ['Innsbruck', 'lat=47.27&lon=11.39'],
    ['Salzburg', 'lat=47.8&lon=13.04'],
    ['Basel', 'lat=47.56&lon=7.59'],
    ['Venlo, a few km across the border', 'lat=51.37&lon=6.17'],
    ['Kreuzlingen, next to Konstanz', 'lat=47.65&lon=9.17'],
    ['Zgorzelec, next to Görlitz', 'lat=51.15&lon=15.01'],
    ['a point of France that is in the box', 'lat=47.5&lon=3.5'],
  ] as const
  /** Towns of Germany that the zone of the position reads as a neighbour's, and waters it reads so too */
  const FUZZ = [
    ['Heringsdorf, on Usedom: Warsaw', 'lat=53.95&lon=14.17'],
    ['Bansin, on Usedom: Warsaw', 'lat=53.97&lon=14.13'],
    ['Ahlbeck, on Usedom: Warsaw', 'lat=53.94&lon=14.19'],
    ['Hiddensee: Copenhagen', 'lat=54.57&lon=13.1'],
    ['Süderlügum: Copenhagen', 'lat=54.87&lon=8.93'],
    ['Füssen: Vienna', 'lat=47.57&lon=10.7'],
    ['Reichenau: Zurich', 'lat=47.69&lon=9.06'],
    ['Furth im Wald: Prague', 'lat=49.31&lon=12.84'],
    ['Philippsreut: Prague', 'lat=48.84&lon=13.69'],
    ['the Pomeranian Bay: Warsaw', 'lat=54.0&lon=14.3'],
  ] as const

  it.each([...NEIGHBOURS, ...FUZZ])('asks the backend for %s, whatever the zone of its position says, and is blue "none found" where nothing matched: never green, never "Germany only"', async (_name, query) => {
    const { status, text } = await raw(`/warnings.svg?${query}`)

    expect(status).toBe(200)
    const parts = badge(text)
    expect(parts.value).toBe('none found')
    expect(parts.fill).toBe(BADGE_FILLS.info)
    expect(parts.desc).toContain('The point may lie outside DWD\'s area')
    expect(parts.desc).toContain('this is no all-clear')
    expect(reads()).toHaveLength(1)
  })

  it.each([...NEIGHBOURS, ...FUZZ])('shows the warning the backend found for %s, whatever the zone of its position says', async (_name, query) => {
    alerts = [THUNDER]
    const parts = badge((await raw(`/warnings.svg?${query}`)).text)

    expect(parts.value).toBe('1 warning, red')
    expect(parts.fill).toBe(LEVEL_FILLS[3])
    expect(reads()).toHaveLength(1)
  })

  it('shows a red warning in Heringsdorf, not "Germany only", and a blue "none found" without one', async () => {
    alerts = [THUNDER]
    expect(badge((await raw('/warnings.svg?lat=53.95&lon=14.17&label=Heringsdorf')).text)).toMatchObject({ label: 'Heringsdorf', value: '1 warning, red' })
    alerts = []
    expect(badge((await raw('/warnings.svg?lat=53.95&lon=14.171&label=Heringsdorf')).text)).toMatchObject({ value: 'none found', fill: BADGE_FILLS.info })
  })

  it('is green for Kleinwalsertal and Jungholz, which the zone reads as Germany\'s: Austrian places reached from Germany only, an accepted fuzz of the border', async () => {
    expect(badge((await raw('/warnings.svg?lat=47.35&lon=10.15')).text).value).toBe('no warnings')
    expect(badge((await raw('/warnings.svg?lat=47.52&lon=10.43')).text).value).toBe('no warnings')
  })

  it.each([
    ['Görlitz, at the Polish border', 'lat=51.15&lon=14.99'],
    ['Kehl, at the French one', 'lat=48.57&lon=7.82'],
    ['Konstanz, at the Swiss one', 'lat=47.66&lon=9.18'],
    ['Aachen, at the Belgian and Dutch', 'lat=50.78&lon=6.08'],
    ['Flensburg, at the Danish', 'lat=54.78&lon=9.44'],
    ['Passau, at the Austrian', 'lat=48.57&lon=13.43'],
    ['Helgoland', 'lat=54.18&lon=7.89'],
  ])('asks the backend for %s: a point right inside the border is Germany\'s', async (_name, query) => {
    const { text } = await raw(`/warnings.svg?${query}`)

    expect(badge(text).value).toBe('no warnings')
    expect(reads()).toHaveLength(1)
  })

  it('asks the backend for a point at sea, where DWD warns for the German Bight and the Baltic, and for no point outside the box: "Germany only" is for the box\'s outside alone', async () => {
    expect(badge((await raw('/warnings.svg?lat=54.5&lon=7.0')).text).value).toBe('no warnings')
    expect(reads()).toHaveLength(1)
    for (const outside of ['lat=57&lon=7.0', 'lat=54.5&lon=2.5', 'lat=46.9&lon=9', 'lat=50&lon=16.1', 'lat=48.85&lon=2.35']) {
      const { text } = await raw(`/warnings.svg?${outside}`)
      expect(badge(text).value, outside).toBe('Germany only')
      expect(badge(text).fill).toBe(BADGE_FILLS.info)
    }
    expect(reads()).toHaveLength(1)
  })
})

describe('a point with warnings that have no polygon (the sea areas)', () => {
  /** The backend's answer to a point that no polygon contains, as `_none_for_place` of `alerts` writes it where `n` of the warnings in force have no polygon */
  const noPolygon = (n: number, point = '54.5, 7.0') => (_request: IncomingMessage, response: ServerResponse) => {
    const body = alertsAnswer({ now: NOW, alerts: [] })
    body.metadata.warnings = [{
      code: 'no-alerts-for-place',
      message: `No warning of the snapshot has an area that contains the point ${point} (28 are for other places). That is the answer, not an error: no warning with a polygon covers it. ${n} of them have no polygon (the sea), which a point cannot find: ask for them by name, or with granularity=district.`,
    }] as never
    respond(response, 200, body)
  }

  it.each([
    ['the German Bight', 'lat=54.5&lon=7.0'],
    ['the North Sea off Denmark', 'lat=55.5&lon=5.0'],
  ])('is blue "none found", never green, at sea (%s) while a warning for a sea area is in force, and says where to look', async (_name, query) => {
    answer = noPolygon(1)
    const { status, text } = await raw(`/warnings.svg?${query}`)

    expect(status).toBe(200)
    const parts = badge(text)
    expect(parts.value).toBe('none found')
    expect(parts.fill).toBe(BADGE_FILLS.info)
    expect(parts.desc).toContain('1 warning in force names only an area (the sea, a coast) and has no polygon')
    expect(parts.desc).toContain('this is no all-clear for the sea or the coast')
    expect(parts.desc).toContain('Look them up by name')
    expect(text).not.toContain('no warnings')
  })

  it('says the same in the plural at sea', async () => {
    answer = noPolygon(3)

    expect(badge((await raw('/warnings.svg?lat=54.5&lon=7.0')).text).desc).toContain('3 warnings in force name only an area (the sea, a coast) and have no polygon')
  })

  it('is green on German land, Hamburg, though warnings for the sea are in force: the warnings of a community all have a polygon, so a point on land cannot miss one that has none', async () => {
    answer = noPolygon(3, '53.55, 9.99')
    const { status, text } = await raw(`/warnings.svg?${POINT}`)

    expect(status).toBe(200)
    expect(badge(text)).toMatchObject({ value: 'no warnings', fill: BADGE_FILLS.clear })
    // and the description still says that the warnings that name only an area are not matched to a point
    expect(badge(text).desc).toContain('Warnings that name only an area (the sea, a coast) are not matched to a point.')
  })

  it('shows the warnings of a point on land that has its own, whatever warnings for the sea are in force', async () => {
    answer = (_request, response) => {
      const body = alertsAnswer({ now: NOW, alerts: [WIND] })
      body.metadata.warnings = [] as never
      respond(response, 200, body)
    }
    expect(badge((await raw(`/warnings.svg?${POINT}`)).text).value).toBe('1 warning, orange')
  })

  it.each([
    ['Helgoland, the island: the zone of Germany', 'lat=54.18&lon=7.89'],
    ['Sylt, List', 'lat=55.02&lon=8.43'],
    ['Cuxhaven', 'lat=53.87&lon=8.7'],
    ['Norddeich', 'lat=53.6247&lon=7.1608'],
    ['Borkum', 'lat=53.59&lon=6.67'],
    ['Warnemünde', 'lat=54.18&lon=12.09'],
  ])('stays on the land rule at %s, which the zone of its position puts in Germany and not at sea: green while warnings for the sea are in force', async (_name, query) => {
    answer = noPolygon(2, 'x')
    const parts = badge((await raw(`/warnings.svg?${query}`)).text)

    expect(parts.value).toBe('no warnings')
    expect(parts.fill).toBe(BADGE_FILLS.clear)
    expect(reads()).toHaveLength(1)
  })

  it('is green at sea where the backend says no such warning is in force', async () => {
    answer = (_request, response) => {
      const body = alertsAnswer({ now: NOW, alerts: [] })
      body.metadata.warnings = [{ code: 'no-alerts-for-place', message: 'No warning of the snapshot has an area that contains the point 54.5, 7.0 (2 are for other places). That is the answer, not an error: nothing in force covers it.' }] as never
      respond(response, 200, body)
    }
    expect(badge((await raw('/warnings.svg?lat=54.5&lon=7.0')).text).value).toBe('no warnings')
  })

  it('counts the warnings that match a point at sea and leaves the others to the description', async () => {
    alerts = [WIND]
    const parts = badge((await raw('/warnings.svg?lat=54.5&lon=7.0')).text)

    expect(parts.value).toBe('1 warning, orange')
    expect(parts.desc).toContain('Warnings that name only an area')
  })

  it('keeps the answer: it is an answer, read once for the same point', async () => {
    answer = noPolygon(1)
    await raw('/warnings.svg?lat=54.5&lon=7.0')
    await raw('/warnings.svg?lat=54.5&lon=7.0&label=x')

    expect(reads()).toHaveLength(1)
  })
})

describe('a point in DWD\'s coastal waters (GH-4589)', () => {
  const NEAR_GALE = ALERTS[3]!
  /** The areas, their warn cells and a point in the water of each (DWD's own outlines, found by hand) */
  const AREAS = [
    ['Ostfriesische Küste', '501000001', 'lat=53.75&lon=7.4'],
    ['Helgoland', '501000002', 'lat=54.3&lon=8.0'],
    ['Elbe-/Wesermündung', '501000003', 'lat=53.9&lon=8.65'],
    ['Elbe von Hamburg bis Cuxhaven', '501000004', 'lat=53.85&lon=9.0'],
    ['Nordfriesische Küste', '501000005', 'lat=54.7&lon=8.0'],
    ['Flensburg bis Fehmarn', '501000006', 'lat=54.6&lon=10.4'],
    ['Östlich Fehmarn bis Rügen', '501000007', 'lat=54.3&lon=12.0'],
    ['Östlich Rügen', '501000008', 'lat=54.6&lon=14.0'],
  ] as const
  /** A warning with no polygon, in force for the area of the warn cell */
  const seaWarning = (id: string, name: string) => ({ ...NEAR_GALE, alert_id: `2.49.0.0.276.0.DWD.PVW.${id}.MUL`, area_names: [name], warncell_ids: [id] })

  /**
   * The backend as the real one answers: a read by a warn cell (`name`) finds the warnings issued for it, a read by a point finds only the warnings with a polygon
   * that holds it (none here), and says so in its own words, with the count of the warnings that have no polygon, where it finds none
   */
  const coastalBackend = (inForce: typeof ALERTS, polygonless = inForce.length) => (_request: IncomingMessage, response: ServerResponse, query: URLSearchParams) => {
    const name = query.get('name')
    const found = name ? inForce.filter(alert => alert.warncell_ids.includes(name)) : []
    const body = alertsAnswer({ now: NOW, alerts: found })
    if (found.length === 0) {
      body.metadata.warnings = [{
        code: 'no-alerts-for-place',
        message: name
          ? `No warning in force lists an area named '${name}' (${inForce.length} are for other places).`
          : `No warning of the snapshot has an area that contains the point ${query.get('latitude')}, ${query.get('longitude')} (${inForce.length} are for other places). That is the answer, not an error: no warning with a polygon covers it. ${polygonless} of them have no polygon (the sea), which a point cannot find: ask for them by name, or with granularity=district.`,
      }] as never
    }
    respond(response, 200, body)
  }

  /** The `name` of each read, in order: the point's own read has none. The reads of a point run side by side, so what is told is which reads were made */
  const names = () => reads().map(read => read.query.get('name')).sort((a, b) => String(a).localeCompare(String(b)))

  it.each(AREAS)('shows the warning of %s (%s) for a point in its water, read by the area\'s warn cell: yellow while the near gale with no polygon is in force', async (name, id, query) => {
    answer = coastalBackend([seaWarning(id, name)])
    const { status, text } = await raw(`/warnings.svg?${query}`)

    expect(status).toBe(200)
    const parts = badge(text)
    expect(parts.value).toBe('1 warning, yellow')
    expect(parts.fill).toBe(LEVEL_FILLS[1])
    expect(parts.desc).toContain(`DWD's outline of the coastal water ${name}`)
    // the read for the point, and the read for the area by its warn cell, in the community product as the other
    expect(names()).toEqual([id, null])
    expect(reads().map(read => read.query.get('granularity'))).toEqual(['community', 'community'])
    expect(reads().filter(read => read.query.get('latitude') !== null)).toHaveLength(1)
    expect(reads().find(read => read.query.get('name') === id)!.query.get('latitude')).toBeNull()
  })

  it.each(AREAS)('is green for a point in %s (%s) where its area has no warning in force, though the warnings of the other areas are: the backend\'s count of the polygon-less ones is not this point\'s', async (name, id, query) => {
    const others = AREAS.filter(area => area[1] !== id).map(area => seaWarning(area[1], area[0]))
    answer = coastalBackend(others, 7)
    const { status, text } = await raw(`/warnings.svg?${query}`)

    expect(status).toBe(200)
    const parts = badge(text)
    expect(parts.value).toBe('no warnings')
    expect(parts.fill).toBe(BADGE_FILLS.clear)
    expect(parts.desc).toContain(`DWD's outline of the coastal water ${name}`)
    expect(names()).toEqual([id, null])
  })

  it('reads the area of each of the three where they meet, one after the other, and counts the warning of any of them', async () => {
    answer = coastalBackend([seaWarning('501000002', 'Helgoland')])
    const parts = badge((await raw('/warnings.svg?lat=54&lon=7.925')).text)

    expect(names()).toEqual(['501000001', '501000002', '501000003', null])
    expect(parts.value).toBe('1 warning, yellow')
    expect(parts.desc).toContain('the coastal waters Ostfriesische Küste and Helgoland and Elbe-/Wesermündung')
  })

  it.each([
    ['Cuxhaven', 'lat=53.8605&lon=8.6944'],
    ['Norddeich', 'lat=53.6247&lon=7.1608'],
    ['Helgoland, the island', 'lat=54.1807&lon=7.8905'],
    ['Westerland on Sylt', 'lat=54.9079&lon=8.3036'],
    ['Borkum', 'lat=53.5898&lon=6.6643'],
    ['Burg on Fehmarn', 'lat=54.4412&lon=11.1932'],
    ['Warnemünde', 'lat=54.1767&lon=12.085'],
    ['Hamburg', 'lat=53.5511&lon=9.9937'],
  ])('keeps %s, a town on land, on the land rule: one read, green though a warning for the coast is in force', async (_name, query) => {
    answer = coastalBackend(AREAS.map(area => seaWarning(area[1], area[0])), 8)
    const parts = badge((await raw(`/warnings.svg?${query}`)).text)

    expect(parts.value).toBe('no warnings')
    expect(parts.fill).toBe(BADGE_FILLS.clear)
    expect(reads()).toHaveLength(1)
    expect(names()).toEqual([null])
  })

  it('leaves the open German Bight blue while a warning with no polygon is in force: it is in no area, and the zone says sea', async () => {
    answer = coastalBackend(AREAS.map(area => seaWarning(area[1], area[0])), 8)
    const parts = badge((await raw('/warnings.svg?lat=54.5&lon=7.0')).text)

    expect(parts.value).toBe('none found')
    expect(parts.fill).toBe(BADGE_FILLS.info)
    expect(reads()).toHaveLength(1)
  })

  it('asks the backend for a point with a name as it did: by both, and no area read', async () => {
    answer = coastalBackend([seaWarning('501000001', 'Ostfriesische Küste')])
    const parts = badge((await raw('/warnings.svg?lat=53.75&lon=7.4&name=Ostfriesische%20K%C3%BCste')).text)

    expect(parts.value).toBe('none found')
    expect(reads()).toHaveLength(1)
    expect(names()).toEqual(['Ostfriesische Küste'])
  })

  it('keeps the answer for the point as one: the reads of its areas are made once for five minutes', async () => {
    answer = coastalBackend([seaWarning('501000001', 'Ostfriesische Küste')])
    await raw('/warnings.svg?lat=53.75&lon=7.4')
    await raw('/warnings.svg?lat=53.75&lon=7.4&label=x')

    expect(reads()).toHaveLength(2)
    clock = NOW + 5 * 60_000 + 1000
    await raw('/warnings.svg?lat=53.75&lon=7.4')
    expect(reads()).toHaveLength(4)
  })

  it('takes a place of the route\'s queue for each read, and none is held while another waits: a corner of three areas runs its four reads two at a time', async () => {
    let slots = 0
    let running = 0
    let most = 0
    const counting = async (task: () => Promise<unknown>) => {
      slots += 1
      running += 1
      most = Math.max(most, running)
      try {
        return await task()
      }
      finally {
        running -= 1
      }
    }
    await mount({ queue: counting })
    answer = (request, response, query) => {
      // slow enough for the reads to overlap
      setTimeout(coastalBackend([seaWarning('501000002', 'Helgoland')]), 30, request, response, query)
    }
    await raw('/warnings.svg?lat=54&lon=7.925')

    expect(reads()).toHaveLength(4)
    expect(slots).toBe(4)
    // side by side: more than one at a time, as the route's queue allows
    expect(most).toBeGreaterThan(1)
  })

  it('does not deadlock where two points in an area hold the two places of the queue: with its own limit of two places, each read gets one in turn', async () => {
    const { createLimiter } = await import('../../server/utils/ttlCache')
    await mount({ queue: createLimiter(2, { maxWaiting: 8, maxWaitMs: 5000 }) })
    answer = coastalBackend([seaWarning('501000001', 'Ostfriesische Küste')])
    const both = await Promise.all(['lat=53.75&lon=7.4', 'lat=53.76&lon=7.41'].map(query => raw(`/warnings.svg?${query}`)))

    expect(both.map(result => badge(result.text).value)).toEqual(['1 warning, yellow', '1 warning, yellow'])
  })

  it('reads an area once for any number of points in it, for 5 minutes: three points in the Ostfriesische Küste are 3 reads of a point and 1 of the area', async () => {
    answer = coastalBackend([seaWarning('501000001', 'Ostfriesische Küste')])
    for (const query of ['lat=53.75&lon=7.4', 'lat=53.76&lon=7.41', 'lat=53.74&lon=7.39']) {
      const parts = badge((await raw(`/warnings.svg?${query}`)).text)
      expect(parts.value, query).toBe('1 warning, yellow')
    }

    expect(reads()).toHaveLength(4)
    expect(reads().filter(read => read.query.get('name') === '501000001')).toHaveLength(1)
    expect(reads().filter(read => read.query.get('name') === null)).toHaveLength(3)
    // an area is read once for each language, and again when its 5 minutes are over
    await raw('/warnings.svg?lat=53.75&lon=7.4&language=de')
    expect(reads().filter(read => read.query.get('name') === '501000001')).toHaveLength(2)
    clock = NOW + 5 * 60_000 + 1000
    await raw('/warnings.svg?lat=53.77&lon=7.42')
    expect(reads().filter(read => read.query.get('name') === '501000001')).toHaveLength(3)
  })

  it('is no younger than its oldest read: a point read now with an area read 200 seconds ago is kept for what is left of the area\'s 5 minutes, 100 seconds', async () => {
    answer = coastalBackend([seaWarning('501000001', 'Ostfriesische Küste')])
    expect((await raw('/warnings.svg?lat=53.75&lon=7.4')).headers.get('cache-control')).toBe('public, max-age=300')
    clock = NOW + 200_000
    const second = await raw('/warnings.svg?lat=53.76&lon=7.41')

    expect(reads().filter(read => read.query.get('name') === '501000001')).toHaveLength(1)
    expect(second.headers.get('cache-control')).toBe('public, max-age=100')
  })

  it('keeps no failed read of an area: the next point in it reads the area again, and the area is read when the backend is back', async () => {
    let fail = true
    answer = (request, response, query) => {
      if (fail && query.get('name'))
        respond(response, 503, { type: 'urn:wetterdienst:problem:unavailable', title: 'Service Unavailable', status: 503, detail: 'later' })
      else
        coastalBackend([seaWarning('501000001', 'Ostfriesische Küste')])(request, response, query)
    }
    expect((await raw('/warnings.svg?lat=53.75&lon=7.4')).status).toBe(503)
    expect((await raw('/warnings.svg?lat=53.76&lon=7.41')).status).toBe(503)
    expect(reads().filter(read => read.query.get('name') === '501000001')).toHaveLength(2)
    fail = false
    expect(badge((await raw('/warnings.svg?lat=53.77&lon=7.42')).text).value).toBe('1 warning, yellow')
    expect(reads().filter(read => read.query.get('name') === '501000001')).toHaveLength(3)
  })

  it('keeps the area\'s read apart from the point\'s: a point whose own read is not whole is no answer, and the area read stays for the next', async () => {
    answer = (request, response, query) => {
      if (query.get('name') === null) {
        const body = alertsAnswer({ now: NOW, alerts: [] })
        body.metadata.warnings = [{ code: 'file-skipped', message: 'a file was skipped' }] as never
        respond(response, 200, body)
      }
      else {
        coastalBackend([seaWarning('501000001', 'Ostfriesische Küste')])(request, response, query)
      }
    }
    expect((await raw('/warnings.svg?lat=53.75&lon=7.4')).status).toBe(502)
    answer = coastalBackend([seaWarning('501000001', 'Ostfriesische Küste')])
    expect(badge((await raw('/warnings.svg?lat=53.76&lon=7.41')).text).value).toBe('1 warning, yellow')
    expect(reads().filter(read => read.query.get('name') === '501000001')).toHaveLength(1)
  })

  it('counts the warnings of the point and of the area together, whatever the point\'s own read found: a yellow polygon warning and an orange coastal-water one are 2 warnings, orange', async () => {
    const orange = { ...seaWarning('501000001', 'Ostfriesische Küste'), severity: 'Moderate' }
    answer = (_request, response, query) => {
      const found = query.get('name') ? [orange] : [FOG]
      respond(response, 200, alertsAnswer({ now: NOW, alerts: found }))
    }
    const parts = badge((await raw('/warnings.svg?lat=53.75&lon=7.4')).text)

    expect(parts.value).toBe('2 warnings, orange')
    expect(parts.fill).toBe(LEVEL_FILLS[2])
    expect(parts.desc).toContain('fog (level 1)')
    expect(parts.desc).toContain('near gale (level 2)')
  })

  it('is never green where the read of the area fails: the badge of a failure, and nothing is kept', async () => {
    answer = (_request, response, query) => {
      if (query.get('name'))
        respond(response, 503, { type: 'urn:wetterdienst:problem:unavailable', title: 'Service Unavailable', status: 503, detail: 'later' })
      else
        respond(response, 200, alertsAnswer({ now: NOW, alerts: [] }))
    }
    const { status, text, headers } = await raw('/warnings.svg?lat=53.75&lon=7.4')

    expect(status).toBe(503)
    expect(badge(text).value).toBe('unavailable')
    expect(text).not.toContain('no warnings')
    expect(headers.get('cache-control')).toBe('no-store')
    answer = coastalBackend([])
    expect(badge((await raw('/warnings.svg?lat=53.75&lon=7.4')).text).value).toBe('no warnings')
  })

  it('is never green where the read of the area says a part of the data was skipped: a 502', async () => {
    answer = (_request, response, query) => {
      const body = alertsAnswer({ now: NOW, alerts: [] })
      if (query.get('name'))
        body.metadata.warnings = [{ code: 'file-skipped', message: 'a file was skipped' }] as never
      respond(response, 200, body)
    }
    const { status, text } = await raw('/warnings.svg?lat=53.75&lon=7.4')

    expect(status).toBe(502)
    expect(text).not.toContain('no warnings')
  })
})

describe('what the request may be', () => {
  it.each([
    ['', 'lat', 'Give lat and lon, or name'],
    ['name=', 'lat', 'Give lat and lon, or name'],
    ['name=%20%20', 'lat', 'Give lat and lon, or name'],
    ['lat=53.55', 'lon', 'Give lat and lon together'],
    ['lon=9.99', 'lat', 'Give lat and lon together'],
    ['lat=53.55&lon=', 'lon', 'Give lat and lon together'],
    ['lat=north&lon=9.99', 'lat', 'Invalid parameter: lat'],
    ['lat=53.55&lon=east', 'lon', 'Invalid parameter: lon'],
    ['lat=91&lon=9.99', 'lat', 'Invalid parameter: lat'],
    ['lat=-90.0001&lon=9.99', 'lat', 'Invalid parameter: lat'],
    ['lat=53.55&lon=180.5', 'lon', 'Invalid parameter: lon'],
    ['lat=1e1&lon=9.99', 'lat', 'Invalid parameter: lat'],
    ['lat=0x10&lon=9.99', 'lat', 'Invalid parameter: lat'],
    ['lat=NaN&lon=9.99', 'lat', 'Invalid parameter: lat'],
    ['lat=Infinity&lon=9.99', 'lat', 'Invalid parameter: lat'],
    ['lat=1234&lon=9.99', 'lat', 'Invalid parameter: lat'],
    [`${POINT}&language=ru`, 'language', 'Invalid parameter: language'],
    [`name=${'x'.repeat(101)}`, 'name', 'Input should be at most 100 characters'],
    [`${POINT}&label=${'x'.repeat(200)}`, 'label', 'Input should be at most 32 characters'],
  ])('answers /warnings.svg?%s with a 422 and a grey badge that names the parameter, asking the backend nothing', async (query, _parameter, detail) => {
    const { status, text, headers } = await raw(`/warnings.svg?${query}`)

    expect(status).toBe(422)
    expect(headers.get('content-type')).toBe('image/svg+xml; charset=utf-8')
    const parts = badge(text)
    expect(parts.label).toBe('DWD warnings')
    expect(parts.value).toBe('invalid request')
    expect(parts.fill).toBe(BADGE_FILLS.failure)
    expect(parts.desc).toBe(detail)
    expect(seen).toHaveLength(0)
    // a wrong request stays wrong: kept for 5 minutes
    expect(headers.get('cache-control')).toBe('public, max-age=300')
  })

  it('writes no value of the request into the badge of a refusal', async () => {
    const { text } = await raw(`/warnings.svg?lat=${encodeURIComponent('<script>alert(1)</script>')}&lon=9.99&name=secret-name`)

    expect(text).not.toContain('script')
    expect(text).not.toContain('alert')
    expect(text).not.toContain('secret-name')
  })

  it('reads a coordinate to 4 decimals (11 m) and as the one number it is: one key, one read, and what the backend is asked', async () => {
    await raw('/warnings.svg?lat=53.55&lon=9.99')
    await raw('/warnings.svg?lat=53.550000&lon=9.990001')
    await raw('/warnings.svg?lat=%2053.55004&lon=9.99%20')
    await raw('/warnings.svg?lat=53.5501&lon=9.99')

    expect(reads().map(read => [read.query.get('latitude'), read.query.get('longitude')])).toEqual([['53.55', '9.99'], ['53.5501', '9.99']])
  })

  it.each([
    ['53.550000000000004', '53.55'],
    ['53.1234567890123456789', '53.1235'],
    ['53.55000000000000000000000000000001', '53.55'],
    ['53', '53'],
    ['+53.5', null],
    ['53.', null],
    ['.5', null],
  ])('reads %s as a decimal of any length and rounds it to 4 places: %s', async (text, sent) => {
    const { status } = await raw(`/warnings.svg?lat=${encodeURIComponent(text)}&lon=9.99`)

    if (sent === null) {
      expect(status).toBe(422)
      expect(seen).toHaveLength(0)
    }
    else {
      expect(status).toBe(200)
      expect(reads()[0]!.query.get('latitude')).toBe(sent)
    }
  })

  it('reads a coordinate that rounds to zero as 0, never -0, which would be another key and another text', async () => {
    const { parseWarningsQuery } = await import('../../server/utils/warningsBadge')
    const parsed = parseWarningsQuery({ lat: '-0.00001', lon: '-0' })

    expect(Object.is(parsed.latitude, 0)).toBe(true)
    expect(Object.is(parsed.longitude, 0)).toBe(true)
    expect(String(parsed.latitude)).toBe('0')
  })

  it('takes the first of a query value given twice, as the stripes\' route does', async () => {
    await raw('/warnings.svg?lat=53.55&lat=1&lon=9.99&lon=2')

    expect(reads()[0]!.query.get('latitude')).toBe('53.55')
  })

  it('takes a latitude and longitude at the limits, and leaves a name of 100 characters', async () => {
    expect((await raw('/warnings.svg?lat=-90&lon=-180')).status).toBe(200)
    expect((await raw(`/warnings.svg?name=${'x'.repeat(100)}`)).status).toBe(200)
  })

  it('collapses the white space and the controls of a name, as a line', async () => {
    await raw(`/warnings.svg?name=${encodeURIComponent('  Bad   Doberan\n\t')}`)

    expect(reads()[0]!.query.get('name')).toBe('Bad Doberan')
  })
})

describe('the headers', () => {
  it('let a browser and GitHub\'s image proxy keep the badge for 5 minutes, and carry an ETag and the request\'s id', async () => {
    const { headers } = await raw(`/warnings.svg?${POINT}`, { 'x-request-id': 'my-request' })

    expect(headers.get('cache-control')).toBe('public, max-age=300')
    expect(headers.get('etag')).toMatch(/^"[\w-]{27}"$/)
    expect(headers.get('x-request-id')).toBe('my-request')
  })

  it('let a browser keep the badge for what is left of the 5 minutes the server keeps the answer, so a badge is at most 10 minutes behind the backend\'s snapshot', async () => {
    const maxAge = async (offsetSeconds: number) => {
      clock = NOW + offsetSeconds * 1000
      return (await raw(`/warnings.svg?${POINT}`)).headers.get('cache-control')
    }
    expect(await maxAge(0)).toBe('public, max-age=300')
    expect(await maxAge(1)).toBe('public, max-age=299')
    expect(await maxAge(100)).toBe('public, max-age=200')
    expect(await maxAge(299)).toBe('public, max-age=1')
    expect(await maxAge(299.5)).toBe('public, max-age=0')
    expect(reads()).toHaveLength(1)
    // the answer is gone at 300 s: it is read again, and the badge is kept for the whole of the new 5 minutes
    expect(await maxAge(300)).toBe('public, max-age=300')
    expect(reads()).toHaveLength(2)
  })

  it('never gives more than the 5 minutes where the clock went backwards, nor less than 0 where it is past the answer\'s life', async () => {
    const { remainingSeconds } = await import('../../server/utils/warningsBadge')
    const read = NOW
    expect(remainingSeconds(read, read)).toBe(300)
    expect(remainingSeconds(read, read + 100_000)).toBe(200)
    expect(remainingSeconds(read, read + 299_000)).toBe(1)
    expect(remainingSeconds(read, read + 299_999)).toBe(0)
    // the edge of its life, and beyond it
    expect(remainingSeconds(read, read + 300_000)).toBe(0)
    expect(remainingSeconds(read, read + 301_000)).toBe(0)
    expect(remainingSeconds(read, read + 3_600_000)).toBe(0)
    // a clock that went backwards: not more than the 5 minutes
    expect(remainingSeconds(read, read - 1000)).toBe(300)
    expect(remainingSeconds(read, read - 10_000)).toBe(300)
    expect(remainingSeconds(read, read - 3_600_000)).toBe(300)
  })

  it('sends 300 for a clock that went backwards after the read, and read again at the edge of the life', async () => {
    await raw(`/warnings.svg?${POINT}`)
    clock = NOW - 10_000
    expect((await raw(`/warnings.svg?${POINT}`)).headers.get('cache-control')).toBe('public, max-age=300')
    clock = NOW + 300_000
    expect((await raw(`/warnings.svg?${POINT}`)).headers.get('cache-control')).toBe('public, max-age=300')
    expect(reads()).toHaveLength(2)
  })

  it('has the remaining time on the 304 too, and never more than the answer has to live', async () => {
    const etag = (await raw(`/warnings.svg?${POINT}`)).headers.get('etag')!
    clock = NOW + 120_000
    const { status, headers } = await raw(`/warnings.svg?${POINT}`, { 'if-none-match': etag })

    expect(status).toBe(304)
    expect(headers.get('cache-control')).toBe('public, max-age=180')
  })

  it('give the same ETag to the same badge, and another to another', async () => {
    const first = (await raw(`/warnings.svg?${POINT}`)).headers.get('etag')
    const again = (await raw(`/warnings.svg?${POINT}`)).headers.get('etag')
    alerts = [WIND]
    const other = (await raw(`/warnings.svg?lat=53.5501&lon=9.99`)).headers.get('etag')

    expect(again).toBe(first)
    expect(other).not.toBe(first)
  })

  it('keep the ETag while nothing the badge says changes, though the backend is read again: its body holds no moment of the reading', async () => {
    alerts = [WIND]
    const first = (await raw(`/warnings.svg?${POINT}`)).headers.get('etag')
    // 6 minutes on: the read is kept no longer, and the backend answers with another `retrieved_at` of the same snapshot
    clock = NOW + 6 * 60_000
    const again = (await raw(`/warnings.svg?${POINT}`)).headers.get('etag')

    expect(reads()).toHaveLength(2)
    expect(again).toBe(first)
  })

  it('answer a request that holds the ETag with a 304 and no body, still with the headers of the badge', async () => {
    alerts = [WIND]
    const etag = (await raw(`/warnings.svg?${POINT}`)).headers.get('etag')!
    for (const header of [etag, `W/${etag}`, `"other", ${etag}`, '*']) {
      const { status, text, headers } = await raw(`/warnings.svg?${POINT}`, { 'if-none-match': header })
      expect(status, header).toBe(304)
      expect(text).toBe('')
      expect(headers.get('etag')).toBe(etag)
      expect(headers.get('cache-control')).toBe('public, max-age=300')
    }
    expect((await raw(`/warnings.svg?${POINT}`, { 'if-none-match': '"stale"' })).status).toBe(200)
  })

  it.each([
    ['a badge', `/warnings.svg?${POINT}`, 200],
    ['a place outside Germany', '/warnings.svg?lat=48.85&lon=2.35', 200],
    ['a refusal', '/warnings.svg?lat=north&lon=1', 422],
  ])('are a policy that lets nothing run in %s, and nosniff', async (_name, path, status) => {
    const { headers, status: got } = await raw(path)

    expect(got).toBe(status)
    expect(headers.get('content-security-policy')).toBe('default-src \'none\'; style-src \'unsafe-inline\'')
    expect(headers.get('x-content-type-options')).toBe('nosniff')
  })

  it('are on a 304 too', async () => {
    const etag = (await raw(`/warnings.svg?${POINT}`)).headers.get('etag')!
    const { status, headers } = await raw(`/warnings.svg?${POINT}`, { 'if-none-match': etag })

    expect(status).toBe(304)
    expect(headers.get('content-security-policy')).toBe('default-src \'none\'; style-src \'unsafe-inline\'')
    expect(headers.get('x-content-type-options')).toBe('nosniff')
  })
})

describe('the server\'s memory', () => {
  it('reads a place once for any number of askers, and for any label', async () => {
    alerts = [WIND]
    await Promise.all([raw(`/warnings.svg?${POINT}`), raw(`/warnings.svg?${POINT}`), raw(`/warnings.svg?${POINT}&label=a`)])
    await raw(`/warnings.svg?${POINT}&label=b`)

    expect(reads()).toHaveLength(1)
  })

  it('reads another place, another name and another language again', async () => {
    await raw(`/warnings.svg?${POINT}`)
    await raw('/warnings.svg?lat=52.52&lon=13.4')
    await raw(`/warnings.svg?${POINT}&name=Hamburg`)
    await raw(`/warnings.svg?${POINT}&language=de`)
    await raw('/warnings.svg?name=Hamburg')
    await raw('/warnings.svg?name=hamburg')

    expect(reads()).toHaveLength(6)
  })

  it('keeps an answer for the 5 minutes the browsers keep a badge, and no longer', async () => {
    await raw(`/warnings.svg?${POINT}`)
    clock = NOW + 299_999
    await raw(`/warnings.svg?${POINT}`)
    expect(reads()).toHaveLength(1)
    clock = NOW + 300_000
    await raw(`/warnings.svg?${POINT}`)
    expect(reads()).toHaveLength(2)
  })

  it('keeps exactly WARNINGS_MEMO_ENTRIES places and drops the least recently used for the next one', { timeout: 60_000 }, async () => {
    const { WARNINGS_MEMO_ENTRIES } = await import('../../server/utils/warningsBadge')
    expect(WARNINGS_MEMO_ENTRIES).toBe(500)
    const place = (index: number) => `/warnings.svg?lat=51.${String(index).padStart(4, '0')}&lon=9`
    for (let index = 0; index < WARNINGS_MEMO_ENTRIES; index++)
      await raw(place(index))
    expect(reads()).toHaveLength(WARNINGS_MEMO_ENTRIES)
    // all of them are held, the first one too; asking for it makes it the one used last
    await raw(place(0))
    expect(reads()).toHaveLength(WARNINGS_MEMO_ENTRIES)
    // one more place pushes out the one used longest ago, which is now the second, and nothing else
    await raw(place(WARNINGS_MEMO_ENTRIES))
    expect(reads()).toHaveLength(WARNINGS_MEMO_ENTRIES + 1)
    await raw(place(0))
    await raw(place(2))
    await raw(place(WARNINGS_MEMO_ENTRIES))
    expect(reads()).toHaveLength(WARNINGS_MEMO_ENTRIES + 1)
    await raw(place(1))
    expect(reads()).toHaveLength(WARNINGS_MEMO_ENTRIES + 2)
  })

  it('keeps the facts, not the answer: a place that was read does not hold the outlines of its warnings', async () => {
    alerts = [THUNDER, WIND]
    await raw(`/warnings.svg?${POINT}`)
    const { badgeFactsOf } = await import('../../app/utils/warnings-badge')
    const facts = badgeFactsOf(alertsAnswer({ now: NOW, alerts }), 'en')

    expect(Object.keys(facts.warnings[0]!).sort()).toEqual(['event', 'expires', 'id', 'identified', 'kind', 'level', 'onset', 'polygon'])
    expect(JSON.stringify(facts)).not.toContain('coordinates')
  })
})

describe('what the server keeps is data (the review of the stripes\' route)', () => {
  const OUTAGE_BODIES: Array<[string, Answer]> = [
    ['a 500', (_request, response) => respond(response, 500, { type: 'urn:wetterdienst:problem:internal', title: 'Internal Server Error', status: 500, detail: 'boom' })],
    ['a 503', (_request, response) => respond(response, 503, { type: 'urn:wetterdienst:problem:unavailable', title: 'Service Unavailable', status: 503, detail: 'later' })],
    ['a web page', (_request, response) => respond(response, 200, '<html>Error</html>', 'text/html')],
    ['text that is no JSON', (_request, response) => respond(response, 200, 'oops', 'application/json')],
    ['null', (_request, response) => respond(response, 200, 'null')],
    ['a number', (_request, response) => respond(response, 200, '7')],
    ['a list', (_request, response) => respond(response, 200, '[]')],
    ['an object with no list of warnings', (_request, response) => respond(response, 200, { metadata: {}, alerts: 'none' })],
    ['an empty object', (_request, response) => respond(response, 200, {})],
  ]

  it.each(OUTAGE_BODIES)('does not keep %s: the badge says so with a 5xx, and the next request reads again and is the recovered backend\'s', async (_name, broken) => {
    answer = broken
    const outage = await raw(`/warnings.svg?${POINT}`)
    expect(outage.status).toBeGreaterThanOrEqual(500)
    expect(badge(outage.text).value).toBe('unavailable')
    expect(outage.headers.get('cache-control')).toBe('no-store')
    // a green badge for a backend that was down is the lie this is held against
    expect(outage.text).not.toContain('no warnings')

    answer = null
    alerts = [WIND]
    const recovered = await raw(`/warnings.svg?${POINT}`)
    expect(recovered.status).toBe(200)
    expect(badge(recovered.text).value).toBe('1 warning, orange')
    expect(reads()).toHaveLength(2)
  })

  it.each([
    ['file-skipped', [WIND]],
    ['file-skipped', []],
    ['answer-truncated', [WIND, FOG]],
    ['something-new', []],
  ])('does not draw an incomplete answer (a `%s` of the backend, %# of its alerts): a 502 badge, no-store, never green, and read again', async (code, held) => {
    const incomplete: Answer = (_request, response) => {
      const body = alertsAnswer({ now: NOW, alerts: held })
      body.metadata.warnings = [{ code, message: 'a part of the data was left out' }] as never
      respond(response, 200, body)
    }
    answer = incomplete
    const first = await raw(`/warnings.svg?${POINT}`)

    expect(first.status).toBe(502)
    expect(first.headers.get('cache-control')).toBe('no-store')
    expect(first.headers.get('retry-after')).toBe('30')
    expect(first.headers.get('etag')).toBeNull()
    expect(badge(first.text)).toMatchObject({ label: 'DWD warnings', value: 'unavailable', fill: BADGE_FILLS.failure })
    expect(badge(first.text).desc).toContain('read incompletely')
    expect(first.text).not.toContain('no warnings')
    expect(first.text).not.toContain('warning, orange')
    // not kept: the recovered backend is read at once
    answer = null
    alerts = [WIND]
    expect(badge((await raw(`/warnings.svg?${POINT}`)).text).value).toBe('1 warning, orange')
    expect(reads()).toHaveLength(2)
  })

  it('answers every asker of an incomplete read with the badge of it, though they shared one read', async () => {
    answer = (_request, response) => {
      const body = alertsAnswer({ now: NOW, alerts: [] })
      body.metadata.warnings = [{ code: 'file-skipped', message: 'x' }] as never
      respond(response, 200, body)
    }
    const results = await Promise.all([raw(`/warnings.svg?${POINT}`), raw(`/warnings.svg?${POINT}`)])

    expect(results.map(result => result.status)).toEqual([502, 502])
    expect(reads()).toHaveLength(1)
  })

  it('takes an answer with no `warnings` in its metadata, or no metadata, for a whole one, and keeps it', async () => {
    answer = (_request, response) => {
      const body = alertsAnswer({ now: NOW, alerts: [WIND] }) as { metadata: Record<string, unknown> }
      delete body.metadata.warnings
      respond(response, 200, body)
    }
    expect(badge((await raw(`/warnings.svg?${POINT}`)).text).value).toBe('1 warning, orange')
    expect(badge((await raw(`/warnings.svg?${POINT}&label=again`)).text).value).toBe('1 warning, orange')
    expect(reads()).toHaveLength(1)
    answer = (_request, response) => respond(response, 200, { alerts: [] })
    const bare = await raw('/warnings.svg?lat=52.0001&lon=9')
    expect(bare.status).toBe(200)
    expect(badge(bare.text).value).toBe('no warnings')
  })

  it('keeps an answer whose only warning is that none is for the place: it is an answer', async () => {
    answer = (_request, response) => {
      const body = emptyAlerts(NOW)
      body.metadata.warnings = [{ code: 'no-alerts-for-place', message: 'No warning of the snapshot has an area that contains the point' }] as never
      respond(response, 200, body)
    }
    await raw(`/warnings.svg?${POINT}`)
    await raw(`/warnings.svg?${POINT}`)

    expect(reads()).toHaveLength(1)
  })

  it('has no negative memory: a name that found none is asked again when the snapshot has it, 5 minutes on', async () => {
    expect(badge((await raw('/warnings.svg?name=Hamburg')).text).value).toBe('none found')
    alerts = [THUNDER]
    // inside the 5 minutes the answer of the place is kept; after them it is read again, and a name that was found by no warning is found by one
    clock = NOW + 300_000
    expect(badge((await raw('/warnings.svg?name=Hamburg')).text).value).toBe('1 warning, red')
    // and the key is the name and its words, not the place's part of it
    expect(badge((await raw('/warnings.svg?name=Hamburg%20Mitte')).text).value).toBe('1 warning, red')
    expect(reads()).toHaveLength(3)
  })
})

describe('where the badge cannot be made', () => {
  async function failure(path: string, status: number) {
    const result = await raw(path)
    expect(result.status).toBe(status)
    expect(result.headers.get('content-type')).toBe('image/svg+xml; charset=utf-8')
    expect(result.text).toMatch(/^<svg xmlns=/)
    const parts = badge(result.text)
    expect(parts.label).toBe('DWD warnings')
    expect(parts.value).toBe('unavailable')
    expect(parts.fill).toBe(BADGE_FILLS.failure)
    expect(parts.title).toBe('DWD warnings: unavailable')
    return { ...result, parts }
  }

  const problem = (status: number) => ({ type: 'urn:wetterdienst:problem:x', title: 'x', status, detail: 'a detail' })

  it.each([
    [500, 502],
    [502, 502],
    [404, 502],
    [422, 502],
    [400, 502],
    [503, 503],
    [504, 504],
    [429, 429],
  ])('answers a backend that answers %i with %i and a grey badge, not kept, asked again by the next', async (upstream, status) => {
    answer = (_request, response) => respond(response, upstream, problem(upstream))
    const { headers, parts } = await failure(`/warnings.svg?${POINT}`, status)

    expect(headers.get('cache-control')).toBe('no-store')
    expect(headers.get('retry-after')).toBeTruthy()
    expect(parts.desc).toMatch(/could not be read|try again later/)
    await raw(`/warnings.svg?${POINT}`)
    expect(reads()).toHaveLength(2)
  })

  it('answers a backend that cannot be reached with a 502 and a grey badge', async () => {
    config.apiBase = `${closed}/api`
    const { headers } = await failure(`/warnings.svg?${POINT}`, 502)

    expect(headers.get('cache-control')).toBe('no-store')
  })

  it('answers a backend that answers a web page with a 502, as an outage never reads as no warning', async () => {
    answer = (_request, response) => respond(response, 200, '<html>Error</html>', 'text/html')
    await failure(`/warnings.svg?${POINT}`, 502)
  })

  it('tells nothing of the request in the badge of a failure, a name that is hostile included', async () => {
    answer = (_request, response) => respond(response, 500, problem(500))
    const { text } = await failure(`/warnings.svg?name=${encodeURIComponent('<script>alert(1)</script>Kiel')}`, 502)

    expect(text).not.toContain('Kiel')
    expect(text).not.toContain('script')
  })

  it('answers something it does not know as a 502 badge, logged with the request\'s id, never the JSON of an error', async () => {
    const log = vi.spyOn(console, 'error').mockImplementation(() => {})
    try {
      await mount({ reader: () => async () => {
        throw new TypeError('nobody expected this')
      } })
      const { status, text, headers } = await raw(`/warnings.svg?${POINT}`, { 'x-request-id': 'unexpected-1' })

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

  it('gives a read up where the client has gone: nothing is answered and the backend\'s read is told to stop', async () => {
    let aborted = false
    answer = (request) => {
      // never answered: the client leaves, and the read of the server is aborted
      request.once('close', () => {
        aborted = true
      })
    }
    const log = vi.spyOn(console, 'error').mockImplementation(() => {})
    const controller = new AbortController()
    const pending = fetch(`${app}/warnings.svg?${POINT}`, { signal: controller.signal }).catch(() => 'gone')
    await vi.waitFor(() => expect(reads()).toHaveLength(1))
    controller.abort()
    expect(await pending).toBe('gone')
    await vi.waitFor(() => expect(aborted).toBe(true))
    // a client that has gone is no failure to log, nor to answer
    await new Promise(resolve => setTimeout(resolve, 50))
    expect(log.mock.calls.flat().some(argument => String(argument).includes('failed unexpectedly'))).toBe(false)
    log.mockRestore()
    // and nothing was kept
    answer = null
    expect((await raw(`/warnings.svg?${POINT}`)).status).toBe(200)
    expect(reads()).toHaveLength(2)
  })
})

describe('what is in the badge of what the backend and the caller wrote', () => {
  const HOSTILE = '</title><script>alert(1)</script>]]>&"\'<!-- \u0001\u0008\u000B￾￿\uD800 \u0085 end'
  /** Whether every character of the text is one XML allows in a document (`Char`), a lone surrogate being none */
  const onlyXmlChars = (text: string) => Array.from(text).every((character) => {
    const code = character.codePointAt(0)!
    return code === 0x9 || code === 0xA || code === 0xD || (code >= 0x20 && code <= 0xD7FF) || (code >= 0xE000 && code <= 0xFFFD) || (code >= 0x10000 && code <= 0x10FFFF)
  })

  it('is written as text: the name, the label, the events and the credit are escaped, and nothing opens a tag', async () => {
    const hostileAlert = { ...WIND, texts: { ...WIND.texts, en: { ...WIND.texts.en, event: `event ${HOSTILE}` } } }
    answer = (_request, response) => {
      const body = alertsAnswer({ now: NOW, alerts: [hostileAlert] })
      body.metadata.provider.attribution = `Source ${HOSTILE}`
      body.metadata.provider.license.name = `Licence ${HOSTILE}`
      respond(response, 200, body)
    }
    const { status, text } = await raw(`/warnings.svg?name=${encodeURIComponent(`Name ${HOSTILE.replace('\uD800', '')}`)}`)

    expect(status).toBe(200)
    const ESCAPED = '&lt;/title&gt;&lt;script&gt;alert(1)&lt;/script&gt;]]&gt;&amp;&quot;&apos;&lt;!-- '
    expect(text).not.toContain('<script')
    expect(text).not.toContain('<!--')
    expect(text.match(/<title/g)).toHaveLength(1)
    expect(text.match(/<desc/g)).toHaveLength(1)
    expect(text.match(/<text /g)).toHaveLength(2)
    // the label is cut at 32 characters, the rest of the places it is written in are whole
    expect(text).toContain('<title id="title">DWD · Name &lt;/title&gt;&lt;script&gt;aler…: ')
    expect(text).toContain(`an area named &apos;Name ${ESCAPED}`)
    expect(text).toContain(`event ${ESCAPED}`)
    expect(text).toContain(`Source ${ESCAPED}`)
    expect(text).toContain('(Licence &lt;/title&gt;')
  })

  it('holds no character XML does not allow (controls, U+FFFE, U+FFFF, a lone surrogate): the document is well-formed', async () => {
    const hostileAlert = { ...WIND, texts: { ...WIND.texts, en: { ...WIND.texts.en, event: `e${HOSTILE}` } } }
    alerts = [hostileAlert]
    const { text } = await raw(`/warnings.svg?name=${encodeURIComponent(`n${HOSTILE.replace('\uD800', '')}`)}&label=${encodeURIComponent(`label ${HOSTILE.replace('\uD800', '')}`)}`)

    expect(onlyXmlChars(text)).toBe(true)
    // the text around them is kept
    expect(text).toContain('label ')
    expect(text).toContain(' end')
  })

  it('does the same for the badge of a failure, whose words are the route\'s own, and for a label that is all controls', async () => {
    const refused = await raw('/warnings.svg?lat=%01&lon=1&label=%01%02%03')

    expect(onlyXmlChars(refused.text)).toBe(true)
    const plain = await raw(`/warnings.svg?${POINT}&label=%01%02%03`)
    // a label that is nothing is the place's
    expect(badge(plain.text).label).toBe('DWD · 53.55, 9.99')
  })

  it('is as wide as its text: the width of each part is set, so that a font that is not there cannot make it overflow', async () => {
    alerts = [THUNDER]
    const { text } = await raw(`/warnings.svg?${POINT}`)

    const width = Number(/<svg [^>]* width="(\d+)"/.exec(text)![1])
    const lengths = [...text.matchAll(/textLength="(\d+)"/g)].map(match => Number(match[1]))
    expect(lengths).toHaveLength(2)
    // 6 px of space each side of each text
    expect(width).toBe(lengths[0]! + lengths[1]! + 24)
    expect(text).toContain('lengthAdjust="spacingAndGlyphs"')
  })
})

describe('the queue of the route', () => {
  /** The reads of the backend of one path that wait for the test to answer them */
  let held: Array<() => void> = []

  function hold(path: string) {
    held = []
    answer = (_request, response, _query) => {
      const url = new URL(path, 'http://backend')
      if (_request.url?.startsWith(path))
        held.push(() => respondDefault(response, url))
      else
        respondDefault(response, new URL(_request.url ?? '/', 'http://backend'))
    }
  }

  /** Answers what is held, and what then comes to be, until `done` */
  function release<T>(done: Promise<T>): Promise<T> {
    answer = null
    const timer = setInterval(() => held.splice(0).forEach(answerHeld => answerHeld()), 10)
    return done.finally(() => clearInterval(timer))
  }

  it('runs 2 reads at once and lets 8 wait: of 11 concurrent places the 11th is refused with the 503 badge, and 2 are at the backend', async () => {
    hold('/api/alerts')
    const settled: Array<{ index: number, status: number, retryAfter: string | null, text: string }> = []
    const pending = Array.from({ length: 11 }, (_, index) => raw(`/warnings.svg?${point(index)}`).then((result) => {
      settled.push({ index, status: result.status, retryAfter: result.headers.get('retry-after'), text: result.text })
      return result
    }))
    await vi.waitFor(() => expect(settled).toHaveLength(1))
    await new Promise(resolve => setTimeout(resolve, 150))

    // only the 11th found no place: 2 of the 10 others run and 8 wait
    expect(settled).toHaveLength(1)
    expect(settled[0]).toMatchObject({ index: 10, status: 503, retryAfter: '10' })
    expect(badge(settled[0]!.text).value).toBe('unavailable')
    expect(settled[0]!.text).not.toContain('no warnings')
    expect(held).toHaveLength(2)
    const done = await release(Promise.all(pending))
    expect(done.filter(result => result.status === 200)).toHaveLength(10)
    // the refused place is read when it is asked for again
    expect((await raw(`/warnings.svg?${point(10)}`)).status).toBe(200)
  })

  it('is a small one of its own: a client that asks for many places gets the 503 badge, no-store and with a Retry-After, and a route with the queue of the process is still answered', async () => {
    hold('/api/alerts')
    const pending = Array.from({ length: 30 }, (_, index) => raw(`/warnings.svg?${point(index)}`))
    await vi.waitFor(() => expect(held.length).toBeGreaterThanOrEqual(2))
    const refused = (await Promise.all(pending.map(read => Promise.race([read, new Promise<null>(resolve => setTimeout(resolve, 300, null))])))).filter(Boolean)
    expect(refused.length).toBeGreaterThanOrEqual(15)
    for (const result of refused) {
      expect(result!.status).toBe(503)
      expect(result!.headers.get('cache-control')).toBe('no-store')
      expect(result!.headers.get('retry-after')).toBe('10')
    }
    // `/_ghcn/annual` waits in the queue of the process, which none of this has used: its read reaches the backend (which has no values here: a problem, not a wait)
    const other = await raw('/_ghcn/annual?kind=temperature&station=USW00000001')
    expect(other.status).not.toBe(503)
    await release(Promise.all(pending))
  })

  it('is not starved by a route with the queue of the process: with its places held, the badge is still read', async () => {
    hold('/api/values')
    // the queue of the process takes as many reads as it takes, and holds the rest
    const crowd = Array.from({ length: 12 }, (_, index) => raw(`/_ghcn/annual?kind=temperature&station=USW0000${String(index).padStart(4, '0')}`))
    await vi.waitFor(() => expect(held.length).toBeGreaterThanOrEqual(2))
    alerts = [WIND]
    const badgeAnswer = await Promise.race([raw(`/warnings.svg?${POINT}`), new Promise<null>(resolve => setTimeout(resolve, 2000, null))])
    expect(badgeAnswer?.status).toBe(200)
    expect(badge(badgeAnswer!.text).value).toBe('1 warning, orange')
    await release(Promise.all(crowd))
  })

  it('has a queue the tests may give: a read waits for its turn in it', async () => {
    const { createLimiter } = await import('../../server/utils/ttlCache')
    await mount({ queue: createLimiter(1, { maxWaiting: 0 }) })
    hold('/api/alerts')
    const first = raw(`/warnings.svg?${point(1)}`)
    await vi.waitFor(() => expect(held.length).toBe(1))
    expect((await raw(`/warnings.svg?${point(2)}`)).status).toBe(503)
    await release(first)
  })

  it('has a queue per handler: the place a handler holds is none of another\'s', async () => {
    const { warningsBadgeHandler } = await import('../../server/utils/warningsBadge')
    const router = h3.createApp()
    router.use('/one', warningsBadgeHandler({ now: () => new Date(clock) }))
    router.use('/two', warningsBadgeHandler({ now: () => new Date(clock) }))
    const server = createServer(h3.toNodeListener(router))
    mounted.push(server)
    const url = await listen(server)
    hold('/api/alerts')
    // fill the 10 places of the first handler and one over: the 11th is refused; the second handler has all of its own
    const first = Array.from({ length: 11 }, (_, index) => fetch(`${url}/one?${point(index)}`).then(response => response.status))
    await vi.waitFor(() => expect(held).toHaveLength(2))
    expect(await first[10]).toBe(503)
    const second = fetch(`${url}/two?${point(20)}`).then(response => response.status)
    await vi.waitFor(() => expect(held).toHaveLength(3))
    await release(Promise.all([...first, second]))
    expect(await second).toBe(200)
  })
})

describe('the limit per client', () => {
  it('does not count the route: it is out of the paths the middleware counts', async () => {
    const { isLimited } = await import('../../server/utils/rateLimit')

    expect(isLimited('/warnings.svg?lat=53.55&lon=9.99')).toBe(false)
    expect(isLimited('/warnings.svg')).toBe(false)
  })
})
