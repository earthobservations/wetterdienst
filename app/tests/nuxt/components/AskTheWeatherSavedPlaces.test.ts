import { mountSuspended, registerEndpoint } from '@nuxt/test-utils/runtime'
import { flushPromises } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest'
import { clearNuxtData, clearNuxtState, useRouter } from '#app'
import AskTheWeather from '~/components/AskTheWeather.vue'
import { DEFAULT_PLACE, PLACE_STORAGE_KEY } from '~/composables/usePlace'
import { SAVED_PLACES_STORAGE_KEY } from '~/utils/saved-places'
import { dayValues, rainValues, summerValues } from '../../e2e/accessibility/ask-backend'
import { providersAnswer } from '../fixtures/providers'

// "Ask the weather" with the saved places (GH-4618): the place it starts at is the default entry of the list, the
// place that `wd-place` kept is taken over once, the place dialog chooses an entry (a station as it is, a town or another
// network's station by its position, with the station nearest to it), and a link names one place and writes no list.

const requests: Array<{ path: string, query: URLSearchParams }> = []
function record(event: { path: string }, path: string) {
  const query = new URL(event.path, 'http://localhost').searchParams
  requests.push({ path, query })
  return query
}
const asked = (path: string) => requests.filter(request => request.path === path)

const ANDECHS = { station_id: '00125', name: 'Andechs-Rothenfeld', region: 'Bayern', latitude: 47.9794, longitude: 11.1888, elevation: 680, start_timestamp: null, end_timestamp: null }
const HAMBURG = { station_id: '01975', name: 'Hamburg-Fuhlsbüttel', region: 'Hamburg', latitude: 53.63, longitude: 10, elevation: 11, start_timestamp: null, end_timestamp: null }
const DONAUESCHINGEN = { station_id: '00011', name: 'Donaueschingen (Landeplatz)', region: 'Baden-Württemberg', latitude: 47.9737, longitude: 8.5205, elevation: 680, start_timestamp: null, end_timestamp: null }
/** Where the ranked request finds its nearest stations */
let nearest: Array<typeof ANDECHS> = [ANDECHS]
/** A request held back until the test lets it go: the ones its test says (`holds`), each with the gate it waits at and the signal that its answer was given */
interface Held { matches: (query: URLSearchParams) => boolean, gate: Promise<void>, release: () => void, answered: boolean }
const held: Held[] = []
function hold(matches: Held['matches']): Held {
  let release!: () => void
  const gate = new Promise<void>((resolve) => {
    release = resolve
  })
  const entry: Held = { matches, gate, release, answered: false }
  held.push(entry)
  return entry
}
/** The stations by their id, as the ranked request does not ask for them */
const POTSDAM = { station_id: '03987', name: 'Potsdam', region: 'Brandenburg', latitude: 52.38, longitude: 13.06, elevation: 81, start_timestamp: null, end_timestamp: null }
const byId: Record<string, unknown> = { '01975': HAMBURG, '03987': POTSDAM }

/** The search for the nearest station fails as an outage does */
let nearestDown = false
registerEndpoint('/api/stations', async (event) => {
  const query = record(event, 'stations')
  if (query.get('network') === 'mosmix')
    return { stations: [] }
  const id = query.get('stations')
  if (id) {
    const waiting = held.find(entry => !entry.answered && entry.matches(query))
    if (waiting) {
      await waiting.gate
      waiting.answered = true
    }
    return { stations: byId[id] ? [byId[id]] : [] }
  }
  if (nearestDown)
    throw createError({ statusCode: 503, statusMessage: 'Service Unavailable' })
  // the station nearest to Tuttlingen is Donaueschingen, anywhere else it is `nearest`
  const answer = Math.abs(Number(query.get('longitude')) - 8.8186) < 0.01 ? [DONAUESCHINGEN] : nearest
  const wait = held.find(entry => !entry.answered && entry.matches(query))
  if (wait) {
    await wait.gate
    wait.answered = true
  }
  return { stations: answer }
})
registerEndpoint('/api/providers', () => providersAnswer())
registerEndpoint('/api/values', (event) => {
  const query = record(event, 'values')
  const station = query.get('stations') ?? ''
  if (query.get('network') === 'mosmix')
    return { values: rainValues(station) }
  const parameters = query.get('parameters') ?? ''
  return { values: parameters.startsWith('monthly/') ? summerValues(station) : dayValues(station, query.get('timestamp')) }
})

/** A precipitation gauge, saved in another tool: the daily climate summary's list has no station of its id */
const gaugeEntry = { kind: 'station' as const, name: 'Kirchheim gauge', region: 'Bayern', latitude: 48.17, longitude: 11.75, station: { provider: 'dwd', network: 'observation', id: '02600' } }
const hamburgEntry = { kind: 'station' as const, name: 'Hamburg-Fuhlsbüttel', region: 'Hamburg', latitude: 53.63, longitude: 10, station: { provider: 'dwd', network: 'observation', id: '01975' } }
const toelzEntry = { kind: 'town' as const, name: 'Bad Tölz', region: 'Bayern, Germany', latitude: 47.761, longitude: 11.5596 }
const toelzWithStation = { ...toelzEntry, nearest: { id: '00125', name: 'Andechs-Rothenfeld', latitude: 47.9794, longitude: 11.1888, distanceKm: 37.2 } }
const mosmixEntry = { kind: 'station' as const, name: 'Bad Tölz forecast point', region: null, latitude: 47.77, longitude: 11.55, station: { provider: 'dwd', network: 'mosmix', id: 'M0814' } }

const mounted: Array<{ unmount: () => void }> = []
async function mountAsk(route = '/', saved: Array<Record<string, unknown>> = []) {
  const list = useSavedPlaces()
  for (const place of saved)
    list.save(place as never)
  const wrapper = await mountSuspended(AskTheWeather, { attachTo: document.body, route })
  mounted.push(wrapper)
  return { wrapper, list }
}
const placeButton = (wrapper: { find: (selector: string) => { text: () => string } }) => wrapper.find('[data-testid="place-button"]')
const items = () => [...document.body.querySelectorAll<HTMLElement>('[role="option"]')]

/** Opens the place dialog, which lists the saved places (GH-5325) */
async function openDialog(wrapper: Awaited<ReturnType<typeof mountAsk>>['wrapper']) {
  await wrapper.find('[data-testid="place-button"]').trigger('click')
  await vi.waitFor(() => expect(items().length).toBeGreaterThan(0))
}

