import type { VueWrapper } from '@vue/test-utils'
import { mountSuspended, registerEndpoint } from '@nuxt/test-utils/runtime'
import { flushPromises } from '@vue/test-utils'
import { setResponseStatus } from 'h3'
import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest'
import { defineComponent, h, ref, shallowRef } from 'vue'
import { clearNuxtState } from '#app'
import StationPicker from '~/components/StationPicker.vue'
import { LOCATION_STORAGE_KEY } from '~/utils/geolocation'
import { CATALOGUE_TIMEOUT_MS } from '~/utils/within-deadline'
import { LOCATION_STATE } from '../fixtures/state'

// "Use my location" in the station picker (GH-3651): the button under the toggle, the nearest station that the ranked
// `stations` request answers (or the list in hand, for the stripes), picked as the search would pick it, its distance
// told in a live region, and a refusal told in another. The browser's APIs are mocks, the backend is an endpoint.

vi.mock('~/components/MapStations.vue', async () => {
  const { defineComponent: define, h: render } = await import('vue')
  return { __esModule: true, default: define({ name: 'MapStationsStub', render: () => render('div', { class: 'leaflet-container' }) }) }
})

const berlin = { station_id: '00433', name: 'Berlin-Tempelhof', region: 'Berlin', latitude: 52.47, longitude: 13.4 }
const potsdam = { station_id: '03987', name: 'Potsdam', region: 'Brandenburg', latitude: 52.38, longitude: 13.06 }
const hamburg = { station_id: '01975', name: 'Hamburg-Fuhlsbüttel', region: 'Hamburg', latitude: 53.63, longitude: 10.0 }
const stations = [berlin, potsdam, hamburg]

const requests: URLSearchParams[] = []
let answer: unknown = { stations: [berlin] }
let failing = false
/** An answer that is held back until the test lets it go: a lookup that is on its way */
let hold: Promise<void> | null = null
registerEndpoint('/api/stations', async (event) => {
  requests.push(new URL(event.path, 'http://localhost').searchParams)
  if (hold)
    await hold
  if (failing) {
    setResponseStatus(event, 404)
    return { type: 'urn:wetterdienst:problem:not-found', title: 'Not Found', status: 404, detail: 'Not Found' }
  }
  return answer
})

type Props = Record<string, any>

function mockBrowser(options: { fix?: { latitude: number, longitude: number }, code?: number, permission?: PermissionState }) {
  const getCurrentPosition = vi.fn((success: (position: unknown) => void, failure: (error: unknown) => void) => {
    if (options.code)
      failure({ code: options.code })
    else
      success({ coords: options.fix ?? { latitude: 52.5234, longitude: 13.4111 } })
  })
  Object.defineProperty(navigator, 'geolocation', { configurable: true, value: { getCurrentPosition } })
  Object.defineProperty(navigator, 'permissions', { configurable: true, value: { query: vi.fn(async () => ({ state: options.permission ?? 'prompt' })) } })
  return getCurrentPosition
}

beforeEach(() => {
  clearNuxtState(LOCATION_STATE)
  requests.length = 0
  answer = { stations: [berlin] }
  failing = false
  hold = null
})
afterEach(() => {
  delete (navigator as any).geolocation
  delete (navigator as any).permissions
  vi.unstubAllGlobals()
  clearNuxtState(LOCATION_STATE)
})

async function mountPage(props: Props = {}) {
  const picked = ref<typeof stations>(props.selected ?? [])
  const Host = defineComponent({
    setup: () => () => h(StationPicker as any, {
      'tool': 'explorer',
      stations,
      'multiple': true,
      ...props,
      'selected': picked.value,
      'onUpdate:selected': (value: typeof stations) => {
        picked.value = value
      },
    }),
  })
  const wrapper = await mountSuspended(Host, { attachTo: document.body })
  onTestFinished(() => wrapper.unmount())
  return { wrapper, picked }
}

