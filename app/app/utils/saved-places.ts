// The reader's saved places (GH-4618): a short list of towns and stations that every tool with a station picker, and
// "Ask the weather", offers to choose from, kept in the browser (localStorage `wd-places`) and nowhere else: it is in no
// address and goes to no server. The reader's own position is no entry: "Use my location" stays its own button, with
// its own consent (`wd-location`).
//
// A browser that cannot read or write its storage (blocked, a private window, a full quota) is no failure: the list
// is then what the visit holds, and what cannot be kept is not kept.

/** The most entries the list holds: a longer list is no shortlist, and a full one is told, never trimmed */
export const SAVED_PLACES_MAX = 10

/** The longest name an entry has: what is longer (a pasted paragraph) is cut where it is typed and read */
export const SAVED_PLACE_NAME_MAX = 80

export const SAVED_PLACES_STORAGE_KEY = 'wd-places'

/** Where the place `wd-place` kept before the list was (the station or town of "Ask the weather"), which is taken over into the list once */
export const OLD_PLACE_STORAGE_KEY = 'wd-place'

/** A station of one network, as the picker of that network knows it */
export interface SavedStation {
  provider: string
  network: string
  /** The station's id in that network */
  id: string
}

/** The measuring station nearest to a town, where it is known (taken over from the place of "Ask the weather", which holds one) */
export interface SavedNearest {
  id: string
  name: string
  latitude: number
  longitude: number
  distanceKm: number
}

/**
 * What a place is without the list's own id: a town found by its name (`kind: 'town'`, no station) or a station
 * (`kind: 'station'`, with the network it belongs to). Both have a position, which is what a tool of another network
 * uses to find its own nearest station.
 */
export interface SavedPlaceDraft {
  kind: 'town' | 'station'
  /** The name shown: the town's or the station's own, or the one the reader gave it */
  name: string
  region: string | null
  latitude: number
  longitude: number
  station?: SavedStation
  nearest?: SavedNearest
}

/** An entry of the list: a place with the id that tells it from the others (a rename and a removal go by it) */
export interface SavedPlace extends SavedPlaceDraft {
  id: string
}

/** The list as it is kept: the entries in the reader's order, and the one that is the default (`null`: the first) */
export interface SavedPlaceList {
  places: SavedPlace[]
  defaultId: string | null
}

const POSITION_DIGITS = 4

/** An id that is none of the other entries' (the storage of a browser that has no `crypto.randomUUID` still gets one) */
export function newPlaceId(): string {
  try {
    return globalThis.crypto.randomUUID()
  }
  catch {
    return `p${Date.now().toString(36)}${Math.random().toString(36).slice(2, 10)}`
  }
}

/** A name as an entry holds it: on one line, without end spaces, at most `SAVED_PLACE_NAME_MAX` characters; empty where there is none */
export function cleanName(text: string): string {
  return text.replace(/\s+/g, ' ').trim().slice(0, SAVED_PLACE_NAME_MAX).trim()
}

/** What makes two places the same one: a station by its network and id, a town by its name and position (to about 100 m) */
export function placeKey(place: SavedPlaceDraft): string {
  if (place.kind === 'station' && place.station)
    return `station:${place.station.provider}/${place.station.network}/${place.station.id}`
  return `town:${place.name.toLowerCase()}|${place.latitude.toFixed(3)},${place.longitude.toFixed(3)}`
}

/** Whether an entry is a station of this network: it is then selected as it is, where any other entry has its position used */
export function isStationOf(place: SavedPlaceDraft, network: { provider: string, network: string } | undefined): place is SavedPlaceDraft & { station: SavedStation } {
  return !!network && place.kind === 'station' && place.station?.provider === network.provider && place.station.network === network.network
}

/**
 * Whether two places are the same one: the same key, or the same name at the same position (to about 100 m), so that the town the forecast shows for
 * a saved station of another network (its name and position, handed over as a place) is not offered to be saved a second time
 */
export function samePlace(a: SavedPlaceDraft, b: SavedPlaceDraft): boolean {
  return placeKey(a) === placeKey(b)
    || (a.name.toLowerCase() === b.name.toLowerCase() && a.latitude.toFixed(3) === b.latitude.toFixed(3) && a.longitude.toFixed(3) === b.longitude.toFixed(3))
}

const isText = (value: unknown): value is string => typeof value === 'string'
const isNumber = (value: unknown): value is number => typeof value === 'number' && Number.isFinite(value)

function readNearest(raw: unknown): SavedNearest | undefined {
  const near = raw as Record<string, unknown> | null
  if (!near || typeof near !== 'object' || !isText(near.id) || !isText(near.name) || !isNumber(near.latitude) || !isNumber(near.longitude) || !isNumber(near.distanceKm))
    return undefined
  return { id: near.id, name: near.name, latitude: near.latitude, longitude: near.longitude, distanceKm: near.distanceKm }
}