async function choose(wrapper: Awaited<ReturnType<typeof mountAsk>>['wrapper'], name: string) {
  await openDialog(wrapper)
  items().find(entry => entry.textContent?.includes(name))!.click()
  await vi.waitFor(() => expect(items()).toHaveLength(0))
}

beforeEach(() => {
  nearest = [ANDECHS]
  nearestDown = false
  held.length = 0
  clearNuxtState('saved-places')
  clearNuxtState('saved-places-kept')
  clearNuxtState('saved-places-hosts')
  clearNuxtState('place')
  useToast().clear()
  usePlace().place.value = DEFAULT_PLACE
})
afterEach(() => {
  // a request that a test left held is let go, so that no answer is left for the next test to meet
  held.forEach(entry => entry.release())
  mounted.splice(0).forEach(wrapper => wrapper.unmount())
  clearNuxtData()
  requests.length = 0
})

describe('the place it starts at', () => {
  it('is Kiel where nothing is saved, with no list of none and no offer to save Kiel: the app\'s own default is what nobody chose (GH-4793)', async () => {
    const { wrapper } = await mountAsk()
    expect(placeButton(wrapper).text()).toContain('Kiel-Holtenau')
    expect(wrapper.find('[data-testid="saved-places-button"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="save-place"]').exists()).toBe(false)
  })

  it('is the default entry, a station of DWD\'s observations as it is, at once: the climate summary\'s list is only asked whether it has the station', async () => {
    clearNuxtState('place')
    useSavedPlaces().save(hamburgEntry)
    const { wrapper } = await mountAsk()
    expect(placeButton(wrapper).text()).toContain('Hamburg-Fuhlsbüttel')
    await vi.waitFor(() => expect(asked('stations')).toHaveLength(1))
    await flushPromises()
    expect(Object.fromEntries(asked('stations')[0]!.query)).toMatchObject({ parameters: 'daily/climate_summary', stations: '01975' })
    expect(usePlace().place.value).toMatchObject({ id: '01975', name: 'Hamburg-Fuhlsbüttel' })
    expect(asked('stations')).toHaveLength(1)
  })

  it('is read at the nearest climate station where the default is a station without the daily climate summary, under its own name (GH-4881)', async () => {
    clearNuxtState('place')
    useSavedPlaces().save(gaugeEntry)
    const { wrapper } = await mountAsk()
    await vi.waitFor(() => expect(usePlace().place.value).toMatchObject({ name: 'Kirchheim gauge', id: '00125', town: { station: { name: 'Andechs-Rothenfeld' } } }))
    await vi.waitFor(() => expect(wrapper.text()).toContain('Andechs-Rothenfeld'))
    expect(Object.fromEntries(asked('stations').at(-1)!.query)).toMatchObject({ latitude: '48.17', longitude: '11.75', rank: '20' })
    // the start writes no link, and the list is as it was saved
    expect(useRoute().fullPath).toBe('/')
    expect(useSavedPlaces().places.value[0]).toMatchObject({ kind: 'station', station: { id: '02600' } })
  })

  it('is the first entry where the reader chose no default, the chosen one where they did', async () => {
    const list = useSavedPlaces()
    list.save(hamburgEntry)
    list.save(toelzWithStation)
    list.setDefault(list.places.value[1]!.id)
    clearNuxtState('place')
    const { wrapper } = await mountAsk()
    expect(placeButton(wrapper).text()).toContain('Bad Tölz')
    expect(usePlace().place.value).toMatchObject({ id: '00125', town: { station: { id: '00125' } } })
    expect(asked('stations')).toEqual([])
  })

  it('looks up the station of a default town that has none, as a link\'s town does, and asks no question about the place before while it does', async () => {
    useSavedPlaces().save(toelzEntry)
    clearNuxtState('place')
    const { wrapper } = await mountAsk('/?ask=season')
    expect(placeButton(wrapper).text()).toContain('Bad Tölz')
    expect(wrapper.find('[data-testid="answer"]').exists()).toBe(false)
    await vi.waitFor(() => expect(usePlace().place.value).toMatchObject({ name: 'Bad Tölz', id: '00125', town: { station: { name: 'Andechs-Rothenfeld' } } }))
    expect(Object.fromEntries(asked('stations')[0]!.query)).toMatchObject({ network: 'observation', latitude: '47.761', longitude: '11.5596', rank: '20' })
    // the link is not touched by the start
    expect(useRoute().fullPath).toBe('/?ask=season')
  })

  it('is the place of the link where the link names one: the list is not asked, and not written', async () => {
    useSavedPlaces().save(hamburgEntry)
    clearNuxtState('place')
    nearest = [ANDECHS]
    const { wrapper } = await mountAsk('/?lat=47.7610&lon=11.5596&placeName=Bad%20T%C3%B6lz&placeRegion=Bayern%2C%20Germany')
    await vi.waitFor(() => expect(usePlace().place.value.name).toBe('Bad Tölz'))
    expect(placeButton(wrapper).text()).toContain('Bad Tölz')
    expect(useSavedPlaces().places.value.map(place => place.name)).toEqual(['Hamburg-Fuhlsbüttel'])
    expect(JSON.parse(localStorage.getItem(SAVED_PLACES_STORAGE_KEY) ?? '{"places":[]}').places).toHaveLength(1)
  })
})

describe('the place `wd-place` kept', () => {
  it('is taken over into the list as its first entry, and removed, the first time the list is read', async () => {
    localStorage.setItem(PLACE_STORAGE_KEY, JSON.stringify({ id: '01975', name: 'Hamburg-Fuhlsbüttel', latitude: 53.63, longitude: 10, region: 'Hamburg' }))
    clearNuxtState('saved-places')
    clearNuxtState('place')
    const { wrapper, list } = await mountAsk()
    expect(placeButton(wrapper).text()).toContain('Hamburg-Fuhlsbüttel')
    expect(list.places.value.map(place => place.name)).toEqual(['Hamburg-Fuhlsbüttel'])
    expect(localStorage.getItem(PLACE_STORAGE_KEY)).toBeNull()
    expect(JSON.parse(localStorage.getItem(SAVED_PLACES_STORAGE_KEY)!).places).toHaveLength(1)
  })
})

