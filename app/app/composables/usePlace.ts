import type { Station } from '#shared/types/api'
import type { SavedPlace, SavedPlaceDraft } from '~/utils/saved-places'
import { nearestReporting, PLACE_REACH_KM } from '~/utils/place-stations'

/**
 * The place the home page's questions are about: a DWD weather station, as `GET /api/stations` lists it for the
 * daily climate summary. A station rather than a town: the answers are its readings, and a town has none. The
 * forecast question takes the MOSMIX station nearest to it.
 *
 * Where it starts (GH-4618): the station that the reader's own position made, if the browser keeps one (`wd-place`, only for that:
 * the position is no entry of the list), else the default entry of the reader's saved places (`useSavedPlaces`), else Kiel,
 * which the questions name. A link that names a place (`/?place=02564`) takes that one for the visit; it writes no list, and, like any place the
 * reader chooses, it takes the position's station out of `wd-place`. The place the reader chose before the list was is taken over into it
 * (`readSavedPlaces`); a leftover `wd-place` that is not the position's is never used as the place.
 */
export interface Place {
  id: string
  name: string
  /** The town's or station's own name where `name` is the reader's label for it (a renamed entry of the saved places, GH-4618): what a link carries */
  origin?: string
  latitude: number
  longitude: number
  region: string | null
  /** The station nearest to the reader's own position (GH-3651): kept in the browser only with "remember", and forgotten with the position */
  fromPosition?: boolean
  /**
   * Where the place is a town or another place found by its name (GH-3791) and no station: `name`, `region`, `latitude` and `longitude` are the town's own,
   * and `id` is the station of the measurements nearest to it, which is told here with how far it is (it may be too far to be the place's, `townTooFar`).
   * The questions that read a station read that one, and the answers name it and say how far it is.
   */
  town?: { station: TownStation }
}

/** The measuring station nearest to a town, and how far it is from it */
export interface TownStation {
  id: string
  name: string
  latitude: number
  longitude: number
  distanceKm: number
}

/** Kiel-Holtenau: the station of the town the first question names */
export const DEFAULT_PLACE: Place = { id: '02564', name: 'Kiel-Holtenau', latitude: 54.3776, longitude: 10.1424, region: 'Schleswig-Holstein' }

/** The network whose stations are places: DWD's measurements, by their daily climate summary */
export const PLACE_NETWORK = { provider: 'dwd', network: 'observation', parameters: 'daily/climate_summary' } as const

/** The entry of the browser that keeps the station the reader's position made (the other places are in the list, `wd-places`) */
export const PLACE_STORAGE_KEY = 'wd-place'

function stored(): Place | null {
  try {
    const raw = JSON.parse(localStorage.getItem(PLACE_STORAGE_KEY) ?? 'null')
    if (raw && typeof raw.id === 'string' && typeof raw.name === 'string' && Number.isFinite(raw.latitude) && Number.isFinite(raw.longitude)) {
      const station = raw.town?.station
      const town = station && typeof station.id === 'string' && typeof station.name === 'string' && Number.isFinite(station.latitude) && Number.isFinite(station.longitude) && Number.isFinite(station.distanceKm)
        ? { station: { id: station.id, name: station.name, latitude: station.latitude, longitude: station.longitude, distanceKm: station.distanceKm } }
        : undefined
      return { id: raw.id, name: raw.name, latitude: raw.latitude, longitude: raw.longitude, region: typeof raw.region === 'string' ? raw.region : null, ...(raw.fromPosition === true ? { fromPosition: true } : {}), ...(town ? { town } : {}) }
    }
  }
  catch {}
  return null
}

/**
 * A saved place as the place of the questions, where that needs no request: a station of DWD's observations, or a town that has the station
 * nearest to it with it. Null otherwise (a town saved in another tool, a station of another network): the page looks up its own station.
 */
export function placeOfEntry(entry: SavedPlace): Place | null {
  const origin = entry.origin && entry.origin !== entry.name ? { origin: entry.origin } : {}
  if (entry.kind === 'station') {
    return entry.station?.provider === PLACE_NETWORK.provider && entry.station.network === PLACE_NETWORK.network
      ? { id: entry.station.id, name: entry.name, ...origin, latitude: entry.latitude, longitude: entry.longitude, region: entry.region }
      : null
  }
  return entry.nearest
    ? { id: entry.nearest.id, name: entry.name, ...origin, region: entry.region, latitude: entry.latitude, longitude: entry.longitude, town: { station: entry.nearest } }
    : null
}

/** A place as it is saved: null for the station of the reader's own position, which is no entry (GH-4618) */
export function draftOfPlace(place: Place): SavedPlaceDraft | null {
  if (place.fromPosition)
    return null
  if (place.town)
    return { kind: 'town', name: place.name, ...(place.origin ? { origin: place.origin } : {}), region: place.region, latitude: place.latitude, longitude: place.longitude, nearest: place.town.station }
  return { kind: 'station', name: place.name, ...(place.origin ? { origin: place.origin } : {}), region: place.region, latitude: place.latitude, longitude: place.longitude, station: { provider: PLACE_NETWORK.provider, network: PLACE_NETWORK.network, id: place.id } }
}

