import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  cleanName,
  draftOfStation,
  draftOfTown,
  isStationOf,
  OLD_PLACE_STORAGE_KEY,
  placeKey,
  readSavedPlaces,
  samePlace,
  SAVED_PLACE_NAME_MAX,
  SAVED_PLACES_MAX,
  SAVED_PLACES_STORAGE_KEY,
  STAND_IN_KM,
  standsFor,
  writeSavedPlaces,
} from '../../app/utils/saved-places'

// The list of saved places in the browser (GH-4618): what is read from `wd-places`, the take-over of the place `wd-place`
// kept before the list was, and a storage that cannot be read or written, which never breaks anything.

afterEach(() => {
  vi.unstubAllGlobals()
})

const hamburg = { id: 'a', kind: 'station', name: 'Hamburg-Fuhlsbüttel', region: 'Hamburg', latitude: 53.63, longitude: 10, station: { provider: 'dwd', network: 'observation', id: '01975' } }
const toelz = { id: 'b', kind: 'town', name: 'Bad Tölz', region: 'Bayern, Germany', latitude: 47.761, longitude: 11.5596 }

function keep(list: unknown) {
  localStorage.setItem(SAVED_PLACES_STORAGE_KEY, JSON.stringify(list))
}
function entry(index: number) {
  return { id: `e${index}`, kind: 'town', name: `Town ${index}`, region: null, latitude: 50 + index, longitude: 10 }
}

describe('reading the list', () => {
  it('is empty where the browser keeps none', () => {
    expect(readSavedPlaces()).toEqual({ places: [], defaultId: null })
  })

  it('reads what was kept, in the order it was kept in, with its default', () => {
    keep({ v: 1, default: 'b', places: [hamburg, toelz] })
    // an entry kept without its own name has its name as it stands
    expect(readSavedPlaces()).toEqual({ places: [{ ...hamburg, origin: hamburg.name }, { ...toelz, origin: toelz.name }], defaultId: 'b' })
  })

  it('leaves out an entry that is none (a missing field, a position that is no number, a station with no network) and a default that is not in the list', () => {
    keep({
      default: 'gone',
      places: [
        hamburg,
        { ...toelz, id: 'x', latitude: '47' },
        { ...toelz, id: 'y', name: '   ' },
        { id: 'z', kind: 'station', name: 'No network', region: null, latitude: 1, longitude: 2 },
        { id: 'w', kind: 'planet', name: 'Mars', region: null, latitude: 1, longitude: 2 },
        'text',
        null,
      ],
    })
    expect(readSavedPlaces()).toEqual({ places: [{ ...hamburg, origin: hamburg.name }], defaultId: null })
  })

  it('keeps the own name of a renamed entry with it, and cleans it as a name', () => {
    keep({ places: [{ ...toelz, name: 'The mountains', origin: '  Bad\nTölz ' }] })
    expect(readSavedPlaces().places[0]).toMatchObject({ name: 'The mountains', origin: 'Bad Tölz' })
  })

  it('keeps at most ten entries, and an id only once', () => {
    keep({ places: [...Array.from({ length: 14 }, (_, index) => entry(index)), entry(0)] })
    const { places } = readSavedPlaces()
    expect(places).toHaveLength(SAVED_PLACES_MAX)
    expect(new Set(places.map(place => place.id)).size).toBe(SAVED_PLACES_MAX)
  })

  it('is empty where the storage holds something that is no list', () => {
    for (const raw of ['not json', '[]', '{"places":"x"}', 'null', '7']) {
      localStorage.setItem(SAVED_PLACES_STORAGE_KEY, raw)
      expect(readSavedPlaces(), raw).toEqual({ places: [], defaultId: null })
    }
  })

  it('cuts a name that is too long and drops its line breaks', () => {
    keep({ places: [{ ...toelz, name: `A\nB${'x'.repeat(200)}` }] })
    const [first] = readSavedPlaces().places
    expect(first!.name.length).toBeLessThanOrEqual(SAVED_PLACE_NAME_MAX)
    expect(first!.name.startsWith('A Bxxx')).toBe(true)
    expect(cleanName('  a \t b  ')).toBe('a b')
  })

  it('is no failure where the storage cannot be read, and is written to nothing where it cannot be written', () => {
    const refuse = () => {
      throw new Error('blocked')
    }
    vi.stubGlobal('localStorage', { getItem: refuse, setItem: refuse, removeItem: refuse })
    expect(readSavedPlaces()).toEqual({ places: [], defaultId: null })
    expect(writeSavedPlaces({ places: [], defaultId: null })).toBe(false)
  })
})