describe('choosing an entry', () => {
  it('takes a station of DWD\'s observations as it is, names it in the link, and makes it the default', async () => {
    const { wrapper, list } = await mountAsk('/', [toelzWithStation, hamburgEntry])
    await choose(wrapper, 'Hamburg-Fuhlsbüttel')
    await vi.waitFor(() => expect(placeButton(wrapper).text()).toContain('Hamburg-Fuhlsbüttel'))
    expect(list.defaultPlace.value?.name).toBe('Hamburg-Fuhlsbüttel')
    await vi.waitFor(() => expect(useRoute().fullPath).toContain('place=01975'))
    // nothing of the list is in the address
    expect(useRoute().fullPath).not.toMatch(/Tölz|T%C3%B6lz|saved/)
    // no nearest station is looked for: the climate summary's list is only asked whether it has this one (GH-4881)
    expect(asked('stations').map(request => request.query.get('stations'))).toEqual(['01975'])
  })

  it('looks up the station nearest to a town that has none, says which it is and how far, and names the town in the link', async () => {
    nearest = [ANDECHS]
    const { wrapper } = await mountAsk('/', [hamburgEntry, toelzEntry])
    await choose(wrapper, 'Bad Tölz')
    await vi.waitFor(() => expect(usePlace().place.value).toMatchObject({ name: 'Bad Tölz', id: '00125' }))
    await vi.waitFor(() => expect(wrapper.find('[data-testid="place-station-line"]').text()).not.toBe(''))
    expect(wrapper.find('[data-testid="place-station-line"]').text()).toMatch(/^Read at Andechs-Rothenfeld \(00125\), the weather station nearest to Bad Tölz, [\d.,]+ km away\.$/)
    await vi.waitFor(() => expect(useRoute().fullPath).toContain('placeName=Bad'))
    expect(useRoute().fullPath).not.toContain('place=0')
  })

  it('uses the position of a station of another network like a town\'s', async () => {
    nearest = [ANDECHS]
    const { wrapper } = await mountAsk('/', [mosmixEntry])
    await choose(wrapper, 'Bad Tölz forecast point')
    await vi.waitFor(() => expect(usePlace().place.value).toMatchObject({ name: 'Bad Tölz forecast point', id: '00125' }))
    expect(Object.fromEntries(asked('stations')[0]!.query)).toMatchObject({ network: 'observation', latitude: '47.77', longitude: '11.55' })
  })

  it('says that no station is near enough where the nearest is farther than 50 km, and gives no answer for it', async () => {
    nearest = [{ ...ANDECHS, station_id: '00011', name: 'Donaueschingen', latitude: 47.97, longitude: 8.52 }]
    const { wrapper } = await mountAsk('/?ask=season', [toelzEntry])
    await choose(wrapper, 'Bad Tölz')
    await vi.waitFor(() => expect(wrapper.find('[data-testid="place-station-line"]').text()).not.toBe(''))
    expect(wrapper.find('[data-testid="place-station-line"]').text()).toMatch(/^There is no weather station within 50 km of Bad Tölz\. The nearest, Donaueschingen \(00011\), is [\d.,]+ km away/)
    expect(wrapper.find('[data-testid="answer-verdict"]').exists()).toBe(false)
  })
})

describe('saving the place of the questions (GH-4793)', () => {
  const control = (wrapper: Awaited<ReturnType<typeof mountAsk>>['wrapper']) => wrapper.find('[data-testid="save-place"]')

  it('offers the place the reader chose, beside the place, and keeps it as an entry the place dialog then lists', async () => {
    const { wrapper, list } = await mountAsk()
    // Kiel searched for is a place somebody chose, not the app's own default object
    usePlace().setPlace({ ...DEFAULT_PLACE })
    await flushPromises()
    expect(control(wrapper).text()).toBe('Save place')
    expect(control(wrapper).attributes('aria-label')).toBe('Save place: Kiel-Holtenau')
    await control(wrapper).trigger('click')
    expect(list.places.value.map(place => place.name)).toEqual(['Kiel-Holtenau'])
    expect(list.places.value[0]).toMatchObject({ kind: 'station', station: { provider: 'dwd', network: 'observation', id: '02564' } })
    expect(control(wrapper).text()).toBe('Saved')
    // it sits in the line of the place
    expect(control(wrapper).element.closest('div')).toBe(wrapper.find('[data-testid="place-button"]').element.closest('div'))
    await openDialog(wrapper)
    expect(items().map(entry => entry.textContent)).toEqual([expect.stringContaining('Saved place, Kiel-Holtenau')])
  })

  it('offers nothing of the station that the reader\'s own position made: the position is no entry', async () => {
    usePlace().place.value = { ...HAMBURG, id: '01975', latitude: 53.63, longitude: 10, region: 'Hamburg', name: 'Hamburg-Fuhlsbüttel', fromPosition: true }
    const { wrapper } = await mountAsk()
    expect(control(wrapper).exists()).toBe(false)
  })

  it('says Saved for a station that is the nearest of a saved town, and offers no second entry', async () => {
    const { wrapper, list } = await mountAsk('/', [toelzWithStation])
    usePlace().setPlace({ id: '00125', name: 'Andechs-Rothenfeld', latitude: 47.9794, longitude: 11.1888, region: 'Bayern' })
    await flushPromises()
    expect(control(wrapper).text()).toBe('Saved')
    expect(control(wrapper).attributes('aria-label')).toBe('Saved: Bad Tölz')
    await control(wrapper).trigger('click')
    // the entry that keeps it is taken out, which the notice says by its own name
    expect(list.places.value).toEqual([])
    expect(useToast().toasts.value[0]).toMatchObject({ title: 'Removed: Bad Tölz.' })
  })

  it('is not drawn while the town the page started at is looked up: the button names it, the questions are not about it yet', async () => {
    const gate = hold(query => query.has('rank'))
    const list = useSavedPlaces()
    list.save(toelzEntry)
    clearNuxtState('place')
    const wrapper = await mountSuspended(AskTheWeather, { attachTo: document.body, route: '/?ask=season' })
    mounted.push(wrapper)
    await flushPromises()
    expect(control(wrapper).exists()).toBe(false)
    gate.release()
    await vi.waitFor(() => expect(control(wrapper).exists()).toBe(true))
    expect(control(wrapper).text()).toBe('Saved')
  })
})