const button = (wrapper: VueWrapper) => wrapper.find('[data-testid="use-my-location-button"]')
const status = (wrapper: VueWrapper) => wrapper.find('[data-testid="use-my-location-status"]')
const problem = (wrapper: VueWrapper) => wrapper.find('[data-testid="use-my-location-problem"]')
// the search that the toggle controls: the one place of the choice, in list mode
const search = (wrapper: VueWrapper) => wrapper.find(`[id="${wrapper.find('[role="radio"]').attributes('aria-controls')}"] button`)
const remember = (wrapper: VueWrapper) => wrapper.find('[data-testid="use-my-location-remember"] button[role="checkbox"], button[role="checkbox"]')
const chips = (wrapper: VueWrapper) => wrapper.findAll('[data-station-chip]').map(chip => chip.text())
const query = { provider: 'dwd', network: 'observation', parameters: 'daily/climate_summary' }

describe('the button', () => {
  it('is not there without `locate`: a picker that has no way to rank by position offers none', async () => {
    const { wrapper } = await mountPage()
    expect(wrapper.find('[data-testid="use-my-location"]').exists()).toBe(false)
  })

  it('is a real button with a text label, in the picker\'s own place under the toggle, hidden in print', async () => {
    mockBrowser({})
    const { wrapper } = await mountPage({ locate: query })
    const element = button(wrapper).element
    expect(element.tagName).toBe('BUTTON')
    expect(element.getAttribute('type')).toBe('button')
    expect(button(wrapper).text()).toBe('Use my location')
    expect(element.closest('[data-print="hide"]')).not.toBeNull()
  })

  it('asks the browser for nothing until it is pressed, and nothing of the backend', async () => {
    const getCurrentPosition = mockBrowser({})
    await mountPage({ locate: query })
    expect(getCurrentPosition).not.toHaveBeenCalled()
    expect(requests).toEqual([])
  })

  it('shows only the button at first, and after a press the note of what is done with the position and a box for keeping it that is not ticked', async () => {
    mockBrowser({})
    const { wrapper, picked } = await mountPage({ locate: query })
    expect(wrapper.find('[data-testid="use-my-location"]').text()).not.toContain('Rounded to about 1 km')
    expect(remember(wrapper).exists()).toBe(false)

    await button(wrapper).trigger('click')
    await vi.waitFor(() => expect(picked.value).toEqual([berlin]))
    expect(wrapper.find('[data-testid="use-my-location"]').text()).toContain('Rounded to about 1 km')
    expect(remember(wrapper).attributes('aria-checked')).toBe('false')
  })
})

