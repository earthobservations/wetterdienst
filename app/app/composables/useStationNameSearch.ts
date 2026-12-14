import type { Ref } from 'vue'
import type { Station } from '#shared/types/api'
import { isPlaceQuery } from '#shared/utils/places'

/** How long the search waits after the last key: the backend is the app's own, so a shorter pause than the places' (`PLACES_DEBOUNCE_MS`, a third party's) */
export const STATION_NAME_DEBOUNCE_MS = 300

/** How long a search for stations is waited for, as long as the app's server waits for Photon (`PLACES_TIMEOUT_MS`): past it the answer is "could not be searched", and not a row that looks for ever */
export const STATION_NAME_TIMEOUT_MS = 4000

/**
 * The network a point of the heavy-rainfall tool may be named by (GH-4663): DWD's precipitation stations (`daily/more_precip`, several times the
 * number of `daily/kl`, so that many more small towns have one). A closed station is as good as a running one, since only its position matters,
 * and a request with no `timestamp` has no window, so the backend keeps them in the list it matches the name against.
 */
export const PRECIPITATION_STATIONS = { provider: 'dwd', network: 'observation', parameters: 'daily/more_precip' } as const

/** A station of the search that has a position: what a point is made of */
export type NamedStation = Station & { latitude: number, longitude: number }

/**
 * The DWD precipitation stations whose name matches a text (GH-4663): the backend's own search by name (`GET /api/stations?name=`, its best five,
 * fuzzy and without regard to case or accents), asked as the command palette asks for the forecast's points, with the rules of `usePlacesSearch`:
 * from three letters on, after a pause, never for a text that looks like a position, and what is in flight is given up when the text changes. A
 * failure leaves `stations` empty and `failed` set until the next text asks again. The list of stations is never downloaded: the browser asks for
 * a few hundred bytes for a text. `current` says whether `stations` are the answer for the text typed now (GH-4775, as in `usePlacesSearch`): the answer of
 * the text before stays in the list until the next one is there, and is none to choose.
 */
export function useStationNameSearch(query: Ref<string>, options: { enabled?: MaybeRefOrGetter<boolean> } = {}) {
  const stations = shallowRef<NamedStation[]>([])
  const failed = ref(false)
  const pending = ref(false)
  /** The text `stations` are the answer for (trimmed, as it is asked) */
  const answeredFor = ref('')
  let ticket = 0
  let request: AbortController | null = null
  let closed = false

  onBeforeUnmount(() => {
    closed = true
    request?.abort()
  })
  // a key that changes what is asked gives up what is in flight for the text before it: the answer is no longer wanted; a space at either end is no change
  const asked = () => query.value.trim()
  watch(asked, () => request?.abort())
  const current = computed(() => answeredFor.value === asked())

  watchDebounced(asked, async (value) => {
    const mine = ++ticket
    request?.abort()
    const text = value.trim()
    if (closed || !(options.enabled === undefined || toValue(options.enabled)) || !isPlaceQuery(text)) {
      answeredFor.value = text
      stations.value = []
      failed.value = false
      pending.value = false
      return
    }
    const controller = request = new AbortController()
    // the deadline is ours: `$fetch` ignores its `timeout` where a `signal` is given
    let timedOut = false
    const deadline = setTimeout(() => {
      timedOut = true
      controller.abort()
    }, STATION_NAME_TIMEOUT_MS)
    pending.value = true
    try {
      const answer = await $fetch<{ stations?: Station[] }>('/api/stations', { query: { ...PRECIPITATION_STATIONS, name: text }, signal: controller.signal, retry: 0, ...API_ANSWER })
      if (timedOut)
        throw new Error('timeout')
      if (mine !== ticket || controller.signal.aborted)
        return
      // the text first, then the stations, as in `usePlacesSearch`: between the two a watcher that runs at once sees the stations before as current,
      // never new stations as stale (GH-4775)
      answeredFor.value = text
      stations.value = (answer.stations ?? []).filter((station): station is NamedStation => typeof station.latitude === 'number' && typeof station.longitude === 'number')
      failed.value = false
    }
    catch {
      // a request that is given up for the next text is nobody's failure; one that ran out of time is
      if (mine === ticket && (!controller.signal.aborted || timedOut)) {
        answeredFor.value = text
        stations.value = []
        failed.value = true
      }
    }
    finally {
      clearTimeout(deadline)
      if (mine === ticket)
        pending.value = false
    }
  }, { debounce: STATION_NAME_DEBOUNCE_MS })

  return { stations, current, failed, pending }
}