// What puts a place on the page is one action at a time: the latest wins, and an answer of an earlier one is dropped whole. The requests are
// held at a gate, never waited out: the answer of the held one is given, and is let reach the page, before the test looks.
describe('a lookup that is overtaken', () => {
  const tuttlingenEntry = { kind: 'town' as const, name: 'Tuttlingen', region: 'Baden-Württemberg, Germany', latitude: 47.9847, longitude: 8.8186 }
  /** The point of a town's request: Bad Tölz's longitude is 11.5596, Tuttlingen's 8.8186 */
  const atToelz = (query: URLSearchParams) => query.has('rank') && Math.abs(Number(query.get('longitude')) - 11.5596) < 0.01
  const atPosition = (query: URLSearchParams) => query.get('rank') === '1'

  /** Lets the held request go and the page take the answer: the answer was given, and what follows it (the fetch's own turns) has run */
  async function releaseAndSettle(entry: Held) {
    entry.release()
    await vi.waitFor(() => expect(entry.answered).toBe(true))
    await flushPromises()
    await flushPromises()
  }

  it('does not overwrite a later choice from the list: A, then B, ends at B, with B in the link and A not the default', async () => {
    const { wrapper, list } = await mountAsk('/', [hamburgEntry, toelzEntry, tuttlingenEntry])
    const first = hold(atToelz)
    await choose(wrapper, 'Bad Tölz')
    await vi.waitFor(() => expect(asked('stations').some(request => atToelz(request.query))).toBe(true))
    await choose(wrapper, 'Tuttlingen')
    await vi.waitFor(() => expect(usePlace().place.value).toMatchObject({ name: 'Tuttlingen', id: '00011' }))
    await vi.waitFor(() => expect(useRoute().fullPath).toContain('placeName=Tuttlingen'))

    await releaseAndSettle(first)
    expect(usePlace().place.value).toMatchObject({ name: 'Tuttlingen', id: '00011' })
    expect(placeButton(wrapper).text()).toContain('Tuttlingen')
    expect(useRoute().fullPath).toContain('placeName=Tuttlingen')
    expect(useRoute().fullPath).not.toContain('Tölz')
    // the entry that was overtaken is not the default, and no answer of it is told as a problem
    expect(list.defaultPlace.value?.name).toBe('Tuttlingen')
    expect(wrapper.find('[data-testid="town-problem"]').exists()).toBe(false)
  })

  it('does not overwrite a later pick of a station with the default town that the page started to look up', async () => {
    const gate = hold(atToelz)
    const list = useSavedPlaces()
    list.save(toelzEntry)
    list.save(hamburgEntry)
    clearNuxtState('place')
    const wrapper = await mountSuspended(AskTheWeather, { attachTo: document.body, route: '/?ask=rain' })
    mounted.push(wrapper)
    // the start: the town's name on the button and no question asked of the place before
    expect(placeButton(wrapper).text()).toContain('Bad Tölz')
    expect(wrapper.find('[data-testid="answer"]').exists()).toBe(false)

    await choose(wrapper, 'Hamburg-Fuhlsbüttel')
    await vi.waitFor(() => expect(usePlace().place.value.name).toBe('Hamburg-Fuhlsbüttel'))
    // the reader has acted: the button names what was chosen, not the town that is still being looked up
    expect(placeButton(wrapper).text()).toContain('Hamburg-Fuhlsbüttel')
    expect(placeButton(wrapper).text()).not.toContain('Bad Tölz')
    await vi.waitFor(() => expect(useRoute().fullPath).toContain('place=01975'))

    await releaseAndSettle(gate)
    expect(usePlace().place.value).toMatchObject({ id: '01975', name: 'Hamburg-Fuhlsbüttel' })
    expect(placeButton(wrapper).text()).toContain('Hamburg-Fuhlsbüttel')
    expect(useRoute().fullPath).toContain('place=01975')
    expect(useRoute().fullPath).not.toContain('placeName')
    expect(wrapper.find('[data-testid="question-rain"]').text()).toContain('Hamburg-Fuhlsbüttel')
  })

  describe('and "Use my location"', () => {
    function mockBrowser() {
      const getCurrentPosition = vi.fn((success: (position: unknown) => void) => success({ coords: { latitude: 53.6012, longitude: 10.0499 } }))
      Object.defineProperty(navigator, 'geolocation', { configurable: true, value: { getCurrentPosition } })
      Object.defineProperty(navigator, 'permissions', { configurable: true, value: { query: vi.fn(async () => ({ state: 'prompt' })) } })
    }
    beforeEach(() => {
      clearNuxtState(['wd-location-position', 'wd-location-failure', 'wd-location-busy', 'wd-location-remember', 'wd-location-not-kept', 'wd-location-not-kept-count', 'wd-location-withdrawn', 'wd-location-checking', 'wd-location-loaded'])
      mockBrowser()
    })
    afterEach(() => {
      delete (navigator as any).geolocation
      delete (navigator as any).permissions
    })

    it('does not overwrite the station of the position with a town that was looked up before it, and leaves the browser\'s entry of it as it was', async () => {
      // the reader's position is remembered with the station it made
      const made = { id: '01975', name: 'Hamburg-Fuhlsbüttel', latitude: 53.63, longitude: 10, region: 'Hamburg', fromPosition: true }
      localStorage.setItem('wd-location', JSON.stringify({ latitude: 53.6, longitude: 10.05 }))
      localStorage.setItem('wd-place', JSON.stringify(made))
      clearNuxtState('place')
      clearNuxtState(['wd-location-position', 'wd-location-remember', 'wd-location-loaded'])
      const { wrapper } = await mountAsk('/', [toelzEntry])
      const town = hold(atToelz)
      await choose(wrapper, 'Bad Tölz')
      await vi.waitFor(() => expect(asked('stations').some(request => atToelz(request.query))).toBe(true))
      await wrapper.find('[data-testid="use-my-location-button"]').trigger('click')
      // the position's own station (remembered, so kept in the browser) replaces the one the page started with
      await vi.waitFor(() => expect(usePlace().place.value).toMatchObject({ fromPosition: true, id: '00125' }))
      const kept = localStorage.getItem('wd-place')
      expect(JSON.parse(kept!).id).toBe('00125')

      await releaseAndSettle(town)
      expect(usePlace().place.value).toMatchObject({ fromPosition: true, id: '00125' })
      expect(placeButton(wrapper).text()).toContain('Andechs-Rothenfeld')
      expect(localStorage.getItem('wd-place')).toBe(kept)
      expect(wrapper.find('[data-testid="town-problem"]').exists()).toBe(false)
    })

    it('is overwritten by a choice made while it was looked up: the late answer of the position is dropped', async () => {
      const { wrapper } = await mountAsk('/', [hamburgEntry])
      const position = hold(atPosition)
      await wrapper.find('[data-testid="use-my-location-button"]').trigger('click')
      await vi.waitFor(() => expect(asked('stations').some(request => atPosition(request.query))).toBe(true))
      await choose(wrapper, 'Hamburg-Fuhlsbüttel')
      await vi.waitFor(() => expect(usePlace().place.value).toMatchObject({ id: '01975', name: 'Hamburg-Fuhlsbüttel' }))

      await releaseAndSettle(position)
      expect(usePlace().place.value).toMatchObject({ id: '01975', name: 'Hamburg-Fuhlsbüttel' })
      expect(usePlace().place.value.fromPosition).toBeUndefined()
      expect(placeButton(wrapper).text()).toContain('Hamburg-Fuhlsbüttel')
      expect(wrapper.find('[data-testid="use-my-location-status"]').text()).toBe('')
    })
  })
})