/** The station of the reader's own position that the browser keeps (`wd-place`): the only place it keeps there; any other entry is a leftover and never the place */
function positionStation(): Place | null {
  const kept = stored()
  return kept?.fromPosition ? kept : null
}

/** A station as a place, or null where it has no name or no position to ask about */
export function placeOf(station: Station): Place | null {
  if (!station.name || station.latitude === null || station.longitude === null)
    return null
  return { id: station.station_id, name: station.name, latitude: station.latitude, longitude: station.longitude, region: station.region }
}

/**
 * A town found by its name (GH-3791) as the place of the questions, with the measuring station nearest to it that still reports (a closed one has no
 * weather now): null where none of the stations reports. The station is used where it is within reach; beyond it the questions say there is no
 * station near, and name this one.
 */
export function townPlace(town: { name: string, region: string | null, latitude: number, longitude: number }, stations: readonly Station[], now = Date.now()): Place | null {
  const found = nearestReporting(town, stations, now)
  if (!found)
    return null
  const nearest = found.station
  const distance = found.distanceKm
  return {
    id: nearest.station_id,
    name: town.name,
    region: town.region,
    latitude: town.latitude,
    longitude: town.longitude,
    town: { station: { id: nearest.station_id, name: nearest.name ?? nearest.station_id, latitude: nearest.latitude as number, longitude: nearest.longitude as number, distanceKm: distance } },
  }
}

/** Whether the station nearest to a town is too far to be the town's (`PLACE_REACH_KM`): a place that is a station is never */
export function townTooFar(place: Pick<Place, 'town'>): boolean {
  return !!place.town && place.town.station.distanceKm > PLACE_REACH_KM
}

export function usePlace() {
  // the list is read first: it takes over the place `wd-place` held, which is then removed
  const { defaultPlace, takeOverLeftover } = useSavedPlaces()
  /** The place the browser keeps for the reader: the station of the position, else the default entry (where it needs no request), else Kiel */
  const kept = () => positionStation() ?? (defaultPlace.value ? placeOfEntry(defaultPlace.value) : null) ?? DEFAULT_PLACE
  const place = useState<Place>('place', () => kept())

  /**
   * Makes `next` the place, for this visit. The station nearest to the reader's own position (GH-3651) is kept in the browser
   * (`wd-place`) where `keep` is true: the reader ticked "remember"; a leftover `wd-place` of an older version is taken over into the list first,
   * and is replaced only where the list has no room for it. Any other place, from the list, the search, the palette or a link, is the reader's
   * latest choice: it takes the position's station out of `wd-place` (the position itself, `wd-location`, stays, so "Use my location" works without
   * asking the browser again), so that the next visit starts at the default of the list. It writes nothing else (the reader keeps a place by saving
   * it to the list, GH-4618). An answer that was overtaken never gets here: its caller drops it first.
   */
  function setPlace(next: Place, keep = true) {
    place.value = next
    try {
      if (next.fromPosition) {
        if (!keep)
          return
        takeOverLeftover()
        localStorage.setItem(PLACE_STORAGE_KEY, JSON.stringify(next))
      }
      else if (stored()?.fromPosition) {
        localStorage.removeItem(PLACE_STORAGE_KEY)
      }
    }
    catch {}
  }

  /**
   * The entry in the browser goes where it is the one that came from the position (GH-4014), whenever the position's own
   * entry is removed: a station must not outlive the position it was made from. The place of the page is left as it is.
   */
  function forgetStoredPositionPlace() {
    try {
      if (stored()?.fromPosition)
        localStorage.removeItem(PLACE_STORAGE_KEY)
    }
    catch {}
  }

  /**
   * What the reader's position made of the place is taken back (GH-3651): the entry in the browser goes where it is the
   * one that came from the position (the reader's own choice of a place is theirs), and the place of the page is the
   * one the browser still keeps, or Kiel, as the position it was derived from is forgotten.
   */
  function dropPositionPlace() {
    forgetStoredPositionPlace()
    if (place.value.fromPosition)
      place.value = kept()
  }

  /**
   * Another tab changed what the browser keeps (GH-4014): a place that the position made, and that the browser no longer
   * keeps as such (forgotten, replaced by another place, or by the place a newer position made), gives way to the one it
   * keeps, or to Kiel.
   */
  function followStoredPlace() {
    if (!place.value.fromPosition)
      return
    const stillKept = stored()
    if (!stillKept?.fromPosition || stillKept.id !== place.value.id)
      place.value = kept()
  }

  return { place, setPlace, dropPositionPlace, forgetStoredPositionPlace, followStoredPlace }
}
