import type { VueWrapper } from '@vue/test-utils'
import { mountSuspended, registerEndpoint } from '@nuxt/test-utils/runtime'
import { flushPromises } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest'
import { defineComponent, h, ref } from 'vue'
import { clearNuxtState } from '#app'
import StationPicker from '~/components/StationPicker.vue'

// The saved places in the station picker (GH-4618): the dropdown every tool has. A saved station of the picker's own
// network is picked as it is; any other entry has its position used for the picker's own nearest station, which is told
// with how far it is, and none is picked where it is farther than 50 km. Nothing is sent for an entry of the list that
// is in hand. The backend is an endpoint, the map a stand-in.

vi.mock('~/components/MapStations.vue', async () => {
  const { defineComponent: define, h: render } = await import('vue')
  return { __esModule: true, default: define({ name: 'MapStationsStub', render: () => render('div', { class: 'leaflet-container' }) }) }
})

const berlin = { station_id: '00433', name: 'Berlin-Tempelhof', region: 'Berlin', latitude: 52.47, longitude: 13.4 }
const potsdam = { station_id: '03987', name: 'Potsdam', region: 'Brandenburg', latitude: 52.38, longitude: 13.06 }
const hamburg = { station_id: '01975', name: 'Hamburg-Fuhlsbüttel', region: 'Hamburg', latitude: 53.63, longitude: 10.0 }
const stations = [berlin, potsdam, hamburg]
const NETWORK = { provider: 'dwd', network: 'observation' }
const locate = { ...NETWORK, parameters: 'daily/climate_summary' }

const requests: URLSearchParams[] = []
/** What the ranked request answers: the stations nearest to the point */
let nearest: unknown[] = [potsdam]
/** The stations asked for by their id */
let byId: Record<string, unknown> = {}
let failing = false
/** An answer that is held back until the test lets it go: a lookup that is on its way */
let hold: Promise<void> | null = null
/** The held request was answered: its answer was given, and is on its way to the picker */
let heldAnswered = false
registerEndpoint('/api/stations', async (event) => {
  const query = new URL(event.path, 'http://localhost').searchParams
  requests.push(query)
  if (hold) {
    await hold
    heldAnswered = true
  }
  if (failing)
    throw createError({ statusCode: 500 })
  const id = query.get('stations')
  if (id)
    return { stations: byId[id] ? [byId[id]] : [] }
  return { stations: nearest }
})

type Props = Record<string, any>

const savedStation = (station: typeof berlin, network = NETWORK) => ({ kind: 'station' as const, name: station.name, region: station.region, latitude: station.latitude, longitude: station.longitude, station: { ...network, id: station.station_id } })
const toelz = { kind: 'town' as const, name: 'Bad Tölz', region: 'Bayern, Germany', latitude: 47.761, longitude: 11.5596 }
const kiel = { kind: 'town' as const, name: 'Kiel', region: 'Schleswig-Holstein', latitude: 54.32, longitude: 10.14 }
/** A town a few kilometres from Potsdam */
const babelsberg = { kind: 'town' as const, name: 'Babelsberg', region: 'Brandenburg', latitude: 52.39, longitude: 13.09 }

beforeEach(() => {
  clearNuxtState('saved-places')
  requests.length = 0
  nearest = [potsdam]
  byId = {}
  failing = false
  hold = null
  heldAnswered = false
})
afterEach(() => {
  vi.unstubAllGlobals()
})

async function mountPage(props: Props = {}, saved: unknown[] = []) {
  const list = useSavedPlaces()
  for (const place of saved)
    list.save(place as never)
  const picked = ref<typeof stations>(props.selected ?? [])
  const places: unknown[] = []
  /** Every pick the picker handed over, in order: an unchanged pick is none */
  const updates: Array<typeof stations> = []
  /** What a page holds that changes: the list of the stations and whether it is on its way */
  const page = ref<{ stations: typeof stations, loading: boolean }>({ stations: props.stations ?? stations, loading: props.loading ?? false })
  const Host = defineComponent({
    setup: () => () => h(StationPicker as any, {
      'tool': 'explorer',
      'multiple': false,
      'network': NETWORK,
      locate,
      ...props,
      'stations': page.value.stations,
      'loading': page.value.loading,
      'selected': picked.value,
      'onUpdate:selected': (value: typeof stations) => {
        updates.push(value)
        picked.value = value
      },
      'onUpdate:place': (place: unknown) => places.push(place),
    }),
  })
  const wrapper = await mountSuspended(Host, { attachTo: document.body })
  onTestFinished(() => wrapper.unmount())
  return { wrapper, picked, places, list, updates, page }
}

