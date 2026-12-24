import { mountSuspended, registerEndpoint } from '@nuxt/test-utils/runtime'
import { getQuery, setResponseStatus } from 'h3'
import { beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest'
import { clearNuxtState } from '#app'
import AppCommandPalette from '~/components/AppCommandPalette.vue'
import PlaceField from '~/components/PlaceField.vue'
import StationPicker from '~/components/StationPicker.vue'
import { PLACES_BROWSER_TIMEOUT_MS } from '~/composables/usePlacesSearch'

// The places that cannot be searched (GH-4829): a request that the app's server never answers runs out of time, and each field that finds places says so, with a
// Retry that asks again. `mode` is what the server does with the next request.

let mode: 'ok' | 'fail' | 'stall' = 'ok'
const asked: string[] = []
registerEndpoint('/_search/places', async (event) => {
  const q = getQuery(event).q as string
  asked.push(q)
  if (mode === 'stall')
    await new Promise(() => {})
  if (mode === 'fail') {
    setResponseStatus(event, 502)
    return { status: 502 }
  }
  return { query: q, state: 'ok', places: [{ id: `P-${q}`, name: `Ort ${q}`, kind: 'town', region: 'Region', latitude: 50, longitude: 10 }], attribution: '© OpenStreetMap contributors' }
})
registerEndpoint('/api/stations', () => ({ stations: [] }))

const STATIONS = [{ station_id: 'M0814', name: 'BAD TOELZ', region: null, latitude: 47.7, longitude: 11.5, elevation: 600 }]

beforeEach(() => {
  mode = 'ok'
  asked.length = 0
  clearNuxtState('places-search-off')
})

const rows = () => [...document.body.querySelectorAll<HTMLElement>('[role="option"]')]
const row = (text: string) => rows().find(option => option.textContent!.includes(text))
const searchInput = () => document.body.querySelector<HTMLInputElement>('[data-slot="content"] input')!
function typeIn(input: HTMLInputElement, value: string) {
  input.value = value
  input.dispatchEvent(new Event('input', { bubbles: true }))
}
async function openMenu(wrapper: { find: (selector: string) => { trigger: (event: string) => Promise<unknown> } }) {
  await wrapper.find('button[aria-haspopup="listbox"]').trigger('click')
  await vi.waitFor(() => expect(searchInput()).not.toBeNull())
}
/** Lets the deadline of the browser's request run out: the clock moves past the pause before the search and past the deadline */
async function runOutOfTime() {
  await vi.advanceTimersByTimeAsync(PLACES_BROWSER_TIMEOUT_MS + 1000)
}

describe.each([
  ['the field of places', () => mountSuspended(PlaceField, { props: { label: 'Point' }, attachTo: document.body })],
  ['the station picker with places', () => mountSuspended(StationPicker as any, { props: { tool: 'forecast', stations: STATIONS, selected: [], places: true }, attachTo: document.body })],
])('%s', (_name, mount) => {
  async function open() {
    const wrapper = await mount()
    onTestFinished(() => wrapper.unmount())
    await openMenu(wrapper as any)
    return wrapper
  }

  it('says the places are unavailable where the request never answers, and takes the Retry to ask again', async () => {
    await open()
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    onTestFinished(() => {
      vi.useRealTimers()
    })
    mode = 'stall'
    typeIn(searchInput(), 'bad t')
    await runOutOfTime()
    await vi.waitFor(() => expect(row('Retry')).toBeDefined())
    expect(row('Places are unavailable just now.')).toBeDefined()
    expect(row('Looking for places')).toBeUndefined()

    mode = 'ok'
    row('Retry')!.click()
    await vi.advanceTimersByTimeAsync(100)
    await vi.waitFor(() => expect(row('Ort bad t')).toBeDefined())
    expect(row('Retry')).toBeUndefined()
    expect(asked).toEqual(['bad t', 'bad t'])
  })

  it('keeps a row highlighted when the search fails, and after a Retry that works highlights the first place', async () => {
    mode = 'fail'
    await open()
    typeIn(searchInput(), 'bad t')
    await vi.waitFor(() => expect(row('Retry')).toBeDefined())
    const highlighted = () => document.body.querySelector('[role="option"][data-highlighted]')?.textContent
    // the station where there is one, else the Retry, which is the one thing to choose
    await vi.waitFor(() => expect(highlighted()).toContain(row('BAD TOELZ') ? 'BAD TOELZ' : 'Retry'))
    for (let step = 0; step < 5 && !highlighted()?.includes('Retry'); step++)
      searchInput().dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowDown', bubbles: true }))
    await new Promise(resolve => setTimeout(resolve, 100))
    expect(highlighted()).toContain('Retry')
    mode = 'ok'
    searchInput().dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))
    await vi.waitFor(() => expect(row('Ort bad t')).toBeDefined())
    await vi.waitFor(() => expect(highlighted()).toContain('Ort bad t'))
  })

  it('has the Retry for a request the server refuses, too', async () => {
    mode = 'fail'
    await open()
    typeIn(searchInput(), 'bad t')
    await vi.waitFor(() => expect(row('Retry')).toBeDefined())
  })
})

describe('the palette', () => {
  it('says the places could not be searched where the request never answers, and takes the Retry to ask again', async () => {
    const wrapper = await mountSuspended(AppCommandPalette, { attachTo: document.body })
    onTestFinished(() => wrapper.unmount())
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    onTestFinished(() => {
      vi.useRealTimers()
    })
    mode = 'stall'
    await wrapper.find('input[role="combobox"]').setValue('bad t')
    await runOutOfTime()
    const notice = () => wrapper.find('[data-testid="palette-places-failed"]')
    await vi.waitFor(() => expect(notice().text()).toContain('Places could not be searched.'))

    mode = 'ok'
    await wrapper.find('[data-testid="palette-places-retry"]').trigger('click')
    await vi.advanceTimersByTimeAsync(100)
    await vi.waitFor(() => expect(wrapper.text()).toContain('Ort bad t'))
    expect(notice().exists()).toBe(false)
  })
})
