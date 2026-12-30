// The reader's saved places (GH-4618): a short list of towns and stations that every tool with a station picker, and
// "Ask the weather", offers to choose from, kept in the browser (localStorage `wd-places`) and nowhere else: it is in no
// address and goes to no server. The reader's own position is no entry: "Use my location" stays its own button, with
// its own consent (`wd-location`).
//
// A browser that cannot read or write its storage (blocked, a private window, a full quota) is no failure: the list
// is then what the visit holds, and what cannot be kept is not kept.
import { distanceKm } from './map-tool'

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
  /**
   * The town's or the station's own name, which a rename leaves as it was: it is what an address carries (`placeName`), never the reader's label,
   * and what tells a place from another. Where an entry has none (a draft, an entry kept without one) it is `name`.
   */
  origin?: string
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

/**
 * How far a station may lie from a saved place for it to stand for it, in kilometres (GH-4793): the same site under another network's number
 * (DWD's observation and forecast stations of one airport differ by a few hundred metres, rarely more than one kilometre). A tool that shows
 * such a station shows "Saved" for the place, never an offer to keep a second entry for the same town. Nearer than a town's neighbour, so
 * the stations of two towns that are a few kilometres apart stay two places.
 */
export const STAND_IN_KM = 1

/** An id that is none of the other entries' (the storage of a browser that has no `crypto.randomUUID` still gets one) */
export function newPlaceId(): string {
  try {
    return globalThis.crypto.randomUUID()
  }
  catch {
    return `p${Date.now().toString(36)}${Math.random().toString(36).slice(2, 10)}`
  }
}

/** The list with the default entry first, the others in the reader's order: as the place dialog lists them */
export function defaultFirst(places: readonly SavedPlace[], defaultId: string | null): SavedPlace[] {
  return [...places.filter(entry => entry.id === defaultId), ...places.filter(entry => entry.id !== defaultId)]
}

/** What an entry is, in a line: a town or a station (with its network), where it lies, and that it is the default; `t` gives the words */
export function savedPlaceLine(entry: SavedPlace, isDefault: boolean, t: (key: string, named: Record<string, unknown>) => string): string {
  const kind = entry.kind === 'station' && entry.station
    ? t('savedPlaces.kindStation', { network: `${entry.station.provider}/${entry.station.network}` })
    : t('savedPlaces.kindTown', {})
  return [kind, entry.region, isDefault ? t('savedPlaces.defaultTag', {}) : null].filter(Boolean).join(' · ')
}

/** A name as an entry holds it: on one line, without end spaces, at most `SAVED_PLACE_NAME_MAX` characters; empty where there is none */
export function cleanName(text: string): string {
  return text.replace(/\s+/g, ' ').trim().slice(0, SAVED_PLACE_NAME_MAX).trim()
}

/** What makes two places the same one: a station by its network and id, a town by its name and position (to about 100 m) */
export function placeKey(place: SavedPlaceDraft): string {
  if (place.kind === 'station' && place.station)
    return `station:${place.station.provider}/${place.station.network}/${place.station.id}`
  return `town:${originOf(place).toLowerCase()}|${place.latitude.toFixed(3)},${place.longitude.toFixed(3)}`
}

/** The own name of a place: what a link carries, whatever the reader called it */
export function originOf(place: Pick<SavedPlaceDraft, 'name' | 'origin'>): string {
  return place.origin ?? place.name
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
    || (originOf(a).toLowerCase() === originOf(b).toLowerCase() && a.latitude.toFixed(3) === b.latitude.toFixed(3) && a.longitude.toFixed(3) === b.longitude.toFixed(3))
}

/**
 * Whether what a tool shows (`shown`) is the place that the entry keeps (GH-4793), so that a second entry for it is not offered. Three ways: it is the entry
 * itself (`samePlace`: the same station of the same network, or the same name at the same position); the entry is a town and the station shown is the nearest
 * one the entry knows (`nearest`, the station of DWD's observations the town was saved with); or the entry is a station and the one shown is a station of
 * another* network within `STAND_IN_KM` of it, which is how the forecast's point of the airport that a saved DWD station is at is known without the entry having
 * to list it. Two stations of one network are two places however near they are (a relocated site, a precipitation-only gauge), and a town is only ever its
 * own entry: a station that lies near its centre does not stand for it.
 */
