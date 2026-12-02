import type { loadEcharts } from '../../app/utils/echarts-loader'
import type { Drawing } from '../../app/utils/meteogram-chart'
import type { PanelToggle } from '../../app/utils/meteogram-geometry'
import type { SeriesMap } from '../../app/utils/meteogram-series'
import type { MeteogramUnits, Translate } from '../../app/utils/meteogram-units'
import type { Value } from '../../shared/types/api'
import type { LocaleCode } from '../../shared/utils/locales'
import type { ReadQueue } from './ghcnRoutes'
import type { BackendRead } from './ghcnStripes'
import type { ImageEvent } from './imageRoute'
import type { SymbolFiles } from './yrSymbols'
import { STATIC_CHART_THEMES } from '../../app/utils/chart-theme'
import { formatRunTime, withData } from '../../app/utils/format'
import { meteogramValuesQuery, MOSMIX_METEOGRAM } from '../../app/utils/meteogram'
import { meteogramDrawing } from '../../app/utils/meteogram-chart'
import { buildSeries, seriesSpan } from '../../app/utils/meteogram-series'
import { meteogramTable } from '../../app/utils/meteogram-summary'
import { DEFAULT_HOURS, DEFAULT_WIDTH, IMAGE_FONT_FAMILY, MAX_CREDIT_LENGTH, MAX_HOURS, MAX_NAME_LENGTH, MAX_WIDTH, meteogramErrorSvg, meteogramSvg, MIN_HOURS, MIN_WIDTH, symbolPlaceholder } from '../../app/utils/meteogram-svg'
import { meteogramUnits } from '../../app/utils/meteogram-units'
import { zoneOfPosition } from '../../app/utils/station-zone'
import { tidyText } from '../../app/utils/svg-text'
import { unitsOfAnswer } from '../../app/utils/units'
import { LOCALES } from '../../shared/utils/locales'
import { useApiBase } from './apiBase'
import { busyProblem } from './ghcnRoutes'
import { backendReader, UpstreamProblem } from './ghcnStripes'
import { closedBy, expectObject, ifNoneMatchHits, imageEtag, queryText, setImageHeaders } from './imageRoute'
import { messageLanguage, translatorFor } from './meteogramMessages'
import { requestIdOf } from './requestId'
import { AbortedError, createLimiter, TtlCache } from './ttlCache'
import { assetSymbolFiles, symbolSources } from './yrSymbols'

