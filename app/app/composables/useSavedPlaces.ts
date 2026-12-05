import type { SavedPlace, SavedPlaceDraft, SavedPlaceList } from '~/utils/saved-places'
import {
  cleanName,
  newPlaceId,
  readSavedPlaces,
  samePlace,
  SAVED_PLACES_MAX,
  SAVED_PLACES_STORAGE_KEY,
  takeOverInto,
  writeSavedPlaces,
} from '~/utils/saved-places'

/** What `save` came to: kept, already in the list, or refused because the list is full (nothing is ever dropped to make room) */
export type SaveResult = 'saved' | 'exists' | 'full'

/**
 * The reader's saved places (GH-4618): at most `SAVED_PLACES_MAX` towns and stations, in the reader's order, one of them
 * the default ("Ask the weather" starts from it; none chosen, the first is). Shared by every control of the page that
 * asks for it, and kept in the browser (`wd-places`) where the browser lets it; where it does not, the list is the
 * visit's. What another tab changes reaches this one (the `storage` event).
 *
 * The first read takes over the place `wd-place` kept before the list was (`readSavedPlaces`).
 */
export function useSavedPlaces() {
  const list = useState<SavedPlaceList>('saved-places', () => import.meta.client ? readSavedPlaces() : { places: [], defaultId: null })

  const places = computed(() => list.value.places)
  const full = computed(() => list.value.places.length >= SAVED_PLACES_MAX)
  /** The default entry: the one the reader chose, else the first; none where the list is empty */
  const defaultPlace = computed<SavedPlace | null>(() => list.value.places.find(entry => entry.id === list.value.defaultId) ?? list.value.places[0] ?? null)

  /** Takes `next` as the list and keeps it where the browser lets it */
  function commit(next: SavedPlaceList) {
    list.value = next
    writeSavedPlaces(next)
  }

  /** The entry that is the same place as `draft`, if the list has it */
  function find(draft: SavedPlaceDraft): SavedPlace | undefined {
    return list.value.places.find(entry => samePlace(entry, draft))
  }

  /** Adds a place at the end of the list: not where it is in the list already, and not beyond `SAVED_PLACES_MAX` */
  function save(draft: SavedPlaceDraft): SaveResult {
    if (find(draft))
      return 'exists'
    if (full.value)
      return 'full'
    const name = cleanName(draft.name)
    if (!name)
      return 'exists'
    commit({ ...list.value, places: [...list.value.places, { ...draft, name, origin: cleanName(draft.origin ?? draft.name), id: newPlaceId() }] })
    return 'saved'
  }

  /** Gives an entry another name; false where the name is empty or there is no such entry (the old name stays) */
  function rename(id: string, name: string): boolean {
    const clean = cleanName(name)
    if (!clean || !list.value.places.some(entry => entry.id === id))
      return false
    commit({ ...list.value, places: list.value.places.map(entry => entry.id === id ? { ...entry, name: clean } : entry) })
    return true
  }

  /** Takes an entry out; where it was the default, the first is the default again */
  function remove(id: string) {
    if (!list.value.places.some(entry => entry.id === id))
      return
    commit({ places: list.value.places.filter(entry => entry.id !== id), defaultId: list.value.defaultId === id ? null : list.value.defaultId })
  }

  /** Moves an entry one place up (`-1`) or down (`1`); an entry at the end of the list stays */
  function move(id: string, step: -1 | 1) {
    const from = list.value.places.findIndex(entry => entry.id === id)
    const to = from + step
    if (from < 0 || to < 0 || to >= list.value.places.length)
      return
    const places = [...list.value.places]
    const [entry] = places.splice(from, 1)
    places.splice(to, 0, entry!)
    commit({ ...list.value, places })
  }

  /** Makes an entry the default: the place "Ask the weather" starts from */
  function setDefault(id: string) {
    if (!list.value.places.some(entry => entry.id === id) || list.value.defaultId === id)
      return
    commit({ ...list.value, defaultId: id })
  }

  /** Takes a `wd-place` that an older tab left over into the list, where the list has room (before the position's station is written over it) */
  function takeOverLeftover() {
    list.value = takeOverInto(list.value)
  }

  /** Another tab changed the list: this one follows what the browser keeps (a `wd-place` that appears meanwhile is not taken over before the next page starts) */
  function onStorage(event: StorageEvent) {
    if (event.key !== null && event.key !== SAVED_PLACES_STORAGE_KEY)
      return
    list.value = readSavedPlaces(false)
  }
  if (import.meta.client && getCurrentScope()) {
    window.addEventListener('storage', onStorage)
    onScopeDispose(() => window.removeEventListener('storage', onStorage))
  }

  return { places, full, defaultPlace, defaultId: computed(() => defaultPlace.value?.id ?? null), find, save, rename, remove, move, setDefault, takeOverLeftover }
}