const dropdown = (wrapper: VueWrapper) => wrapper.find('[data-testid="saved-places-button"]')
const result = (wrapper: VueWrapper) => wrapper.find('[data-testid="saved-places-result"]').text()
const problem = (wrapper: VueWrapper) => wrapper.find('[data-testid="saved-places-problem"]')
const items = () => [...document.body.querySelectorAll<HTMLElement>('[role="menuitem"]')]

async function choose(wrapper: VueWrapper, name: string) {
  await dropdown(wrapper).trigger('keydown', { key: 'Enter' })
  await vi.waitFor(() => expect(items().length).toBeGreaterThan(0))
  items().find(entry => entry.textContent?.includes(name))!.click()
  // the menu closes as an entry is chosen: the next choice opens it again
  await vi.waitFor(() => expect(items()).toHaveLength(0))
}
async function save(wrapper: VueWrapper, label: string) {
  await dropdown(wrapper).trigger('keydown', { key: 'Enter' })
  await vi.waitFor(() => expect(items().length).toBeGreaterThan(0))
  items().find(entry => entry.textContent?.includes(label))!.click()
}

describe('the dropdown in the picker', () => {
  it('is in the picker of a tool, hidden in print, and shows how many places are saved', async () => {
    const { wrapper } = await mountPage({}, [savedStation(berlin), toelz])
    expect(dropdown(wrapper).text()).toBe('Saved places (2)')
    expect(dropdown(wrapper).element.closest('[data-print="hide"]')).not.toBeNull()
  })
})

describe('a saved station of the picker\'s own network', () => {
  it('is picked as it is, from the list in hand, with nothing asked of the backend', async () => {
    const { wrapper, picked } = await mountPage({}, [savedStation(hamburg)])
    await choose(wrapper, 'Hamburg-Fuhlsbüttel')
    await vi.waitFor(() => expect(picked.value.map(station => station.station_id)).toEqual(['01975']))
    expect(result(wrapper)).toBe('Picked Hamburg-Fuhlsbüttel.')
    expect(requests).toEqual([])
  })

  it('is added to the stations picked where the picker takes several, once', async () => {
    const { wrapper, picked, updates } = await mountPage({ multiple: true, selected: [berlin] }, [savedStation(hamburg), savedStation(berlin)])
    await choose(wrapper, 'Hamburg-Fuhlsbüttel')
    await vi.waitFor(() => expect(picked.value.map(station => station.station_id)).toEqual(['00433', '01975']))
    await choose(wrapper, 'Hamburg-Fuhlsbüttel')
    // the second choice is over (nothing it waits for is asynchronous: the list is in hand), and handed nothing
    await flushPromises()
    expect(updates).toHaveLength(1)
    expect(result(wrapper)).toBe('Picked Hamburg-Fuhlsbüttel.')
    expect(picked.value.map(station => station.station_id)).toEqual(['00433', '01975'])
  })

  it('is asked for by its id where the list is not in yet (the explorer fetches it on opening), and picked as it is', async () => {
    byId = { '01975': hamburg }
    const { wrapper, picked } = await mountPage({ stations: [] }, [savedStation(hamburg)])
    await choose(wrapper, 'Hamburg-Fuhlsbüttel')
    await vi.waitFor(() => expect(picked.value.map(station => station.station_id)).toEqual(['01975']))
    expect(requests).toHaveLength(1)
    expect(Object.fromEntries(requests[0]!)).toEqual({ ...locate, stations: '01975' })
    expect(result(wrapper)).toBe('Picked Hamburg-Fuhlsbüttel.')
  })

  it('has its position used where this dataset has no such station: the nearest of the picker, told with its distance', async () => {
    byId = {}
    nearest = [berlin]
    const near = { ...savedStation(berlin), latitude: 52.48, longitude: 13.41 }
    const { wrapper, picked } = await mountPage({ stations: [] }, [near])
    await choose(wrapper, 'Berlin-Tempelhof')
    await vi.waitFor(() => expect(picked.value.map(station => station.station_id)).toEqual(['00433']))
    expect(requests.map(query => query.get('rank'))).toEqual([null, '1'])
    expect(result(wrapper)).toMatch(/^Nearest station to Berlin-Tempelhof: Berlin-Tempelhof \(00433\), 1\.\d km away\.$/)
  })
})