describe('a press, with a ranked request', () => {
  it('sends the rounded position as the coordinates of the `stations` request, ranked by one, and picks the station', async () => {
    mockBrowser({ fix: { latitude: 52.523401, longitude: 13.411199 } })
    const { wrapper, picked } = await mountPage({ locate: query })

    await button(wrapper).trigger('click')
    await vi.waitFor(() => expect(picked.value).toEqual([berlin]))

    expect(requests).toHaveLength(1)
    expect(Object.fromEntries(requests[0]!)).toEqual({ ...query, latitude: '52.52', longitude: '13.41', rank: '1' })
    expect(chips(wrapper)).toEqual(['Berlin-Tempelhof (00433) ×'])
  })

  it('tells the distance of the station in a polite live region', async () => {
    mockBrowser({ fix: { latitude: 52.47, longitude: 13.5 } })
    const { wrapper } = await mountPage({ locate: query })
    await button(wrapper).trigger('click')
    await vi.waitFor(() => expect(status(wrapper).text()).not.toBe(''))
    // 0.1 degree of longitude at 52.5 N is 6.8 km
    expect(status(wrapper).text()).toBe('Nearest station: Berlin-Tempelhof (00433), 6.8 km from your position.')
    expect(status(wrapper).attributes('role')).toBe('status')
    expect(status(wrapper).attributes('aria-live')).toBe('polite')
    expect(problem(wrapper).exists()).toBe(false)
  })

  it('adds the station to those picked for several, and replaces the one before for one', async () => {
    mockBrowser({})
    const several = await mountPage({ locate: query, selected: [hamburg] })
    await button(several.wrapper).trigger('click')
    await vi.waitFor(() => expect(several.picked.value.map(station => station.station_id)).toEqual(['01975', '00433']))

    const one = await mountPage({ locate: query, multiple: false, selected: [hamburg] })
    await button(one.wrapper).trigger('click')
    await vi.waitFor(() => expect(one.picked.value.map(station => station.station_id)).toEqual(['00433']))
  })

  it('leaves the other picks as they are where the nearest station is picked already, for several', async () => {
    mockBrowser({})
    const { wrapper, picked } = await mountPage({ locate: query, selected: [hamburg, berlin] })
    await button(wrapper).trigger('click')
    await vi.waitFor(() => expect(status(wrapper).text()).toContain('Berlin-Tempelhof'))
    expect(picked.value.map(station => station.station_id)).toEqual(['01975', '00433'])
  })

  it('drops the answer of a lookup that was made for another dataset or network: it is not a station of this one', async () => {
    mockBrowser({})
    let release!: () => void
    hold = new Promise((resolve) => {
      release = resolve
    })
    const locate = ref<Record<string, string>>(query)
    const picked = ref<typeof stations>([])
    const Host = defineComponent({
      setup: () => () => h(StationPicker as any, {
        'tool': 'explorer',
        stations,
        'multiple': true,
        'locate': locate.value,
        'selected': picked.value,
        'onUpdate:selected': (value: typeof stations) => {
          picked.value = value
        },
      }),
    })
    const wrapper = await mountSuspended(Host, { attachTo: document.body })
    onTestFinished(() => wrapper.unmount())

    await button(wrapper).trigger('click')
    await vi.waitFor(() => expect(requests).toHaveLength(1))
    // the reader chooses another dataset while the answer is on its way
    locate.value = { ...query, parameters: 'hourly/temperature_air' }
    await vi.waitFor(() => expect(button(wrapper).attributes('aria-busy')).toBe('false'))
    release()
    await new Promise(resolve => setTimeout(resolve, 50))
    expect(picked.value).toEqual([])
    expect(status(wrapper).text()).toBe('')
  })

  it('keeps the status region in the tree while it is empty, so that what fills it is announced', async () => {
    mockBrowser({})
    const { wrapper } = await mountPage({ locate: query })
    const classes = status(wrapper).classes()
    expect(classes).toContain('empty:sr-only')
    expect(classes).not.toContain('empty:hidden')
    expect(classes).not.toContain('hidden')
  })

  it('has a link to the section of the privacy policy beside its note', async () => {
    mockBrowser({})
    const { wrapper } = await mountPage({ locate: query })
    // the note and its link come with the box, after a press
    await button(wrapper).trigger('click')
    await vi.waitFor(() => expect(wrapper.find('[data-testid="use-my-location-privacy"]').exists()).toBe(true))
    const link = wrapper.find('[data-testid="use-my-location-privacy"]')
    expect(link.text()).toBe('More in the privacy policy')
    expect(link.attributes('href')).toBe('/datenschutz#location')
    // the note that describes the button holds the link
    expect(wrapper.find(`[id="${button(wrapper).attributes('aria-describedby')}"]`).element.contains(link.element)).toBe(true)
  })

  it('does not pick a station twice', async () => {
    mockBrowser({})
    const { wrapper, picked } = await mountPage({ locate: query, selected: [berlin] })
    await button(wrapper).trigger('click')
    await vi.waitFor(() => expect(status(wrapper).text()).not.toBe(''))
    expect(picked.value).toEqual([berlin])
  })

  it('tells where no station is near, in the alert region', async () => {
    mockBrowser({})
    answer = { stations: [] }
    const { wrapper, picked } = await mountPage({ locate: query })
    await button(wrapper).trigger('click')
    await vi.waitFor(() => expect(problem(wrapper).text()).toBe('No station was found near your position.'))
    expect(problem(wrapper).attributes('role')).toBe('alert')
    expect(picked.value).toEqual([])
  })

  it('tells a lookup that fails, and leaves the search as it was', async () => {
    mockBrowser({})
    failing = true
    onTestFinished(() => {
      failing = false
    })
    const { wrapper, picked } = await mountPage({ locate: query })
    await button(wrapper).trigger('click')
    await vi.waitFor(() => expect(problem(wrapper).text()).toBe('The nearest station could not be looked up. Try again, or use the search.'))
    expect(picked.value).toEqual([])
    expect(search(wrapper).exists()).toBe(true)
  })
})

