import type { VueWrapper } from '@vue/test-utils'
import { mockNuxtImport, mountSuspended, registerEndpoint } from '@nuxt/test-utils/runtime'
import { setResponseStatus } from 'h3'
import { afterEach, beforeAll, describe, expect, it, onTestFinished, vi } from 'vitest'
import { h, nextTick } from 'vue'
import StationPicker from '~/components/StationPicker.vue'
import StationSelection from '~/components/StationSelection.vue'
import { CATALOGUE_TIMEOUT_MS, GHCN_LIST_TIMEOUT_MS } from '~/utils/within-deadline'

const parameterSelection = {
  provider: 'dwd',
  network: 'observation',
  resolution: 'daily' as const,
  dataset: 'climate_summary',
  parameters: ['temperature_air_mean_2m'],
}

const stationsResponse = {
  stations: [{ station_id: '00001', name: 'Test Station', region: 'Berlin', latitude: 52.5, longitude: 13.4 }],
}

/** The option of the picker's toggle with this name: "List" or "Map" */
function modeRadio(wrapper: VueWrapper, name: 'List' | 'Map') {
  return wrapper.findAll('[role="radio"]').find(radio => radio.text() === name)!
}

describe('stationSelection', () => {
  // The first mount of a file loads the component's lazy parts, which takes about a second on a
  // quiet machine and several times that under load, inside the first test's 5 s. Pay it here,
  // where it is no part of what a test measures.
  beforeAll(async () => {
    registerEndpoint('/api/stations', () => stationsResponse)
    const wrapper = await mountSuspended(StationSelection, { props: { tool: 'explorer', parameterSelection, multiple: true } })
    wrapper.unmount()
  }, 30_000)

  // a component left mounted keeps reacting, and fetching, while the next test runs
  async function mountSelection(props: InstanceType<typeof StationSelection>['$props'], options: Record<string, unknown> = {}) {
    const wrapper = await mountSuspended(StationSelection, { props, attachTo: document.body, ...options })
    onTestFinished(() => wrapper.unmount())
    return wrapper
  }

  // The wait that follows a gate: a request made after the list is in (a second one) is made while
  // it is drawn. It can only miss under load, never fail a test that holds.
  const settle = () => new Promise(resolve => setTimeout(resolve, 50))

  it('does not fetch the station list until the select menu is opened', async () => {
    let calls = 0
    registerEndpoint('/api/stations', () => {
      calls++
      return stationsResponse
    })

    const wrapper = await mountSelection({ tool: 'explorer', parameterSelection, multiple: true })
    await new Promise(resolve => setTimeout(resolve, 50))
    await wrapper.vm.$nextTick()

    expect(calls).toBe(0)

    const vm = wrapper.vm as any
    vm.selectOpen = true
    await wrapper.vm.$nextTick()

    await vi.waitFor(() => expect(vm.allStations).toEqual(stationsResponse.stations))
    await settle()
    expect(calls).toBe(1)
  })

  it('does not fetch the station list until the map picker is opened', async () => {
    let calls = 0
    registerEndpoint('/api/stations', () => {
      calls++
      return stationsResponse
    })

    // Stub ClientOnly -- it wraps MapStations, which mounts real Leaflet +
    // leaflet.markercluster (CJS/PNG asset code that isn't happy-dom/Node-ESM
    // friendly and isn't what this test is about). The map's own rendering
    // is covered by e2e (real browser) tests instead.
    const wrapper = await mountSelection({ tool: 'explorer', parameterSelection, multiple: true }, { global: { stubs: { ClientOnly: true } } })
    await new Promise(resolve => setTimeout(resolve, 50))
    await wrapper.vm.$nextTick()

    expect(calls).toBe(0)

    await modeRadio(wrapper, 'Map').trigger('click')
    await wrapper.vm.$nextTick()

    await vi.waitFor(() => expect(calls).toBeGreaterThan(0))
    await settle()
    expect(calls).toBe(1)
  })

  it('fetches immediately when stations need to be restored from a shared URL', async () => {
    let calls = 0
    registerEndpoint('/api/stations', () => {
      calls++
      return stationsResponse
    })

    const wrapper = await mountSelection({ tool: 'explorer', parameterSelection, initialStationIds: ['00001'], multiple: true })
    const vm = wrapper.vm as any
    await vi.waitFor(() => expect(vm.selectedStations).toEqual([expect.objectContaining({ station_id: '00001' })]))
    await settle()

    expect(calls).toBe(1)
  })

  it('restores the stations in the order of the shared URL, not the order of their ids', async () => {
    // the value details name the stations in the order of the list, so a reload or a shared link must not reorder them (GH-4296)
    registerEndpoint('/api/stations', () => ({
      stations: ['00001', '00044', '03379', '01975'].map(station_id => ({ station_id, name: `Station ${station_id}`, region: 'x', latitude: 52.5, longitude: 13.4 })),
    }))

    const wrapper = await mountSelection({ tool: 'explorer', parameterSelection, initialStationIds: ['03379', '01975', '00044'], multiple: true })
    const vm = wrapper.vm as any
    await vi.waitFor(() => expect(vm.selectedStations).toHaveLength(3))
    expect(vm.selectedStations.map((station: { station_id: string }) => station.station_id)).toEqual(['03379', '01975', '00044'])
  })

  it('resets stationsLoaded on a failed fetch, so reopening the picker retries', async () => {
    let failing = true
    registerEndpoint('/api/stations', (event) => {
      if (failing) {
        setResponseStatus(event, 500)
        return { error: 'boom' }
      }
      return stationsResponse
    })

    const wrapper = await mountSelection({ tool: 'explorer', parameterSelection, multiple: true })
    await new Promise(resolve => setTimeout(resolve, 50))
    await wrapper.vm.$nextTick()

    const vm = wrapper.vm as any
    vm.selectOpen = true
    await wrapper.vm.$nextTick()
    await vi.waitFor(() => expect(wrapper.text()).toContain('The stations could not be loaded.'))

    // A failed request must not be treated as "loaded" -- otherwise reopening
    // the picker would never retry, and the empty result would misleadingly
    // look like a confirmed "no stations found" instead of a failed request.
    expect(vm.stationsLoaded).toBe(false)
    expect(wrapper.text()).toContain('The stations could not be loaded.')

    failing = false
    vm.selectOpen = false
    await wrapper.vm.$nextTick()
    vm.selectOpen = true
    await wrapper.vm.$nextTick()
    await vi.waitFor(() => expect(vm.allStations).toEqual(stationsResponse.stations))

    expect(vm.stationsLoaded).toBe(true)
    expect(wrapper.text()).not.toContain('The stations could not be loaded.')
    expect(vm.allStations).toEqual(stationsResponse.stations)
  })

  it('fetches the station list once, not twice', async () => {
    // `useFetch` refetches on its own when its reactive query changes, and `fetchStations` also
    // refreshes explicitly -- which fetched the whole list (332 kB for dwd daily) twice per open.
    let calls = 0
    registerEndpoint('/api/stations', () => {
      calls++
      return stationsResponse
    })

    const wrapper = await mountSelection({ tool: 'explorer', parameterSelection, multiple: true })
    const vm = wrapper.vm as any
    vm.selectOpen = true
    await wrapper.vm.$nextTick()
    await vi.waitFor(() => expect(vm.allStations).toEqual(stationsResponse.stations))
    await settle()

    expect(calls).toBe(1)
  })

  it('refetches when parameters change while a picker is open', async () => {
    // Changing parameters clears the list, since it is now for the wrong dataset. With a picker
    // open on screen -- the map stays expanded while parameters are edited above it -- that leaves
    // it visibly empty, so the refetch has to happen without waiting for a reopen.
    let calls = 0
    registerEndpoint('/api/stations', () => {
      calls++
      return stationsResponse
    })

    const wrapper = await mountSelection({ tool: 'explorer', parameterSelection, multiple: true })
    const vm = wrapper.vm as any
    vm.selectOpen = true
    await wrapper.vm.$nextTick()
    await vi.waitFor(() => expect(vm.allStations).toEqual(stationsResponse.stations))
    await settle()

    expect(calls).toBe(1)

    await wrapper.setProps({
      parameterSelection: { ...parameterSelection, dataset: 'precipitation_more', parameters: ['precipitation_amount'] },
    })
    await vi.waitFor(() => expect(calls).toBeGreaterThan(1))
    await vi.waitFor(() => expect(vm.allStations).toEqual(stationsResponse.stations))
    await settle()

    expect(calls).toBe(2)
  })

  describe('stations restored from a shared URL (GH-2959)', () => {
    // ParameterSelection answers the link it was given with a new selection of the same dataset (it
    // adds `dateRequired`) once it has checked it against the coverage. The station list, which the
    // link needs at once, is usually in before that, and the answer cleared the stations just restored
    async function mountRestored() {
      let calls = 0
      registerEndpoint('/api/stations', () => {
        calls++
        return stationsResponse
      })
      const wrapper = await mountSuspended(StationSelection, {
        props: { tool: 'explorer', parameterSelection, initialStationIds: ['00001'], multiple: true },
        attachTo: document.body,
      })
      onTestFinished(() => wrapper.unmount())
      const vm = wrapper.vm as any
      await vi.waitFor(() => expect(vm.selectedStations).toHaveLength(1))
      return { wrapper, vm, calls: () => calls }
    }

    it('keeps them when the selection is answered with an equal one', async () => {
      const { wrapper, vm, calls } = await mountRestored()

      await wrapper.setProps({ parameterSelection: { ...parameterSelection, dateRequired: false } })
      await new Promise(resolve => setTimeout(resolve, 50))

      expect(vm.selectedStations).toEqual([expect.objectContaining({ station_id: '00001' })])
      expect(vm.allStations).toEqual(stationsResponse.stations)
      expect(calls()).toBe(1)
    })

    it('keeps them when other parameters of the dataset are chosen', async () => {
      const { wrapper, vm, calls } = await mountRestored()

      await wrapper.setProps({ parameterSelection: { ...parameterSelection, parameters: ['precipitation_amount'] } })
      await new Promise(resolve => setTimeout(resolve, 50))

      expect(vm.selectedStations).toEqual([expect.objectContaining({ station_id: '00001' })])
      expect(calls()).toBe(1)
    })

    it('drops them, and asks for the list of the dataset, when another dataset is chosen', async () => {
      const { wrapper, vm, calls } = await mountRestored()
      vm.selectOpen = true

      await wrapper.setProps({
        parameterSelection: { ...parameterSelection, dataset: 'precipitation_more', parameters: ['precipitation_amount'] },
      })
      await vi.waitFor(() => expect(calls()).toBe(2))

      expect(vm.selectedStations).toEqual([])
    })
  })

  it.each([true, false])('labels a station without a region by name and id alone (multiple: %s)', async (multiple) => {
    // A network without regions, e.g. DWD MOSMIX, sends `region: null` for every station.
    registerEndpoint('/api/stations', () => ({
      stations: [
        { station_id: '01001', name: 'JAN MAYEN', region: null, latitude: 70.9, longitude: -8.7 },
        ...stationsResponse.stations,
      ],
    }))

    const wrapper = await mountSuspended(StationSelection, {
      props: { tool: 'explorer', parameterSelection, initialStationIds: ['01001'], multiple },
      attachTo: document.body,
    })
    onTestFinished(() => wrapper.unmount())
    const vm = wrapper.vm as any
    await vi.waitFor(() => expect(vm.selectedStations).toHaveLength(1))

    const picker = wrapper.findComponent(StationPicker).vm as any
    expect(picker.items.map((i: { label: string }) => i.label)).toEqual([
      'JAN MAYEN (ID: 01001)',
      'Test Station (ID: 00001, Berlin)',
    ])
    // an array for several stations, the one item for one
    const item = { label: 'JAN MAYEN (ID: 01001)', value: '01001' }
    expect(picker.selectedItems).toEqual(multiple ? [item] : item)
  })

  it('does not fetch anything while parameters are unselected', async () => {
    let calls = 0
    registerEndpoint('/api/stations', () => {
      calls++
      return stationsResponse
    })

    const wrapper = await mountSelection({ tool: 'explorer', parameterSelection: { ...parameterSelection, parameters: [] }, multiple: true })
    await new Promise(resolve => setTimeout(resolve, 50))
    await wrapper.vm.$nextTick()

    const vm = wrapper.vm as any
    vm.selectOpen = true
    await wrapper.vm.$nextTick()
    await new Promise(resolve => setTimeout(resolve, 50))

    expect(calls).toBe(0)
  })
})

