import type { H3Event } from 'h3'
import { mountSuspended, registerEndpoint } from '@nuxt/test-utils/runtime'
import { flushPromises } from '@vue/test-utils'
import { setHeader, setResponseStatus } from 'h3'
import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest'
import { clearNuxtData, clearNuxtState } from '#app'
import AskTheWeather from '~/components/AskTheWeather.vue'
import { DEFAULT_PLACE, PLACE_STORAGE_KEY } from '~/composables/usePlace'
import { dayValues, summerValues } from '../../e2e/accessibility/ask-backend'
import { providersAnswer } from '../fixtures/providers'

// Ask the weather when the lookup of its place fails (GH-4964): a lookup that no answer came to (a 503, a 504) is told as that, "The place could not be looked up just
// now.", with a Retry that repeats it, and never as a place that is not there; an empty list and a 404 are, and keep their texts and have no Retry. Each way a place gets
// on the page is one path: the link's station, the link's town, the position, a saved town chosen, the default town the page starts at. The backend answers as each test
// scripts it (`answer`), and holds a request at a gate where the order of answers matters (gates, never delays).

type Outcome = 'ok' | 'outage' | 'timeout' | 'gone' | 'empty'

const requests: Array<{ path: string, query: URLSearchParams }> = []
function record(event: H3Event, path: string) {
  const query = new URL(event.path, 'http://localhost').searchParams
  requests.push({ path, query })
  return query
}
const asked = (path: string) => requests.filter(request => request.path === path)

const ANDECHS = { station_id: '00125', name: 'Andechs-Rothenfeld', region: 'Bayern', latitude: 47.9794, longitude: 11.1888, elevation: 680, start_timestamp: null, end_timestamp: null }
const HAMBURG = { station_id: '01975', name: 'Hamburg-Fuhlsbüttel', region: 'Hamburg', latitude: 53.63, longitude: 10, elevation: 11, start_timestamp: null, end_timestamp: null }
const POTSDAM = { station_id: '03987', name: 'Potsdam', region: 'Brandenburg', latitude: 52.38, longitude: 13.06, elevation: 81, start_timestamp: null, end_timestamp: null }
const byId: Record<string, unknown> = { '01975': HAMBURG, '03987': POTSDAM }

/** What the backend does with the request of the test: its outcome, given at once or after a gate */
let answer: (query: URLSearchParams) => Outcome | Promise<Outcome> = () => 'ok'
/** The attempts of a lookup that fails the first time and then succeeds, or the other way round: the outcomes in turn, the last one repeating */
function inTurn(...outcomes: Outcome[]) {
  let calls = 0
  return () => outcomes[Math.min(calls++, outcomes.length - 1)]!
}
/** A gate the test opens: what waits at it is a request on its way */
function gate() {
  let open!: () => void
  const closed = new Promise<void>((resolve) => {
    open = resolve
  })
  return { closed, open }
}

registerEndpoint('/api/stations', async (event) => {
  const query = record(event, 'stations')
  if (query.get('network') === 'mosmix')
    return { stations: [] }
  const outcome = await answer(query)
  if (outcome === 'outage' || outcome === 'timeout') {
    const status = outcome === 'outage' ? 503 : 504
    // asks for 30 s, which the app does not wait out: one request is one attempt
    if (status === 503)
      setHeader(event, 'retry-after', 30)
    setResponseStatus(event, status)
    return { type: 'urn:wetterdienst:problem:unavailable', title: 'Unavailable', status, detail: 'The server is busy.' }
  }
  if (outcome === 'gone') {
    setResponseStatus(event, 404)
    return { type: 'urn:wetterdienst:problem:not-found', title: 'Not Found', status: 404, detail: 'No such station.' }
  }
  if (outcome === 'empty')
    return { stations: [] }
  const id = query.get('stations')
  if (id)
    return { stations: byId[id] ? [byId[id]] : [] }
  // the ranked request: the position's (one station, Hamburg) and the town's (twenty, the nearest first)
  return { stations: query.get('rank') === '1' ? [HAMBURG] : [ANDECHS] }
})
registerEndpoint('/api/providers', () => providersAnswer())
registerEndpoint('/api/values', (event) => {
  const query = record(event, 'values')
  const station = query.get('stations') ?? ''
  const parameters = query.get('parameters') ?? ''
  return { values: parameters.startsWith('monthly/') ? summerValues(station) : dayValues(station, query.get('timestamp')) }
})