describe('a press, with the list in hand', () => {
  it('picks the nearest of the stations the picker holds and sends nothing', async () => {
    mockBrowser({ fix: { latitude: 53.6, longitude: 10.05 } })
    const { wrapper, picked } = await mountPage({ locate: 'list' })
    await button(wrapper).trigger('click')
    await vi.waitFor(() => expect(picked.value).toEqual([hamburg]))
    expect(requests).toEqual([])
    expect(status(wrapper).text()).toMatch(/^Nearest station: Hamburg-Fuhlsbüttel \(01975\), \d/)
  })

  // the rules of a saved place (GH-4848): a station that still reports, and one within reach, or none
  it('passes over a station that stopped reporting for one that still does', async () => {
    mockBrowser({ fix: { latitude: 53.6, longitude: 10.05 } })
    const closed = { station_id: '09999', name: 'Closed', region: 'Hamburg', latitude: 53.6, longitude: 10.05, end_timestamp: '2001-01-01T00:00:00+00:00' }
    const { wrapper, picked } = await mountPage({ locate: 'list', stations: [closed, hamburg] })
    await button(wrapper).trigger('click')
    await vi.waitFor(() => expect(picked.value).toEqual([hamburg]))
  })

  it('picks none where the nearest one that reports is beyond the reach, and says so with the nearest', async () => {
    mockBrowser({ fix: { latitude: 48.14, longitude: 11.58 } })
    const { wrapper, picked } = await mountPage({ locate: 'list', stations: [berlin, potsdam] })
    await button(wrapper).trigger('click')
    await vi.waitFor(() => expect(problem(wrapper).text()).toMatch(/^No station is within 50 km of your position\. The nearest, Potsdam \(03987\), is [\d,]+ km away, so it is not picked\.$/))
    expect(picked.value).toEqual([])
    expect(status(wrapper).text()).toBe('')
  })

  // GH-5078: what is asked before the list is in waits for it
  async function pressWhileLoading(failed = ref(false)) {
    mockBrowser({ fix: { latitude: 53.6, longitude: 10.05 } })
    const loading = ref(true)
    const list = shallowRef<typeof stations>([])
    const mounted = await mountPage({
      locate: 'list',
      get loading() {
        return loading.value
      },
      get stations() {
        return list.value
      },
      get error() {
        return failed.value
      },
    })
    await button(mounted.wrapper).trigger('click')
    await flushPromises()
    return { ...mounted, loading, list }
  }

  it('waits for a list that is on its way, and picks from it once it is in', async () => {
    const { wrapper, picked, loading, list } = await pressWhileLoading()
    expect(status(wrapper).text()).toBe('Loading stations …')
    expect(problem(wrapper).exists()).toBe(false)
    list.value = stations
    loading.value = false
    await vi.waitFor(() => expect(picked.value).toEqual([hamburg]))
    expect(status(wrapper).text()).toMatch(/^Nearest station: Hamburg-Fuhlsbüttel/)
  })

  it('says that the list could not be loaded where it could not, and picks none', async () => {
    const failed = ref(false)
    const { wrapper, picked, loading } = await pressWhileLoading(failed)
    failed.value = true
    loading.value = false
    await vi.waitFor(() => expect(problem(wrapper).text()).not.toBe(''))
    expect(problem(wrapper).text()).not.toBe('No station was found near your position.')
    expect(status(wrapper).text()).toBe('')
    expect(picked.value).toEqual([])
  })

  it('drops the line of the nearest station where the list changes', async () => {
    mockBrowser({ fix: { latitude: 53.6, longitude: 10.05 } })
    const list = shallowRef(stations)
    const { wrapper } = await mountPage({
      locate: 'list',
      get stations() {
        return list.value
      },
    })
    await button(wrapper).trigger('click')
    await vi.waitFor(() => expect(status(wrapper).text()).toContain('Nearest station'))
    list.value = [berlin]
    await flushPromises()
    expect(status(wrapper).text()).toBe('')
  })

  it('takes the word of a station too far back with another network or another list', async () => {
    mockBrowser({ fix: { latitude: 48.14, longitude: 11.58 } })
    const list = shallowRef([potsdam])
    const { wrapper } = await mountPage({
      locate: 'list',
      get stations() {
        return list.value
      },
    })
    await button(wrapper).trigger('click')
    await vi.waitFor(() => expect(problem(wrapper).text()).toContain('is not picked'))
    list.value = [berlin]
    await flushPromises()
    expect(wrapper.text()).not.toContain('is not picked')
  })

  it('keeps the word of a station too far where the page hands the same network in anew', async () => {
    mockBrowser({ fix: { latitude: 48.14, longitude: 11.58 } })
    const rendered = shallowRef(0)
    const stations = [potsdam]
    const { wrapper } = await mountPage({
      locate: 'list',
      stations,
      get network() {
        return { provider: 'dwd', network: 'observation', rendered: rendered.value }
      },
    })
    await button(wrapper).trigger('click')
    await vi.waitFor(() => expect(problem(wrapper).text()).toContain('is not picked'))
    rendered.value++
    await flushPromises()
    expect(problem(wrapper).text()).toContain('is not picked')
  })

  it('tells that no station is near where all of them have stopped', async () => {
    mockBrowser({ fix: { latitude: 53.6, longitude: 10.05 } })
    const { wrapper, picked } = await mountPage({ locate: 'list', stations: [{ ...hamburg, end_timestamp: '2001-01-01T00:00:00+00:00' }] })
    await button(wrapper).trigger('click')
    await vi.waitFor(() => expect(problem(wrapper).text()).toBe('No station was found near your position.'))
    expect(picked.value).toEqual([])
  })

  it('tells where the list has no station with a position', async () => {
    mockBrowser({})
    const { wrapper } = await mountPage({ locate: 'list', stations: [{ station_id: '1', name: 'No place', region: null, latitude: null, longitude: null }] })
    await button(wrapper).trigger('click')
    await vi.waitFor(() => expect(problem(wrapper).text()).toBe('No station was found near your position.'))
  })
})