describe('the take-over of the place `wd-place` kept before the list', () => {
  const station = { id: '01975', name: 'Hamburg-Fuhlsbüttel', latitude: 53.63, longitude: 10, region: 'Hamburg' }
  const town = { id: '00125', name: 'Bad Tölz', region: 'Bayern, Germany', latitude: 47.761, longitude: 11.5596, town: { station: { id: '00125', name: 'Andechs-Rothenfeld', latitude: 47.9794, longitude: 11.1888, distanceKm: 37.2 } } }

  it('makes a station the first entry of the list, and removes `wd-place`', () => {
    localStorage.setItem(OLD_PLACE_STORAGE_KEY, JSON.stringify(station))
    const { places } = readSavedPlaces()
    expect(places).toHaveLength(1)
    expect(places[0]).toMatchObject({ kind: 'station', name: 'Hamburg-Fuhlsbüttel', region: 'Hamburg', station: { provider: 'dwd', network: 'observation', id: '01975' } })
    expect(localStorage.getItem(OLD_PLACE_STORAGE_KEY)).toBeNull()
    // what the browser keeps now is the list, with the entry in it
    expect(JSON.parse(localStorage.getItem(SAVED_PLACES_STORAGE_KEY)!).places).toHaveLength(1)
  })

  it('makes a town an entry with the station nearest to it', () => {
    localStorage.setItem(OLD_PLACE_STORAGE_KEY, JSON.stringify(town))
    const [first] = readSavedPlaces().places
    expect(first).toMatchObject({ kind: 'town', name: 'Bad Tölz', nearest: { id: '00125', distanceKm: 37.2 } })
    expect(first!.station).toBeUndefined()
    expect(localStorage.getItem(OLD_PLACE_STORAGE_KEY)).toBeNull()
  })

  it('puts it at the end of a list the browser has (it never changes the order or the default), and does it once: the second read finds nothing to take over', () => {
    keep({ default: 'b', places: [toelz] })
    localStorage.setItem(OLD_PLACE_STORAGE_KEY, JSON.stringify(station))
    expect(readSavedPlaces().places.map(place => place.name)).toEqual(['Bad Tölz', 'Hamburg-Fuhlsbüttel'])
    expect(readSavedPlaces().places.map(place => place.name)).toEqual(['Bad Tölz', 'Hamburg-Fuhlsbüttel'])
    expect(readSavedPlaces().defaultId).toBe('b')
  })

  it('takes nothing over in a read that follows another tab (a leftover of an older tab is looked at when a page starts)', () => {
    keep({ places: [toelz] })
    localStorage.setItem(OLD_PLACE_STORAGE_KEY, JSON.stringify(station))
    expect(readSavedPlaces(false).places.map(place => place.name)).toEqual(['Bad Tölz'])
    expect(localStorage.getItem(OLD_PLACE_STORAGE_KEY)).not.toBeNull()
  })

  it('does not add it twice where the list has it already, and removes `wd-place`', () => {
    keep({ places: [hamburg] })
    localStorage.setItem(OLD_PLACE_STORAGE_KEY, JSON.stringify(station))
    expect(readSavedPlaces().places).toEqual([{ ...hamburg, origin: hamburg.name }])
    expect(localStorage.getItem(OLD_PLACE_STORAGE_KEY)).toBeNull()
  })

  it('leaves the station of the reader\'s own position where it is: the position is no entry', () => {
    const raw = JSON.stringify({ ...station, fromPosition: true })
    localStorage.setItem(OLD_PLACE_STORAGE_KEY, raw)
    expect(readSavedPlaces().places).toEqual([])
    expect(localStorage.getItem(OLD_PLACE_STORAGE_KEY)).toBe(raw)
  })

  it('leaves what is no place alone', () => {
    localStorage.setItem(OLD_PLACE_STORAGE_KEY, '{"id":1}')
    expect(readSavedPlaces().places).toEqual([])
    expect(localStorage.getItem(OLD_PLACE_STORAGE_KEY)).toBe('{"id":1}')
  })

  it('drops no entry to make room: with a full list `wd-place` stays', () => {
    keep({ places: Array.from({ length: SAVED_PLACES_MAX }, (_, index) => entry(index)) })
    localStorage.setItem(OLD_PLACE_STORAGE_KEY, JSON.stringify(station))
    expect(readSavedPlaces().places.map(place => place.id)).toEqual(Array.from({ length: SAVED_PLACES_MAX }, (_, index) => `e${index}`))
    expect(localStorage.getItem(OLD_PLACE_STORAGE_KEY)).not.toBeNull()
  })

  it('keeps `wd-place` where the list cannot be written, and still holds the entry for the visit', () => {
    localStorage.setItem(OLD_PLACE_STORAGE_KEY, JSON.stringify(station))
    const real = localStorage
    vi.stubGlobal('localStorage', {
      getItem: (key: string) => real.getItem(key),
      removeItem: (key: string) => real.removeItem(key),
      setItem: () => {
        throw new Error('full')
      },
    })
    expect(readSavedPlaces().places).toHaveLength(1)
    expect(real.getItem(OLD_PLACE_STORAGE_KEY)).not.toBeNull()
  })
})