const TOWN = '/?lat=47.7610&lon=11.5596&placeName=Bad%20T%C3%B6lz&placeRegion=Bayern%2C%20Germany'
const NOT_FOUND = 'The place in the link was not found.'
const OUTAGE = 'The place could not be looked up just now.'

const mounted: Array<{ unmount: () => void }> = []
async function mountAsk(route: string) {
  const wrapper = await mountSuspended(AskTheWeather, { attachTo: document.body, route })
  mounted.push(wrapper)
  return wrapper
}
type Wrapper = Awaited<ReturnType<typeof mountAsk>>
const outageText = (wrapper: Wrapper) => wrapper.find('[data-testid="place-outage-text"]')
const retryButton = (wrapper: Wrapper) => wrapper.find('[data-testid="place-outage-retry"]')
const placeName = (wrapper: Wrapper) => wrapper.find('[data-testid="place-button"]').text()
/** The page after what is under way has been taken in */
async function settle() {
  await flushPromises()
  await flushPromises()
}

beforeEach(() => {
  answer = () => 'ok'
  usePlace().place.value = DEFAULT_PLACE
  useState('saved-places').value = { places: [], defaultId: null }
  localStorage.removeItem(PLACE_STORAGE_KEY)
})
afterEach(() => {
  mounted.splice(0).forEach(wrapper => wrapper.unmount())
  clearNuxtData()
  requests.length = 0
})