describe('the name in a link', () => {
  it('is the own name of the town, never the name the reader gave the entry, which the button shows', async () => {
    const { wrapper, list } = await mountAsk('/', [toelzEntry])
    list.rename(list.places.value[0]!.id, 'The mountains')
    await choose(wrapper, 'The mountains')
    await vi.waitFor(() => expect(usePlace().place.value).toMatchObject({ id: '00125', name: 'The mountains', origin: 'Bad Tölz' }))
    await vi.waitFor(() => expect(useRoute().fullPath).toContain('placeName=Bad'))
    expect(useRoute().fullPath).not.toContain('mountains')
    expect(placeButton(wrapper).text()).toContain('The mountains')
    // the link's town is the place already: it is not looked up again, and the label stays
    const townLookups = () => asked('stations').filter(request => request.query.get('rank') === '20').length
    const lookups = townLookups()
    await navigateTo(`${useRoute().fullPath}&ask=rain`)
    await flushPromises()
    expect(townLookups()).toBe(lookups)
    expect(placeButton(wrapper).text()).toContain('The mountains')
  })

  it('is the own name of a station of another network, and of a renamed town with its station known', async () => {
    const mosmix = { ...mosmixEntry, origin: 'Bad Tölz forecast point', name: 'My forecast' }
    const { wrapper } = await mountAsk('/', [mosmix, { ...toelzWithStation, name: 'Home', origin: 'Bad Tölz' }])
    await choose(wrapper, 'My forecast')
    await vi.waitFor(() => expect(useRoute().fullPath).toContain('placeName=Bad'))
    expect(useRoute().fullPath).toContain('forecast')
    expect(useRoute().fullPath).not.toContain('My')
    await choose(wrapper, 'Home')
    await vi.waitFor(() => expect(usePlace().place.value.name).toBe('Home'))
    await vi.waitFor(() => expect(useRoute().fullPath).toContain('placeName=Bad'))
    expect(useRoute().fullPath).not.toContain('Home')
    expect(usePlace().place.value.origin).toBe('Bad Tölz')
  })

  it('does not make a place that the list has a new entry: a renamed one is still the same place', async () => {
    const { wrapper, list } = await mountAsk('/', [hamburgEntry])
    await choose(wrapper, 'Hamburg-Fuhlsbüttel')
    list.rename(list.places.value[0]!.id, 'Home')
    await vi.waitFor(() => expect(placeButton(wrapper).text()).toContain('Hamburg-Fuhlsbüttel'))
    await openDialog(wrapper)
    expect(items().map(entry => entry.textContent)).toEqual([expect.stringContaining('Saved place, Home')])
  })
})

describe('the station line of a town', () => {
  it('is a polite status that is in the page from the start, and says which station and how far where the place is a town', async () => {
    const { wrapper } = await mountAsk('/', [toelzEntry])
    const line = wrapper.find('[data-testid="place-station-line"]')
    expect(line.attributes('role')).toBe('status')
    expect(line.text()).toBe('')
    await choose(wrapper, 'Bad Tölz')
    await vi.waitFor(() => expect(wrapper.find('[data-testid="place-station-line"]').text()).toMatch(/^Read at Andechs-Rothenfeld \(00125\)/))
    // the same element, so that the change is announced
    expect(wrapper.find('[data-testid="place-station-line"]').element).toBe(line.element)
  })
})

describe('a town that has no station', () => {
  it('is not the default: the entry that was not made the place stays as it was', async () => {
    nearest = []
    const { wrapper, list } = await mountAsk('/', [hamburgEntry, toelzEntry])
    await choose(wrapper, 'Bad Tölz')
    await vi.waitFor(() => expect(wrapper.find('[data-testid="town-problem"]').exists()).toBe(true))
    expect(list.defaultPlace.value?.name).toBe('Hamburg-Fuhlsbüttel')
  })
})