describe('which place is which', () => {
  it('knows a station by its network and id, and a town by its name and position to about 100 m', () => {
    expect(placeKey(hamburg as never)).toBe('station:dwd/observation/01975')
    expect(placeKey({ ...toelz, latitude: 47.7611 } as never)).toBe(placeKey(toelz as never))
    expect(placeKey({ ...toelz, latitude: 47.78 } as never)).not.toBe(placeKey(toelz as never))
  })

  it('takes a town that has the name and position of a station for that station, so that it is not saved twice', () => {
    const asTown = { kind: 'town', name: 'hamburg-fuhlsbüttel', region: null, latitude: 53.63, longitude: 10 }
    expect(samePlace(hamburg as never, asTown as never)).toBe(true)
    expect(samePlace(hamburg as never, { ...asTown, longitude: 10.1 } as never)).toBe(false)
    expect(samePlace(hamburg as never, { ...asTown, name: 'Elsewhere' } as never)).toBe(false)
    // a rename changes the label and not the place: the own name is what is compared
    const renamed = { ...toelz, name: 'The mountains', origin: 'Bad Tölz' }
    expect(samePlace(renamed as never, toelz as never)).toBe(true)
    expect(placeKey(renamed as never)).toBe(placeKey(toelz as never))
  })

  it('tells a station of this network from any other entry', () => {
    const network = { provider: 'dwd', network: 'observation' }
    expect(isStationOf(hamburg as never, network)).toBe(true)
    expect(isStationOf(hamburg as never, { provider: 'dwd', network: 'mosmix' })).toBe(false)
    expect(isStationOf(toelz as never, network)).toBe(false)
    expect(isStationOf(hamburg as never, undefined)).toBe(false)
  })
})