// `GET /meteogram.svg` (GH-4583): the forecast of a MOSMIX station, the chart of the Forecast page and of `/widget`, as an SVG image for a place that can show an
// image and not a page or a frame: a README, a wiki, an e-mail, a chat. The chart is the page's own, not a second drawing of it: the model, the frame and the option are
// `app/utils/meteogram-chart.ts` (which `MeteogramChart.vue` builds its chart from as well), and the server draws that option with ECharts' own SVG renderer
// (`renderToSVGString`, no browser, no canvas); what is around it (the heading, the credits, the weather symbols as inline SVG, the paper) is `app/utils/meteogram-svg.ts`.
// This file reads the backend as the other image routes do (`/stripes.svg`, `/warnings.svg`), from the server, and answers as they do: an image that nothing runs in, an
// `ETag` and a 304, a queue of its own, a memory of what was read, and a small image for every failure.
//
// What the image is of:
//   station    the id of a station of MOSMIX-L (`10147`), the only parameter that is required
//   theme      `light` (the default) or `dark`: the colours of the page's own chart for that scheme, on the paper of it. An image has no page behind it that is
//              known to be light or dark, so the paper is drawn
//   width      px, 800 by default (320 to 2400): the most the image may be wide. The panels have a fixed height and each hour a fixed width of 10 to 22 px, as on
//              the page, so the chart is as wide as its hours need up to this: 48 hours fill 800 px, and are no wider than 22 px each in a larger image
//   hours      how many hours of the run from its start the chart shows, 48 by default (6 to 264; a run is 247 hours): the page's own `horizon`. All of them are in the
//              image: the page opens on the hours its plot holds at its spacing and scrolls to the rest, an image cannot scroll, so hours that `width` does not hold at 10 px
//              each are drawn closer, as on the page zoomed right out (`meteogramDrawing`)
//   language   a language of the app (`en`, the default, `de`, `fr`, ...): the words of the chart and its credits, and how the days, hours and numbers are written
//   panels     the panels shown, a list of `temp`, `wind`, `precip`, `cloud` and `pressure` (all by default), as the page's `panels`; the snow forecast
//              (MOSMIX-SNOW, a few Alpine stations) is not drawn, as the widget has none either
// The chart is of the run from its start and carries no line for the moment it is, so the image is the same until the next run: its `ETag` is a hash of it, and it
// names the run. The height is that of the panels (674 px with the five panels and the symbols), with a heading and a footer.
//
// MOSMIX-L has a run every 6 hours (03, 09, 15 and 21 UTC; `data_updated_at` of the backend's answer is the run's issue, not the time DWD published it). The server keeps what it
// read of a station until the next run is due and no longer (`forecastLifeMs`), and the image made of it for the same time, so that every view between two runs, in
// any size and theme, asks the backend once for the station. The answer carries `Cache-Control: public, max-age=` what is left of that life, so that a browser or
// proxy never holds an image beyond the next run. DWD publishes a run an hour or two after its issue: once the next run is due and the backend still has the old one, the
// server keeps the old forecast for 10 minutes only and asks again, and the image says which run it is of. What is kept is a forecast that is whole: a station the
// backend does not know, an answer that says a listing of DWD's server was skipped, one that has no rows, or one that is no answer is passed on as a failure and read
// again by the next request; a station that is not there is remembered for five minutes only, for the dataset it was looked up in. Where the image cannot be made it is a
// small one that says so with the status of the failure, and `Cache-Control: no-store` (a request that is wrong, 422, or a station that is not there, 404, is kept five minutes).
//
// The route is not counted by the limit per client (`server/utils/rateLimit.ts`): a refusal would be a 429 with a JSON body where an image stands. What a client can cost
// the backend is bounded otherwise: the reads wait in a queue of their own (`METEOGRAM_CONCURRENT_READS` running, `METEOGRAM_MAX_WAITING_READS` waiting; one more is a 503 with
// a `Retry-After`), apart from the queues of the other image routes and the `/_ghcn` routes, and each read has a place of its own.
//
// The drawing is work of the process, not of the backend, and is synchronous (about 20 ms of the event loop, and the model and option of the chart in memory while it runs):
// a client that asks for many distinct images of a station that is kept (a width, hours, language and panels each) would have every request build its model and wait at the
// import of ECharts, which stalled the server for seconds and held hundreds of megabytes (measured on the built app, GH-4592). So it has a queue of its own, one drawing at a
// time (`METEOGRAM_MAX_WAITING_DRAWS` waiting, 10 seconds at the most; one more is the same 503 image with a `Retry-After`), and the model and the option are built inside its
// place, never before it. An image that is kept is served before any of it.

/** The hours between two runs of MOSMIX-L */
export const METEOGRAM_RUN_SECONDS = 6 * 60 * 60
/** How long a forecast is kept once the next run is due and the backend still answers the old one: DWD publishes a run an hour or two after its issue */
export const METEOGRAM_OVERDUE_SECONDS = 10 * 60
/** How long a forecast is kept whose answer does not say which run it is of */
export const METEOGRAM_UNDATED_SECONDS = 5 * 60
/** How long an image that says the request is wrong or the station is not there is kept: it stays wrong, and a fix of the address is seen soon */
export const METEOGRAM_ERROR_MAX_AGE_SECONDS = 300
/** How many stations' forecasts the server keeps: the series of a run, some 3,000 values, a few hundred kilobytes each */
export const METEOGRAM_FORECAST_ENTRIES = 60
/** How many images the server keeps: 100 to 200 kB each (five panels at 800 px) */
export const METEOGRAM_IMAGE_ENTRIES = 120
/** How many stations that are not there are remembered */
export const METEOGRAM_ABSENT_ENTRIES = 500
/**
 * How many reads of the backend this route runs side by side (two: that is what protects the backend), and how many wait for their turn (30 seconds at the most). A waiter holds a closure
 * and nothing else, so the room to wait is wide: a cold image is two reads (the station and its values), and a page that shows 12 stations at once is 24 of them
 */
