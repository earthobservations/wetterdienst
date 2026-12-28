import type { MaybeRefOrGetter } from 'vue'
import type { Station, StationsResponse, Value, ValuesResponse } from '#shared/types/api'
import type { PollenPart, UvPlace } from '~/utils/uv-pollen'
import { onScopeDispose, shallowRef, toValue, watch } from 'vue'
import { API_FETCH, readJsonAnswer } from '~/utils/api-answer'
import { fetchRetrying } from '~/utils/fetch-retry'
import { pollenRegions } from '~/utils/pollen-regions'
import { inGermany, nearestUvPlace, pollenPartsOfState, pollenRegionsQuery, pollenValuesQuery, stateOfStation, stateQuery, uvPlaceQuery, uvValuesQuery } from '~/utils/uv-pollen'
import { withinDeadline } from '~/utils/within-deadline'

/** The UV index of the place nearest to the forecast station: the place and how far it is, and the rows of the file */
export interface UvAnswer {
  place: UvPlace
  rows: Value[]
}

/** The pollen load of the part-regions of the forecast station's state: the state, its parts and the rows of all of them */
export interface PollenAnswer {
  state: string
  parts: PollenPart[]
  rows: Value[]
}

/** The position a forecast is of, and the station that has it (a new station at the same position is a new forecast) */
export interface ForecastPoint {
  stationId: string
  latitude: number | null | undefined
  longitude: number | null | undefined
}

/**
 * The UV index and the pollen load for a forecast station (GH-4501), each its own request that the forecast does not wait for and
 * whose failure only its own part shows: the answer of the one that failed, or has nothing to say (no place within reach, no
 * region for the state, a file DWD has not written), is `null`, and the panel shows the other alone. Each request has its ticket,
 * so that the answer of a station that was left meanwhile is not applied, as the snow forecast's is not.
 *
 * Nothing is asked for a station outside Germany (`inGermany`, by the border of the country): both products are DWD's and cover
 * Germany only.
 */
export function useUvPollen(point: MaybeRefOrGetter<ForecastPoint | null>) {
  const uv = shallowRef<UvAnswer | null>(null)
  const pollen = shallowRef<PollenAnswer | null>(null)
  let uvTicket = 0
  let pollenTicket = 0
  // what the requests of the station now asked for are aborted with: a new station (or position) gives up the ones of the station before, and so does leaving the page
  let controller: AbortController | null = null
  onScopeDispose(() => controller?.abort())

  // a read is given up after a while (GH-5199, GH-5230), as well as where its station is left
  function givenUp<T>(read: (signal: AbortSignal) => Promise<T>, left?: AbortSignal): Promise<T> {
    return withinDeadline((deadline) => {
      // `AbortSignal.any` is too young for some browsers still in use
      const either = new AbortController()
      for (const signal of [left, deadline]) {
        // one that has aborted already tells no listener: the pollen's values can follow the shared regions after the page was left
        if (signal?.aborted)
          either.abort()
        signal?.addEventListener('abort', () => either.abort(), { once: true })
      }
      return read(either.signal)
    })
  }

  function readValues(query: Record<string, string>, left: AbortSignal, wanted: () => boolean): Promise<Value[] | null> {
    return givenUp(async (signal) => {
      const res = await fetchRetrying(`/api/values?${new URLSearchParams(query)}`, { signal, wanted })
      if (!res.ok)
        return null
      const json = await readJsonAnswer<ValuesResponse>('/api/values', res)
      return json.values ?? []
    }, left)
  }

  function readStations<T>(query: Record<string, string | number>, left?: AbortSignal): Promise<T> {
    return givenUp(signal => $fetch<T>('/api/stations', { query, signal, ...API_FETCH }) as Promise<T>, left)
  }

  // a read of stations is given up after a while (GH-5199), as well as where its station is left
  function readStations<T>(query: Record<string, string | number>, left?: AbortSignal): Promise<T> {
    return withinDeadline((deadline) => {
      // `AbortSignal.any` is too young for some browsers still in use
      const either = new AbortController()
      for (const signal of [left, deadline])
        signal?.addEventListener('abort', () => either.abort(), { once: true })
      return $fetch<T>('/api/stations', { query, signal: either.signal, ...API_FETCH })
    }) as Promise<T>
  }

  async function fetchUv(here: { latitude: number, longitude: number }, ticket: number, signal: AbortSignal) {
    try {
      const res = await readStations<StationsResponse>(uvPlaceQuery(here), signal)
      const place = nearestUvPlace(here, res.stations ?? [])
      if (!place || ticket !== uvTicket)
        return
      const rows = await readValues(uvValuesQuery(place.station.station_id), signal, () => ticket === uvTicket)
      if (ticket === uvTicket && rows?.length)
        uv.value = { place, rows }
    }
    catch {
      // no UV part: the rest of the panel and the forecast stand
    }
  }

  async function fetchPollen(here: { latitude: number, longitude: number }, ticket: number, signal: AbortSignal) {
    try {
      const nearest = await readStations<StationsResponse>(stateQuery(here), signal)
      const state = stateOfStation(here, nearest.stations ?? [])
      if (!state || ticket !== pollenTicket)
        return
      const regions = await pollenRegions(() => readStations<{ stations: Station[] }>(pollenRegionsQuery()))
      const parts = pollenPartsOfState(state, regions)
      if (!parts.length || ticket !== pollenTicket)
        return
      const rows = await readValues(pollenValuesQuery(parts.map(part => part.id)), signal, () => ticket === pollenTicket)
      if (ticket === pollenTicket && rows?.length)
        pollen.value = { state, parts, rows }
    }
    catch {
      // no pollen part
    }
  }

  watch(
    // the station and its position: a new forecast is asked for when either changes
    () => {
      const here = toValue(point)
      return here ? `${here.stationId}|${here.latitude}|${here.longitude}` : ''
    },
    () => {
      const here = toValue(point)
      // the answers of the station before are not applied, whatever they are
      const ticketOfUv = ++uvTicket
      const ticketOfPollen = ++pollenTicket
      controller?.abort()
      controller = null
      uv.value = null
      pollen.value = null
      if (!here || here.latitude == null || here.longitude == null)
        return
      const position = { latitude: here.latitude, longitude: here.longitude }
      if (!inGermany(position))
        return
      const own = controller = new AbortController()
      void fetchUv(position, ticketOfUv, own.signal)
      void fetchPollen(position, ticketOfPollen, own.signal)
    },
    { immediate: true },
  )

  return { uv, pollen }
}