describe('a refusal', () => {
  it('is announced in the alert region, with the way to allow it, and the search is still there', async () => {
    const getCurrentPosition = mockBrowser({ code: 1 })
    const { wrapper, picked } = await mountPage({ locate: query })
    await button(wrapper).trigger('click')
    await vi.waitFor(() => expect(problem(wrapper).text()).toContain('Your browser blocks location for this site'))
    expect(getCurrentPosition).toHaveBeenCalledTimes(1)
    expect(problem(wrapper).attributes('role')).toBe('alert')
    expect(problem(wrapper).text()).toContain('set Location to Allow')
    expect(requests).toEqual([])
    expect(picked.value).toEqual([])
    expect(search(wrapper).exists()).toBe(true)
  })

  it('that the browser reports as denied already is not asked for again, and is told the same', async () => {
    const getCurrentPosition = mockBrowser({ permission: 'denied' })
    const { wrapper } = await mountPage({ locate: query })
    await button(wrapper).trigger('click')
    await vi.waitFor(() => expect(problem(wrapper).text()).toContain('set Location to Allow'))
    expect(getCurrentPosition).not.toHaveBeenCalled()
    expect(requests).toEqual([])
  })

  it.each([
    [3, 'Finding your position took too long. Press the button to try again, or use the search.'],
    [2, 'Your position could not be found. Use the search instead.'],
  ])('with the browser\'s code %i is told as the text says', async (code, text) => {
    mockBrowser({ code })
    const { wrapper } = await mountPage({ locate: query })
    await button(wrapper).trigger('click')
    await vi.waitFor(() => expect(problem(wrapper).text()).toBe(text))
  })

  it('is told for a browser without geolocation, which the button does not hide', async () => {
    Object.defineProperty(navigator, 'geolocation', { configurable: true, value: undefined })
    const { wrapper } = await mountPage({ locate: query })
    await button(wrapper).trigger('click')
    await vi.waitFor(() => expect(problem(wrapper).text()).toBe('This browser cannot tell your position. Use the search instead.'))
  })
})