export const METEOGRAM_CONCURRENT_READS = 2
export const METEOGRAM_MAX_WAITING_READS = 32
const METEOGRAM_MAX_WAIT_MS = 30_000
/** How many drawings this route makes at once (one: they are synchronous), how many wait for their turn (a closure each), and for how long (10 seconds at the most) */
export const METEOGRAM_CONCURRENT_DRAWS = 1
export const METEOGRAM_MAX_WAITING_DRAWS = 32
const METEOGRAM_MAX_DRAW_WAIT_MS = 10_000

/** The panels of the page's `panels` the image can show: the snow forecast has a request of its own and no station of the widget's has it */
export const METEOGRAM_PANELS = ['temp', 'wind', 'precip', 'cloud', 'pressure'] as const satisfies readonly PanelToggle[]
/** A MOSMIX station id: DWD's are five characters (`10147`, `P0489`, `XYZ12`); more room for the others the list has */
const STATION = /^[A-Z0-9][\w.-]{0,15}$/i

/** What a request for the image names, once it is read */
export interface MeteogramRequest {
  station: string
  theme: 'light' | 'dark'
  width: number
  hours: number
  language: LocaleCode
  panels: readonly (typeof METEOGRAM_PANELS)[number][]
}

/** A request that is wrong, as a 422 that names the parameter and says what to do, never what the request wrote */
export class MeteogramRefusedError extends Error {
  parameter: string
  detail: string

  constructor(parameter: string, detail = 'Invalid value') {
    super(`${parameter}: ${detail}`)
    this.name = 'MeteogramRefusedError'
    this.parameter = parameter
    this.detail = detail
  }
}

/** The station the backend does not know */
export class StationNotFoundError extends Error {
  constructor() {
    super('No station with this id.')
    this.name = 'StationNotFoundError'
  }
}

/** The forecast has nothing to show for the panels asked for: the station has no series of them */
export class NothingToDrawError extends Error {
  constructor() {
    super('The forecast has nothing to show for these panels.')
    this.name = 'NothingToDrawError'
  }
}

/** The backend's answer cannot be drawn: it says a part of the data was skipped, or holds no forecast of the station. It is the provider's side, never "no forecast" */
export class ForecastUnavailableError extends Error {
  constructor(message: string) {
    super(message)
    this.name = 'ForecastUnavailableError'
  }
}

/** A whole number in `[min, max]`, or the default where the parameter is not there; anything else is refused */
function integerOf(query: Record<string, unknown>, parameter: string, fallback: number, min: number, max: number): number {
  const text = queryText(query[parameter])?.trim()
  if (text === undefined || text === '')
    return fallback
  if (!/^\d{1,6}$/.test(text) || Number(text) < min || Number(text) > max)
    throw new MeteogramRefusedError(parameter, `Input should be a whole number from ${min} to ${max}`)
  return Number(text)
}

/**
 * What a request names: the station, the theme, the width, the hours, the language and the panels.
 *
 * @param query - The query of the request
 * @throws {MeteogramRefusedError} A 422 that names the parameter that is wrong
 */
export function parseMeteogramQuery(query: Record<string, unknown>): MeteogramRequest {
  const station = (queryText(query.station) ?? '').trim()
  if (!station)
    throw new MeteogramRefusedError('station', 'Field required')
  if (!STATION.test(station))
    throw new MeteogramRefusedError('station', 'Input should be the id of a station of MOSMIX, up to 16 letters and digits')
  const theme = queryText(query.theme) || 'light'
  if (theme !== 'light' && theme !== 'dark')
    throw new MeteogramRefusedError('theme', 'Input should be \'light\' or \'dark\'')
  const language = messageLanguage(queryText(query.language) || 'en')
  if (!language)
    throw new MeteogramRefusedError('language', `Input should be one of ${LOCALES.map(locale => locale.code).join(', ')}`)
  const given = queryText(query.panels)
  const names = given === undefined || given.trim() === '' ? [...METEOGRAM_PANELS] : given.split(',').map(name => name.trim())
  if (!names.every(name => (METEOGRAM_PANELS as readonly string[]).includes(name)))
    throw new MeteogramRefusedError('panels', `Input should be a list of ${METEOGRAM_PANELS.join(', ')}`)
  return {
    station,
    theme,
    width: integerOf(query, 'width', DEFAULT_WIDTH, MIN_WIDTH, MAX_WIDTH),
    hours: integerOf(query, 'hours', DEFAULT_HOURS, MIN_HOURS, MAX_HOURS),
    language: language!,
    // in the order of the panels, each once: the key of what is kept does not depend on how the list was written
    panels: METEOGRAM_PANELS.filter(panel => names.includes(panel)),
  }
}