describe('the choice of the reader and a remembered position', () => {
  const made = { id: '01975', name: 'Hamburg-Fuhlsbüttel', latitude: 53.63, longitude: 10, region: 'Hamburg', fromPosition: true }
  const potsdamEntry = { kind: 'station' as const, name: 'Potsdam', region: 'Brandenburg', latitude: 52.38, longitude: 13.06, station: { provider: 'dwd', network: 'observation', id: '03987' } }
  const clearLocationState = () => clearNuxtState(['wd-location-position', 'wd-location-failure', 'wd-location-busy', 'wd-location-remember', 'wd-location-not-kept', 'wd-location-not-kept-count', 'wd-location-withdrawn', 'wd-location-checking', 'wd-location-loaded'])
  beforeEach(() => {
    localStorage.setItem('wd-location', JSON.stringify({ latitude: 53.6, longitude: 10.05 }))
    localStorage.setItem('wd-place', JSON.stringify(made))
    clearLocationState()
    clearNuxtState('place')
    Object.defineProperty(navigator, 'permissions', { configurable: true, value: { query: vi.fn(async () => ({ state: 'granted' })) } })
  })
  afterEach(() => {
    delete (navigator as any).permissions
    clearLocationState()
  })

  it('wins over it: a saved entry chosen takes the position\'s station out of the browser, the next visit starts at the default, and the position stays', async () => {
    const { wrapper, list } = await mountAsk('/', [potsdamEntry])
    // the visit starts at the station of the remembered position
    await vi.waitFor(() => expect(placeButton(wrapper).text()).toContain('Hamburg-Fuhlsbüttel'))
    expect(localStorage.getItem('wd-place')).not.toBeNull()

    await choose(wrapper, 'Potsdam')
    await vi.waitFor(() => expect(placeButton(wrapper).text()).toContain('Potsdam'))
    expect(localStorage.getItem('wd-place')).toBeNull()
    expect(JSON.parse(localStorage.getItem('wd-location')!)).toEqual({ latitude: 53.6, longitude: 10.05 })
    expect(list.defaultPlace.value?.name).toBe('Potsdam')

    // a reload: a new page, the state of the first one gone, the browser as the first left it
    wrapper.unmount()
    mounted.pop()
    clearNuxtState('place')
    clearNuxtState('saved-places')
    clearLocationState()
    const next = await mountSuspended(AskTheWeather, { attachTo: document.body, route: '/' })
    mounted.push(next)
    expect(placeButton(next).text()).toContain('Potsdam')
    expect(usePlace().place.value.fromPosition).toBeUndefined()
    expect(localStorage.getItem('wd-location')).not.toBeNull()
  })

  it('wins over it where the place comes from a link (`?place=`)', async () => {
    const { wrapper } = await mountAsk('/?place=03987', [potsdamEntry])
    await vi.waitFor(() => expect(usePlace().place.value.id).toBe('03987'))
    expect(localStorage.getItem('wd-place')).toBeNull()
    expect(localStorage.getItem('wd-location')).not.toBeNull()
    expect(placeButton(wrapper).text()).toContain('Potsdam')
  })

  it('is not undone by a stale answer: the late answer of the position takes nothing out and writes nothing', async () => {
    const getCurrentPosition = vi.fn((success: (position: unknown) => void) => success({ coords: { latitude: 53.6012, longitude: 10.0499 } }))
    Object.defineProperty(navigator, 'geolocation', { configurable: true, value: { getCurrentPosition } })
    onTestFinished(() => {
      delete (navigator as any).geolocation
    })
    localStorage.removeItem('wd-place')
    clearNuxtState('place')
    const { wrapper } = await mountAsk('/', [potsdamEntry])
    // the position is remembered but has made no station here: its late answer is asked for by position
    const position = hold(query => query.get('rank') === '1')
    await wrapper.find('[data-testid="use-my-location-button"]').trigger('click')
    await vi.waitFor(() => expect(asked('stations').some(request => request.query.get('rank') === '1')).toBe(true))
    await choose(wrapper, 'Potsdam')
    await vi.waitFor(() => expect(usePlace().place.value.id).toBe('03987'))
    expect(localStorage.getItem('wd-place')).toBeNull()

    position.release()
    await vi.waitFor(() => expect(position.answered).toBe(true))
    await flushPromises()
    await flushPromises()
    expect(usePlace().place.value.id).toBe('03987')
    expect(localStorage.getItem('wd-place')).toBeNull()
  })
})

