import type { SavedPlace, SavedPlaceDraft, SavedPlaceList } from '~/utils/saved-places'
import {
  cleanName,
  heldSavedPlaces,
  newPlaceId,
  placeKey,
  readSavedPlaces,
  samePlace,
  SAVED_PLACES_MAX,
  SAVED_PLACES_STORAGE_KEY,
  standsFor,
  takeOverInto,
  writeSavedPlaces,
} from '~/utils/saved-places'

/** What `save` came to: kept, already in the list, or refused because the list is full (nothing is ever dropped to make room) */
export type SaveResult = 'saved' | 'exists' | 'full'

/**
 * What `remove` took out of the list, as much as puts it back exactly (GH-4793): the entry, the place it had, and whether the reader had made it
 * the default (the first entry is the default without being chosen, and is again where it is put back first).
 */
export interface RemovedPlace {
  entry: SavedPlace
  index: number
  wasDefault: boolean
}

/** What `restore` came to: put back, the list is full (nothing is dropped to make room), or the entry is in the list again already */
export type RestoreResult = 'restored' | 'full' | 'exists'

/**
 * The reader's saved places (GH-4618): at most `SAVED_PLACES_MAX` towns and stations, in the reader's order, one of them
 * the default ("Ask the weather" starts from it; none chosen, the first is). Shared by every control of the page that
 * asks for it, and kept in the browser (`wd-places`) where the browser lets it; where it does not, the list is the
 * visit's. What another tab changes reaches this one (the `storage` event).
 *
 * The list is read anew when a component starts to use it and before every change (GH-5330): a tab on a page that does not use it hears nothing
 * of what another tab does, and must not write its older list over that. Where the browser has refused a write, the visit's list is the one that stands.
 *
 * The first read takes over the place `wd-place` kept before the list was (`readSavedPlaces`).
 */