/** The width of the place a request would have filled, for the image that tells a failure: the one asked for where it is valid, else the default */
export function meteogramSvgWidth(query: Record<string, unknown>): number {
  const text = queryText(query.width)?.trim()
  const number = text !== undefined && /^\d{1,6}$/.test(text) ? Number(text) : Number.NaN
  return number >= MIN_WIDTH && number <= MAX_WIDTH ? number : DEFAULT_WIDTH
}

/** The theme the request asks for, where it is one, so that a failure's image is of it */
function themeOf(query: Record<string, unknown>): 'light' | 'dark' {
  return queryText(query.theme) === 'dark' ? 'dark' : 'light'
}

/** The status and the words of a failure, as the image that stands for the forecast tells them */
export interface MeteogramFailure {
  status: number
  /** The second line of the image */
  detail: string
  retryAfter?: number
}

/**
 * Why the image could not be made, as a status and a few words that name no value of the request: a request that is wrong, a station that is not there, a problem of the
 * backend or of the server, or a queue that is full. A refusal of the backend that is not a lack of time (a 4xx but 429, a 404 included, since the route has checked what it
 * asks for) is not the client's, so it is a 502.
 */
export function meteogramFailure(raised: unknown): MeteogramFailure | undefined {
  if (raised instanceof MeteogramRefusedError)
    return { status: 422, detail: `${raised.parameter}: ${raised.detail}` }
  if (raised instanceof StationNotFoundError)
    return { status: 404, detail: 'No station with this id' }
  if (raised instanceof NothingToDrawError)
    return { status: 404, detail: 'The forecast has nothing to show for these panels' }
  if (raised instanceof ForecastUnavailableError)
    return { status: 502, detail: 'The forecast of this station could not be read, try again later', retryAfter: 30 }
  const failure = busyProblem(raised) ?? raised
  if (failure instanceof UpstreamProblem) {
    if (failure.status === 429 || failure.status === 503 || failure.status === 504)
      return { status: failure.status, detail: 'The forecast is not available just now, try again later', retryAfter: failure.retryAfter ?? 30 }
    return { status: 502, detail: 'The forecast could not be read', retryAfter: failure.retryAfter ?? 30 }
  }
  return undefined
}

/** The failure of something that was not expected, as a 502: logged with the request's id, and nothing of it is written into the image */
function unexpected(raised: unknown, requestId: string): MeteogramFailure {
  console.error(`Request ${requestId} for /meteogram.svg failed unexpectedly:`, raised)
  return { status: 502, detail: 'The data provider answered something unexpected', retryAfter: 30 }
}

/** What the server keeps of a station's answers: the forecast of one run, as the series the chart is drawn from */
export interface MeteogramForecast {
  station: { id: string, name: string, latitude: number | null, longitude: number | null }
  series: SeriesMap
  /** the unit of each parameter, as the answer says */
  units: Record<string, string>
  /** the provider's credit line, and the name of its licence where the answer has them */
  attribution: string
  license: string | null
  /** the run's issue, in ms; null where the answer states none */
  run: number | null
  /** until when the forecast is served, in ms: the next run, or a short time where it is overdue */
  expiresAt: number
}

/** A drawn image, and until when the server serves it: never beyond the forecast it was made from */
export interface MeteogramImage {
  body: string
  etag: string
  expiresAt: number
}

/**
 * How long a forecast of the run issued at `run` is served when it is read at `now`, in ms: until the next run of MOSMIX-L is due, which is its issue and 6 hours,
 * and no longer. A forecast that is read after that (the next run is due and the backend still has this one, as DWD publishes a run an hour or two after its issue)
 * is served for 10 minutes only, and then asked for again; one whose answer names no run, for 5. A run that lies ahead of the clock is served for 6 hours at the most.
 */