describe('a town, or a station of another network', () => {
  it('has its position used: the picker\'s own nearest station is picked, and which it is and how far is told', async () => {
    nearest = [potsdam]
    const { wrapper, picked } = await mountPage({}, [babelsberg])
    await choose(wrapper, 'Babelsberg')
    await vi.waitFor(() => expect(picked.value.map(station => station.station_id)).toEqual(['03987']))
    expect(result(wrapper)).toMatch(/^Nearest station to Babelsberg: Potsdam \(03987\), \d+(\.\d)? km away\.$/)
    expect(Object.fromEntries(requests[0]!)).toEqual({ ...locate, latitude: '52.39', longitude: '13.09', rank: '1' })
    expect(problem(wrapper).exists()).toBe(false)
  })

  it('does the same for a station of another network, by its position', async () => {
    nearest = [potsdam]
    const mosmix = savedStation({ ...babelsberg, station_id: 'M0814' } as never, { provider: 'dwd', network: 'mosmix' })
    const { wrapper, picked } = await mountPage({}, [mosmix])
    await choose(wrapper, 'Babelsberg')
    await vi.waitFor(() => expect(picked.value.map(station => station.station_id)).toEqual(['03987']))
    expect(requests.map(query => query.get('stations'))).toEqual([null])
  })

  it('says that no station is near enough, names the nearest and picks none: a far station is never taken silently', async () => {
    nearest = [hamburg]
    const { wrapper, picked } = await mountPage({ selected: [berlin] }, [kiel, toelz])
    await choose(wrapper, 'Bad Tölz')
    await vi.waitFor(() => expect(problem(wrapper).exists()).toBe(true))
    expect(problem(wrapper).text()).toMatch(/^No station is within 50 km of Bad Tölz\. The nearest, Hamburg-Fuhlsbüttel \(01975\), is [\d.,]+ km away, so it is not picked\.$/)
    expect(problem(wrapper).attributes('role')).toBe('alert')
    expect(result(wrapper)).toBe('')
    // the station picked before stays as it was
    expect(picked.value.map(station => station.station_id)).toEqual(['00433'])
  })

  it('says so where the request finds no station at all', async () => {
    nearest = []
    const { wrapper, picked } = await mountPage({}, [babelsberg])
    await choose(wrapper, 'Babelsberg')
    await vi.waitFor(() => expect(problem(wrapper).text()).toBe('No station was found near Babelsberg.'))
    expect(picked.value).toEqual([])
  })

  it('says so where the request fails, and picks none', async () => {
    const { wrapper, picked } = await mountPage({}, [babelsberg])
    failing = true
    await choose(wrapper, 'Babelsberg')
    await vi.waitFor(() => expect(problem(wrapper).text()).toBe('The nearest station could not be looked up. Try again, or use the search.'))
    expect(picked.value).toEqual([])
  })

  it('uses the list in hand where the picker has no ranked request (the stripes)', async () => {
    const { wrapper, picked } = await mountPage({ locate: 'list' }, [babelsberg])
    await choose(wrapper, 'Babelsberg')
    await vi.waitFor(() => expect(picked.value.map(station => station.station_id)).toEqual(['03987']))
    expect(requests).toEqual([])
  })

  it('says to choose the data first where the tool has no request to ask yet', async () => {
    const { wrapper, picked } = await mountPage({ locate: undefined }, [babelsberg])
    await choose(wrapper, 'Babelsberg')
    await vi.waitFor(() => expect(problem(wrapper).text()).toBe('Choose the data first; then a saved place can be used.'))
    expect(picked.value).toEqual([])
    expect(requests).toEqual([])
  })

  it('is handed to the page as a place where the page finds the stations near a place itself (the forecast)', async () => {
    const { wrapper, places } = await mountPage({ places: true }, [toelz])
    await choose(wrapper, 'Bad Tölz')
    await vi.waitFor(() => expect(places).toHaveLength(1))
    expect(places[0]).toMatchObject({ name: 'Bad Tölz', region: 'Bayern, Germany', latitude: 47.761, longitude: 11.5596 })
    // the page does the looking: the picker sent nothing
    expect(requests).toEqual([])
  })

  it('drops the answer of an entry that was left for another', async () => {
    let release!: () => void
    hold = new Promise<void>((resolve) => {
      release = resolve
    })
    const { wrapper, picked } = await mountPage({}, [babelsberg, savedStation(hamburg)])
    await choose(wrapper, 'Babelsberg')
    await choose(wrapper, 'Hamburg-Fuhlsbüttel')
    await vi.waitFor(() => expect(picked.value.map(station => station.station_id)).toEqual(['01975']))
    // the held answer is given and let reach the picker before the test looks: it is the one that must change nothing
    release()
    await vi.waitFor(() => expect(heldAnswered).toBe(true))
    await flushPromises()
    await flushPromises()
    expect(picked.value.map(station => station.station_id)).toEqual(['01975'])
    expect(result(wrapper)).toBe('Picked Hamburg-Fuhlsbüttel.')
    expect(problem(wrapper).exists()).toBe(false)
  })
})

