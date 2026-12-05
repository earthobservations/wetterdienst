import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { clearNuxtState } from '#app'
import { DEFAULT_PLACE, draftOfPlace, PLACE_STORAGE_KEY, placeOfEntry } from '~/composables/usePlace'
import { SAVED_PLACES_MAX, SAVED_PLACES_STORAGE_KEY } from '~/utils/saved-places'

// The saved places of the reader (GH-4618): the list every picker and "Ask the weather" share, its cap of ten, the
// take-over of `wd-place`, the editing of it (rename, remove, reorder, the default), and a storage that fails.

const hamburg = { kind: 'station', name: 'Hamburg-Fuhlsbüttel', region: 'Hamburg', latitude: 53.63, longitude: 10, station: { provider: 'dwd', network: 'observation', id: '01975' } } as const
const toelz = { kind: 'town', name: 'Bad Tölz', region: 'Bayern, Germany', latitude: 47.761, longitude: 11.5596 } as const
const town = (index: number) => ({ kind: 'town' as const, name: `Town ${index}`, region: null, latitude: 40 + index, longitude: 10 })

function fresh() {
  clearNuxtState('saved-places')
  clearNuxtState('place')
  return useSavedPlaces()
}
const kept = () => JSON.parse(localStorage.getItem(SAVED_PLACES_STORAGE_KEY) ?? 'null')

beforeEach(() => {
  clearNuxtState('saved-places')
  clearNuxtState('place')
})
afterEach(() => {
  vi.unstubAllGlobals()
})