describe('what a station that is shown stands for (GH-4793)', () => {
  const entry = { kind: 'station' as const, name: 'Hamburg-Fuhlsbüttel', region: 'Hamburg', latitude: 53.6332, longitude: 9.9881, station: { provider: 'dwd', network: 'observation', id: '01975' } }
  const shown = (latitude: number, longitude: number, network = 'mosmix', id = '10147') => ({ kind: 'station' as const, name: 'X', region: null, latitude, longitude, station: { provider: 'dwd', network, id } })

  it('is true for the entry itself, whatever it was renamed to', () => {
    expect(standsFor({ ...entry, name: 'Home', origin: 'Hamburg-Fuhlsbüttel' }, entry)).toBe(true)
  })

  it('is true for a station of another network within the stand-in distance, and false just beyond it', () => {
    // 1 km of latitude is 0.00899 degrees
    expect(STAND_IN_KM).toBe(1)
    expect(standsFor(entry, shown(53.6332 + 0.0085, 9.9881))).toBe(true)
    expect(standsFor(entry, shown(53.6332 + 0.0095, 9.9881))).toBe(false)
  })

  it('is true for the nearest station a saved town knows, wherever the town is, and not for another station of the same network', () => {
    const town = { kind: 'town' as const, name: 'Hamburg', region: null, latitude: 53.55, longitude: 9.99, nearest: { id: '01975', name: 'Hamburg-Fuhlsbüttel', latitude: 53.6332, longitude: 9.9881, distanceKm: 9 } }
    expect(standsFor(town, shown(53.6332, 9.9881, 'observation', '01975'))).toBe(true)
    expect(standsFor(town, shown(53.1, 10.5, 'observation', '01976'))).toBe(false)
  })

  it('is false for another station of the same network, however near: two stations are two places', () => {
    expect(standsFor(entry, shown(53.6333, 9.9882, 'observation', '01976'))).toBe(false)
  })

  it('is false for a station near the centre of a saved town: a town is its own entry only, or the nearest station it was saved with', () => {
    const town = { kind: 'town' as const, name: 'Hamburg', region: null, latitude: 53.6333, longitude: 9.9882 }
    expect(standsFor(town, shown(53.6333, 9.9883, 'mosmix', '10147'))).toBe(false)
    expect(standsFor(town, shown(53.6333, 9.9883, 'observation', '01975'))).toBe(false)
  })

  it('is false for a town that is shown: it is its own entry only', () => {
    expect(standsFor(entry, { kind: 'town', name: 'Fuhlsbüttel', region: null, latitude: 53.6333, longitude: 9.9882 })).toBe(false)
  })
})

describe('a station or a town as a place that can be saved (GH-4793)', () => {
  it('is a station of the network, with the position a link keeps, the name as its own, and its region', () => {
    expect(draftOfStation({ station_id: '10147', name: 'HAMBURG', region: null, latitude: 53.633212, longitude: 9.988123 }, { provider: 'dwd', network: 'mosmix' })).toEqual({
      kind: 'station',
      name: 'HAMBURG',
      origin: 'HAMBURG',
      region: null,
      latitude: 53.6332,
      longitude: 9.9881,
      station: { provider: 'dwd', network: 'mosmix', id: '10147' },
    })
  })

  it('is named by its number where it has no name, and is none where it has no position', () => {
    expect(draftOfStation({ station_id: '10147', latitude: 1, longitude: 2 }, { provider: 'dwd', network: 'mosmix' })?.name).toBe('10147')
    expect(draftOfStation({ station_id: '10147', name: 'X', latitude: null, longitude: 2 }, { provider: 'dwd', network: 'mosmix' })).toBeNull()
  })

  it('is a town with its own name, and none where it has no name', () => {
    expect(draftOfTown({ name: ' Bad  Tölz ', region: 'Bayern, Germany', latitude: 47.76101, longitude: 11.55963 })).toEqual({ kind: 'town', name: 'Bad Tölz', origin: 'Bad Tölz', region: 'Bayern, Germany', latitude: 47.761, longitude: 11.5596 })
    expect(draftOfTown({ name: '   ', region: null, latitude: 1, longitude: 2 })).toBeNull()
  })
})