export function forecastLifeMs(run: number | null, now: number): number {
  if (run === null)
    return METEOGRAM_UNDATED_SECONDS * 1000
  const left = run + METEOGRAM_RUN_SECONDS * 1000 - now
  return left <= 0 ? METEOGRAM_OVERDUE_SECONDS * 1000 : Math.min(left, METEOGRAM_RUN_SECONDS * 1000)
}

/** The seconds an image is served for: what is left of its forecast's life, whole, from 0 to the 6 hours of a run */
export function meteogramRemainingSeconds(expiresAt: number, now: number): number {
  return Math.min(METEOGRAM_RUN_SECONDS, Math.max(0, Math.floor((expiresAt - now) / 1000)))
}

/** The warnings of a backend's answer, by their codes */
function warningCodes(answer: Record<string, unknown>): string[] {
  const warnings = (answer.metadata as { warnings?: unknown } | undefined)?.warnings
  return Array.isArray(warnings) ? warnings.map(warning => String((warning as { code?: unknown } | null)?.code ?? '')) : []
}

/** What the backend says when it skipped a part of what was asked for (a listing of DWD's server that was not there, a station it left out): the data is no whole forecast */
const SKIPPED = ['file-skipped', 'station-skipped', 'station-without-rows', 'no-station-read', 'unknown-station', 'answer-truncated']

