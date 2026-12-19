import type { components, operations } from '../../.generated/api-schema'
import type { Point } from './map-tool'
import type { ProviderCredit } from './provider-credit'
import { creditOf } from './provider-credit'

/**
 * DWD's design rainfall (KOSTRA-DWD, GH-4500) as the Heavy-rainfall tool reads it: what `GET /api/kostra` answers for a point
 * read into the table the page draws (the durations by the return periods the version has, each with a depth and, where the version
 * gives them, an intensity and DWD's uncertainty), the cell of DWD's grid drawn on the map, and the few decisions of the page (the point
 * and the version in the link, the label of a duration).
 *
 * The answer says which version it is from, and the table takes its durations, return periods and cell corners from the answer: a
 * version DWD publishes next is the backend's declaration, and the page draws it as it draws these two (GH-4593).
 *
 * The values are DWD's estimates for the cell that holds the point, not measurements at it.
 */

type Answer = components['schemas']['_KostraWithMetadataDict']

/** The versions of KOSTRA-DWD the backend offers, as its document lists them */
export type KostraVersion = NonNullable<NonNullable<operations['kostra_api_kostra_get']['parameters']['query']>['version']>

/**
 * The versions the page offers, the current one first. A version the document lists and this does not fails the typecheck
 * (`KostraVersionsOffered`), so that the backend's next version is not forgotten here
 */
export const KOSTRA_VERSIONS = ['2020', '2010R'] as const satisfies readonly KostraVersion[]

type KostraVersionsOffered = Exclude<KostraVersion, (typeof KOSTRA_VERSIONS)[number]> extends never ? true : never
export const KOSTRA_VERSIONS_OFFERED: KostraVersionsOffered = true

/** The current version, which a request that names none asks for: the one the page opens with and leaves out of the link */
export const KOSTRA_CURRENT_VERSION: KostraVersion = KOSTRA_VERSIONS[0]

/** The version a link names (`?version=2010r`, in any case), the current one where it names none or one that is none */
export function linkVersion(query: Record<string, unknown>): KostraVersion {
  const text = Array.isArray(query.version) ? query.version[0] : query.version
  return typeof text === 'string' ? KOSTRA_VERSIONS.find(version => version.toLowerCase() === text.trim().toLowerCase()) ?? KOSTRA_CURRENT_VERSION : KOSTRA_CURRENT_VERSION
}

/** What the table shows: the depth of the rain in mm, or its intensity in l/(s·ha) */
export type KostraQuantity = 'depth' | 'intensity'

export interface KostraCell {
  /** DWD's own name of the cell: the row (counted from the north) and the column, `144197` (`35062` of 2010R, which does not pad it) */
  indexRc: string
  /** Its centre */
  latitude: number
  longitude: number
  /** Its four corners as `[latitude, longitude]`, north-west first, which the map outlines it with; null where the answer has none */
  corners: [number, number][] | null
}

/** One value of the table: null where DWD gives none */
export interface KostraEntry {
  depthMm: number | null
  intensity: number | null
  /** DWD's tolerance in plus-minus percent, for the depth and for the intensity */
  uncertaintyPercent: number | null
}

export interface KostraTable {
  /** The version as the request names it (`2020`) and as DWD does (`KOSTRA-DWD-2020`) */
  version: string
  edition: string
  cell: KostraCell
  /** The durations of the version, in minutes, from the shortest */
  durations: number[]
  /** Its return periods, in years, from the shortest */
  returnPeriods: number[]
  /** `rows[d][r]` is the value of `durations[d]` and `returnPeriods[r]`, null where the answer has none */
  rows: (KostraEntry | null)[][]
  /** Whether the version gives the intensity (2010R gives the depth alone) */
  hasIntensity: boolean
  /** Whether it gives the uncertainty */
  hasUncertainty: boolean
  credit: ProviderCredit | null
}

const isRecord = (value: unknown): value is Record<string, unknown> => typeof value === 'object' && value !== null && !Array.isArray(value)
const number = (value: unknown): number | null => typeof value === 'number' && Number.isFinite(value) ? value : null

/** The four corners of a cell as the answer gives them, or null where it gives anything else */
function cornersOf(value: unknown): [number, number][] | null {
  if (!Array.isArray(value) || value.length !== 4)
    return null
  const corners: [number, number][] = []
  for (const corner of value) {
    const latitude = Array.isArray(corner) && corner.length === 2 ? number(corner[0]) : null
    const longitude = Array.isArray(corner) && corner.length === 2 ? number(corner[1]) : null
    if (latitude === null || longitude === null)
      return null
    corners.push([latitude, longitude])
  }
  return corners
}

/**
 * The table of an answer, or null where it is not one (no cell, no list of values): a page that read a proxy's page for it would show
 * a table of nothing. Its durations and return periods are those the answer's values name; a value of a duration or a return period
 * that is no number, or a row that is no value, is left out.
 */
