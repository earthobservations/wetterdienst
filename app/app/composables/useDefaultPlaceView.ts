import type { LocationQuery } from 'vue-router'
import type { SavedPlace } from '~/utils/saved-places'
import { queryOfPlace } from '~/utils/place-link'
import { heldSavedPlaces, isStationOf, originOf, pinnedPosition } from '~/utils/saved-places'

/** Whether an address names neither a station nor a position: it says nothing of what to show */
const namesNothing = (query: LocationQuery) => !query.station && !query.lat && !query.lon

/**
 * A tool opened on the reader's default saved place (GH-4877), where its address names nothing. The address stays as it is, since the saved places are in no
 * address: `query` is what a link to the place would say, which the tool reads in place of its address until the reader picks something (`end`), or
 * the address names something itself.
 *
 * A station of `network` is asked for as a link's station is; a town, a station of another network, and one the network no longer has (`asPosition`), as a
 * link's place, by its own name and position and never the reader's name for it.
 *
 * Called in the setup of a component that is the browser's alone: the list is read from storage there and then, so that the first render is the place's.
 *
 * @param network - The network whose stations the tool shows
 * @param network.provider - Its provider
 * @param network.network - Its name
 * @param off - A copy of the tool that takes nothing of the reader's (the tour's)
 * @param onAddress - Called after the default view has ended because the address came to name something (not by `end`): the tool, which was not made anew
 * for it, has to take all that the address says, as it showed something the address never said
 */
export function useDefaultPlaceView(network: { provider: string, network: string }, off: boolean, onAddress: () => void) {
  const route = useRoute()
  const saved = useSavedPlaces()

  function defaultNow(): SavedPlace | null {
    // what the browser holds, and not the state, which on a page that is being taken over from the server's may still be the server's empty list; but where the
    // browser has refused a write, the visit's list is the one that stands
    const list = saved.kept.value ? heldSavedPlaces() : null
    if (!list)
      return saved.defaultPlace.value
    return list.places.find(entry => entry.id === list.defaultId) ?? list.places[0] ?? null
  }

  const held = shallowRef<SavedPlace | null>(import.meta.client && !off && namesNothing(route.query) ? defaultNow() : null)
  const byPosition = ref(!!held.value && !isStationOf(held.value, network))

  function end() {
    held.value = null
  }
  watch(() => namesNothing(route.query), (nothing) => {
    if (nothing || !held.value)
      return
    end()
    // after the tool's own watchers of the address, which look up a station it names
    void nextTick(onAddress)
  }, { flush: 'sync' })

  const query = computed<Record<string, string> | null>(() => {
    const entry = held.value
    if (!entry)
      return null
    if (!byPosition.value && isStationOf(entry, network))
      return { station: entry.station.id }
    return queryOfPlace({ name: originOf(entry), region: entry.region, ...pinnedPosition(entry.latitude, entry.longitude) })
  })

  return {
    /** The entry the tool shows of its own accord; null once the reader has picked something */
    entry: held,
    query,
    /** Whether the entry is still the default: one taken out of the list, or no longer its default, is not called that */
    isDefault: computed(() => !!held.value && saved.defaultPlace.value?.id === held.value.id),
    asPosition: () => { byPosition.value = true },
    end,
  }
}
