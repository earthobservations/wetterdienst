/**
 * What the Share control of a tool offers beside the link (GH-4786): the address of the tool's picture where the app's server draws one
 * (`/stripes.svg`, `/meteogram.svg`, `/warnings.svg`, see `docs/web-app/embedding.md`). The picture is worked out from the address of the
 * page (its query), never from the tool's own state: the link and the picture then name the same view, and a tool that keeps its state in
 * the address (all of them do) needs no code of its own for it. Pure, so that a unit test can call it with plain values.
 */

/** The tools whose view has a picture of its own */
export type ShareImageTool = 'forecast' | 'stripes' | 'map'

export interface ShareImage {
  /** The address of the picture, from the origin: `/stripes.svg?station=02290` */
  path: string
  /** Which picture it is, for the words that name it */
  kind: 'stripes' | 'forecast' | 'warnings'
}

type Query = Record<string, unknown>

/** A query value as one text: the first of a repeated key, and nothing for a key that is not there */
function text(query: Query, key: string): string {
  const value = query[key]
  const first = Array.isArray(value) ? value[0] : value
  return typeof first === 'string' || typeof first === 'number' ? String(first).trim() : ''
}

/** `/path?key=value&...` from the pairs that hold a value, in the order given */
function addressOf(path: string, pairs: [string, string][]): string {
  const params = new URLSearchParams()
  for (const [key, value] of pairs) {
    if (value !== '')
      params.set(key, value)
  }
  const rest = params.toString()
  return rest ? `${path}?${rest}` : path
}

/** The panels of the forecast the picture can draw: the snow forecast has a request of its own, which no station of the picture has */
const FORECAST_IMAGE_PANELS = ['temp', 'wind', 'precip', 'cloud', 'pressure'] as const
/** The hours of a run the picture takes (`server/utils/meteogramSvg.ts`: 6 to 264) */
const MIN_HOURS = 6
const MAX_HOURS = 264

/** The forecast of a station as the picture of `/meteogram.svg`: its hours and panels as the address says them, in the language of the page */
function forecastImage(query: Query, language: string): ShareImage | null {
  const station = text(query, 'station')
  // the route draws the latest run: a link to a run chosen from the list has no picture of it
  if (!station || text(query, 'issue'))
    return null
  const horizon = Number(text(query, 'horizon'))
  const hours = Number.isInteger(horizon) && horizon >= MIN_HOURS && horizon <= MAX_HOURS ? String(horizon) : ''
  const named = text(query, 'panels').split(',').filter(Boolean)
  const panels = FORECAST_IMAGE_PANELS.filter(panel => named.includes(panel))
  // panels named and none of them the picture can draw (the snow alone): the picture would show the ones the reader switched off
  if (named.length && !panels.length)
    return null
  return {
    kind: 'forecast',
    path: addressOf('/meteogram.svg', [
      ['station', station],
      ['hours', hours],
      ['panels', panels.join(',')],
      ['language', language === 'en' ? '' : language],
    ]),
  }
}

/** The climate stripes of a station as the picture of `/stripes.svg`: the kind, the window and, for NOAA's GHCN, the network, as the address says them */
function stripesImage(query: Query): ShareImage | null {
  const station = text(query, 'station')
  if (!station)
    return null
  const year = (key: string) => /^\d{4}$/.test(text(query, key)) ? text(query, key) : ''
  const kind = text(query, 'kind') === 'precipitation' ? 'precipitation' : ''
  const ghcn = text(query, 'provider') === 'noaa' && text(query, 'network') === 'ghcn'
  return {
    kind: 'stripes',
    path: addressOf('/stripes.svg', [
      ['station', station],
      ['provider', ghcn ? 'noaa' : ''],
      ['network', ghcn ? 'ghcn' : ''],
      ['kind', kind],
      ['start_year', year('start_year')],
      ['end_year', year('end_year')],
    ]),
  }
}

/** A coordinate as the badge takes it: four decimals, and none for a text that is not a number in range */
function coordinate(query: Query, key: 'lat' | 'lon', limit: number): string {
  const raw = text(query, key)
  const value = Number(raw)
  return raw !== '' && Number.isFinite(value) && Math.abs(value) <= limit ? value.toFixed(4) : ''
}

/**
 * The warnings of a place as the badge of `/warnings.svg`, where the map has them on and the address names a place (a point with no station
 * or the place a station was picked beside): the badge is of a place, not of a station
 */
function warningsImage(query: Query): ShareImage | null {
  if (text(query, 'warnings') !== '1')
    return null
  const lat = coordinate(query, 'lat', 90)
  const lon = coordinate(query, 'lon', 180)
  if (!lat || !lon)
    return null
  return { kind: 'warnings', path: addressOf('/warnings.svg', [['lat', lat], ['lon', lon]]) }
}

/** The picture of what `query` shows in `tool`, or null where the tool has none or the address does not name enough of one yet */
export function shareImage(tool: ShareImageTool, query: Query, language: string): ShareImage | null {
  if (tool === 'forecast')
    return forecastImage(query, language)
  if (tool === 'stripes')
    return stripesImage(query)
  return warningsImage(query)
}

/** The tools that have a picture, by the path of their page (without the language's prefix) */
export const SHARE_IMAGE_TOOLS: Record<string, ShareImageTool> = {
  '/meteogram': 'forecast',
  '/stripes': 'stripes',
  '/map': 'map',
}