describe('the first read', () => {
  it('takes the place `wd-place` kept over as the first entry, and removes it, so that the browser keeps one list', () => {
    localStorage.setItem(PLACE_STORAGE_KEY, JSON.stringify({ id: '01975', name: 'Hamburg-Fuhlsbüttel', latitude: 53.63, longitude: 10, region: 'Hamburg' }))
    const saved = fresh()
    expect(saved.places.value.map(place => place.name)).toEqual(['Hamburg-Fuhlsbüttel'])
    expect(saved.defaultPlace.value?.name).toBe('Hamburg-Fuhlsbüttel')
    expect(localStorage.getItem(PLACE_STORAGE_KEY)).toBeNull()
    expect(kept().places).toHaveLength(1)
  })

  it('leaves the station of the reader\'s own position in `wd-place`, and out of the list', () => {
    localStorage.setItem(PLACE_STORAGE_KEY, JSON.stringify({ id: '01975', name: 'Hamburg-Fuhlsbüttel', latitude: 53.63, longitude: 10, region: 'Hamburg', fromPosition: true }))
    const saved = fresh()
    expect(saved.places.value).toEqual([])
    expect(localStorage.getItem(PLACE_STORAGE_KEY)).not.toBeNull()
    // the page still starts at that station
    expect(usePlace().place.value.id).toBe('01975')
  })

  it('starts the questions at the default entry, the first where the reader chose none, and at Kiel where there is none', () => {
    expect(usePlace().place.value).toEqual(DEFAULT_PLACE)
    clearNuxtState('place')
    const saved = fresh()
    saved.save(hamburg)
    saved.save({ ...hamburg, name: 'Potsdam', station: { ...hamburg.station, id: '03987' } })
    clearNuxtState('place')
    expect(usePlace().place.value).toMatchObject({ id: '01975', name: 'Hamburg-Fuhlsbüttel' })
    saved.setDefault(saved.places.value[1]!.id)
    clearNuxtState('place')
    expect(usePlace().place.value).toMatchObject({ id: '03987', name: 'Potsdam' })
  })

  it('does not write the list for a place that a link or a search chose: the place is the visit\'s', () => {
    const { setPlace } = usePlace()
    setPlace({ id: '00433', name: 'Berlin-Tempelhof', latitude: 52.47, longitude: 13.4, region: 'Berlin' })
    expect(localStorage.getItem(PLACE_STORAGE_KEY)).toBeNull()
    expect(localStorage.getItem(SAVED_PLACES_STORAGE_KEY)).toBeNull()
  })

  it('keeps the position\'s station in `wd-place` with remember, and takes it out where the reader chooses another place: the position stays', () => {
    localStorage.setItem('wd-location', JSON.stringify({ latitude: 53.6, longitude: 10.05 }))
    const { setPlace } = usePlace()
    const here = { id: '01975', name: 'Hamburg-Fuhlsbüttel', latitude: 53.63, longitude: 10, region: 'Hamburg', fromPosition: true }
    setPlace(here)
    expect(JSON.parse(localStorage.getItem(PLACE_STORAGE_KEY)!)).toMatchObject({ id: '01975', fromPosition: true })
    // for the visit only: nothing is kept
    setPlace(here, false)
    expect(JSON.parse(localStorage.getItem(PLACE_STORAGE_KEY)!)).toMatchObject({ id: '01975' })
    setPlace({ id: '00433', name: 'Berlin-Tempelhof', latitude: 52.47, longitude: 13.4, region: 'Berlin' })
    expect(localStorage.getItem(PLACE_STORAGE_KEY)).toBeNull()
    expect(localStorage.getItem('wd-location')).not.toBeNull()
    // another place with nothing of the position's kept writes nothing at all
    expect(localStorage.getItem(SAVED_PLACES_STORAGE_KEY)).toBeNull()
  })

  it('starts the next visit at the default of the list where the reader chose a place after the position: `wd-location` stays', () => {
    localStorage.setItem('wd-location', JSON.stringify({ latitude: 53.6, longitude: 10.05 }))
    const list = fresh()
    list.save({ kind: 'station', name: 'Potsdam', region: null, latitude: 52.38, longitude: 13.06, station: { provider: 'dwd', network: 'observation', id: '03987' } })
    const { setPlace } = usePlace()
    setPlace({ id: '01975', name: 'Hamburg-Fuhlsbüttel', latitude: 53.63, longitude: 10, region: 'Hamburg', fromPosition: true })
    setPlace({ id: '03987', name: 'Potsdam', latitude: 52.38, longitude: 13.06, region: null })
    list.setDefault(list.places.value[0]!.id)
    // the next visit
    clearNuxtState('place')
    expect(usePlace().place.value).toMatchObject({ id: '03987', name: 'Potsdam' })
    expect(usePlace().place.value.fromPosition).toBeUndefined()
    expect(localStorage.getItem('wd-location')).not.toBeNull()
  })

  it('takes a leftover `wd-place` into the list before the position\'s station is written over it, where the list has room', () => {
    const saved = fresh()
    localStorage.setItem(PLACE_STORAGE_KEY, JSON.stringify({ id: '00183', name: 'Arkona', latitude: 54.68, longitude: 13.43, region: null }))
    usePlace().setPlace({ id: '01975', name: 'Hamburg-Fuhlsbüttel', latitude: 53.63, longitude: 10, region: 'Hamburg', fromPosition: true })
    expect(saved.places.value.map(place => place.name)).toEqual(['Arkona'])
    expect(kept().places.map((place: { name: string }) => place.name)).toEqual(['Arkona'])
    expect(JSON.parse(localStorage.getItem(PLACE_STORAGE_KEY)!)).toMatchObject({ id: '01975', fromPosition: true })
  })

  it('replaces a leftover that has no room in the list with the position\'s station: no entry is dropped, and the policy says so', () => {
    const saved = fresh()
    for (let index = 0; index < SAVED_PLACES_MAX; index++)
      saved.save(town(index))
    localStorage.setItem(PLACE_STORAGE_KEY, JSON.stringify({ id: '00183', name: 'Arkona', latitude: 54.68, longitude: 13.43, region: null }))
    usePlace().setPlace({ id: '01975', name: 'Hamburg-Fuhlsbüttel', latitude: 53.63, longitude: 10, region: 'Hamburg', fromPosition: true })
    expect(saved.places.value).toHaveLength(SAVED_PLACES_MAX)
    expect(JSON.parse(localStorage.getItem(PLACE_STORAGE_KEY)!)).toMatchObject({ id: '01975', fromPosition: true })
  })

  it('never takes a leftover `wd-place` that is no position\'s for the place: the list\'s default is, and a full list leaves the leftover alone', () => {
    const saved = fresh()
    saved.save(hamburg)
    for (let index = 1; index < SAVED_PLACES_MAX; index++)
      saved.save(town(index))
    localStorage.setItem(PLACE_STORAGE_KEY, JSON.stringify({ id: '00183', name: 'Arkona', latitude: 54.68, longitude: 13.43, region: null }))
    clearNuxtState('saved-places')
    clearNuxtState('place')
    const again = useSavedPlaces()
    expect(again.places.value).toHaveLength(SAVED_PLACES_MAX)
    // it is still there for the next page that starts, and is no place
    expect(localStorage.getItem(PLACE_STORAGE_KEY)).not.toBeNull()
    expect(usePlace().place.value).toMatchObject({ id: '01975', name: 'Hamburg-Fuhlsbüttel' })
  })
})