describe('the station of a link (?place=)', () => {
  it.each<[string, Outcome]>([['a 503', 'outage'], ['a 504', 'timeout']])('tells %s as the outage it is, with a Retry, and not as a place that is not there', async (_name, outcome) => {
    answer = () => outcome
    const wrapper = await mountAsk('/?place=01975&ask=season')
    await vi.waitFor(() => expect(outageText(wrapper).text()).toBe(OUTAGE))
    expect(retryButton(wrapper).text()).toBe('Retry')
    expect(wrapper.text()).not.toContain(NOT_FOUND)
    expect(wrapper.find('[data-testid="town-problem"]').exists()).toBe(false)
    // the place is not known, so the place before is not answered for: no answer is shown (as the station of the link is looked up, the panel of the place before is asked its values, which is not new)
    expect(wrapper.find('[data-testid="answer"]').exists()).toBe(false)
    expect(placeName(wrapper)).toContain('Kiel-Holtenau')
    // nor are the questions, which are worded for the place before, offered: none can be picked, and none is shown as asked
    const chips = wrapper.findAll('[data-testid="questions"] button')
    expect(chips).toHaveLength(5)
    for (const chip of chips) {
      expect(chip.attributes('aria-disabled')).toBe('true')
      expect(chip.attributes('aria-pressed')).toBe('false')
    }
    expect(wrapper.find('[data-testid="ask-idle"]').exists()).toBe(false)
  })

  it('keeps "not found" for a list that came back empty and for a 404, with no Retry', async () => {
    for (const outcome of ['empty', 'gone'] as const) {
      answer = () => outcome
      const wrapper = await mountAsk('/?place=01975')
      await vi.waitFor(() => expect(wrapper.text()).toContain(NOT_FOUND))
      expect(wrapper.find('[data-testid="place-outage"]').exists()).toBe(false)
      expect(retryButton(wrapper).exists()).toBe(false)
      wrapper.unmount()
      mounted.pop()
      requests.length = 0
      await navigateTo('/')
    }
  })

  it('is the place after a Retry that works: the notice goes, the focus goes to the place, and the questions are answered for it', async () => {
    answer = inTurn('outage', 'ok')
    const wrapper = await mountAsk('/?place=01975&ask=season')
    await vi.waitFor(() => expect(retryButton(wrapper).exists()).toBe(true))
    ;(retryButton(wrapper).element as HTMLElement).focus()
    await retryButton(wrapper).trigger('click')
    await vi.waitFor(() => expect(placeName(wrapper)).toContain('Hamburg-Fuhlsbüttel'))
    expect(wrapper.find('[data-testid="place-outage"]').exists()).toBe(false)
    expect(document.activeElement).toBe(wrapper.find('[data-testid="place-button"]').element)
    await vi.waitFor(() => expect(wrapper.find('[data-testid="answer-verdict"]').exists()).toBe(true))
    expect(asked('values').at(-1)!.query.get('stations')).toBe('01975')
    expect(asked('stations')).toHaveLength(2)
    // the questions can be picked again, and the one of the link is the one shown as asked
    const chips = wrapper.findAll('[data-testid="questions"] button')
    expect(chips.every(chip => chip.attributes('aria-disabled') === undefined)).toBe(true)
    expect(wrapper.find('[data-testid="question-season"]').attributes('aria-pressed')).toBe('true')
  })

  it('keeps the notice, and its button the focus, after a Retry that fails too, and says it again as a new alert', async () => {
    answer = () => 'outage'
    const wrapper = await mountAsk('/?place=01975')
    await vi.waitFor(() => expect(retryButton(wrapper).exists()).toBe(true))
    const first = outageText(wrapper).element
    const button = retryButton(wrapper).element as HTMLElement
    button.focus()
    await retryButton(wrapper).trigger('click')
    await vi.waitFor(() => expect(asked('stations')).toHaveLength(2))
    await vi.waitFor(() => expect(outageText(wrapper).exists()).toBe(true))
    // the same button, with the focus, and the text mounted anew so that a screen reader says it again
    expect(retryButton(wrapper).element).toBe(button)
    expect(document.activeElement).toBe(button)
    expect(outageText(wrapper).element).not.toBe(first)
    expect(wrapper.find('[data-testid="place-outage"]').attributes('aria-busy')).toBeUndefined()
  })

  it('asks once for two presses made while the first is under way, and keeps the notice meanwhile', async () => {
    answer = inTurn('outage')
    const wrapper = await mountAsk('/?place=01975')
    await vi.waitFor(() => expect(retryButton(wrapper).exists()).toBe(true))
    const held = gate()
    answer = () => held.closed.then(() => 'ok' as const)
    await retryButton(wrapper).trigger('click')
    await vi.waitFor(() => expect(asked('stations')).toHaveLength(2))
    expect(retryButton(wrapper).attributes('aria-busy')).toBe('true')
    expect(retryButton(wrapper).attributes('aria-disabled')).toBe('true')
    await retryButton(wrapper).trigger('click')
    await retryButton(wrapper).trigger('click')
    await settle()
    expect(asked('stations')).toHaveLength(2)
    held.open()
    await vi.waitFor(() => expect(placeName(wrapper)).toContain('Hamburg-Fuhlsbüttel'))
    expect(asked('stations')).toHaveLength(2)
  })

  it('is not told by an answer of a lookup that the reader has moved on from', async () => {
    const held = gate()
    answer = query => query.get('stations') === '01975' ? held.closed.then(() => 'outage' as const) : 'ok'
    const wrapper = await mountAsk('/?place=01975')
    await vi.waitFor(() => expect(asked('stations')).toHaveLength(1))
    await navigateTo('/?place=03987')
    await vi.waitFor(() => expect(placeName(wrapper)).toContain('Potsdam'))
    held.open()
    await settle()
    expect(wrapper.find('[data-testid="place-outage"]').exists()).toBe(false)
    expect(placeName(wrapper)).toContain('Potsdam')
  })

  it('takes the notice away when the reader makes another place the place', async () => {
    answer = query => query.get('stations') === '01975' ? 'outage' : 'ok'
    const wrapper = await mountAsk('/?place=01975')
    await vi.waitFor(() => expect(retryButton(wrapper).exists()).toBe(true))
    await navigateTo('/?place=03987')
    await vi.waitFor(() => expect(placeName(wrapper)).toContain('Potsdam'))
    expect(wrapper.find('[data-testid="place-outage"]').exists()).toBe(false)
  })
})