describe('"remember"', () => {
  it('keeps the rounded position in the browser when ticked after the press, and shows the Stored control, with a way to forget it', async () => {
    mockBrowser({ fix: { latitude: 52.523401, longitude: 13.411199 } })
    const { wrapper } = await mountPage({ locate: query })

    await button(wrapper).trigger('click')
    await vi.waitFor(() => expect(remember(wrapper).exists()).toBe(true))
    expect(localStorage.getItem(LOCATION_STORAGE_KEY)).toBeNull()
    await remember(wrapper).trigger('click')
    expect(localStorage.getItem(LOCATION_STORAGE_KEY)).toBe('{"latitude":52.52,"longitude":13.41}')
    const stored = () => wrapper.find('[data-testid="use-my-location-stored"]')
    await vi.waitFor(() => expect(stored().exists()).toBe(true))
    expect(remember(wrapper).exists()).toBe(false)

    await stored().trigger('click')
    // the popover's content is teleported to the body
    await vi.waitFor(() => expect(document.body.querySelector('[data-testid="use-my-location-remembered"]')?.textContent).toContain('52.52, 13.41'))
    document.body.querySelector<HTMLElement>('[data-testid="use-my-location-forget"]')!.click()
    await vi.waitFor(() => expect(stored().exists()).toBe(false))
    expect(localStorage.getItem(LOCATION_STORAGE_KEY)).toBeNull()
  })

  it('keeps nothing in the browser when it is not ticked', async () => {
    mockBrowser({})
    const { wrapper, picked } = await mountPage({ locate: query })
    await button(wrapper).trigger('click')
    await vi.waitFor(() => expect(picked.value).toEqual([berlin]))
    expect(localStorage.getItem(LOCATION_STORAGE_KEY)).toBeNull()
  })
})

// "Forget my position" with a lookup on its way (GH-4014): the position is gone, so an answer that arrives after it is not the
// reader's: it picks no station and tells nothing
describe('"Forget my position" during a lookup', () => {
  it('drops the answer: no station is picked and no distance is told for a position that is gone', async () => {
    mockBrowser({})
    let release!: () => void
    hold = new Promise((resolve) => {
      release = resolve
    })
    const { wrapper, picked } = await mountPage({ locate: query })

    await button(wrapper).trigger('click')
    await vi.waitFor(() => expect(requests).toHaveLength(1))
    // the position is in hand, so the box is there; it is ticked and forgotten while the lookup is on its way
    await vi.waitFor(() => expect(remember(wrapper).exists()).toBe(true))
    await remember(wrapper).trigger('click')
    const stored = () => wrapper.find('[data-testid="use-my-location-stored"]')
    await vi.waitFor(() => expect(stored().exists()).toBe(true))
    await stored().trigger('click')
    await vi.waitFor(() => expect(document.body.querySelector('[data-testid="use-my-location-forget"]')).not.toBeNull())
    document.body.querySelector<HTMLElement>('[data-testid="use-my-location-forget"]')!.click()
    await vi.waitFor(() => expect(stored().exists()).toBe(false))
    // the lookup was dropped at once: the button is no longer busy
    expect(button(wrapper).attributes('aria-busy')).toBe('false')

    release()
    await new Promise(resolve => setTimeout(resolve, 50))
    expect(picked.value).toEqual([])
    expect(status(wrapper).text()).toBe('')
    expect(problem(wrapper).exists()).toBe(false)
  })
})

describe('a lookup that no answer comes to (GH-5137)', () => {
  it('is given up, and said', async () => {
    mockBrowser({})
    hold = new Promise(() => {})
    vi.useFakeTimers({ shouldAdvanceTime: true, toFake: ['setTimeout', 'clearTimeout'] })
    onTestFinished(() => void vi.useRealTimers())
    const { wrapper, picked } = await mountPage({ locate: { provider: 'dwd', network: 'mosmix', parameters: 'hourly/large' } })
    await button(wrapper).trigger('click')
    await vi.waitFor(() => expect(requests).toHaveLength(1))
    await vi.advanceTimersByTimeAsync(CATALOGUE_TIMEOUT_MS + 1000)
    await vi.waitFor(() => expect(wrapper.text()).toContain('The nearest station could not be looked up.'))
    expect(picked.value).toEqual([])
  })
})