describe('saving', () => {
  it('adds a place at the end and keeps it in the browser', () => {
    const saved = fresh()
    expect(saved.save(hamburg)).toBe('saved')
    expect(saved.save(toelz)).toBe('saved')
    expect(saved.places.value.map(place => place.name)).toEqual(['Hamburg-Fuhlsbüttel', 'Bad Tölz'])
    expect(kept().places.map((place: { name: string }) => place.name)).toEqual(['Hamburg-Fuhlsbüttel', 'Bad Tölz'])
  })

  it('does not add a place twice', () => {
    const saved = fresh()
    saved.save(hamburg)
    expect(saved.save(hamburg)).toBe('exists')
    expect(saved.save({ ...hamburg, name: 'renamed elsewhere' })).toBe('exists')
    expect(saved.places.value).toHaveLength(1)
  })

  it('holds ten at most: the eleventh is refused and told, and no entry goes', () => {
    const saved = fresh()
    for (let index = 0; index < SAVED_PLACES_MAX; index++)
      expect(saved.save(town(index))).toBe('saved')
    const before = saved.places.value.map(place => place.id)
    expect(saved.full.value).toBe(true)
    expect(saved.save(town(99))).toBe('full')
    expect(saved.places.value.map(place => place.id)).toEqual(before)
    expect(kept().places).toHaveLength(SAVED_PLACES_MAX)
    // a place the list has is told as that, not as a full list
    expect(saved.save(town(3))).toBe('exists')
    // room made by a removal is room
    saved.remove(before[0]!)
    expect(saved.full.value).toBe(false)
    expect(saved.save(town(99))).toBe('saved')
  })
})

describe('editing', () => {
  it('renames an entry, to a clean name, and not to none', () => {
    const saved = fresh()
    saved.save(hamburg)
    const id = saved.places.value[0]!.id
    expect(saved.rename(id, '  Home \n town ')).toBe(true)
    expect(saved.places.value[0]!.name).toBe('Home town')
    expect(kept().places[0].name).toBe('Home town')
    expect(saved.rename(id, '   ')).toBe(false)
    expect(saved.rename('nobody', 'x')).toBe(false)
    expect(saved.places.value[0]!.name).toBe('Home town')
    // the renamed one is still the same station: saving it again says so
    expect(saved.save(hamburg)).toBe('exists')
  })

  it('removes an entry, and the first is the default again where the default was removed', () => {
    const saved = fresh()
    saved.save(hamburg)
    saved.save(toelz)
    saved.save(town(1))
    const [first, second, third] = saved.places.value
    saved.setDefault(third!.id)
    expect(saved.defaultPlace.value?.id).toBe(third!.id)
    saved.remove(third!.id)
    expect(saved.places.value.map(place => place.id)).toEqual([first!.id, second!.id])
    expect(saved.defaultPlace.value?.id).toBe(first!.id)
    saved.remove('nobody')
    expect(saved.places.value).toHaveLength(2)
  })

  it('moves an entry up and down, and leaves the ends where they are', () => {
    const saved = fresh()
    saved.save(hamburg)
    saved.save(toelz)
    saved.save(town(1))
    const names = () => saved.places.value.map(place => place.name)
    saved.move(saved.places.value[2]!.id, -1)
    expect(names()).toEqual(['Hamburg-Fuhlsbüttel', 'Town 1', 'Bad Tölz'])
    saved.move(saved.places.value[0]!.id, -1)
    saved.move(saved.places.value[2]!.id, 1)
    expect(names()).toEqual(['Hamburg-Fuhlsbüttel', 'Town 1', 'Bad Tölz'])
    saved.move(saved.places.value[0]!.id, 1)
    expect(names()).toEqual(['Town 1', 'Hamburg-Fuhlsbüttel', 'Bad Tölz'])
    expect(kept().places.map((place: { name: string }) => place.name)).toEqual(names())
  })

  it('chooses the default, which is kept with the list', () => {
    const saved = fresh()
    saved.save(hamburg)
    saved.save(toelz)
    expect(saved.defaultPlace.value?.name).toBe('Hamburg-Fuhlsbüttel')
    saved.setDefault(saved.places.value[1]!.id)
    expect(saved.defaultPlace.value?.name).toBe('Bad Tölz')
    expect(kept().default).toBe(saved.places.value[1]!.id)
    saved.setDefault('nobody')
    expect(saved.defaultPlace.value?.name).toBe('Bad Tölz')
  })
})