describe('saving what the picker shows', () => {
  it('offers the station picked, as a station of the picker\'s network, and saves it', async () => {
    const { wrapper, list } = await mountPage({ selected: [potsdam] })
    await save(wrapper, 'Save Potsdam')
    await vi.waitFor(() => expect(list.places.value).toHaveLength(1))
    expect(list.places.value[0]).toMatchObject({ kind: 'station', name: 'Potsdam', region: 'Brandenburg', latitude: 52.38, longitude: 13.06, station: { provider: 'dwd', network: 'observation', id: '03987' } })
    expect(result(wrapper)).toBe('')
    expect(wrapper.find('[data-testid="saved-places-status"]').text()).toBe('Saved: Potsdam.')
  })

  it('offers every station picked where the picker takes several', async () => {
    const { wrapper } = await mountPage({ multiple: true, selected: [berlin, potsdam] })
    await dropdown(wrapper).trigger('keydown', { key: 'Enter' })
    await vi.waitFor(() => expect(items().length).toBeGreaterThan(0))
    const labels = items().map(entry => entry.textContent?.trim())
    expect(labels.filter(label => label?.startsWith('Save '))).toEqual(['Save Berlin-Tempelhof', 'Save Potsdam'])
  })

  it('offers the town the page shows, saved as a town', async () => {
    const { wrapper, list } = await mountPage({ places: true, place: { name: 'Bad Tölz', region: 'Bayern, Germany', latitude: 47.76104, longitude: 11.55961 } })
    await save(wrapper, 'Save Bad Tölz')
    await vi.waitFor(() => expect(list.places.value).toHaveLength(1))
    // the position as a link keeps it, to four decimals
    expect(list.places.value[0]).toMatchObject({ kind: 'town', name: 'Bad Tölz', latitude: 47.761, longitude: 11.5596 })
  })

  it('offers no station where the picker is told no network: a station of no network is none', async () => {
    const { wrapper } = await mountPage({ network: undefined, selected: [potsdam] })
    await dropdown(wrapper).trigger('keydown', { key: 'Enter' })
    await vi.waitFor(() => expect(items().length).toBeGreaterThan(0))
    expect(items().some(entry => entry.textContent?.startsWith('Save '))).toBe(false)
  })

  it('shares the list with the other picker on the page', async () => {
    const { wrapper } = await mountPage({ selected: [potsdam] })
    await save(wrapper, 'Save Potsdam')
    await vi.waitFor(() => expect(dropdown(wrapper).text()).toBe('Saved places (1)'))
    const second = await mountPage({ tool: 'forecast' })
    expect(dropdown(second.wrapper).text()).toBe('Saved places (1)')
  })
})