export function standsFor(entry: SavedPlaceDraft, shown: SavedPlaceDraft): boolean {
  if (samePlace(entry, shown))
    return true
  if (shown.kind !== 'station' || !shown.station)
    return false
  if (entry.kind === 'town')
    return !!entry.nearest && shown.station.provider === 'dwd' && shown.station.network === 'observation' && entry.nearest.id === shown.station.id
  const held = entry.station
  if (!held || (held.provider === shown.station.provider && held.network === shown.station.network))
    return false
  return distanceKm(entry, shown) <= STAND_IN_KM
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
  // an entry kept before the own name was kept with it is its own name as it stands
  const origin = isText(entry.origin) && cleanName(entry.origin) ? cleanName(entry.origin) : name
  return {
    id: entry.id,
    kind: entry.kind,
    name,
    origin,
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

/**
 * What the browser holds now, to apply a change to (GH-5330): an empty list where it holds none (never kept, or cleared), null where it
 * cannot be asked or what it holds is not a list, and then the visit's own list stands
 */
export function heldSavedPlaces(): SavedPlaceList | null {
  try {
    if (localStorage.getItem(SAVED_PLACES_STORAGE_KEY) === null)
      return { places: [], defaultId: null }
  }
  catch {
    return null
  }
  return readList()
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
 * The list the browser keeps. With `takeOver` (the read that starts a page, once) the place `wd-place` kept before the list was is taken over into
 * it and `wd-place` is removed, so that the browser keeps one list (GH-4618): as the first entry where the browser has no list yet, at the end of the
 * list where it has one (a `wd-place` that a tab of an older version wrote later never changes the order or the default). A place the list has
 * already is not added twice. Where the take-over cannot be kept (the storage refuses it, or the list is full: no entry is dropped to make room)
 * `wd-place` stays as it is and is looked at again by the next page that starts; it is never used as a place, and never overrides the default. A read
 * that follows another tab (`takeOver` false) takes nothing over.
 */
export function readSavedPlaces(takeOver = true, onWrite?: (kept: boolean) => void): SavedPlaceList {
  const hadList = readList()
  const list = hadList ?? { places: [], defaultId: null }
  return takeOver ? takeOverInto(list, onWrite) : list
}

/**
 * Takes the place `wd-place` kept before the list was over into `list` (appended: a list that is empty has it as its first entry), and removes
 * `wd-place` where the list was kept; the list unchanged where there is nothing to take over or no room. Also tried before the station of the
 * reader's position is written to `wd-place`, which a leftover would else be replaced by.
 */
export function takeOverInto(list: SavedPlaceList, onWrite?: (kept: boolean) => void): SavedPlaceList {
  const old = oldPlace()
  if (!old)
    return list
  const known = list.places.some(entry => placeKey(entry) === placeKey(old))
  if (!known && list.places.length >= SAVED_PLACES_MAX)
    return list
  const entry: SavedPlace = { id: newPlaceId(), origin: old.name, ...old }
  const next: SavedPlaceList = known ? list : { ...list, places: [...list.places, entry] }
  const written = writeSavedPlaces(next)
  onWrite?.(written)
  if (written) {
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

/**
 * A station of a network as a place that can be saved (GH-4793), or null where it has no position (a place that another network cannot be asked about) or no
 * name to call it by. The position is the one a link keeps (`pinnedPosition`).
 */
export function draftOfStation(
  station: { station_id: string, name?: string | null, region?: string | null, latitude?: number | null, longitude?: number | null },
  network: { provider: string, network: string },
): SavedPlaceDraft | null {
  if (station.latitude == null || station.longitude == null)
    return null
  const name = cleanName(station.name ?? station.station_id)
  if (!name)
    return null
  return {
    kind: 'station',
    name,
    origin: name,
    region: station.region ?? null,
    ...pinnedPosition(station.latitude, station.longitude),
    station: { provider: network.provider, network: network.network, id: station.station_id },
  }
}

/** A town found by its name as a place that can be saved (GH-4793), or null where it has no name */
export function draftOfTown(town: { name: string, region: string | null, latitude: number, longitude: number }): SavedPlaceDraft | null {
  const name = cleanName(town.name)
  if (!name)
    return null
  return { kind: 'town', name, origin: name, region: town.region, ...pinnedPosition(town.latitude, town.longitude) }
}