function numberOrNull(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

interface Handlers {
  /** Reads the backend, as `backendReader` does; the tests give another */
  reader?: (apiBase: string, requestId: string, signal?: AbortSignal) => BackendRead
  /** The queue this route's reads wait in; the tests give a smaller or a larger one */
  queue?: ReadQueue
  /** The queue this route's drawings wait in (one at a time); the tests give a smaller or a larger one */
  drawQueue?: ReadQueue
  /** Draws the chart of a forecast, as `drawForecastChart` does; the tests count and hold the drawings */
  drawChart?: typeof drawForecastChart
  /** The clock, which decides how long a forecast is kept and how long a browser may keep the image; the tests move it */
  now?: () => Date
  /** The files of Yr's symbols; the tests read them from the folder of the app */
  symbols?: SymbolFiles
}

/** The query the backend takes for the station's name and position: the stations of the dataset the chart's values are of, as the page's own lookup asks for it */
function stationQuery(station: string): Record<string, string> {
  return { provider: MOSMIX_METEOGRAM.provider, network: MOSMIX_METEOGRAM.network, parameters: `${MOSMIX_METEOGRAM.resolution}/${MOSMIX_METEOGRAM.dataset}`, stations: station }
}

/** The key of the image: what its body is made of */
function imageKey(request: MeteogramRequest): string {
  return JSON.stringify([request.station, request.theme, request.width, request.hours, request.language, request.panels])
}

/** What drawing a forecast leaves: ECharts' SVG of the page's chart, and what the words around it are made from */
export interface DrawnChart {
  /** ECharts' own SVG document, whose symbols are `symbolPlaceholder`s */
  chart: string
  drawing: Drawing
  units: MeteogramUnits
  t: Translate
  zone: string
  formatLanguage: string
  panels: Record<PanelToggle, boolean>
}

/**
 * The chart of a forecast as the page draws it, in the theme, the width, the hours, the language and the panels of the request, rendered by ECharts to an SVG string. The model, the frame
 * and the option are those of `app/utils/meteogram-chart.ts`, which `MeteogramChart.vue` builds its chart from as well; `tests/nuxt/components/MeteogramImage.test.ts` holds this to the
 * page's own drawing.
 *
 * @param forecast - The series of the station's run, and where it is
 * @param request - What the request names
 * @param library - ECharts, as `loadEcharts` gives it; a test gives the real one where it has replaced the page's
 * @throws {NothingToDrawError} The forecast has no series of the panels asked for
 */
export async function drawForecastChart(forecast: MeteogramForecast, request: MeteogramRequest, library?: () => Pick<ReturnType<typeof loadEcharts>, 'init'>): Promise<DrawnChart> {
  const t = translatorFor(request.language)
  const locale = request.language
  const formatLanguage = withData(LOCALES.find(candidate => candidate.code === locale)!.language, Intl.DateTimeFormat.supportedLocalesOf)
  const { latitude, longitude } = forecast.station
  const zone = zoneOfPosition(latitude, longitude)
  // the day bands are the sun at the station: without a position there are none
  const sun = latitude !== null && longitude !== null ? await import('suncalc') : null
  const units = meteogramUnits(forecast.units, t)
  const panels = { temp: false, wind: false, precip: false, snow: false, cloud: false, pressure: false, ...Object.fromEntries(request.panels.map(panel => [panel, true])) }
  const drawing = meteogramDrawing({
    series: forecast.series,
    panels,
    horizonHours: request.hours,
    zone,
    language: formatLanguage,
    coords: { latitude, longitude },
    sun,
    units,
    t,
    theme: STATIC_CHART_THEMES[request.theme],
    width: request.width,
    fontFamily: IMAGE_FONT_FAMILY,
    locale,
    symbolUrl: symbolPlaceholder,
  })
  if (!drawing)
    throw new NothingToDrawError()
  // loaded when the first image is drawn, as the page loads it when its first chart is: the server holds none of it until then
  const echarts = library ? library() : (await import('../../app/utils/echarts-loader')).loadEcharts()
  const chart = echarts.init(null as never, null, { renderer: 'svg', ssr: true, width: drawing.width, height: drawing.height })
  try {
    chart.setOption(drawing.option as never)
    return { chart: chart.renderToSVGString(), drawing, units, t, zone, formatLanguage, panels }
  }
  finally {
    chart.dispose()
  }
}

/** The image of a drawn forecast: the chart with its heading, its symbols, its credits and the run it is of, as one document */
export function forecastImage({ chart, drawing, units, t, zone, formatLanguage, panels }: DrawnChart, forecast: MeteogramForecast, request: MeteogramRequest, sources: ReadonlyMap<string, string>): string {
  const runText = forecast.run === null ? '' : formatRunTime(new Date(forecast.run).toISOString(), formatLanguage)
  const table = meteogramTable(forecast.series, { panels, horizonHours: request.hours, zone, formatLanguage, locale: request.language, units, t, widget: false })
  const credit = [forecast.attribution, 'DWD MOSMIX', ...(runText ? [`${t('meteogram.runLabel')}: ${runText}`] : [])].join(' · ')
  return meteogramSvg({
    chart,
    width: drawing.width,
    height: drawing.height,
    theme: STATIC_CHART_THEMES[request.theme],
    name: forecast.station.name,
    stationId: forecast.station.id,
    title: t('meteogram.chart.label', { name: forecast.station.name }),
    description: [...(table?.sentences ?? []), credit, ...(forecast.license ? [forecast.license] : [])].join(' '),
    footer: [credit, ...(drawing.model.symbols.length ? [t('meteogram.chart.symbolsCredit', { yr: 'Yr', licence: 'CC BY 4.0' })] : [])],
    symbolSource: symbol => sources.get(symbol),
  })
}

/** The handler of `GET /meteogram.svg` */
export function meteogramSvgHandler({
  reader = backendReader,
  queue = createLimiter(METEOGRAM_CONCURRENT_READS, { maxWaiting: METEOGRAM_MAX_WAITING_READS, maxWaitMs: METEOGRAM_MAX_WAIT_MS }),
  now = () => new Date(),
  symbols = assetSymbolFiles,
  drawQueue = createLimiter(METEOGRAM_CONCURRENT_DRAWS, { maxWaiting: METEOGRAM_MAX_WAITING_DRAWS, maxWaitMs: METEOGRAM_MAX_DRAW_WAIT_MS }),
  drawChart = drawForecastChart,
}: Handlers = {}) {
  const clock = () => now().getTime()
  // what the backend answered for a station, for any number of images of it (any theme, width, hours and language): the expensive part. It lives until its run's next is due
  const forecasts = new TtlCache<MeteogramForecast>({ ttlMs: METEOGRAM_RUN_SECONDS * 1000, maxEntries: METEOGRAM_FORECAST_ENTRIES, now: clock, ttlOf: forecast => forecast.expiresAt - clock() })
  // what was drawn of it, for as long as the forecast it was made from
  const images = new TtlCache<MeteogramImage>({ ttlMs: METEOGRAM_RUN_SECONDS * 1000, maxEntries: METEOGRAM_IMAGE_ENTRIES, now: clock, ttlOf: image => image.expiresAt - clock() })
  // the stations that were not found, for a few minutes, by the dataset they were looked up in: the answer for a station that is not there is no data
  const absent = new TtlCache<true>({ ttlMs: METEOGRAM_ERROR_MAX_AGE_SECONDS * 1000, maxEntries: METEOGRAM_ABSENT_ENTRIES, now: clock })
  const symbolsOf = symbolSources(symbols)

  /** One read of the backend, in a place of the queue of its own */
  function read(apiBase: string, requestId: string, path: string, query: Record<string, string>, abort: AbortSignal): Promise<Record<string, unknown>> {
    return queue(async () => expectObject(await reader(apiBase, requestId, abort)(path, query), `/api${path}`), abort)
  }

  /**
   * The station of the backend's list of stations. A station is not there where the backend says so (`unknown-station`) and skipped nothing else: a list that is
   * empty for any other reason, or whose reading went without a directory of DWD's server, is an outage that may pass, and is no absence to remember.
   */
  function foundIn(answer: Record<string, unknown>): Record<string, unknown> {
    if (!Array.isArray(answer.stations))
      throw new UpstreamProblem(502, { type: 'urn:wetterdienst:problem:upstream-failed', title: 'Bad Gateway', status: 502, detail: 'The backend answered with something that is no answer.' }, 30)
    const found: unknown = answer.stations[0]
    if (found && typeof found === 'object')
      return found as Record<string, unknown>
    const codes = warningCodes(answer)
    throw codes.includes('unknown-station') && !codes.includes('file-skipped') && !codes.includes('station-skipped')
      ? new StationNotFoundError()
      : new ForecastUnavailableError('The list of stations is incomplete.')
  }

  /** The station's name and position, and its forecast of the newest run, as the page asks for them: two reads, each with a place of the queue of its own, side by side */
  async function readForecast(request: MeteogramRequest, requestId: string, signal: AbortSignal): Promise<MeteogramForecast> {
    const apiBase = useApiBase()
    // the one that fails stops the other, whose place is then given up
    const stop = new AbortController()
    const abort = AbortSignal.any([signal, stop.signal])
    let found: Record<string, unknown>
    let values: Record<string, unknown>
    try {
      // the station is judged as soon as its answer is in: a station that is not there is told at once, and the read of its values, which may be slow, is given up
      [found, values] = await Promise.all([
        read(apiBase, requestId, '/stations', stationQuery(request.station), abort).then(foundIn),
        read(apiBase, requestId, '/values', meteogramValuesQuery(request.station, { units: {}, convertUnits: true }), abort),
      ])
    }
    catch (failed) {
      stop.abort()
      throw failed
    }
    if (!Array.isArray(values.values))
      throw new UpstreamProblem(502, { type: 'urn:wetterdienst:problem:upstream-failed', title: 'Bad Gateway', status: 502, detail: 'The backend answered with something that is no answer.' }, 30)
    if (warningCodes(values).some(code => SKIPPED.includes(code)))
      throw new ForecastUnavailableError('The forecast is incomplete.')
    const series = buildSeries(values.values as Value[])
    // a series with no value in it is no forecast: it is the backend's answer being less than it should be, and it is no answer to keep
    if (seriesSpan(series) === null)
      throw new ForecastUnavailableError('The backend has no forecast for the station.')
    const metadata = (values.metadata ?? {}) as { data_updated_at?: unknown, provider?: { attribution?: unknown, license?: { name?: unknown } | null } }
    const issued = typeof metadata.data_updated_at === 'string' ? Date.parse(metadata.data_updated_at) : Number.NaN
    const run = Number.isFinite(issued) ? issued : null
    const readAt = clock()
    return {
      station: {
        id: typeof found.station_id === 'string' && found.station_id ? tidyText(found.station_id, 16) : request.station,
        name: tidyText(typeof found.name === 'string' && found.name ? found.name : request.station, MAX_NAME_LENGTH),
        latitude: numberOrNull(found.latitude),
        longitude: numberOrNull(found.longitude),
      },
      series,
      units: unitsOfAnswer(values as Parameters<typeof unitsOfAnswer>[0]),
      attribution: tidyText(typeof metadata.provider?.attribution === 'string' ? metadata.provider.attribution : 'Source: Deutscher Wetterdienst', MAX_CREDIT_LENGTH),
      license: typeof metadata.provider?.license?.name === 'string' ? tidyText(metadata.provider.license.name, MAX_CREDIT_LENGTH) : null,
      run,
      expiresAt: readAt + forecastLifeMs(run, readAt),
    }
  }

  /** Draws a forecast: the page's chart in the theme and the width, with its heading, symbols and credits */
  async function draw(forecast: MeteogramForecast, request: MeteogramRequest): Promise<MeteogramImage> {
    // a turn of the event loop before the work, not after it: what has arrived while the drawing before this one ran (the cheap requests, and the ones a full queue refuses) is
    // taken in first. Without it every request is read, and drawn, to its end before the next is read, so that the queue never fills and a flood is only slower (GH-4592)
    await new Promise<void>(resolve => setImmediate(resolve))
    const drawn = await drawChart(forecast, request)
    const body = forecastImage(drawn, forecast, request, await symbolsOf(request.theme === 'dark'))
    return { body, etag: imageEtag(body), expiresAt: forecast.expiresAt }
  }

  /** The image of a request: from the memory, or drawn from the forecast of the station, which is itself read once for any number of images */
  function imageOf(request: MeteogramRequest, requestId: string, signal: AbortSignal): Promise<MeteogramImage> {
    const missing = `${MOSMIX_METEOGRAM.dataset}|${request.station}`
    return images.get(imageKey(request), async (abort) => {
      if (absent.has(missing))
        throw new StationNotFoundError()
      try {
        // the forecast is read first, in the places of the reads; the drawing then waits for its own, and builds the model and the option inside it
        const forecast = await forecasts.get(request.station, run => readForecast(request, requestId, run), abort)
        return await drawQueue(() => draw(forecast, request), abort)
      }
      catch (failed) {
        // remembered for a few minutes, so that a loop over ids costs the backend one read each
        if (failed instanceof StationNotFoundError)
          await absent.get(missing, async () => true)
        throw failed
      }
    }, signal)
  }

  function send(event: ImageEvent, requestId: string, image: MeteogramImage): string {
    setResponseHeader(event, 'etag', image.etag)
    setResponseHeader(event, 'cache-control', `public, max-age=${meteogramRemainingSeconds(image.expiresAt, clock())}`)
    setImageHeaders(event, requestId)
    if (ifNoneMatchHits(getRequestHeader(event, 'if-none-match'), image.etag)) {
      setResponseStatus(event, 304)
      return ''
    }
    return image.body
  }

  function sendFailure(event: ImageEvent, requestId: string, failure: MeteogramFailure, width: number, theme: 'light' | 'dark'): string {
    setResponseStatus(event, failure.status)
    setImageHeaders(event, requestId)
    // a wrong request stays wrong and a station that is not there is told for a while; what is the server's or the provider's to answer is asked again
    setResponseHeader(event, 'cache-control', failure.status < 500 && failure.status !== 429 ? `public, max-age=${METEOGRAM_ERROR_MAX_AGE_SECONDS}` : 'no-store')
    if (failure.retryAfter)
      setResponseHeader(event, 'retry-after', failure.retryAfter)
    return meteogramErrorSvg({ width, theme, detail: failure.detail })
  }

  return defineEventHandler(async (event) => {
    const requestId = requestIdOf(getRequestHeader(event, 'x-request-id'))
    const query = getQuery(event)
    const closed = closedBy(event)
    try {
      return send(event, requestId, await imageOf(parseMeteogramQuery(query), requestId, closed))
    }
    catch (raised) {
      // the client has gone: nobody is left to tell
      if (raised instanceof AbortedError)
        return undefined
      // anything that is not a failure this route knows is the backend's answer being something it was not: a 502 that is asked again, as an image,
      // never the JSON of an error where an image stands
      return sendFailure(event, requestId, meteogramFailure(raised) ?? unexpected(raised, requestId), meteogramSvgWidth(query), themeOf(query))
    }
  })
}