describe('the list of the picker that is on its way (the stripes)', () => {
  it('is waited for: no station is told as none near while the list loads, and the entry is applied once the list is in', async () => {
    const { wrapper, picked, page } = await mountPage({ locate: 'list' }, [babelsberg])
    page.value = { stations: [], loading: true }
    await flushPromises()
    await choose(wrapper, 'Babelsberg')
    await flushPromises()
    expect(problem(wrapper).exists()).toBe(false)
    expect(result(wrapper)).toBe('Loading stations …')
    expect(picked.value).toEqual([])
    // the list arrives
    page.value = { stations, loading: false }
    await vi.waitFor(() => expect(picked.value.map(station => station.station_id)).toEqual(['03987']))
    expect(result(wrapper)).toMatch(/^Nearest station to Babelsberg: Potsdam \(03987\)/)
    expect(problem(wrapper).exists()).toBe(false)
    expect(requests).toEqual([])
  })

  it('is waited for where the list is fetched again (the source or the kind changed) and still holds the old stations', async () => {
    const { wrapper, picked, page } = await mountPage({ locate: 'list' }, [babelsberg])
    page.value = { stations: [hamburg], loading: true }
    await flushPromises()
    await choose(wrapper, 'Babelsberg')
    await flushPromises()
    // not taken from the list of the source before
    expect(picked.value).toEqual([])
    expect(problem(wrapper).exists()).toBe(false)
    page.value = { stations, loading: false }
    await vi.waitFor(() => expect(picked.value.map(station => station.station_id)).toEqual(['03987']))
  })

  it('is no longer waited for once the reader chose another entry: the late list applies the last choice only', async () => {
    const { wrapper, picked, page } = await mountPage({ locate: 'list' }, [babelsberg, savedStation(hamburg)])
    page.value = { stations: [], loading: true }
    await flushPromises()
    await choose(wrapper, 'Babelsberg')
    await choose(wrapper, 'Hamburg-Fuhlsbüttel')
    page.value = { stations, loading: false }
    await vi.waitFor(() => expect(picked.value.map(station => station.station_id)).toEqual(['01975']))
    await flushPromises()
    expect(picked.value.map(station => station.station_id)).toEqual(['01975'])
  })

  it('says the list could not be loaded where it failed, and not that no station is near', async () => {
    const { wrapper, picked } = await mountPage({ locate: 'list', stations: [], error: true }, [babelsberg])
    await choose(wrapper, 'Babelsberg')
    await vi.waitFor(() => expect(problem(wrapper).text()).toBe('The stations could not be loaded. Change the data source or the weather element, or reload the page.'))
    expect(picked.value).toEqual([])
  })
})

describe('the name a place has in the page\'s link', () => {
  it('is its own name where the page is handed the entry as a place (the forecast), never the name the reader gave it', async () => {
    const renamed = { ...babelsberg, name: 'My town', origin: 'Babelsberg' }
    const { wrapper, places } = await mountPage({ places: true }, [renamed])
    await choose(wrapper, 'My town')
    await vi.waitFor(() => expect(places).toHaveLength(1))
    expect(places[0]).toMatchObject({ name: 'Babelsberg' })
  })

  it('is the same place as an entry that was renamed: the town the page shows is not offered to be saved again', async () => {
    const renamed = { ...babelsberg, name: 'My town', origin: 'Babelsberg' }
    const { wrapper } = await mountPage({ places: true, place: { name: 'Babelsberg', region: 'Brandenburg', latitude: 52.39, longitude: 13.09 } }, [renamed])
    await dropdown(wrapper).trigger('keydown', { key: 'Enter' })
    await vi.waitFor(() => expect(items().length).toBeGreaterThan(0))
    expect(items().some(entry => entry.textContent?.startsWith('Save '))).toBe(false)
  })

  it('is kept with a saved place as its own name', async () => {
    const { wrapper, list } = await mountPage({ selected: [potsdam] })
    await save(wrapper, 'Save Potsdam')
    await vi.waitFor(() => expect(list.places.value).toHaveLength(1))
    list.rename(list.places.value[0]!.id, 'Work')
    expect(list.places.value[0]).toMatchObject({ name: 'Work', origin: 'Potsdam' })
  })
})