describe('a notice that the address or a later action has left behind', () => {
  it('goes with the link that named the place, and the answers of the place on the page come back', async () => {
    answer = query => query.get('stations') === '01975' ? 'outage' : 'ok'
    const wrapper = await mountAsk('/?place=01975&ask=season')
    await vi.waitFor(() => expect(retryButton(wrapper).exists()).toBe(true))
    expect(wrapper.find('[data-testid="answer"]').exists()).toBe(false)
    await navigateTo('/?ask=season')
    await vi.waitFor(() => expect(wrapper.find('[data-testid="place-outage"]').exists()).toBe(false))
    await vi.waitFor(() => expect(wrapper.find('[data-testid="answer-verdict"]').exists()).toBe(true))
  })

  it('goes where the link is back at the place that is shown, which needs no lookup', async () => {
    answer = query => query.get('stations') === '01975' ? 'outage' : 'ok'
    const wrapper = await mountAsk('/?place=01975&ask=season')
    await vi.waitFor(() => expect(retryButton(wrapper).exists()).toBe(true))
    await navigateTo(`/?place=${DEFAULT_PLACE.id}&ask=season`)
    await vi.waitFor(() => expect(wrapper.find('[data-testid="place-outage"]').exists()).toBe(false))
    await vi.waitFor(() => expect(wrapper.find('[data-testid="answer-verdict"]').exists()).toBe(true))
  })

  it('goes with the link that named the town', async () => {
    answer = () => 'outage'
    const wrapper = await mountAsk(`${TOWN}&ask=season`)
    await vi.waitFor(() => expect(retryButton(wrapper).exists()).toBe(true))
    await navigateTo('/?ask=season')
    await vi.waitFor(() => expect(wrapper.find('[data-testid="place-outage"]').exists()).toBe(false))
  })

  it('does not stay under way when the reader has chosen another place meanwhile: the notice goes at once, not when the request of the Retry has answered', async () => {
    answer = query => query.get('stations') === '01975' ? 'outage' : 'ok'
    const wrapper = await mountAsk('/?place=01975')
    await vi.waitFor(() => expect(retryButton(wrapper).exists()).toBe(true))
    const held = gate()
    answer = query => query.get('stations') === '01975' ? held.closed.then(() => 'outage' as const) : 'ok'
    await retryButton(wrapper).trigger('click')
    await vi.waitFor(() => expect(asked('stations')).toHaveLength(2))
    expect(wrapper.find('[data-testid="place-outage"]').exists()).toBe(true)
    await navigateTo('/?place=03987')
    await vi.waitFor(() => expect(placeName(wrapper)).toContain('Potsdam'))
    // the Retry's request is still held, and its notice is gone
    expect(wrapper.find('[data-testid="place-outage"]').exists()).toBe(false)
    held.open()
    await settle()
    expect(wrapper.find('[data-testid="place-outage"]').exists()).toBe(false)
    expect(placeName(wrapper)).toContain('Potsdam')
  })
})

describe('a new failure after a Retry that was overtaken', () => {
  it('says its text and has a Retry that can be pressed, while the old Retry\'s request is still held', async () => {
    answer = () => 'outage'
    const wrapper = await mountAsk('/?place=01975')
    await vi.waitFor(() => expect(retryButton(wrapper).exists()).toBe(true))
    const held = gate()
    answer = query => query.get('stations') === '01975' ? held.closed.then(() => 'outage' as const) : 'outage'
    await retryButton(wrapper).trigger('click')
    await vi.waitFor(() => expect(asked('stations')).toHaveLength(2))
    // the reader goes on to a town, whose lookup fails too
    await navigateTo(TOWN)
    await vi.waitFor(() => expect(outageText(wrapper).text()).toBe(OUTAGE))
    expect(retryButton(wrapper).attributes('aria-busy')).toBeUndefined()
    const before = asked('stations').length
    answer = () => 'ok'
    await retryButton(wrapper).trigger('click')
    await vi.waitFor(() => expect(asked('stations')).toHaveLength(before + 1))
    await vi.waitFor(() => expect(placeName(wrapper)).toContain('Bad Tölz'))
    held.open()
    await settle()
    expect(placeName(wrapper)).toContain('Bad Tölz')
    expect(wrapper.find('[data-testid="place-outage"]').exists()).toBe(false)
  })
})