export function parseKostra(answer: unknown): KostraTable | null {
  if (!isRecord(answer) || !isRecord(answer.cell) || !Array.isArray(answer.values))
    return null
  const cell = answer.cell as Partial<Answer['cell']>
  const latitude = number(cell.latitude)
  const longitude = number(cell.longitude)
  if (typeof cell.index_rc !== 'string' || latitude === null || longitude === null)
    return null
  const values = (answer.values as unknown[]).filter(isRecord)
  const sorted = (name: string) => [...new Set(values.map(value => number(value[name])).filter((entry): entry is number => entry !== null))].sort((a, b) => a - b)
  const durations = sorted('duration_minutes')
  const returnPeriods = sorted('return_period_years')
  const rows: (KostraEntry | null)[][] = durations.map(() => returnPeriods.map(() => null))
  for (const value of values) {
    const duration = durations.indexOf(Number(value.duration_minutes))
    const period = returnPeriods.indexOf(Number(value.return_period_years))
    if (duration < 0 || period < 0)
      continue
    rows[duration]![period] = { depthMm: number(value.depth_mm), intensity: number(value.intensity_l_s_ha), uncertaintyPercent: number(value.uncertainty_percent) }
  }
  const entries = rows.flat().filter((entry): entry is KostraEntry => entry !== null)
  const edition = typeof answer.edition === 'string' ? answer.edition : 'KOSTRA-DWD-2020'
  return {
    version: typeof answer.version === 'string' ? answer.version : edition.replace(/^KOSTRA-DWD-/, ''),
    edition,
    cell: { indexRc: cell.index_rc, latitude, longitude, corners: cornersOf(cell.corners) },
    durations,
    returnPeriods,
    rows,
    hasIntensity: entries.some(entry => entry.intensity !== null),
    hasUncertainty: entries.some(entry => entry.uncertaintyPercent !== null),
    credit: creditOf(answer.metadata),
  }
}

/** The number a table shows for an entry in the quantity chosen, null where DWD gives none */
export function quantityOf(entry: KostraEntry | null, quantity: KostraQuantity): number | null {
  if (!entry)
    return null
  return quantity === 'depth' ? entry.depthMm : entry.intensity
}

/** The unit of the quantity, as it is written in every language */
export const KOSTRA_UNITS: Record<KostraQuantity, string> = { depth: 'mm', intensity: 'l/(s·ha)' }

// ------------------------------------------------------------------------------------------------ the label of a duration

type Translate = (key: string, named?: Record<string, unknown>) => string

/**
 * A duration as it is read: minutes under an hour and where it is not a whole number of hours (`5 min`, `90 min`), hours for a whole
 * number of them under a day (`1 h`, `12 h`), days for a whole number of them (`1 d`, `7 d`). The unit is the language's own
 * abbreviation (`kostra.duration.*`); the number is a plain integer in every language.
 */
export function durationLabel(minutes: number, t: Translate): string {
  if (minutes >= 1440 && minutes % 1440 === 0)
    return t('kostra.duration.days', { n: minutes / 1440 })
  if (minutes >= 60 && minutes < 1440 && minutes % 60 === 0)
    return t('kostra.duration.hours', { n: minutes / 60 })
  return t('kostra.duration.minutes', { n: minutes })
}

// ------------------------------------------------------------------------------------------------ the point in the link

/** A decimal number as a link writes it: an optional sign, digits and an optional fraction, and nothing else (`Number` would read `0x34` as 52 and `1e1` as 10) */
const DECIMAL = /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$/

/** The point of a link's `lat` and `lon`, or null where either is missing, is no decimal number or is no place on the globe */
export function linkPoint(query: Record<string, unknown>): Point | null {
  const read = (value: unknown): number | null => {
    const text = Array.isArray(value) ? value[0] : value
    if (typeof text !== 'string' || !DECIMAL.test(text.trim()))
      return null
    const parsed = Number(text.trim())
    return Number.isFinite(parsed) ? parsed : null
  }
  const latitude = read(query.lat)
  const longitude = read(query.lon)
  if (latitude === null || longitude === null || Math.abs(latitude) > 90 || Math.abs(longitude) > 180)
    return null
  return { latitude, longitude }
}

/** A coordinate to the four decimals a link keeps (about 11 m: far less than the 5 km cell the answer is for) */
export function roundLinkCoordinate(value: number): number {
  return Math.round(value * 10_000) / 10_000
}

/** The `lat` and `lon` of a link for a point, rounded, as text with a point in every language */
export function queryOfPoint(point: Point): { lat: string, lon: string } {
  return { lat: String(roundLinkCoordinate(point.latitude)), lon: String(roundLinkCoordinate(point.longitude)) }
}

/** The query of the request for the table of a point (`GET /api/kostra`): the current version is not named, which an older backend that knows no versions also answers (GH-4593) */
export function kostraQuery(point: Point, version: KostraVersion): Record<string, string | number> {
  return { latitude: point.latitude, longitude: point.longitude, ...(version === KOSTRA_CURRENT_VERSION ? {} : { version }) }
}

/** The `version` of a link for a version: the current one is the link's default, and is left out */
export function queryOfVersion(version: KostraVersion): { version?: string } {
  return version === KOSTRA_CURRENT_VERSION ? {} : { version }
}

/** The point as the page writes it: a point in every language, as a position is copied into a map or a query */
export function pointText(point: Point): string {
  return `${roundLinkCoordinate(point.latitude).toFixed(4)}, ${roundLinkCoordinate(point.longitude).toFixed(4)}`
}

// ------------------------------------------------------------------------------------------------ the colours of the curves

/**
 * The nine return periods are an order, from the shortest to the longest, so they are one hue from light to dark (a sequential ramp, not nine
 * hues): by day the lightest is 3.4:1 against the white of a card and the darkest 13.6:1; at night it is turned, the longest period
 * the lightest on the dark card (3.1:1 to 11.3:1). `tests/unit/kostra.test.ts` holds both to 3:1.
 */
export const KOSTRA_CURVE_COLOURS = {
  light: ['#5d8ece', '#4d81c3', '#3e74b8', '#2f67ad', '#1e5ba1', '#134e91', '#084382', '#003772', '#002c63'],
  dark: ['#3f70ad', '#4a7dbf', '#548bd0', '#5f99e2', '#6aa7f4', '#7bb6ff', '#8bc4ff', '#9cd3ff', '#ace2ff'],
} as const
