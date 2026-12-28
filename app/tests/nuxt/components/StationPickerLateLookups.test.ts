import type { VueWrapper } from '@vue/test-utils'
import { mountSuspended, registerEndpoint } from '@nuxt/test-utils/runtime'
import { setResponseStatus } from 'h3'
import { afterEach, beforeEach, describe, expect, it, onTestFinished } from 'vitest'
import { defineComponent, h, nextTick, ref } from 'vue'
import { clearNuxtState } from '#app'
import SavedPlaces from '~/components/SavedPlaces.vue'
import StationPicker from '~/components/StationPicker.vue'
import UseMyLocation from '~/components/UseMyLocation.vue'
import { LOCATION_STATE } from '../fixtures/state'

// A pick by hand drops a lookup of "Use my location" or of a saved place that is still out (GH-5166): neither its
// late answer nor its late failure overrides or adds to what the reader did meanwhile.

const berlin = { station_id: '00433', name: 'Berlin-Tempelhof', region: 'Berlin', latitude: 52.47, longitude: 13.4 }
const potsdam = { station_id: '03987', name: 'Potsdam', region: 'Brandenburg', latitude: 52.38, longitude: 13.06 }
const hamburg = { station_id: '01975', name: 'Hamburg-Fuhlsbüttel', region: 'Hamburg', latitude: 53.63, longitude: 10.0 }
const stations = [berlin, potsdam, hamburg]
// a town within reach of the station the lookup answers, so that a late answer that is not dropped is picked
const mitte = { kind: 'town' as const, id: 'mitte', name: 'Mitte', region: 'Berlin, Germany', latitude: 52.52, longitude: 13.41 }

registerEndpoint('/_search/places', () => ({ state: 'ok', places: [{ id: '1', name: 'Monaco', kind: 'town', region: null, latitude: 43.7, longitude: 7.4 }] }))

let failing = false
let asked = 0
/** The answer waits at this gate until the test opens it */
let gate: Promise<void>
let open: () => void
let answered = 0
registerEndpoint('/api/stations', async (event) => {
  asked++
  await gate
  answered++
  if (failing) {
    setResponseStatus(event, 404)
    return { title: 'Not Found', status: 404 }
  }
  return { stations: [berlin] }
})

beforeEach(() => {
  clearNuxtState(LOCATION_STATE)
  failing = false
  asked = 0
  answered = 0
  gate = new Promise((resolve) => {
    open = resolve
  })
})
afterEach(() => {
  open()
  delete (navigator as any).geolocation
  delete (navigator as any).permissions
  clearNuxtState(LOCATION_STATE)
})

/** The browser answers the position once `fix` is called */
function mockBrowser() {
  let fix!: () => void
  Object.defineProperty(navigator, 'geolocation', {
    configurable: true,
    value: { getCurrentPosition: (success: (position: unknown) => void) => { fix = () => success({ coords: { latitude: 52.52, longitude: 13.41 } }) } },
  })
  Object.defineProperty(navigator, 'permissions', { configurable: true, value: { query: async () => ({ state: 'prompt' }) } })
  return { fix: () => fix(), asked: () => !!fix }
}

async function mountPicker(props: Record<string, unknown> = {}) {
  const picked = ref<typeof stations>([])
  const Host = defineComponent({
    setup: () => () => h(StationPicker as any, {
      'tool': 'explorer',
      stations,
      'multiple': true,
      'locate': { provider: 'dwd', network: 'observation', parameters: 'daily/climate_summary' },
      ...props,
      'selected': picked.value,
      'onUpdate:selected': (value: typeof stations) => {
        picked.value = value
      },
    }),
  })
  const wrapper = await mountSuspended(Host, { attachTo: document.body })
  onTestFinished(() => wrapper.unmount())
  return { wrapper, picked, vm: wrapper.findComponent(StationPicker).vm as any }
}

const ids = (list: typeof stations) => list.map(station => station.station_id)
const problem = (wrapper: VueWrapper) => wrapper.find('[data-testid="use-my-location-problem"]')
const status = (wrapper: VueWrapper) => wrapper.find('[data-testid="use-my-location-status"]').text()
const savedProblem = (wrapper: VueWrapper) => wrapper.find('[data-testid="saved-places-problem"]')
function pickBySearch(vm: any, list: typeof stations) {
  vm.selectedItems = list.map(station => ({ label: station.name, value: station.station_id }))
}