describe('a saved station without the daily climate summary (GH-4881)', () => {
  it('chosen from the list, gives its position to the nearest climate station, and the link names the place by that position', async () => {
    const { wrapper, list } = await mountAsk('/', [hamburgEntry, gaugeEntry])
    await choose(wrapper, 'Kirchheim gauge')
    await vi.waitFor(() => expect(usePlace().place.value).toMatchObject({ name: 'Kirchheim gauge', id: '00125', town: { station: { name: 'Andechs-Rothenfeld' } } }))
    await vi.waitFor(() => expect(useRoute().query).toMatchObject({ lat: '48.1700', lon: '11.7500', placeName: 'Kirchheim gauge' }))
    expect(useRoute().query.place).toBeUndefined()
    expect(list.defaultPlace.value?.name).toBe('Kirchheim gauge')
  })

  it('stays the place chosen after it, where the list\'s answer for it comes late', async () => {
    const { wrapper } = await mountAsk('/', [hamburgEntry, gaugeEntry])
    const late = hold(query => query.get('stations') === '02600')
    await choose(wrapper, 'Kirchheim gauge')
    await choose(wrapper, 'Hamburg-Fuhlsbüttel')
    late.release()
    await vi.waitFor(() => expect(late.answered).toBe(true))
    await flushPromises()
    expect(usePlace().place.value).toMatchObject({ id: '01975', name: 'Hamburg-Fuhlsbüttel' })
  })

  it('sets no place, no default and no address where the answer comes after the reader has left the page', async () => {
    const { wrapper, list } = await mountAsk('/', [hamburgEntry, toelzEntry])
    const before = usePlace().place.value
    const late = hold(query => query.has('latitude'))
    await choose(wrapper, 'Bad Tölz')
    await vi.waitFor(() => expect(asked('stations').some(request => request.query.has('latitude'))).toBe(true))
    wrapper.unmount()
    mounted.splice(0)
    late.release()
    await vi.waitFor(() => expect(late.answered).toBe(true))
    await new Promise(resolve => setTimeout(resolve, 50))
    expect(usePlace().place.value).toEqual(before)
    expect(list.defaultPlace.value?.name).toBe('Hamburg-Fuhlsbüttel')
    expect(useRoute().query.lat).toBeUndefined()
  })

  it('is checked also where the link already names the saved station the page starts at, as a reload does', async () => {
    useSavedPlaces().save(gaugeEntry)
    clearNuxtState('place')
    await mountAsk('/?place=02600')
    await vi.waitFor(() => expect(usePlace().place.value).toMatchObject({ name: 'Kirchheim gauge', id: '00125' }))
    await vi.waitFor(() => expect(useRoute().query).toMatchObject({ lat: '48.1700', placeName: 'Kirchheim gauge' }))
    expect(useRoute().query.place).toBeUndefined()
  })

  it('keeps the notice and its Retry where the nearest station cannot be asked for, and the Retry asks for that', async () => {
    const { wrapper } = await mountAsk('/', [hamburgEntry, gaugeEntry])
    nearestDown = true
    await choose(wrapper, 'Kirchheim gauge')
    const retry = () => wrapper.find('[data-testid="place-outage-retry"]')
    await vi.waitFor(() => expect(retry().exists()).toBe(true), { timeout: 10_000 })
    await retry().trigger('click')
    await new Promise(resolve => setTimeout(resolve, 1000))
    await vi.waitFor(() => expect(retry().exists()).toBe(true), { timeout: 10_000 })
    nearestDown = false
    await retry().trigger('click')
    await vi.waitFor(() => expect(usePlace().place.value).toMatchObject({ name: 'Kirchheim gauge', id: '00125' }), { timeout: 10_000 })
  }, 40_000)

  it('writes no address while the reader is on the way to another page, which it would cancel', async () => {
    const { wrapper } = await mountAsk('/', [hamburgEntry, gaugeEntry])
    const late = hold(query => query.get('stations') === '02600')
    await choose(wrapper, 'Kirchheim gauge')
    await vi.waitFor(() => expect(useRoute().query.place).toBe('02600'))
    const router = useRouter()
    let arrive!: () => void
    const code = new Promise<void>(resolve => (arrive = resolve))
    onTestFinished(router.beforeResolve(to => to.path === '/glossary' ? code : undefined))
    const move = router.push('/glossary')
    late.release()
    await vi.waitFor(() => expect(usePlace().place.value.id).toBe('00125'), { timeout: 10_000 })
    arrive()
    expect(await move).toBeUndefined()
    expect(router.currentRoute.value.fullPath).toBe('/glossary')
  })

  it('still writes the address after the page is in another language, which is the same page', async () => {
    const { wrapper } = await mountAsk('/', [hamburgEntry, gaugeEntry])
    const router = useRouter()
    onTestFinished(async () => {
      await router.replace('/')
    })
    await router.replace('/de')
    await choose(wrapper, 'Kirchheim gauge')
    await vi.waitFor(() => expect(router.currentRoute.value.query.lat).toBe('48.1700'), { timeout: 10_000 })
  })

  it.each([
    ['the check', (query: URLSearchParams) => query.get('stations') === '02600'],
    ['the look-up of the nearest station', (query: URLSearchParams) => query.has('latitude')],
  ])('left while %s is open, the station stays the place, and Back to its link answers it', async (_, matches) => {
    const { wrapper } = await mountAsk('/', [hamburgEntry, gaugeEntry])
    const late = hold(matches)
    await choose(wrapper, 'Kirchheim gauge')
    await vi.waitFor(() => expect(useRoute().query.place).toBe('02600'))
    await vi.waitFor(() => expect(asked('stations').some(request => matches(request.query))).toBe(true))
    wrapper.unmount()
    mounted.splice(0)
    late.release()
    await vi.waitFor(() => expect(late.answered).toBe(true))
    await new Promise(resolve => setTimeout(resolve, 50))
    expect(usePlace().place.value.id).toBe('02600')
    const again = await mountSuspended(AskTheWeather, { attachTo: document.body, route: '/?place=02600' })
    mounted.push(again)
    await vi.waitFor(() => expect(usePlace().place.value).toMatchObject({ name: 'Kirchheim gauge', id: '00125' }))
    expect(again.text()).not.toContain('The place in the link was not found.')
  })

  it('asks for its default town again when opened after it was left, also with another choice pending then', async () => {
    useSavedPlaces().save(toelzEntry)
    useSavedPlaces().save({ kind: 'town', name: 'Tuttlingen', region: null, latitude: 47.985, longitude: 8.8186 })
    clearNuxtState('place')
    const toelz = (query: URLSearchParams) => query.get('latitude')?.startsWith('47.76') === true
    const first = hold(toelz)
    const other = hold(query => query.get('longitude')?.startsWith('8.81') === true)
    const { wrapper } = await mountAsk('/')
    await vi.waitFor(() => expect(asked('stations').filter(request => toelz(request.query))).toHaveLength(1))
    await choose(wrapper, 'Tuttlingen')
    wrapper.unmount()
    mounted.splice(0)
    mounted.push(await mountSuspended(AskTheWeather, { attachTo: document.body, route: '/' }))
    await vi.waitFor(() => expect(asked('stations').filter(request => toelz(request.query))).toHaveLength(2))
    first.release()
    other.release()
    await vi.waitFor(() => expect(usePlace().place.value).toMatchObject({ name: 'Bad Tölz' }))
  })

  it('answers the link of a saved station the summary lacks, as after Back, instead of saying it was not found', async () => {
    useSavedPlaces().save(hamburgEntry)
    useSavedPlaces().save(gaugeEntry)
    const { wrapper } = await mountAsk('/?place=02600')
    await vi.waitFor(() => expect(usePlace().place.value).toMatchObject({ name: 'Kirchheim gauge', id: '00125' }))
    expect(wrapper.text()).not.toContain('The place in the link was not found.')
  })

  it('drops the look-up behind a saved station\'s link when the link goes', async () => {
    useSavedPlaces().save(hamburgEntry)
    useSavedPlaces().save(gaugeEntry)
    const late = hold(query => query.has('latitude'))
    await mountAsk('/?place=02600')
    await vi.waitFor(() => expect(asked('stations').some(request => request.query.has('latitude'))).toBe(true))
    await useRouter().replace('/')
    await flushPromises()
    late.release()
    await vi.waitFor(() => expect(late.answered).toBe(true))
    await new Promise(resolve => setTimeout(resolve, 50))
    expect(usePlace().place.value.name).not.toBe('Kirchheim gauge')
  })

  it('takes the notice of that look-up away with the link', async () => {
    useSavedPlaces().save(hamburgEntry)
    useSavedPlaces().save(gaugeEntry)
    nearestDown = true
    const { wrapper } = await mountAsk('/?place=02600')
    const notice = () => wrapper.find('[data-testid="place-outage"]')
    await vi.waitFor(() => expect(notice().exists()).toBe(true), { timeout: 10_000 })
    await useRouter().replace('/')
    await vi.waitFor(() => expect(notice().exists()).toBe(false))
  }, 30_000)
})