describe('a storage that fails', () => {
  it('is no failure: a list that cannot be kept is the visit\'s, and a read that fails is an empty list', () => {
    const refuse = () => {
      throw new Error('blocked')
    }
    vi.stubGlobal('localStorage', { getItem: refuse, setItem: refuse, removeItem: refuse })
    const saved = fresh()
    expect(saved.places.value).toEqual([])
    expect(saved.save(hamburg)).toBe('saved')
    expect(saved.save(toelz)).toBe('saved')
    saved.move(saved.places.value[1]!.id, -1)
    saved.rename(saved.places.value[0]!.id, 'Home')
    expect(saved.places.value.map(place => place.name)).toEqual(['Home', 'Hamburg-Fuhlsbüttel'])
    expect(() => usePlace().setPlace(DEFAULT_PLACE)).not.toThrow()
  })

  it('follows what another tab keeps (the storage event)', async () => {
    const saved = fresh()
    saved.save(hamburg)
    localStorage.setItem(SAVED_PLACES_STORAGE_KEY, JSON.stringify({ default: null, places: [{ id: 'other', ...toelz }] }))
    // a listener exists only inside a component's scope: the composable of the page is under test here through one
    const { mountSuspended } = await import('@nuxt/test-utils/runtime')
    const { defineComponent, h } = await import('vue')
    let inside!: ReturnType<typeof useSavedPlaces>
    const wrapper = await mountSuspended(defineComponent({ setup: () => {
      inside = useSavedPlaces()
      return () => h('div')
    } }))
    window.dispatchEvent(new StorageEvent('storage', { key: SAVED_PLACES_STORAGE_KEY }))
    expect(inside.places.value.map(place => place.name)).toEqual(['Bad Tölz'])
    wrapper.unmount()
  })
})

describe('a place as an entry and back', () => {
  it('turns a station of DWD\'s observations into an entry, and back into the place of the questions, with no request', () => {
    const draft = draftOfPlace({ id: '01975', name: 'Hamburg-Fuhlsbüttel', latitude: 53.63, longitude: 10, region: 'Hamburg' })!
    expect(draft).toMatchObject({ kind: 'station', station: { provider: 'dwd', network: 'observation', id: '01975' } })
    expect(placeOfEntry({ id: 'x', ...draft })).toEqual({ id: '01975', name: 'Hamburg-Fuhlsbüttel', latitude: 53.63, longitude: 10, region: 'Hamburg' })
  })

  it('turns a town with its station into an entry and back; a town with none, and a station of another network, need a look-up', () => {
    const near = { id: '00125', name: 'Andechs-Rothenfeld', latitude: 47.9794, longitude: 11.1888, distanceKm: 37 }
    const draft = draftOfPlace({ id: '00125', name: 'Bad Tölz', region: 'Bayern', latitude: 47.761, longitude: 11.5596, town: { station: near } })!
    expect(draft).toMatchObject({ kind: 'town', nearest: near })
    expect(placeOfEntry({ id: 'x', ...draft })).toMatchObject({ id: '00125', name: 'Bad Tölz', town: { station: near } })
    expect(placeOfEntry({ id: 'y', ...toelz })).toBeNull()
    expect(placeOfEntry({ id: 'z', ...hamburg, station: { provider: 'dwd', network: 'mosmix', id: '10147' } })).toBeNull()
  })

  it('is no entry for the station of the reader\'s own position', () => {
    expect(draftOfPlace({ id: '01975', name: 'Hamburg', latitude: 53.6, longitude: 10, region: null, fromPosition: true })).toBeNull()
  })
})