/** A lookup that is out: the reader's position is handed over, or a saved town is chosen */
const lookups = {
  'the position': (wrapper: VueWrapper) => {
    const button = wrapper.findComponent(UseMyLocation).vm
    button.$emit('press')
    button.$emit('position', { latitude: 52.52, longitude: 13.41 })
  },
  'a saved place': (wrapper: VueWrapper) => wrapper.findComponent(SavedPlaces).vm.$emit('choose', mitte),
}

/** Opens the gate, and waits until the answer has reached the page */
async function answer() {
  open()
  await expect.poll(() => answered).toBe(1)
  await new Promise(resolve => setTimeout(resolve, 20))
}

describe.each(Object.entries(lookups))('a pick by hand while the lookup of %s is out', (_name, start) => {
  it.each([
    ['its answer', false],
    ['its failure', true],
  ])('drops %s', async (_what, fails) => {
    failing = fails
    const { wrapper, picked, vm } = await mountPicker()
    start(wrapper)
    await expect.poll(() => asked).toBe(1)
    pickBySearch(vm, [hamburg])
    await nextTick()
    expect(wrapper.find('[data-testid="use-my-location-button"]').attributes('aria-busy')).toBe('false')
    await answer()
    expect(ids(picked.value)).toEqual(['01975'])
    expect(problem(wrapper).exists()).toBe(false)
    expect(savedProblem(wrapper).exists()).toBe(false)
    expect(status(wrapper)).toBe('')
  })

  it('drops it for a station taken out by its chip, and for "Clear all"', async () => {
    for (const act of [(vm: any) => vm.removeStation(0), (vm: any) => vm.clearAll()]) {
      gate = new Promise((resolve) => {
        open = resolve
      })
      answered = 0
      const before = asked
      const { wrapper, picked, vm } = await mountPicker()
      pickBySearch(vm, [hamburg])
      await nextTick()
      start(wrapper)
      await expect.poll(() => asked).toBe(before + 1)
      await act(vm)
      await answer()
      expect(ids(picked.value)).toEqual([])
    }
  })

  it('drops it for a station tapped on the map', async () => {
    const { wrapper, picked, vm } = await mountPicker({ multiple: false })
    start(wrapper)
    await expect.poll(() => asked).toBe(1)
    vm.onMapSelected([hamburg])
    await answer()
    expect(ids(picked.value)).toEqual(['01975'])
  })
})

describe('a place chosen in the search while the lookup of the position is out', () => {
  it('drops the lookup: the place is what the reader chose', async () => {
    const places: unknown[] = []
    const { wrapper, picked, vm } = await mountPicker({ 'places': true, 'onUpdate:place': (place: unknown) => places.push(place) })
    lookups['the position'](wrapper)
    await expect.poll(() => asked).toBe(1)
    vm.open = true
    vm.searchTerm = 'Monaco'
    await expect.poll(() => vm.placeItems.some((item: { disabled: boolean }) => !item.disabled), { timeout: 3000 }).toBe(true)
    vm.selectedItems = [vm.placeItems[0]]
    expect(places).toHaveLength(1)
    await answer()
    expect(ids(picked.value)).toEqual([])
    expect(status(wrapper)).toBe('')
  })
})

describe('the browser that is still asked for the position', () => {
  it.each([
    ['a station picked', (vm: any) => pickBySearch(vm, [hamburg])],
    ['a saved place chosen', (_vm: any, wrapper: VueWrapper) => wrapper.findComponent(SavedPlaces).vm.$emit('choose', { ...mitte, kind: 'station', name: hamburg.name, station: { provider: 'dwd', network: 'observation', id: hamburg.station_id } })],
  ])('has its late position picked no station after %s', async (_name, act) => {
    const browser = mockBrowser()
    open()
    const { wrapper, picked, vm } = await mountPicker({ network: { provider: 'dwd', network: 'observation' } })
    await wrapper.find('[data-testid="use-my-location-button"]').trigger('click')
    await expect.poll(() => browser.asked()).toBe(true)
    act(vm, wrapper)
    await expect.poll(() => ids(picked.value)).toEqual(['01975'])
    browser.fix()
    await new Promise(resolve => setTimeout(resolve, 50))
    expect(asked).toBe(0)
    expect(ids(picked.value)).toEqual(['01975'])
  })

  it('has its position picked where the reader did nothing else', async () => {
    const browser = mockBrowser()
    open()
    const { wrapper, picked, vm } = await mountPicker()
    pickBySearch(vm, [hamburg])
    await nextTick()
    await wrapper.find('[data-testid="use-my-location-button"]').trigger('click')
    await expect.poll(() => browser.asked()).toBe(true)
    browser.fix()
    await expect.poll(() => ids(picked.value)).toEqual(['01975', '00433'])
  })
})