describe('the place dialog (GH-5325)', () => {
  const named = () => items().map(option => option.querySelector('.font-semibold')!.textContent)
  const type = async (text: string) => {
    const field = document.body.querySelector<HTMLInputElement>('[role="combobox"]')!
    field.value = text
    field.dispatchEvent(new Event('input'))
    await flushPromises()
  }

  it('lists the saved places as it opens, the default one first, each under its group and said to be saved', async () => {
    const list = useSavedPlaces()
    list.save(toelzWithStation)
    list.save({ ...mosmixEntry, name: 'Ärø Ferienhaus' })
    list.setDefault(list.places.value[1]!.id)
    const { wrapper } = await mountAsk()
    await openDialog(wrapper)
    expect(named()).toEqual(['Saved place, Ärø Ferienhaus', 'Saved place, Bad Tölz'])
    expect(items()[0]!.textContent).toContain('Station of dwd/mosmix · default')
    const group = items()[0]!.closest('[role="group"]')!
    expect(document.getElementById(group.getAttribute('aria-labelledby')!)!.textContent!.trim()).toBe('Saved places')
  })

  it('puts the name the text is before a default that only starts with it, and none for the middle of a name', async () => {
    const list = useSavedPlaces()
    list.save({ ...toelzWithStation, name: 'Hamburg-Altona' })
    list.save({ ...toelzWithStation, name: 'Hamburg', latitude: 53.55 })
    list.save({ ...toelzWithStation, name: 'Kulmbach', latitude: 50.1 })
    const { wrapper } = await mountAsk()
    await openDialog(wrapper)
    await type('hamburg')
    expect(named()).toEqual(['Saved place, Hamburg', 'Saved place, Hamburg-Altona'])
    await type('ulm')
    expect(named().filter(name => name!.startsWith('Saved place'))).toEqual([])
  })

  it('lists a saved station once, once the search has answered, a renamed one with its own name', async () => {
    const list = useSavedPlaces()
    list.save({ ...hamburgEntry, id: undefined, name: 'Mum', origin: 'Andechs-Rothenfeld', station: { provider: 'dwd', network: 'observation', id: '00125' } } as never)
    const { wrapper } = await mountAsk()
    await openDialog(wrapper)
    await type('andechs')
    // the stations of the backend (the stub answers the station of Andechs) are asked for after a pause
    await vi.waitFor(() => expect(asked('stations').some(request => request.query.get('name') === 'andechs')).toBe(true))
    await flushPromises()
    expect(named()).toEqual(['Saved place, Mum'])
    expect(items()[0]!.textContent).toContain('Andechs-Rothenfeld · Station of dwd/observation')
  })

  it('finds them by the reader\'s name and the place\'s own, without accents and with the umlaut written out', async () => {
    const list = useSavedPlaces()
    list.save({ ...hamburgEntry, name: 'Büro', origin: 'Arkona' })
    list.save(toelzWithStation)
    const { wrapper } = await mountAsk()
    await openDialog(wrapper)
    await type('buro')
    expect(named()).toEqual(['Saved place, Büro'])
    await type('arko')
    expect(named()).toEqual(['Saved place, Büro'])
    list.save({ ...toelzWithStation, name: 'Work', origin: 'Köln' })
    await type('koeln')
    expect(named()).toEqual(['Saved place, Work'])
  })

  it('shows five of many and the rest on a press, which leaves the dialog open', async () => {
    const list = useSavedPlaces()
    for (let number = 1; number <= 8; number++)
      list.save({ ...toelzWithStation, name: `Town ${number}`, latitude: 47 + number / 10 })
    const { wrapper } = await mountAsk()
    await openDialog(wrapper)
    expect(items()).toHaveLength(6)
    const status = () => document.body.querySelector('[role="dialog"] [role="status"]')!.textContent!.trim()
    expect(status()).toBe('5 results. Saved places: 5 of 8')
    items().at(-1)!.click()
    await vi.waitFor(() => expect(items()).toHaveLength(8))
    expect(status()).toBe('8 results')
    expect(document.body.querySelector('[role="dialog"]')).not.toBeNull()
  })

  it('lists nothing and offers no "Manage" where nothing is saved', async () => {
    const { wrapper } = await mountAsk()
    await wrapper.find('[data-testid="place-button"]').trigger('click')
    await vi.waitFor(() => expect(document.body.querySelector('[role="combobox"]')).not.toBeNull())
    expect(items()).toHaveLength(0)
    expect(document.body.querySelector('[data-testid="palette-manage-saved"]')).toBeNull()
  })

  it('takes back what the panel said of the default when the dialog makes another the default', async () => {
    const { wrapper, list } = await mountAsk('/', [toelzWithStation, hamburgEntry])
    await openDialog(wrapper)
    document.body.querySelector<HTMLElement>('[data-testid="palette-manage-saved"]')!.click()
    const status = () => wrapper.find('[data-testid="saved-places-status"]').text()
    await vi.waitFor(() => expect(wrapper.find('[data-testid="saved-places-panel"]').exists()).toBe(true))
    await wrapper.findAll('[data-saved-action="default"]')[1]!.trigger('click')
    expect(status()).toBe('Hamburg-Fuhlsbüttel is now the default.')
    list.setDefault(list.places.value[0]!.id)
    await flushPromises()
    expect(status()).toBe('')
  })

  it('takes back what the panel said of an edit as the dialog is opened again (GH-5330)', async () => {
    const { wrapper } = await mountAsk('/', [toelzWithStation, hamburgEntry])
    await openDialog(wrapper)
    document.body.querySelector<HTMLElement>('[data-testid="palette-manage-saved"]')!.click()
    await vi.waitFor(() => expect(wrapper.find('[data-testid="saved-places-panel"]').exists()).toBe(true))
    await wrapper.findAll('[data-saved-action="down"]')[0]!.trigger('click')
    const status = () => wrapper.find('[data-testid="saved-places-status"]').text()
    expect(status()).toContain('Bad Tölz')
    await openDialog(wrapper)
    expect(status()).toBe('')
  })

  it('opens the panel from "Manage", once the dialog is gone', async () => {
    const { wrapper } = await mountAsk('/', [toelzWithStation])
    await openDialog(wrapper)
    expect(wrapper.find('[data-testid="saved-places-panel"]').exists()).toBe(false)
    document.body.querySelector<HTMLElement>('[data-testid="palette-manage-saved"]')!.click()
    await vi.waitFor(() => expect(wrapper.find('[data-testid="saved-places-panel"]').exists()).toBe(true))
    expect(items()).toHaveLength(0)
  })
})
