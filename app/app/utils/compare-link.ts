import type { PeriodYears } from './compare-rollup'
import type { PlaceInLink } from './place-link'
import { MAX_PERIOD_YEARS, MIN_SHARED_YEARS } from './compare-rollup'
import { PLACE_LINK_TEXT_MAX } from './place-link'

// What the address of a comparison keeps (GH-4826), as the reader chose it: the sides, repeated as `side=dwd/observation/<id>` and in the order of their letters
// (A, B, then C and D, at most four, GH-4871; a link keeps its order, GH-4314), for more than two the side the differences are taken from as `ref=b` where it
// is not A, the period as `period=<from>/<to>` in years, the view as `view=table` where it is not the summary, and for a
// side that was a place and not a station its name and position, in the order of the sides: `placeName` and `placeAt` (`lat,lon`), an empty text for a side
// that is a station. What is invalid is left out and never an error: a side that is none of DWD's observations is no side (its letter stays free: the sides keep
// their places, and an empty `side=` holds one), a period of the wrong length is the default one, a view that is none is the summary.

export type CompareView = 'summary' | 'table'

/** The network the first version of the page compares: DWD's observations, whose monthly values are rolled up */
export const COMPARE_NETWORK = 'dwd/observation'

/** The sides there always are, and the most there can be: a link that names more is cut to the first four */
export const MIN_SIDES = 2
export const MAX_SIDES = 4

/** The letters of the sides, in their order */
export const SIDE_LETTERS = ['A', 'B', 'C', 'D'] as const
export type SideLetter = typeof SIDE_LETTERS[number]

/** The normal period of the WMO's climate normals, which the page starts with */
export const DEFAULT_PERIOD: PeriodYears = { from: 1991, to: 2020 }

/** A side of a link: the station that is compared, and the place it stands for where the reader chose a place and not the station */
export interface CompareSideLink {
  id: string
  place: PlaceInLink | null
}

export interface CompareLink {
  /** Two to four sides, each null where the link names none (or names what is none of DWD's observations) */
  sides: (CompareSideLink | null)[]
  /** The index of the side the differences are taken from, where there are more than two */
  reference: number
  view: CompareView
  period: PeriodYears
}

type QueryValue = string | null | undefined | (string | null)[]

const list = (value: QueryValue): string[] => (Array.isArray(value) ? value : value === undefined || value === null ? [] : [value]).map(item => item ?? '')

/** A DWD station's number: five digits */
const STATION_ID = /^\d{5}$/

/** The id of the station a `side` names, or null for a side that is not a station of DWD's observations */
export function stationOfSide(side: string): string | null {
  const [provider, network, id] = side.split('/')
  return `${provider}/${network}` === COMPARE_NETWORK && id !== undefined && STATION_ID.test(id) && side.split('/').length === 3 ? id : null
}

/** The text of a place's name, which a link carries as text and never as markup, or null where it is none */
function placeName(text: string | undefined): string | null {
  const name = text?.replace(/\s+/g, ' ').trim()
  return name && name.length <= PLACE_LINK_TEXT_MAX ? name : null
}

function placePosition(text: string | undefined): { latitude: number, longitude: number } | null {
  const match = /^([-+]?\d{1,2}(?:\.\d{1,8})?),([-+]?\d{1,3}(?:\.\d{1,8})?)$/.exec(text?.trim() ?? '')
  if (!match)
    return null
  const [latitude, longitude] = [Number(match[1]), Number(match[2])]
  return Math.abs(latitude) <= 90 && Math.abs(longitude) <= 180 ? { latitude, longitude } : null
}

/** The period a link names: `1991/2020`, from the first to the last year, of a length the page compares; otherwise the default one */
export function periodOfQuery(value: QueryValue, now = Date.now()): PeriodYears {
  const match = /^(\d{4})\/(\d{4})$/.exec(list(value)[0] ?? '')
  if (!match)
    return DEFAULT_PERIOD
  const [from, to] = [Number(match[1]), Number(match[2])]
  const length = to - from + 1
  return from >= 1800 && to <= new Date(now).getUTCFullYear() && length >= MIN_SHARED_YEARS && length <= MAX_PERIOD_YEARS ? { from, to } : DEFAULT_PERIOD
}

/** The comparison a link names */
export function compareLinkOfQuery(query: Record<string, QueryValue>, now = Date.now()): CompareLink {
  const names = list(query.placeName)
  const positions = list(query.placeAt)
  const entries = list(query.side)
  const side = (index: number): CompareSideLink | null => {
    const id = stationOfSide(entries[index] ?? '')
    if (id === null)
      return null
    const name = placeName(names[index])
    const position = placePosition(positions[index])
    return { id, place: name && position ? { name, region: null, ...position } : null }
  }
  // as many sides as the link names up to the last that is one, so that each keeps its letter, and never fewer than two
  const all = Array.from({ length: MAX_SIDES }, (_, index) => side(index))
  const sides = all.slice(0, Math.max(MIN_SIDES, all.findLastIndex(entry => entry !== null) + 1))
  const letter = list(query.ref)[0]?.toUpperCase()
  const reference = SIDE_LETTERS.findIndex(entry => entry === letter)
  return {
    sides,
    reference: sides.length > MIN_SIDES && reference > 0 && reference < sides.length ? reference : 0,
    view: list(query.view)[0] === 'table' ? 'table' : 'summary',
    period: periodOfQuery(query.period, now),
  }
}

/** The keys of a link for a comparison: the default period and the summary are left out */
export function queryOfCompareLink(link: CompareLink): Record<string, string | string[]> {
  const query: Record<string, string | string[]> = {}
  // an empty side is written before one that is not, so that each keeps its letter when the link is read
  const written = link.sides.slice(0, link.sides.findLastIndex(side => side !== null) + 1)
  if (written.length) {
    query.side = written.map(side => side ? `${COMPARE_NETWORK}/${side.id}` : '')
    if (written.some(side => side?.place)) {
      query.placeName = written.map(side => side?.place?.name ?? '')
      query.placeAt = written.map(side => side?.place ? `${side.place.latitude.toFixed(4)},${side.place.longitude.toFixed(4)}` : '')
    }
  }
  if (link.reference > 0 && written.length > MIN_SIDES && link.reference < written.length)
    query.ref = SIDE_LETTERS[link.reference]!.toLowerCase()
  if (link.view === 'table')
    query.view = 'table'
  if (link.period.from !== DEFAULT_PERIOD.from || link.period.to !== DEFAULT_PERIOD.to)
    query.period = `${link.period.from}/${link.period.to}`
  return query
}

/** The address of a comparison of stations, as the pages that lead to it write it (the Explorer's, the map's, the stripes'): the sides in the order given, the first four */
export function comparePath(stationIds: readonly string[]): string {
  const sides = stationIds.slice(0, MAX_SIDES).map(id => `side=${encodeURIComponent(`${COMPARE_NETWORK}/${id}`).replaceAll('%2F', '/')}`)
  return sides.length ? `/compare?${sides.join('&')}` : '/compare'
}