describe('the town of a link', () => {
  it('tells an outage as that, without saying the town has no station, and a Retry looks the station up and answers for the town', async () => {
    answer = inTurn('outage', 'ok')
    const wrapper = await mountAsk(`${TOWN}&ask=season`)
    await vi.waitFor(() => expect(outageText(wrapper).text()).toBe(OUTAGE))
    expect(wrapper.find('[data-testid="town-problem"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="answer"]').exists()).toBe(false)
    expect(asked('values')).toEqual([])
    await retryButton(wrapper).trigger('click')
    await vi.waitFor(() => expect(placeName(wrapper)).toContain('Bad Tölz'))
    expect(usePlace().place.value).toMatchObject({ id: '00125', town: { station: { name: 'Andechs-Rothenfeld' } } })
    expect(wrapper.find('[data-testid="place-outage"]').exists()).toBe(false)
    await vi.waitFor(() => expect(wrapper.find('[data-testid="answer-verdict"]').exists()).toBe(true))
    // the same lookup, as the link's: by the town's position
    expect(asked('stations').every(request => request.query.get('latitude') === '47.761' && request.query.get('rank') === '20')).toBe(true)
  })

  it('keeps "no weather station" for a town whose list came back empty, with no Retry', async () => {
    answer = () => 'empty'
    const wrapper = await mountAsk(`${TOWN}&ask=season`)
    await vi.waitFor(() => expect(wrapper.find('[data-testid="town-problem"]').text()).toContain('No weather station could be found for Bad Tölz.'))
    expect(wrapper.find('[data-testid="place-outage"]').exists()).toBe(false)
  })

  it('stays the outage after a Retry that fails too, with one request for each press', async () => {
    answer = () => 'timeout'
    const wrapper = await mountAsk(TOWN)
    await vi.waitFor(() => expect(retryButton(wrapper).exists()).toBe(true))
    await retryButton(wrapper).trigger('click')
    await vi.waitFor(() => expect(asked('stations')).toHaveLength(2))
    await vi.waitFor(() => expect(outageText(wrapper).text()).toBe(OUTAGE))
    expect(wrapper.find('[data-testid="town-problem"]').exists()).toBe(false)
  })
})

describe('the reader\'s position', () => {
  function mockBrowser() {
    const getCurrentPosition = vi.fn((success: (position: unknown) => void) => success({ coords: { latitude: 53.6012, longitude: 10.0499 } }))
    Object.defineProperty(navigator, 'geolocation', { configurable: true, value: { getCurrentPosition } })
    Object.defineProperty(navigator, 'permissions', { configurable: true, value: { query: vi.fn(async () => ({ state: 'prompt' })) } })
    return getCurrentPosition
  }
  const clearLocation = () => clearNuxtState(['wd-location-position', 'wd-location-failure', 'wd-location-busy', 'wd-location-remember', 'wd-location-not-kept', 'wd-location-not-kept-count', 'wd-location-withdrawn', 'wd-location-checking', 'wd-location-loaded'])
  beforeEach(clearLocation)
  afterEach(() => {
    delete (navigator as any).geolocation
    delete (navigator as any).permissions
    clearLocation()
  })
  const locate = (wrapper: Wrapper) => wrapper.find('[data-testid="use-my-location-button"]')

  it('tells an outage as that, keeps the place before, and a Retry asks for the station of the same position again', async () => {
    const getCurrentPosition = mockBrowser()
    answer = inTurn('outage', 'ok')
    const wrapper = await mountAsk('/')
    await locate(wrapper).trigger('click')
    await vi.waitFor(() => expect(outageText(wrapper).text()).toBe(OUTAGE))
    // the place before stays, and the answer of the nearest-station text of the position's own is not the problem it told before
    expect(placeName(wrapper)).toContain('Kiel-Holtenau')
    expect(wrapper.find('[data-testid="use-my-location-problem"]').exists()).toBe(false)
    await retryButton(wrapper).trigger('click')
    await vi.waitFor(() => expect(placeName(wrapper)).toContain('Hamburg-Fuhlsbüttel'))
    expect(wrapper.find('[data-testid="place-outage"]').exists()).toBe(false)
    // the browser was asked once: the Retry repeats the lookup of the station, for the position that was given
    expect(getCurrentPosition).toHaveBeenCalledTimes(1)
    const [first, second] = asked('stations')
    expect(Object.fromEntries(second!.query)).toEqual(Object.fromEntries(first!.query))
  })

  it('keeps its own text for a list that came back empty, with no Retry', async () => {
    mockBrowser()
    answer = () => 'empty'
    const wrapper = await mountAsk('/')
    await locate(wrapper).trigger('click')
    await vi.waitFor(() => expect(wrapper.find('[data-testid="use-my-location-problem"]').text()).toBe('No station was found near your position.'))
    expect(wrapper.find('[data-testid="place-outage"]').exists()).toBe(false)
  })

  it('takes the notice away when the position is forgotten', async () => {
    mockBrowser()
    answer = () => 'outage'
    const wrapper = await mountAsk('/')
    await locate(wrapper).trigger('click')
    await vi.waitFor(() => expect(retryButton(wrapper).exists()).toBe(true))
    // what "forget" does to the position (`useMyLocation`): the notice of its lookup goes with it
    useMyLocation().position.value = null
    await vi.waitFor(() => expect(wrapper.find('[data-testid="place-outage"]').exists()).toBe(false))
  })
})