export function useSavedPlaces() {
  /** Whether the browser kept the list the last time it was written: false in a window that does not let a page store anything, where the list is the visit's */
  const kept = useState('saved-places-kept', () => true)
  function onWrite(written: boolean) {
    kept.value = written
  }
  const list = useState<SavedPlaceList>('saved-places', () => import.meta.client
    ? readSavedPlaces(true, onWrite)
    : { places: [], defaultId: null })

  /** Takes what the browser holds now as the list, where it keeps it (`kept`) and can be asked; the list as it is where its JSON is the same */
  function refresh() {
    const held = kept.value ? heldSavedPlaces() : null
    if (held && JSON.stringify(held) !== JSON.stringify(list.value))
      list.value = held
  }

  const places = computed(() => list.value.places)
  const full = computed(() => list.value.places.length >= SAVED_PLACES_MAX)
  /** The default entry: the one the reader chose, else the first; none where the list is empty */
  const defaultPlace = computed<SavedPlace | null>(() => list.value.places.find(entry => entry.id === list.value.defaultId) ?? list.value.places[0] ?? null)

  /** Takes `next` as the list and keeps it where the browser lets it */
  function commit(next: SavedPlaceList) {
    list.value = next
    kept.value = writeSavedPlaces(next)
  }

  /**
   * The entry that keeps the place `draft` is (`standsFor`: the same place, the town whose nearest station it is, the same site under another network's number), if
   * the list has it: the entry that is the place itself before one that only stands for it, so that a press on the control takes out the one that is shown
   */
  function find(draft: SavedPlaceDraft): SavedPlace | undefined {
    return list.value.places.find(entry => samePlace(entry, draft)) ?? list.value.places.find(entry => standsFor(entry, draft))
  }

  /** Adds a place at the end of the list: not where it is in the list already, and not beyond `SAVED_PLACES_MAX`; with the entry it made */
  function add(draft: SavedPlaceDraft): { result: SaveResult, entry?: SavedPlace } {
    refresh()
    if (find(draft))
      return { result: 'exists' }
    if (full.value)
      return { result: 'full' }
    const name = cleanName(draft.name)
    if (!name)
      return { result: 'exists' }
    const entry: SavedPlace = { ...draft, name, origin: cleanName(draft.origin ?? draft.name), id: newPlaceId() }
    commit({ ...list.value, places: [...list.value.places, entry] })
    return { result: 'saved', entry }
  }

  /** Adds a place at the end of the list: not where it is in the list already, and not beyond `SAVED_PLACES_MAX` */
  function save(draft: SavedPlaceDraft): SaveResult {
    return add(draft).result
  }

  /** Gives an entry another name; false where the name is empty or there is no such entry (the old name stays) */
  function rename(id: string, name: string): boolean {
    refresh()
    const clean = cleanName(name)
    if (!clean || !list.value.places.some(entry => entry.id === id))
      return false
    commit({ ...list.value, places: list.value.places.map(entry => entry.id === id ? { ...entry, name: clean } : entry) })
    return true
  }

  /** Takes an entry out; where it was the default, the first is the default again. What was taken out, to be put back by `restore`; null where there is no such entry */
  function remove(id: string): RemovedPlace | null {
    refresh()
    const index = list.value.places.findIndex(entry => entry.id === id)
    const entry = list.value.places[index]
    if (!entry)
      return null
    const wasDefault = list.value.defaultId === id
    commit({ places: list.value.places.filter(one => one.id !== id), defaultId: wasDefault ? null : list.value.defaultId })
    return { entry, index, wasDefault }
  }

  /**
   * Puts back what `remove` took out (GH-4793): at the place it had (at the end where the list is shorter now), and the default again where it was the
   * reader's choice and the list has no other choice since. What changed in the list meanwhile stays: only this entry moves, so an undo that comes late
   * never undoes another edit. A full list takes nothing (no entry is dropped to make room).
   */
  function restore(removed: RemovedPlace): RestoreResult {
    refresh()
    // by the entry or by the place: another tab may have saved it again meanwhile, under an id of its own
    if (list.value.places.some(entry => entry.id === removed.entry.id || placeKey(entry) === placeKey(removed.entry)))
      return 'exists'
    if (full.value)
      return 'full'
    const places = [...list.value.places]
    places.splice(Math.min(removed.index, places.length), 0, removed.entry)
    commit({ places, defaultId: removed.wasDefault && list.value.defaultId === null ? removed.entry.id : list.value.defaultId })
    return 'restored'
  }

  /** Moves an entry one place up (`-1`) or down (`1`); an entry at the end of the list stays */
  function move(id: string, step: -1 | 1) {
    refresh()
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
    refresh()
    if (!list.value.places.some(entry => entry.id === id) || list.value.defaultId === id)
      return
    commit({ ...list.value, defaultId: id })
  }

  /** Takes a `wd-place` that an older tab left over into the list, where the list has room (before the position's station is written over it) */
  function takeOverLeftover() {
    refresh()
    list.value = takeOverInto(list.value, onWrite)
  }

  /** Another tab changed the list: this one follows what the browser keeps (a `wd-place` that appears meanwhile is not taken over before the next page starts) */
  function onStorage(event: StorageEvent) {
    if (event.key !== null && event.key !== SAVED_PLACES_STORAGE_KEY)
      return
    list.value = readSavedPlaces(false)
    // what the browser holds is the list now, also where it had refused a write of this tab's before
    kept.value = true
  }
  // a component that starts to use the list reads it anew. Not while the page is taken over from the server's: the first render has to be the server's,
  // so a component that is part of it reads once it is mounted
  if (import.meta.client) {
    if (!useNuxtApp().isHydrating)
      refresh()
    else if (getCurrentInstance())
      onMounted(refresh)
  }
  if (import.meta.client && getCurrentScope()) {
    window.addEventListener('storage', onStorage)
    onScopeDispose(() => window.removeEventListener('storage', onStorage))
  }

  return { places, full, kept, defaultPlace, defaultId: computed(() => defaultPlace.value?.id ?? null), find, add, save, rename, remove, restore, move, setDefault, takeOverLeftover }
}