/** One entry as the storage holds it, or null where it is none (a missing field, a position that is no number): anything else in the storage is left out, never trusted */
function readEntry(raw: unknown): SavedPlace | null {
  const entry = raw as Record<string, unknown> | null
  if (!entry || typeof entry !== 'object' || !isText(entry.id) || !entry.id || !isText(entry.name) || !isNumber(entry.latitude) || !isNumber(entry.longitude))
    return null
  if (entry.kind !== 'town' && entry.kind !== 'station')
    return null
  const name = cleanName(entry.name)
  if (!name)
    return null
  let station: SavedStation | undefined
  if (entry.kind === 'station') {
    const held = entry.station as Record<string, unknown> | null
    if (!held || typeof held !== 'object' || !isText(held.provider) || !isText(held.network) || !isText(held.id))
      return null
    station = { provider: held.provider, network: held.network, id: held.id }
  }
  const nearest = entry.kind === 'town' ? readNearest(entry.nearest) : undefined
  return {
    id: entry.id,
    kind: entry.kind,
    name,
    region: isText(entry.region) ? entry.region : null,
    latitude: entry.latitude,
    longitude: entry.longitude,
    ...(station ? { station } : {}),
    ...(nearest ? { nearest } : {}),
  }
}

/** What the storage holds as a list, or null where there is none or it is not one */
function readList(): SavedPlaceList | null {
  try {
    const raw = localStorage.getItem(SAVED_PLACES_STORAGE_KEY)
    if (raw === null)
      return null
    const parsed = JSON.parse(raw) as { places?: unknown, default?: unknown } | null
    if (!parsed || typeof parsed !== 'object' || !Array.isArray(parsed.places))
      return null
    const seen = new Set<string>()
    const places: SavedPlace[] = []
    for (const item of parsed.places) {
      const entry = readEntry(item)
      if (!entry || seen.has(entry.id))
        continue
      seen.add(entry.id)
      places.push(entry)
      if (places.length === SAVED_PLACES_MAX)
        break
    }
    return { places, defaultId: isText(parsed.default) && seen.has(parsed.default) ? parsed.default : null }
  }
  catch {
    return null
  }
}

/** Keeps the list in the browser; false where the browser refuses (the list is then the visit's) */
export function writeSavedPlaces(list: SavedPlaceList): boolean {
  try {
    localStorage.setItem(SAVED_PLACES_STORAGE_KEY, JSON.stringify({
      v: 1,
      default: list.defaultId,
      places: list.places,
    }))
    return true
  }
  catch {
    return false
  }
}

/**
 * The place `wd-place` kept before there was a list, as a draft, or null: a station of DWD's observations, or a town with the station nearest to it.
 * The station that the reader's own position made (`fromPosition`) is no entry (the position is not in the list), and is left where it is.
 */
function oldPlace(): SavedPlaceDraft | null {
  try {
    const raw = JSON.parse(localStorage.getItem(OLD_PLACE_STORAGE_KEY) ?? 'null') as Record<string, unknown> | null
    if (!raw || typeof raw !== 'object' || raw.fromPosition === true || !isText(raw.id) || !isText(raw.name) || !isNumber(raw.latitude) || !isNumber(raw.longitude))
      return null
    const region = isText(raw.region) ? raw.region : null
    const name = cleanName(raw.name)
    if (!name)
      return null
    const town = (raw.town as { station?: unknown } | null | undefined)?.station
    if (town) {
      const nearest = readNearest(town)
      if (!nearest)
        return null
      return { kind: 'town', name, region, latitude: raw.latitude, longitude: raw.longitude, nearest }
    }
    return { kind: 'station', name, region, latitude: raw.latitude, longitude: raw.longitude, station: { provider: 'dwd', network: 'observation', id: raw.id } }
  }
  catch {
    return null
  }
}

/**
 * The list the browser keeps. The first time it is read, the place `wd-place` kept becomes its first entry and `wd-place` is removed, so that the
 * browser keeps one list (GH-4618). Where the take-over cannot be kept (the storage refuses, or the list is full already) `wd-place` stays and is
 * taken over at the next read; the entry is in the list the visit holds either way, and no entry is ever dropped to make room.
 */
export function readSavedPlaces(): SavedPlaceList {
  const list = readList() ?? { places: [], defaultId: null }
  const old = oldPlace()
  if (!old)
    return list
  const known = list.places.some(entry => placeKey(entry) === placeKey(old))
  if (!known && list.places.length >= SAVED_PLACES_MAX)
    return list
  const next: SavedPlaceList = known ? list : { ...list, places: [{ id: newPlaceId(), ...old }, ...list.places] }
  if (writeSavedPlaces(next)) {
    try {
      localStorage.removeItem(OLD_PLACE_STORAGE_KEY)
    }
    catch {}
  }
  return next
}

/** The position of a place to the digits a link keeps (about 10 m): what is kept and sent is no more exact than that */
export function pinnedPosition(latitude: number, longitude: number): { latitude: number, longitude: number } {
  return { latitude: Number(latitude.toFixed(POSITION_DIGITS)), longitude: Number(longitude.toFixed(POSITION_DIGITS)) }
}