describe('a saved town', () => {
  const toelz = { kind: 'town' as const, name: 'Bad Tölz', region: 'Bayern, Germany', latitude: 47.761, longitude: 11.5596 }
  const items = () => [...document.body.querySelectorAll<HTMLElement>('[role="menuitem"]')]
  beforeEach(() => {
    clearNuxtState('saved-places')
    clearNuxtState('saved-places-kept')
    clearNuxtState('saved-places-hosts')
    clearNuxtState('place')
    useToast().clear()
    usePlace().place.value = DEFAULT_PLACE
  })

  it('chosen from the list: an outage is told as that, and a Retry makes it the place and the default, as the choice would have', async () => {
    useSavedPlaces().save({ kind: 'station', name: 'Hamburg-Fuhlsbüttel', region: 'Hamburg', latitude: 53.63, longitude: 10, station: { provider: 'dwd', network: 'observation', id: '01975' } } as never)
    useSavedPlaces().save(toelz as never)
    const saved = useSavedPlaces()
    answer = inTurn('outage', 'ok')
    const wrapper = await mountAsk('/')
    await wrapper.find('[data-testid="saved-places-button"]').trigger('keydown', { key: 'Enter' })
    await vi.waitFor(() => expect(items().length).toBeGreaterThan(0))
    items().find(entry => entry.textContent?.includes('Bad Tölz'))!.click()
    await vi.waitFor(() => expect(outageText(wrapper).text()).toBe(OUTAGE))
    expect(wrapper.find('[data-testid="town-problem"]').exists()).toBe(false)
    // the choice that failed made nothing the default, and wrote nothing into the link
    expect(saved.defaultPlace.value?.name).not.toBe('Bad Tölz')
    expect(useRoute().fullPath).not.toContain('placeName')
    await retryButton(wrapper).trigger('click')
    await vi.waitFor(() => expect(placeName(wrapper)).toContain('Bad Tölz'))
    expect(saved.defaultPlace.value?.name).toBe('Bad Tölz')
    await vi.waitFor(() => expect(useRoute().fullPath).toContain('placeName=Bad'))
    expect(wrapper.find('[data-testid="place-outage"]').exists()).toBe(false)
  })

  it('the default of the page\'s start: an outage is told as that, and a Retry makes it the place', async () => {
    useSavedPlaces().save(toelz as never)
    clearNuxtState('place')
    answer = inTurn('outage', 'ok')
    const wrapper = await mountAsk('/?ask=season')
    await vi.waitFor(() => expect(outageText(wrapper).text()).toBe(OUTAGE))
    expect(wrapper.find('[data-testid="town-problem"]').exists()).toBe(false)
    // the button names the place that is the place, not the one that is being looked up
    expect(placeName(wrapper)).not.toContain('Bad Tölz')
    await retryButton(wrapper).trigger('click')
    await vi.waitFor(() => expect(usePlace().place.value).toMatchObject({ name: 'Bad Tölz', id: '00125' }))
    expect(wrapper.find('[data-testid="place-outage"]').exists()).toBe(false)
  })
})