describe('stationSelection with postcode stations', () => {
  // dwd/derived monthly/climate_correction_factor has no station list: its stations are the
  // German postcodes, sent with a null name, region, latitude, longitude and elevation.
  const derivedSelection = {
    provider: 'dwd',
    network: 'derived',
    resolution: 'monthly' as const,
    dataset: 'climate_correction_factor',
    parameters: ['climate_correction_factor'],
  }
  const postcode = { station_id: '01067', name: null, region: null, latitude: null, longitude: null, elevation: null }

  it.each([true, false])('labels a station without a name by its id (multiple: %s)', async (multiple) => {
    registerEndpoint('/api/stations', () => ({ stations: [postcode, { ...postcode, station_id: '01069' }] }))

    const wrapper = await mountSuspended(StationSelection, {
      props: { tool: 'explorer', parameterSelection: derivedSelection, initialStationIds: ['01067'], multiple },
      attachTo: document.body,
    })
    onTestFinished(() => wrapper.unmount())
    const vm = wrapper.vm as any
    await vi.waitFor(() => expect(vm.selectedStations).toHaveLength(1))

    const picker = wrapper.findComponent(StationPicker).vm as any
    expect(picker.items.map((i: { label: string }) => i.label)).toEqual(['ID: 01067', 'ID: 01069'])
    const item = { label: 'ID: 01067', value: '01067' }
    expect(picker.selectedItems).toEqual(multiple ? [item] : item)
    // the chip of a chosen station, which a named station shows as "name (id)": for several stations only, one is the search's (GH-4151)
    const chip = wrapper.findAll('.cursor-pointer').find(c => c.text().includes('01067'))
    if (multiple)
      expect(chip!.text()).toBe('01067 ×')
    else
      expect(wrapper.find('[data-station-chip]').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('null')
  })
})

// Nuxt's reload of the page: the test's document does not take it
const { reloadNuxtApp } = vi.hoisted(() => ({ reloadNuxtApp: vi.fn() }))
mockNuxtImport('reloadNuxtApp', () => reloadNuxtApp)

describe('the station selection\'s station map whose code could not be loaded', () => {
  let wrapper: VueWrapper | undefined

  afterEach(() => {
    wrapper?.unmount()
    wrapper = undefined
    vi.doUnmock('~/components/MapStations.vue')
    vi.restoreAllMocks()
    reloadNuxtApp.mockClear()
  })

  it('says so in place of the map, without the hint to tap it, and offers a reload', async () => {
    registerEndpoint('/api/stations', () => ({
      stations: [{ station_id: '01001', name: 'JAN MAYEN', region: 'Norway', latitude: 70.93, longitude: -8.67 }],
    }))
    wrapper = await mountSuspended(StationSelection, { props: { tool: 'explorer', parameterSelection, multiple: true }, attachTo: document.body })
    // the map's chunk fails as it does where a redeploy has replaced it under an open tab, once the
    // hint was seen while it loaded
    let fail!: () => void
    const failing = new Promise<void>((resolve) => {
      fail = resolve
    })
    vi.doMock('~/components/MapStations.vue', async () => {
      await failing
      throw new Error('chunk failed to load')
    })
    vi.spyOn(console, 'error').mockImplementation(() => {})
    vi.spyOn(console, 'warn').mockImplementation(() => {})
    await modeRadio(wrapper, 'Map').trigger('click')
    await vi.waitFor(() => expect(wrapper!.text()).toContain('Tap markers on the map to add or remove stations.'))
    fail()
    const alert = await vi.waitFor(() => {
      const found = wrapper!.find('[role="alert"]')
      expect(found.exists()).toBe(true)
      return found
    })
    expect(alert.text()).toBe('The stations could not be shown on the map. Reload the page to try again.')
    expect(wrapper.text()).not.toContain('Tap markers on the map to add or remove stations.')
    await wrapper.findAll('button').find(b => b.text() === 'Reload page')!.trigger('click')
    // forced: unforced, Nuxt drops a second click within ten seconds of a first that did not help
    expect(reloadNuxtApp).toHaveBeenCalledExactlyOnceWith({ force: true })

    // where a later opening loads the map, the hint is back: Vue asks for the module again. Not
    // before it has loaded, which may fail again
    let release!: () => void
    const gate = new Promise<void>((resolve) => {
      release = resolve
    })
    let asked = false
    vi.doMock('~/components/MapStations.vue', async () => {
      asked = true
      await gate
      return { __esModule: true, default: { render: () => h('div', 'Leaflet stand-in') } }
    })
    await modeRadio(wrapper, 'List').trigger('click')
    await modeRadio(wrapper, 'Map').trigger('click')
    await vi.waitFor(() => expect(asked).toBe(true))
    await nextTick()
    expect(wrapper.text()).not.toContain('Tap markers on the map to add or remove stations.')
    release()
    await vi.waitFor(() => expect(wrapper!.text()).toContain('Leaflet stand-in'))
    expect(wrapper.text()).toContain('Tap markers on the map to add or remove stations.')
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
  })
})

describe('stationSelection station list that could not be fetched', () => {
  it('asks /api/stations once for a request answered with a 500, and tells its error', async () => {
    // counted at the endpoint, which a request reaches however it is made
    let asked = 0
    onTestFinished(registerEndpoint('/api/stations', (event) => {
      asked++
      setResponseStatus(event, 500)
      return { detail: 'Upstream failed' }
    }))
    // a dataset of its own, so the list is not one the tests above leave mounted
    const wrapper = await mountSuspended(StationSelection, {
      props: { tool: 'explorer', parameterSelection: { ...parameterSelection, dataset: 'kl' }, multiple: true },
      attachTo: document.body,
    })
    onTestFinished(() => wrapper.unmount())
    ;(wrapper.vm as any).selectOpen = true
    await vi.waitFor(() => expect(wrapper.text()).toContain('The stations could not be loaded.'))
    expect(asked).toBe(1)
  })
})

describe('stationSelection station list answered with a 503 once', () => {
  it('asks /api/stations once more, and lists what that answer brings', async () => {
    // a 503 the first time only, as a proxy gives while the backend restarts
    let asked = 0
    onTestFinished(registerEndpoint('/api/stations', (event) => {
      asked++
      if (asked === 1) {
        setResponseStatus(event, 503)
        return { detail: 'Service Unavailable' }
      }
      return stationsResponse
    }))
    // a dataset of its own, so the list is not one the tests above leave mounted
    const wrapper = await mountSuspended(StationSelection, {
      props: { tool: 'explorer', parameterSelection: { ...parameterSelection, dataset: 'more_precip' }, multiple: true },
      attachTo: document.body,
    })
    onTestFinished(() => wrapper.unmount())
    const vm = wrapper.vm as any
    vm.selectOpen = true
    await vi.waitFor(() => expect(vm.allStations).toEqual(stationsResponse.stations))
    expect(asked).toBe(2)
    expect(wrapper.text()).not.toContain('The stations could not be loaded.')
  })
})

describe('stationSelection pick', () => {
  it('tells the parent of a pick once', async () => {
    registerEndpoint('/api/stations', () => stationsResponse)
    const wrapper = await mountSuspended(StationSelection, { props: { tool: 'explorer', parameterSelection: { ...parameterSelection, dataset: 'once' }, multiple: true }, attachTo: document.body })
    onTestFinished(() => wrapper.unmount())
    wrapper.findComponent(StationPicker).vm.$emit('update:selected', [stationsResponse.stations[0]])
    await new Promise(resolve => setTimeout(resolve, 50))
    expect(wrapper.emitted('update:modelValue')).toHaveLength(1)
    expect(wrapper.emitted('update:selectedStations')).toHaveLength(1)
  })
})

// A list that no answer came to (GH-4866) is told as that, with a Retry that asks for it again once, and again when the connection returns; an answer that says no
// (a 404, a 400) is the request's own, which asking again does not change: it keeps its words and has no Retry.
describe('stationSelection, the Retry of a list that could not be fetched', () => {
  const retryButton = (wrapper: VueWrapper) => wrapper.find('[data-testid="station-list-retry"]')
  // the wait that follows a gate, as above: a request made after it can only be missed under load, never fail a test that holds
  const settle = () => new Promise(resolve => setTimeout(resolve, 50))

  /** What the endpoint answers: `status` while it is not 200; `asked` counts the requests; `gate` holds the answer */
  function listEndpoint(initial: number) {
    const state = { status: initial, asked: 0, gate: null as Promise<void> | null }
    onTestFinished(registerEndpoint('/api/stations', async (event) => {
      state.asked++
      if (state.gate)
        await state.gate
      if (state.status !== 200) {
        setResponseStatus(event, state.status)
        return { detail: 'The backend is busy.' }
      }
      return stationsResponse
    }))
    return state
  }
  // a dataset of its own for each test, so the list is not one another test leaves mounted
  let dataset = 0
  async function mountFor(state: ReturnType<typeof listEndpoint>) {
    const wrapper = await mountSuspended(StationSelection, {
      props: { tool: 'explorer', parameterSelection: { ...parameterSelection, dataset: `retry${dataset++}` }, multiple: true },
      attachTo: document.body,
    })
    onTestFinished(() => wrapper.unmount())
    ;(wrapper.vm as any).selectOpen = true
    await vi.waitFor(() => expect(state.asked).toBeGreaterThan(0))
    return wrapper
  }

  it('asks for the list again, once, however often it is pressed, and lists what comes', async () => {
    const state = listEndpoint(502)
    const wrapper = await mountFor(state)
    await vi.waitFor(() => expect(retryButton(wrapper).exists()).toBe(true))
    const before = state.asked
    state.status = 200
    let open!: () => void
    state.gate = new Promise<void>((resolve) => {
      open = resolve
    })
    await retryButton(wrapper).trigger('click')
    await vi.waitFor(() => expect(state.asked).toBe(before + 1))
    expect(retryButton(wrapper).attributes('aria-busy')).toBe('true')
    await retryButton(wrapper).trigger('click')
    await retryButton(wrapper).trigger('click')
    await settle()
    expect(state.asked).toBe(before + 1)
    open()
    await vi.waitFor(() => expect((wrapper.vm as any).allStations).toEqual(stationsResponse.stations))
    expect(state.asked).toBe(before + 1)
    expect(wrapper.find('[data-testid="station-list-failed"]').exists()).toBe(false)
  })

  it('keeps the notice, and says it again, when the Retry fails too', async () => {
    const state = listEndpoint(500)
    const wrapper = await mountFor(state)
    await vi.waitFor(() => expect(retryButton(wrapper).exists()).toBe(true))
    const first = wrapper.find('[data-testid="station-list-failed-text"]').element
    const button = retryButton(wrapper).element as HTMLElement
    button.focus()
    const before = state.asked
    await retryButton(wrapper).trigger('click')
    await vi.waitFor(() => expect(state.asked).toBe(before + 1))
    await vi.waitFor(() => expect(wrapper.find('[data-testid="station-list-failed-text"]').exists()).toBe(true))
    expect(wrapper.find('[data-testid="station-list-failed-text"]').element).not.toBe(first)
    expect(retryButton(wrapper).element).toBe(button)
    expect(document.activeElement).toBe(button)
  })

  it('has no Retry for an answer that says no', async () => {
    const state = listEndpoint(404)
    const wrapper = await mountFor(state)
    await vi.waitFor(() => expect(wrapper.text()).toContain('Failed to load stations. Try reopening the picker.'))
    expect(retryButton(wrapper).exists()).toBe(false)
  })

  it('has no Retry once no parameter is chosen, as no list is asked for then', async () => {
    const state = listEndpoint(503)
    const wrapper = await mountFor(state)
    await vi.waitFor(() => expect(retryButton(wrapper).exists()).toBe(true))
    await wrapper.setProps({ parameterSelection: { ...parameterSelection, dataset: 'none', parameters: [] } })
    await vi.waitFor(() => expect(retryButton(wrapper).exists()).toBe(false))
  })

  it('asks again when the connection returns, once, and not when there was no failure', async () => {
    const state = listEndpoint(503)
    const wrapper = await mountFor(state)
    await vi.waitFor(() => expect(retryButton(wrapper).exists()).toBe(true))
    await settle()
    const before = state.asked
    state.status = 200
    window.dispatchEvent(new Event('online'))
    await vi.waitFor(() => expect((wrapper.vm as any).allStations).toEqual(stationsResponse.stations))
    expect(state.asked).toBe(before + 1)
    // the list is in: another `online` asks for nothing
    window.dispatchEvent(new Event('online'))
    await settle()
    expect(state.asked).toBe(before + 1)
  })
})

// A list no answer comes to is given up, with the picker's failure and its Retry (GH-5137)
describe('stationSelection with a server that hangs', () => {
  it.each([
    [parameterSelection, CATALOGUE_TIMEOUT_MS],
    [{ ...parameterSelection, provider: 'noaa', network: 'ghcn', dataset: 'data' }, GHCN_LIST_TIMEOUT_MS],
  ])('gives the list of $network up after %#', async (selection, expected) => {
    const deadline = new AbortController()
    const spy = vi.spyOn(AbortSignal, 'timeout').mockReturnValue(deadline.signal)
    onTestFinished(() => spy.mockRestore())
    onTestFinished(registerEndpoint('/api/stations', () => new Promise(() => {})))

    const wrapper = await mountSuspended(StationSelection, { props: { tool: 'explorer', parameterSelection: selection, multiple: true }, attachTo: document.body })
    onTestFinished(() => wrapper.unmount())
    const vm = wrapper.vm as any
    vm.selectOpen = true
    await vi.waitFor(() => expect(spy).toHaveBeenCalledWith(expected))
    expect(vm.failed).toBe(false)

    deadline.abort(new DOMException('The operation timed out.', 'TimeoutError'))
    await vi.waitFor(() => expect(vm.failed).toBe(true))
    expect(vm.stationsOutage).toBe(true)
  })
})