// The station of a link is looked up before anything is answered (GH-4981): until it has answered, the page shows the place before (the default), which is not the one the link asks
// about, so nothing is asked for it and no answer is drawn: the answers are the link's place's, or none (as a town of a link is held, `townPending`).
describe('the station of a link while it is looked up', () => {
  it('answers nothing for the place before, and answers for the link\'s place once it is in', async () => {
    const lookup = gate()
    answer = async (): Promise<Outcome> => {
      await lookup.closed
      return 'ok'
    }
    const wrapper = await mountAsk('/?place=01975&ask=season')
    await vi.waitFor(() => expect(asked('stations').length).toBeGreaterThan(0))
    await settle()
    // no panel, no question about the place before, and none of the request for its values
    expect(wrapper.find('[data-testid="answer"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="ask-idle"]').exists()).toBe(false)
    expect(asked('values')).toHaveLength(0)
    expect(placeName(wrapper)).toContain('Kiel-Holtenau')
    lookup.open()
    await vi.waitFor(() => expect(placeName(wrapper)).toContain('Hamburg-Fuhlsbüttel'))
    await vi.waitFor(() => expect(wrapper.find('[data-testid="answer"]').exists()).toBe(true))
    await vi.waitFor(() => expect(asked('values').length).toBeGreaterThan(0))
    // every request for values was for the link's station, none for the default's
    expect(new Set(asked('values').map(request => request.query.get('stations')))).toEqual(new Set(['01975']))
  })

  it('answers for the place the reader picks while the link\'s is looked up, and not for the link\'s', async () => {
    const lookup = gate()
    answer = async (): Promise<Outcome> => {
      await lookup.closed
      return 'ok'
    }
    const wrapper = await mountAsk('/?place=01975&ask=season')
    await vi.waitFor(() => expect(asked('stations').length).toBeGreaterThan(0))
    // the reader picks a place of the dialog, or a saved one: the lookup is overtaken, and what holds the answers goes with it
    await (wrapper.vm as any).onPlace({ id: '03987' })
    lookup.open()
    await vi.waitFor(() => expect(placeName(wrapper)).toContain('Potsdam'))
    await vi.waitFor(() => expect(wrapper.find('[data-testid="answer"]').exists()).toBe(true))
  })

  // the route does not change where the reader picks the station the link names, so nothing else looks it up again (GH-5011)
  it('looks up the link\'s own station again where the reader picks it while it is looked up, and does not answer for the place before', async () => {
    const lookups = [gate(), gate()]
    let calls = 0
    answer = async (): Promise<Outcome> => {
      await lookups[calls++]!.closed
      return 'ok'
    }
    const wrapper = await mountAsk('/?place=01975&ask=season')
    await vi.waitFor(() => expect(asked('stations')).toHaveLength(1))
    await (wrapper.vm as any).onPlace({ id: '01975' })
    await vi.waitFor(() => expect(asked('stations')).toHaveLength(2))
    await settle()
    expect(wrapper.find('[data-testid="answer"]').exists()).toBe(false)
    expect(asked('values')).toHaveLength(0)
    lookups.forEach(lookup => lookup.open())
    await vi.waitFor(() => expect(placeName(wrapper)).toContain('Hamburg-Fuhlsbüttel'))
    await vi.waitFor(() => expect(asked('values').length).toBeGreaterThan(0))
    expect(new Set(asked('values').map(request => request.query.get('stations')))).toEqual(new Set(['01975']))
  })

  it.each<[string, Outcome]>([['a lookup that no answer came to', 'outage'], ['a station that was not found', 'empty']])('looks up the link\'s own station again where the reader picks it after %s', async (_name, outcome) => {
    answer = inTurn(outcome, 'ok')
    const wrapper = await mountAsk('/?place=01975&ask=season')
    await vi.waitFor(() => expect(wrapper.find('[data-testid="place-outage"]').exists() || wrapper.text().includes(NOT_FOUND)).toBe(true))
    await (wrapper.vm as any).onPlace({ id: '01975' })
    await vi.waitFor(() => expect(placeName(wrapper)).toContain('Hamburg-Fuhlsbüttel'))
    expect(wrapper.find('[data-testid="place-outage"]').exists()).toBe(false)
    expect(wrapper.text()).not.toContain(NOT_FOUND)
    await vi.waitFor(() => expect(asked('values').at(-1)?.query.get('stations')).toBe('01975'))
  })

  it('has the answers back when a lookup that no answer came to has its Retry, and not before', async () => {
    answer = inTurn('outage', 'ok')
    const wrapper = await mountAsk('/?place=01975&ask=season')
    await vi.waitFor(() => expect(retryButton(wrapper).exists()).toBe(true))
    expect(wrapper.find('[data-testid="answer"]').exists()).toBe(false)
    await retryButton(wrapper).trigger('click')
    await vi.waitFor(() => expect(wrapper.find('[data-testid="answer"]').exists()).toBe(true))
  })
})

// A lookup that no answer came to is asked again when the connection returns (GH-4866), once, as its Retry would
describe('the lookup of a place when the connection returns', () => {
  it('asks again, once, and has the place; not when nothing failed', async () => {
    answer = inTurn('outage', 'ok')
    const wrapper = await mountAsk('/?place=01975&ask=season')
    await vi.waitFor(() => expect(retryButton(wrapper).exists()).toBe(true))
    expect(asked('stations')).toHaveLength(1)
    window.dispatchEvent(new Event('online'))
    window.dispatchEvent(new Event('online'))
    await vi.waitFor(() => expect(placeName(wrapper)).toContain('Hamburg-Fuhlsbüttel'))
    expect(asked('stations')).toHaveLength(2)
    window.dispatchEvent(new Event('online'))
    await settle()
    expect(asked('stations')).toHaveLength(2)
  })
})

// The reader who goes back while the link's place is still looked up is not held for it
describe('a link left while its place is looked up', () => {
  it.each<[string, string]>([['station', '/?place=01975&ask=season'], ['town', `${TOWN}&ask=season`]])('gives the answers of the place shown back, and drops the late answer of a %s', async (_name, link) => {
    const held = gate()
    answer = async (): Promise<Outcome> => {
      await held.closed
      return 'ok'
    }
    const wrapper = await mountAsk('/?ask=season')
    const router = useRouter()
    await vi.waitFor(() => expect(wrapper.find('[data-testid="answer"]').exists()).toBe(true))
    const before = placeName(wrapper)
    await router.push(link)
    await vi.waitFor(() => expect(wrapper.find('[data-testid="ask-looking"]').exists()).toBe(true))
    await router.push('/?ask=season')
    await vi.waitFor(() => expect(wrapper.find('[data-testid="answer"]').exists()).toBe(true))
    held.open()
    await settle()
    expect(placeName(wrapper)).toBe(before)
  })
})

// While a link's place is looked up, the questions of the place before are held as after a lookup that failed, and the answer's place says that it is worked out
describe('the questions while the place of a link is looked up', () => {
  const chips = (wrapper: Wrapper) => wrapper.findAll('[data-testid="questions"] button')
  const looking = (wrapper: Wrapper) => wrapper.find('[data-testid="ask-looking"]')
  const held = (wrapper: Wrapper) => chips(wrapper).filter(chip => chip.attributes('aria-disabled') === 'true')

  it.each<[string, string]>([['a station', '/?place=01975&ask=season'], ['a town', `${TOWN}&ask=season`]])('holds them for %s, none pressed, with the loading line, keeps the focus, and answers the link\'s question', async (_name, link) => {
    const waiting = gate()
    answer = () => waiting.closed.then(() => 'ok' as const)
    const wrapper = await mountAsk(link)
    const rain = wrapper.find('[data-testid="question-rain"]').element as HTMLElement
    rain.focus()
    // nothing flashes for the first moment
    expect(held(wrapper)).toHaveLength(0)
    await vi.waitFor(() => expect(looking(wrapper).text()).toBe('Working out the answer …'))
    expect(held(wrapper)).toHaveLength(5)
    expect(chips(wrapper).every(chip => chip.attributes('aria-pressed') === 'false')).toBe(true)
    expect(wrapper.find('[data-testid="ask-idle"]').exists()).toBe(false)
    expect(document.activeElement).toBe(rain)
    // a press of a held question does nothing
    await wrapper.find('[data-testid="question-rain"]').trigger('click')
    await settle()
    expect(useRoute().query.ask).toBe('season')
    waiting.open()
    await vi.waitFor(() => expect(wrapper.find('[data-testid="answer"]').exists()).toBe(true))
    expect(looking(wrapper).exists()).toBe(false)
    expect(held(wrapper)).toHaveLength(0)
    expect(wrapper.find('[data-testid="question-season"]').attributes('aria-pressed')).toBe('true')
    expect(document.activeElement).toBe(rain)
  })

  it('shows neither for a lookup that is answered at once', async () => {
    const seen: string[] = []
    const observer = new MutationObserver(() => {
      if (document.querySelector('[data-testid="ask-looking"], [data-testid="questions"] [aria-disabled="true"]'))
        seen.push('held')
    })
    observer.observe(document.body, { subtree: true, childList: true, attributes: true })
    onTestFinished(() => observer.disconnect())
    const wrapper = await mountAsk('/?place=01975&ask=season')
    await vi.waitFor(() => expect(wrapper.find('[data-testid="answer"]').exists()).toBe(true))
    // past the moment after which a slow lookup is shown: the timer went with the answer
    await new Promise(resolve => setTimeout(resolve, 400))
    expect(seen).toEqual([])
  })

  it('keeps the focus on a question through a lookup that fails', async () => {
    const waiting = gate()
    answer = () => waiting.closed.then(() => 'outage' as const)
    const wrapper = await mountAsk('/?place=01975')
    const rain = wrapper.find('[data-testid="question-rain"]').element as HTMLElement
    rain.focus()
    waiting.open()
    await vi.waitFor(() => expect(outageText(wrapper).text()).toBe(OUTAGE))
    expect(held(wrapper)).toHaveLength(5)
    expect(looking(wrapper).exists()).toBe(false)
    expect(document.activeElement).toBe(rain)
  })
})
