import type { H3Event } from 'h3'
import type { ProviderNetworkCoverageResponse, ServerSettings } from '#shared/types/api'
import type { ChromeWithoutLuxembourgish } from '../../helpers/chrome-without-luxembourgish'
import { mockNuxtImport, mountSuspended, registerEndpoint } from '@nuxt/test-utils/runtime'
import { flushPromises } from '@vue/test-utils'
import { createError, getQuery, setResponseHeader, setResponseStatus } from 'h3'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, nextTick } from 'vue'
import { UApp, UInputNumber } from '#components'
import { clearNuxtState, useNuxtApp, useRouter, useServerSettings, useSettings, useToast } from '#imports'
import ExplorerPage from '~/components/ExplorerTool.vue'
import InterpolationSummarySelection from '~/components/InterpolationSummarySelection.vue'
import ParameterSelection from '~/components/ParameterSelection.vue'
import StationPicker from '~/components/StationPicker.vue'
import { SETTINGS_DEFAULTS } from '~/composables/useSettings'
import { chromeWithoutLuxembourgish } from '../../helpers/chrome-without-luxembourgish'
import { coverageAnswer, dailyClimateSummaryCoverage } from '../fixtures/coverage'
import { networksAnswer } from '../fixtures/providers'

// DataViewer's copy-to-clipboard buttons use UTooltip, which needs a
// TooltipProvider -- normally supplied by app.vue's root <UApp>. Mounting the
// bare page works for most tests, but any test that drives it far enough to
// render DataViewer (i.e. picks a station) needs this wrapper too.
const ExplorerWithApp = defineComponent({
  setup() {
    return () => h(UApp, null, { default: () => h(ExplorerPage) })
  },
})

const VALUE_ROW = { station_id: '00001', dataset: 'climate_summary', parameter: 'temperature_air_max_2m', timestamp: '2020-01-01T00:00:00Z', value: 12.3, quality_flags: null, unit: 'degree_celsius' }

// pages mounted, and endpoints registered, by a test: unmounted and removed after it
const mounted: { unmount: () => void }[] = []
const endpoints: (() => void)[] = []

// Mount the page with a station and a parameter selected, ready to fetch; `values` answers /api/values
async function mountWithSelection(values: (event: H3Event) => unknown) {
  endpoints.push(registerEndpoint('/api/coverage', () => dailyClimateSummaryCoverage()))
  endpoints.push(registerEndpoint('/api/providers', () => networksAnswer({ dwd: { observation: {} } })))
  endpoints.push(registerEndpoint('/api/stations', () => ({
    stations: [{ station_id: '00001', name: 'Test Station', latitude: 52.5, longitude: 13.4 }],
  })))
  endpoints.push(registerEndpoint('/api/values', values))

  const wrapper = await mountSuspended(ExplorerWithApp, { attachTo: document.body })
  mounted.push(wrapper)
  const vm = wrapper.findComponent(ExplorerPage).vm as any

  // Let ParameterSelection's initialization settle before driving it externally -- otherwise its
  // own emitUpdate() races and clobbers these. It no longer awaits /api/providers in setup, so
  // that window now spans the whole round trip and is too long to sleep through blindly.
  await vi.waitFor(
    () => expect((wrapper.findComponent(ParameterSelection).vm as any).isInitializing).toBe(false),
    { timeout: 5000 },
  )
  await wrapper.vm.$nextTick()

  vm.parameterSelectionState.selection.resolution = 'daily'
  vm.parameterSelectionState.selection.dataset = 'climate_summary'
  await wrapper.vm.$nextTick()
  await new Promise(resolve => setTimeout(resolve, 50))
  await wrapper.vm.$nextTick()

  vm.parameterSelectionState.selection.parameters = ['temperature_air_max_2m']
  vm.stationSelectionState.selection.stations = [{ station_id: '00001', name: 'Test Station' }]
  await wrapper.vm.$nextTick()
  await new Promise(resolve => setTimeout(resolve, 50))
  await wrapper.vm.$nextTick()

  expect(vm.canFetch).toBe(true)
  return { wrapper, vm }
}

describe('explorer Page', () => {
  beforeEach(() => {
    globalThis.fetch = vi.fn()
  })

  afterEach(() => {
    mounted.splice(0).forEach(wrapper => wrapper.unmount())
    endpoints.splice(0).forEach(remove => remove())
    // the app settings are one store of the whole page: a test that changes them puts them back
    useSettings().reset()
    // toasts are app-wide, so a failed fetch's would be shown by the next test's page
    useToast().clear()
  })

  it('renders the page', async () => {
    vi.mocked(globalThis.fetch).mockResolvedValue(
      new Response(JSON.stringify({ dwd: ['observation'] }), { status: 200 }),
    )

    const wrapper = await mountSuspended(ExplorerPage)
    mounted.push(wrapper)
    expect(wrapper.exists()).toBe(true)
  })

  it('displays parameter selection', async () => {
    vi.mocked(globalThis.fetch).mockResolvedValue(
      new Response(JSON.stringify({ dwd: ['observation'] }), { status: 200 }),
    )

    const wrapper = await mountSuspended(ExplorerPage)
    mounted.push(wrapper)

    expect(wrapper.find('h2').text(), 'the card that holds provider, network, resolution and dataset').toBe('Data')
  })

  it('shows the placeholder of the tools where the result will be, until a place is chosen', async () => {
    vi.mocked(globalThis.fetch).mockResolvedValue(
      new Response(JSON.stringify({ dwd: ['observation'] }), { status: 200 }),
    )

    const wrapper = await mountSuspended(ExplorerPage)
    mounted.push(wrapper)

    expect(wrapper.find('[data-testid="tool-placeholder"]').attributes('data-tool')).toBe('explorer')
    expect(wrapper.text()).toContain('choose a station or a point, by search or on the map, and click “Show” to load data')
  })

  it('displays station mode options', async () => {
    vi.mocked(globalThis.fetch).mockResolvedValue(
      new Response(JSON.stringify({ dwd: ['observation'] }), { status: 200 }),
    )

    const wrapper = await mountSuspended(ExplorerPage)
    mounted.push(wrapper)

    // Check that the component renders successfully
    expect(wrapper.exists()).toBe(true)
  })

  it('has data viewer component', async () => {
    vi.mocked(globalThis.fetch).mockResolvedValue(
      new Response(JSON.stringify({ dwd: ['observation'] }), { status: 200 }),
    )

    const wrapper = await mountSuspended(ExplorerPage)
    mounted.push(wrapper)

    // Check if DataViewer component is present
    expect(wrapper.html()).toBeTruthy()
  })

  it('clicking Show fetches values into the table, and clicking Reset clears them', async () => {
    const { wrapper, vm } = await mountWithSelection(() => ({ values: [VALUE_ROW] }))

    const showButton = wrapper.findAll('button').find(b => b.text() === 'Show')
    await showButton!.trigger('click')
    await vi.waitFor(() => expect(wrapper.text()).toContain('12.3'))
    // nothing has changed since, so there is nothing new to fetch
    expect(vm.canFetch).toBe(false)

    const resetButton = wrapper.findAll('button').find(b => b.text() === 'Reset')
    await resetButton!.trigger('click')
    await wrapper.vm.$nextTick()

    expect(wrapper.text()).not.toContain('12.3')
    expect(vm.canFetch).toBe(true)
  })

  it('tells a 200 page of HTML for the values as a failure, not as a table with no rows (GH-3841)', async () => {
    const { wrapper, vm } = await mountWithSelection((event) => {
      setResponseHeader(event, 'content-type', 'text/html')
      return '<!doctype html><html><body>Bad gateway</body></html>'
    })

    await wrapper.findAll('button').find(b => b.text() === 'Show')!.trigger('click')
    await vi.waitFor(() => expect(vm.dataViewerRef.fetchErrorMessage).toContain('The API answered with a web page, not data'))
    // the error state of the table, as any failed fetch has it
    await vi.waitFor(() => expect(wrapper.text()).toContain('The API answered with a web page, not data'))
    expect(wrapper.text()).not.toContain('12.3')
  })

  it('shows a real answer with no rows as no rows, with no failure (GH-3841)', async () => {
    const { wrapper, vm } = await mountWithSelection(() => ({ values: [] }))

    await wrapper.findAll('button').find(b => b.text() === 'Show')!.trigger('click')
    await vi.waitFor(() => expect(vm.dataViewerRef.valuesPending).toBe(false))
    await vi.waitFor(() => expect(vm.canFetch).toBe(false))
    expect(vm.dataViewerRef.fetchErrorMessage).toBeNull()
  })

  it('offers Show again for the same selection after the fetch failed', async () => {
    // failing until the test lets it answer: a GET that fails is retried once on its own. The answer is
    // then held until the test lets it go
    let failing = true
    let release!: () => void
    const held = new Promise<void>(resolve => (release = resolve))
    const { wrapper, vm } = await mountWithSelection(async () => {
      if (failing)
        throw createError({ statusCode: 502, statusMessage: 'Bad Gateway' })
      await held
      return { values: [VALUE_ROW] }
    })

    const showButton = () => wrapper.findAll('button').find(b => b.text() === 'Show')!
    await showButton().trigger('click')
    await vi.waitFor(() => expect(vm.dataViewerRef.fetchErrorMessage).toBeTruthy())
    await vi.waitFor(() => expect(showButton().attributes('disabled')).toBeUndefined())
    expect(wrapper.text()).not.toContain('12.3')

    failing = false
    await showButton().trigger('click')
    // the failed fetch's error stays until the retry answers, but the retry is under way
    await vi.waitFor(() => expect(vm.dataViewerRef.valuesPending).toBe(true))
    expect(vm.canFetch).toBe(false)
    release()
    await vi.waitFor(() => expect(wrapper.text()).toContain('12.3'))
    expect(vm.canFetch).toBe(false)
  })

  it('keeps Show disabled while a fetch is under way, and for a newer Fetch that cancelled it', async () => {
    // the first request's answer is held until the test lets it go, and differs from the second's
    let release!: () => void
    const held = new Promise<void>(resolve => (release = resolve))
    let requests = 0
    let firstAnswered = false
    const { wrapper, vm } = await mountWithSelection(async () => {
      requests += 1
      if (requests === 1) {
        await held
        firstAnswered = true
        return { values: [VALUE_ROW] }
      }
      return { values: [{ ...VALUE_ROW, value: 45.6 }] }
    })

    const showButton = () => wrapper.findAll('button').find(b => b.text() === 'Show')!
    await showButton().trigger('click')
    await vi.waitFor(() => expect(requests).toBe(1))
    expect(vm.canFetch).toBe(false)

    // the readable names are the app settings': changed there, the request differs, and Show is offered
    useSettings().settings.value.friendlyLabels = false
    await wrapper.vm.$nextTick()
    expect(vm.canFetch).toBe(true)
    await showButton().trigger('click')
    await vi.waitFor(() => expect(wrapper.text()).toContain('45.6'))
    expect(vm.canFetch).toBe(false)
    expect(wrapper.text()).not.toContain('12.3')

    // let the held handler finish, within this test. Its answer cannot reach the table whenever it
    // comes: useAsyncData rejects a cancelled fetch as it is aborted, not when its answer arrives
    release()
    await vi.waitFor(() => expect(firstAnswered).toBe(true))
  })

  it('offers Show again when the station is removed and chosen again', async () => {
    const { wrapper, vm } = await mountWithSelection(() => ({ values: [VALUE_ROW] }))

    await wrapper.findAll('button').find(b => b.text() === 'Show')!.trigger('click')
    await vi.waitFor(() => expect(wrapper.text()).toContain('12.3'))
    expect(vm.canFetch).toBe(false)

    // with no station the viewer is gone, and it comes back empty
    vm.stationSelectionState.selection.stations = []
    await wrapper.vm.$nextTick()
    expect(vm.dataViewerRef).toBeNull()
    vm.stationSelectionState.selection.stations = [{ station_id: '00001', name: 'Test Station' }]
    await vi.waitFor(() => expect(vm.canFetch).toBe(true))
    expect(wrapper.text()).not.toContain('12.3')
  })

  it('keeps Show disabled when a setting the request does not carry changes', async () => {
    const { wrapper, vm } = await mountWithSelection(() => ({ values: [VALUE_ROW] }))

    await wrapper.findAll('button').find(b => b.text() === 'Show')!.trigger('click')
    await vi.waitFor(() => expect(wrapper.text()).toContain('12.3'))
    expect(vm.canFetch).toBe(false)

    // an interpolation point is sent only in interpolation mode; this is station mode
    vm.stationSelectionState.interpolation.latitude = 50.1
    await wrapper.vm.$nextTick()
    expect(vm.canFetch).toBe(false)

    // the shape is sent in station mode, so changing it asks for something new
    vm.dataSettings.shape = 'wide'
    await wrapper.vm.$nextTick()
    expect(vm.canFetch).toBe(true)
  })

  it('offers Show again when a setting sent empty becomes NaN', async () => {
    const { wrapper, vm } = await mountWithSelection(() => ({ values: [VALUE_ROW] }))
    // the share is sent only where stations are skipped; a cleared number input is null
    vm.dataSettings.skipEmpty = true
    vm.dataSettings.skipThreshold = null
    await wrapper.vm.$nextTick()

    await wrapper.findAll('button').find(b => b.text() === 'Show')!.trigger('click')
    await vi.waitFor(() => expect(wrapper.text()).toContain('12.3'))
    expect(vm.canFetch).toBe(false)

    // sent as "NaN" where null is sent as the default share, so another request, though JSON writes both as null
    vm.dataSettings.skipThreshold = Number.NaN
    await wrapper.vm.$nextTick()
    expect(vm.canFetch).toBe(true)
  })
})

describe('explorer Page station picker', () => {
  afterEach(() => {
    mounted.splice(0).forEach(wrapper => wrapper.unmount())
    endpoints.splice(0).forEach(remove => remove())
    useToast().clear()
  })

  it('picks stations with the shared station picker, for several stations, with a mode of its own', async () => {
    const { wrapper } = await mountWithSelection(() => ({ values: [] }))
    const picker = wrapper.findComponent(StationPicker)
    expect(picker.exists()).toBe(true)
    expect((picker.props() as any).tool).toBe('explorer')
    expect((picker.props() as any).multiple).toBe(true)
    // the station chosen is a chip, and the toggle offers the list and the map
    expect(picker.findAll('[data-station-chip]').map(chip => chip.text())).toEqual(['Test Station (00001) ×'])
    expect(picker.findAll('[role="radio"]').map(radio => radio.text())).toEqual(['List', 'Map'])
  })
})

describe('explorer Page station details', () => {
  afterEach(() => {
    mounted.splice(0).forEach(wrapper => wrapper.unmount())
    endpoints.splice(0).forEach(remove => remove())
    useToast().clear()
  })

  it('shows a dash for a chosen station without a position', async () => {
    // dwd/derived climate_correction_factor's stations are postcodes, sent with null coordinates,
    // which reached `.toFixed()` and took the table down
    const { wrapper, vm } = await mountWithSelection(() => ({ values: [] }))
    vm.stationSelectionState.selection.stations = [
      { station_id: '01067', name: null, region: null, latitude: null, longitude: null, elevation: null },
      { station_id: '00001', name: 'Test Station', region: 'Berlin', latitude: 52.5, longitude: 13.4, elevation: 34 },
    ]
    await wrapper.vm.$nextTick()

    await wrapper.findAll('button').find(b => b.text() === 'Stations Details')!.trigger('click')
    await vi.waitFor(() => expect(wrapper.find('table').exists()).toBe(true))

    const rows = wrapper.findAll('tbody tr').map(row => row.findAll('td').map(cell => cell.text()))
    expect(rows.map(cells => cells.slice(0, 5))).toEqual([
      ['01067', '', '', '-', '-'],
      ['00001', 'Test Station', 'Berlin', '52.5000', '13.4000'],
    ])
  })
})

describe('explorer Page DWD DMO lead time', () => {
  // `/api/coverage?provider=dwd&network=dmo`, cut down to a 1-hourly and a 3-hourly parameter of
  // `icon`, and `icon_eu`, which publishes only the short run
  function dmoCoverage() {
    const parameter = (name: string) => ({ name, name_original: name, unit_type: 'precipitation' as const, unit: 'millimeter', description: null })
    return coverageAnswer({
      hourly: {
        description: null,
        datasets: {
          icon: { description: null, parameters: [parameter('precipitation_amount_last_1h'), parameter('precipitation_amount_last_3h')] },
          icon_eu: { description: null, parameters: [parameter('precipitation_amount_last_1h')] },
        },
      },
    } satisfies ProviderNetworkCoverageResponse)
  }

  // the query of every /api/values request, in order
  const sent: Record<string, unknown>[] = []

  afterEach(() => {
    mounted.splice(0).forEach(wrapper => wrapper.unmount())
    endpoints.splice(0).forEach(remove => remove())
    sent.splice(0)
    useToast().clear()
  })

  // Mount the page at `query`, as a shared link restores it, with a station chosen
  async function mountAt(query: string) {
    endpoints.push(registerEndpoint('/api/coverage', (event) => {
      const q = getQuery(event)
      if (q.network === 'dmo')
        return dmoCoverage()
      return dailyClimateSummaryCoverage()
    }))
    endpoints.push(registerEndpoint('/api/providers', () => networksAnswer({ dwd: { dmo: {}, observation: {} } })))
    endpoints.push(registerEndpoint('/api/stations', () => ({
      stations: [{ station_id: '10147', name: 'Hamburg', latitude: 53.6, longitude: 10.0 }],
    })))
    endpoints.push(registerEndpoint('/api/values', (event) => {
      sent.push(getQuery(event))
      return { values: [] }
    }))

    const wrapper = await mountSuspended(ExplorerWithApp, { attachTo: document.body, route: `/explorer?${query}` })
    mounted.push(wrapper)
    const vm = wrapper.findComponent(ExplorerPage).vm as any
    await vi.waitFor(
      () => expect((wrapper.findComponent(ParameterSelection).vm as any).isInitializing).toBe(false),
      { timeout: 5000 },
    )
    vm.stationSelectionState.selection.stations = [{ station_id: '10147', name: 'Hamburg' }]
    await vi.waitFor(() => expect(vm.canFetch).toBe(true))
    return { wrapper, vm }
  }

  const ICON = 'provider=dwd&network=dmo&resolution=hourly&dataset=icon&parameters=precipitation_amount_last_3h'
  const leadTimeCard = (wrapper: any) => wrapper.find('[data-testid="lead-time"]')
  const button = (wrapper: any, label: string) => wrapper.findAll('button').find((b: any) => b.text() === label)!

  // click Show, and return the query the values were asked for with
  async function show(wrapper: any) {
    const before = sent.length
    await button(wrapper, 'Show').trigger('click')
    await vi.waitFor(() => expect(sent.length).toBe(before + 1))
    return sent[before]!
  }

  // the URL's query once the page has written the chosen station into it, which a link it was
  // opened at does not carry
  async function writtenQuery() {
    await vi.waitFor(() => expect(useRouter().currentRoute.value.query.stations).toBe('10147'))
    return useRouter().currentRoute.value.query
  }

  it('sends the long run chosen for icon, and offers Show again for it', async () => {
    const { wrapper, vm } = await mountAt(ICON)
    expect(leadTimeCard(wrapper).exists()).toBe(true)

    expect((await show(wrapper)).lead_time).toBe('short')
    await vi.waitFor(() => expect(vm.canFetch).toBe(false))

    await button(wrapper, 'Long: 78 to 168 h, 3-hourly').trigger('click')
    // another run is another request
    await vi.waitFor(() => expect(vm.canFetch).toBe(true))
    expect((await show(wrapper)).lead_time).toBe('long')
    await vi.waitFor(() => expect(useRouter().currentRoute.value.query.leadTime).toBe('long'))
  })

  it('tells which run is chosen: aria-pressed is true on that button alone, in a group named Forecast run (GH-3989)', async () => {
    const { wrapper } = await mountAt(ICON)
    const group = leadTimeCard(wrapper).find('[role="group"]')
    expect(group.attributes('aria-label')).toBe('Forecast run')
    const pressed = () => group.findAll('button').map((b: any) => b.attributes('aria-pressed'))
    expect(group.findAll('button')).toHaveLength(2)
    expect(pressed()).toEqual(['true', 'false'])

    await group.findAll('button')[1]!.trigger('click')
    await vi.waitFor(() => expect(pressed()).toEqual(['false', 'true']))
  })

  it('restores the long run from a shared link, and sends it', async () => {
    const { wrapper } = await mountAt(`${ICON}&leadTime=long`)
    expect((await show(wrapper)).lead_time).toBe('long')
    expect((await writtenQuery()).leadTime).toBe('long')
  })

  it('offers no run for icon_eu, which has only the short one, and sends none', async () => {
    const { wrapper } = await mountAt('provider=dwd&network=dmo&resolution=hourly&dataset=icon_eu&leadTime=long')
    expect(leadTimeCard(wrapper).exists()).toBe(false)
    expect((await show(wrapper)).lead_time).toBeUndefined()
    expect((await writtenQuery()).leadTime).toBeUndefined()
  })

  it('offers no run outside DWD DMO, and sends none', async () => {
    const { wrapper } = await mountAt('provider=dwd&network=observation&resolution=daily&dataset=climate_summary&parameters=temperature_air_max_2m&leadTime=long')
    expect(leadTimeCard(wrapper).exists()).toBe(false)
    expect((await show(wrapper)).lead_time).toBeUndefined()
    expect((await writtenQuery()).leadTime).toBeUndefined()
  })

  it.each([
    ['network', 'observation'],
    ['provider', 'noaa'],
    ['resolution', 'daily'],
    ['dataset', 'icon_eu'],
  ])('goes back to the short run when the %s changes', async (field, other) => {
    const { wrapper, vm } = await mountAt(`${ICON}&leadTime=long`)
    const selection = vm.parameterSelectionState.selection
    selection[field] = other
    await vi.waitFor(() => expect(vm.leadTime).toBe('short'))
    await vi.waitFor(() => expect(useRouter().currentRoute.value.query.leadTime).toBeUndefined())

    // back on icon, the run offered is the default one, not the one chosen before
    selection.provider = 'dwd'
    selection.network = 'dmo'
    selection.resolution = 'hourly'
    selection.dataset = 'icon'
    await vi.waitFor(() => expect(leadTimeCard(wrapper).exists()).toBe(true))
    expect(vm.leadTime).toBe('short')
    expect(vm.dataViewerRef).toBeNull()
    vm.stationSelectionState.selection.stations = [{ station_id: '10147', name: 'Hamburg' }]
    await vi.waitFor(() => expect(vm.canFetch).toBe(true))
    expect((await show(wrapper)).lead_time).toBe('short')
    expect((await writtenQuery()).leadTime).toBeUndefined()
  })
})

describe('explorer Page DWD DMO parameters per run', () => {
  // `/api/coverage?provider=dwd&network=dmo`, cut down to a parameter only the short run carries,
  // one only the long run carries and two both carry, with the runs the backend names for each
  function dmoCoverage() {
    const parameter = (name: string, lead_times: Array<'short' | 'long'>) => ({ name, name_original: name, unit_type: 'precipitation' as const, unit: 'millimeter', description: null, lead_times })
    return coverageAnswer({
      hourly: {
        description: null,
        datasets: {
          icon: {
            description: null,
            parameters: [
              parameter('precipitation_amount_last_1h', ['short']),
              parameter('precipitation_amount_last_3h', ['long']),
              parameter('temperature_air_2m', ['short', 'long']),
              parameter('wind_speed', ['short', 'long']),
            ],
          },
        },
      },
    } satisfies ProviderNetworkCoverageResponse)
  }

  // the parameters of every /api/values request, in order, with the run they were asked of
  const sent: { parameters: string[], leadTime: unknown }[] = []

  afterEach(() => {
    mounted.splice(0).forEach(wrapper => wrapper.unmount())
    endpoints.splice(0).forEach(remove => remove())
    sent.splice(0)
    useToast().clear()
  })

  // Mount the page at icon with `query` added, as a shared link restores it, with a station chosen
  async function mountAt(query: string) {
    endpoints.push(registerEndpoint('/api/coverage', () => dmoCoverage()))
    endpoints.push(registerEndpoint('/api/providers', () => networksAnswer({ dwd: { dmo: {} } })))
    endpoints.push(registerEndpoint('/api/stations', () => ({
      stations: [{ station_id: '10147', name: 'Hamburg', latitude: 53.6, longitude: 10.0 }],
    })))
    endpoints.push(registerEndpoint('/api/values', (event) => {
      const q = getQuery(event)
      sent.push({ parameters: String(q.parameters).split(',').sort(), leadTime: q.lead_time })
      return { values: [] }
    }))

    const wrapper = await mountSuspended(ExplorerWithApp, { attachTo: document.body, route: `/explorer?provider=dwd&network=dmo&resolution=hourly&dataset=icon${query}` })
    mounted.push(wrapper)
    const vm = wrapper.findComponent(ExplorerPage).vm as any
    const selection = wrapper.findComponent(ParameterSelection).vm as any
    await vi.waitFor(() => expect(selection.isInitializing).toBe(false), { timeout: 5000 })
    vm.stationSelectionState.selection.stations = [{ station_id: '10147', name: 'Hamburg' }]
    await vi.waitFor(() => expect(vm.canFetch).toBe(true))
    return { wrapper, vm, selection }
  }

  const button = (wrapper: any, label: string) => wrapper.findAll('button').find((b: any) => b.text() === label)!

  // click Show, and return what the values were asked for
  async function show(wrapper: any) {
    const before = sent.length
    await button(wrapper, 'Show').trigger('click')
    await vi.waitFor(() => expect(sent.length).toBe(before + 1))
    return sent[before]!
  }

  it('offers and selects what the short run carries, and every one the long run carries once chosen', async () => {
    const { wrapper, vm, selection } = await mountAt('')
    expect(selection.params).toEqual(['precipitation_amount_last_1h', 'temperature_air_2m', 'wind_speed'])
    expect(await show(wrapper)).toEqual({
      parameters: ['hourly/icon/precipitation_amount_last_1h', 'hourly/icon/temperature_air_2m', 'hourly/icon/wind_speed'],
      leadTime: 'short',
    })

    await button(wrapper, 'Long: 78 to 168 h, 3-hourly').trigger('click')
    await vi.waitFor(() => expect(selection.params).toEqual(['precipitation_amount_last_3h', 'temperature_air_2m', 'wind_speed']))
    await vi.waitFor(() => expect(vm.canFetch).toBe(true))
    expect(await show(wrapper)).toEqual({
      parameters: ['hourly/icon/precipitation_amount_last_3h', 'hourly/icon/temperature_air_2m', 'hourly/icon/wind_speed'],
      leadTime: 'long',
    })
  })

  it('drops from a partial selection the parameters the run chosen does not carry', async () => {
    const { wrapper, vm } = await mountAt('&parameters=precipitation_amount_last_1h,temperature_air_2m')
    // the link's parameters are kept, the one only the short run carries among them
    expect(vm.parameterSelectionState.selection.parameters).toEqual(['precipitation_amount_last_1h', 'temperature_air_2m'])
    await button(wrapper, 'Long: 78 to 168 h, 3-hourly').trigger('click')
    await vi.waitFor(() => expect(vm.parameterSelectionState.selection.parameters).toEqual(['temperature_air_2m']))
    await vi.waitFor(() => expect(vm.canFetch).toBe(true))
    expect(await show(wrapper)).toEqual({ parameters: ['hourly/icon/temperature_air_2m'], leadTime: 'long' })
  })

  it('restores from a link only the parameters its run carries', async () => {
    const { wrapper } = await mountAt('&parameters=precipitation_amount_last_1h,precipitation_amount_last_3h,temperature_air_2m&leadTime=long')
    expect(await show(wrapper)).toEqual({
      parameters: ['hourly/icon/precipitation_amount_last_3h', 'hourly/icon/temperature_air_2m'],
      leadTime: 'long',
    })
  })
})

describe('explorer Page toggle groups tell which button is chosen (GH-3989)', () => {
  afterEach(() => {
    mounted.splice(0).forEach(wrapper => wrapper.unmount())
    endpoints.splice(0).forEach(remove => remove())
  })

  // the chosen button of a group named `label`, and every button's `aria-pressed`, by its text
  const groupOf = (wrapper: any, label: string) => wrapper.find(`[role="group"][aria-label="${label}"]`)
  const pressedIn = (group: any) => Object.fromEntries(group.findAll('button').map((b: any) => [b.text(), b.attributes('aria-pressed')]))

  it('says which mode is chosen, and moves it with a click', async () => {
    const { wrapper, vm } = await mountWithSelection(() => ({ values: [] }))
    const group = groupOf(wrapper, 'Mode')
    expect(group.exists()).toBe(true)
    expect(pressedIn(group)).toEqual({ Station: 'true', Interpolation: 'false', Summary: 'false' })

    await group.findAll('button').find((b: any) => b.text() === 'Interpolation')!.trigger('click')
    await vi.waitFor(() => expect(pressedIn(groupOf(wrapper, 'Mode'))).toEqual({ Station: 'false', Interpolation: 'true', Summary: 'false' }))
    expect(vm.stationSelectionState.mode).toBe('interpolation')

    // a change that does not come from a click is told as well
    vm.stationSelectionState.mode = 'summary'
    await vi.waitFor(() => expect(pressedIn(groupOf(wrapper, 'Mode'))).toEqual({ Station: 'false', Interpolation: 'false', Summary: 'true' }))
  })

  it('says which shape and which skip criterion are chosen, in groups named by their labels', async () => {
    const { wrapper, vm } = await mountWithSelection(() => ({ values: [] }))
    await wrapper.findAll('button').find(b => b.text() === 'Settings')!.trigger('click')
    await vi.waitFor(() => expect(wrapper.find('[role="group"][aria-labelledby="explorer-shape-label"]').exists()).toBe(true))

    const shape = () => wrapper.find('[role="group"][aria-labelledby="explorer-shape-label"]')
    expect(wrapper.find('#explorer-shape-label').text()).toBe('Shape:')
    const before = pressedIn(shape())
    expect(Object.keys(before)).toHaveLength(2)
    expect(Object.values(before).sort()).toEqual(['false', 'true'])

    const other = vm.dataSettings.shape === 'long' ? 'wide' : 'long'
    const otherButton = shape().findAll('button').find((b: any) => b.attributes('aria-pressed') === 'false')!
    await otherButton.trigger('click')
    await vi.waitFor(() => expect(vm.dataSettings.shape).toBe(other))
    await vi.waitFor(() => expect(shape().find('button[aria-pressed="true"]').element).toBe(otherButton.element))

    vm.dataSettings.skipEmpty = true
    await vi.waitFor(() => expect(wrapper.find('[role="group"][aria-labelledby="explorer-skip-criteria-label"]').exists()).toBe(true))
    const criteria = () => pressedIn(wrapper.find('[role="group"][aria-labelledby="explorer-skip-criteria-label"]'))
    expect(Object.keys(criteria())).toEqual(['min', 'mean', 'max'])
    expect(Object.values(criteria()).filter(v => v === 'true')).toHaveLength(1)
    vm.dataSettings.skipCriteria = 'max'
    await vi.waitFor(() => expect(criteria()).toEqual({ min: 'false', mean: 'false', max: 'true' }))
  })
})

describe('explorer nearby station distance', () => {
  afterEach(() => {
    mounted.splice(0).forEach(wrapper => wrapper.unmount())
    endpoints.splice(0).forEach(remove => remove())
  })

  // the backend reads it for an interpolation only, and deprecates it for a summary (GH-2333)
  it.each([
    ['interpolation', true],
    ['summary', false],
  ] as const)('offers the nearby station distance in %s mode: %s', async (mode, offered) => {
    const { wrapper, vm } = await mountWithSelection(() => ({ values: [] }))
    vm.stationSelectionState.mode = mode
    await wrapper.vm.$nextTick()
    await wrapper.findAll('button').find(b => b.text() === 'Settings')!.trigger('click')
    await vi.waitFor(() => expect(wrapper.text()).toContain('Interpolation Options'))
    expect(wrapper.text().includes('Nearby station distance')).toBe(offered)
  })
})

describe('explorer per-parameter station distance (GH-3356)', () => {
  afterEach(() => {
    mounted.splice(0).forEach(wrapper => wrapper.unmount())
    endpoints.splice(0).forEach(remove => remove())
  })

  // a cleared input must reach the request as no radius for that parameter, not as 0 and not as a
  // NaN that JSON writes as null, which the backend answers with a 422
  it.each([
    ['null', null],
    ['undefined', undefined],
  ])('keeps a cleared input (%s) an empty field, not 0', async (_name, cleared) => {
    const { wrapper, vm } = await mountWithSelection(() => ({ values: [] }))
    vm.stationSelectionState.mode = 'interpolation'
    await wrapper.vm.$nextTick()
    await wrapper.findAll('button').find(b => b.text() === 'Settings')!.trigger('click')
    await vi.waitFor(() => expect(wrapper.text()).toContain('Interpolation Options'))
    await wrapper.findAll('button').find(b => b.text() === 'Advanced Settings')!.trigger('click')
    await wrapper.findAll('button').find(b => b.text() === 'Add parameter')!.trigger('click')
    await wrapper.find('input[placeholder="parameter_name"]').setValue('temperature_air_mean_2m')
    expect(vm.dataSettings.useStationDistancePerParameter).toEqual({ temperature_air_mean_2m: 20 })

    // after the two default radii, which share its bounds
    const number = wrapper.findAllComponents(UInputNumber).filter(c => (c.props() as Record<string, unknown>).max === 200).at(-1)!
    number.vm.$emit('update:modelValue', cleared)
    await wrapper.vm.$nextTick()

    expect(Number.isNaN(vm.dataSettings.useStationDistancePerParameter.temperature_air_mean_2m)).toBe(true)
    // the row is still there, empty
    expect(vm.parameterDistanceEntries).toHaveLength(1)
    expect(Number.isNaN(vm.parameterDistanceEntries[0].distance)).toBe(true)
  })
})

describe('explorer Page skip threshold', () => {
  afterEach(() => {
    mounted.splice(0).forEach(wrapper => wrapper.unmount())
    endpoints.splice(0).forEach(remove => remove())
    useToast().clear()
  })

  it('does not go down to 0, which unticking the box says', async () => {
    // GH-2334: a share of 0 skips no station, which is what the unticked box says (GH-5183); the lowest the input takes
    // is the first step above 0
    const sent: unknown[] = []
    const { wrapper, vm } = await mountWithSelection((event) => {
      sent.push(getQuery(event).min_coverage)
      return { values: [VALUE_ROW] }
    })
    vm.dataSettings.skipEmpty = true
    await wrapper.findAll('button').find(b => b.text() === 'Settings')!.trigger('click')
    await vi.waitFor(() => expect(wrapper.text()).toContain('Threshold'))

    // the threshold's is the only number input the settings show in station mode
    expect(wrapper.findAll('input[inputmode="decimal"]')).toHaveLength(1)
    const input = wrapper.find('input[inputmode="decimal"]')
    await input.setValue('0')
    await input.trigger('blur')
    await wrapper.vm.$nextTick()
    expect(vm.dataSettings.skipThreshold).toBe(0.05)

    await wrapper.findAll('button').find(b => b.text() === 'Show')!.trigger('click')
    await vi.waitFor(() => expect(sent).toEqual(['0.05']))
  })

  it.each([
    ['a share of 0 where no station is skipped', false, 0.8, '0'],
    ['the share where stations are skipped', true, 0.8, '0.8'],
    ['the default share for a cleared box', true, null, '0.95'],
  ])('sends %s (GH-5183)', async (_, skipEmpty, skipThreshold, share) => {
    const sent: Record<string, unknown>[] = []
    const { wrapper, vm } = await mountWithSelection((event) => {
      sent.push(getQuery(event))
      return { values: [VALUE_ROW] }
    })
    Object.assign(vm.dataSettings, { skipEmpty, skipThreshold })
    await wrapper.vm.$nextTick()

    await wrapper.findAll('button').find(b => b.text() === 'Show')!.trigger('click')
    await vi.waitFor(() => expect(sent).toHaveLength(1))
    expect(sent[0]!.min_coverage).toBe(share)
    expect(Object.keys(sent[0]!).filter(key => key.startsWith('skip_'))).toEqual([])
  })
})

describe('explorer Page settings from the server (GH-2359)', () => {
  // what GET /api/settings answers on a server whose WD_TS_* variables move every setting the
  // explorer shows off wetterdienst's default. The wide shape turns drop_nulls off, as the server
  // reports it
  function serverSettings(): ServerSettings {
    const common = {
      humanize: false,
      convert_units: true,
      unit_targets: { temperature: 'degree_fahrenheit', speed: 'knots', length_long: 'furlong', angle: 'degree' },
      min_coverage: 0.8,
      min_coverage_by: 'max' as const,
      drop_nulls: false,
    }
    const geo = {
      ...common,
      estimate_radius_factors: { hourly: 1, daily: 2 },
    }
    return {
      values: { ...common, shape: 'wide' },
      interpolate: {
        ...geo,
        estimate_nearby_radius: 2.5,
        estimate_radius: {},
        estimate_radius_smooth: 60,
        estimate_radius_patchy: 30,
      },
      summarize: {
        ...geo,
        estimate_radius: {},
        estimate_radius_smooth: 60,
        estimate_radius_patchy: 30,
      },
    }
  }

  // the settings the explorer starts from where the server reports none: wetterdienst's
  const WETTERDIENST_DEFAULTS = {
    shape: 'long',
    skipEmpty: false,
    skipThreshold: 0.95,
    skipCriteria: 'min',
    dropNulls: true,
    useNearbyStationDistance: 1,
    stationDistanceHomogeneous: 40,
    stationDistanceHeterogeneous: 20,
    useStationDistancePerParameter: {},
  }

  // the server's settings, by the explorer's names
  const SERVER_DEFAULTS = {
    ...WETTERDIENST_DEFAULTS,
    shape: 'wide',
    skipEmpty: true,
    skipThreshold: 0.8,
    skipCriteria: 'max',
    dropNulls: false,
    useNearbyStationDistance: 2.5,
    stationDistanceHomogeneous: 60,
    stationDistanceHeterogeneous: 30,
  }

  // the requests GET /api/settings got
  let settingsAsked = 0

  beforeEach(() => {
    // asked once per app load: each test loads it afresh
    clearNuxtState('server-settings')
    settingsAsked = 0
  })

  afterEach(() => {
    mounted.splice(0).forEach(wrapper => wrapper.unmount())
    endpoints.splice(0).forEach(remove => remove())
    useToast().clear()
  })

  // the query Show sends to /api/values
  async function showQuery(wrapper: Awaited<ReturnType<typeof mountWithSelection>>['wrapper'], sent: Record<string, unknown>[]) {
    await wrapper.findAll('button').find(b => b.text() === 'Show')!.trigger('click')
    await vi.waitFor(() => expect(sent).toHaveLength(1))
    return sent[0]!
  }

  it('starts from the server\'s settings and sends every one, with the names and units of the app settings', async () => {
    endpoints.push(registerEndpoint('/api/settings', () => {
      settingsAsked += 1
      return serverSettings()
    }))
    const sent: Record<string, unknown>[] = []
    const { wrapper, vm } = await mountWithSelection((event) => {
      sent.push(getQuery(event))
      return { values: [VALUE_ROW] }
    })

    await vi.waitFor(() => expect(vm.dataSettings).toEqual(SERVER_DEFAULTS))
    // the boxes' placeholders, and a new parameter's radius, are the server's radii too
    expect(vm.startingSettings).toEqual(SERVER_DEFAULTS)

    const query = await showQuery(wrapper, sent)
    // the server reports humanize off, Fahrenheit, knots and furlongs: the names and units are the app settings'
    // (GH-3878), which the request names whatever the server's
    expect(query).toMatchObject({
      humanize: 'true',
      convert_units: 'true',
      shape: 'wide',
      min_coverage: '0.8',
      min_coverage_by: 'max',
      drop_nulls: 'false',
    })
    expect(JSON.parse(String(query.unit_targets))).toEqual(useSettings().settings.value.units)
    expect(settingsAsked).toBe(1)
  })

  it.each([404, 500])('keeps wetterdienst\'s settings where /api/settings answers %i', async (status) => {
    endpoints.push(registerEndpoint('/api/settings', () => {
      settingsAsked += 1
      throw createError({ statusCode: status })
    }))
    const sent: Record<string, unknown>[] = []
    const { wrapper, vm } = await mountWithSelection((event) => {
      sent.push(getQuery(event))
      return { values: [VALUE_ROW] }
    })

    await expect(useServerSettings()).resolves.toBeNull()
    expect(settingsAsked).toBeGreaterThan(0)
    expect(vm.dataSettings).toEqual(WETTERDIENST_DEFAULTS)

    // and the page works on
    const query = await showQuery(wrapper, sent)
    expect(query).toMatchObject({ humanize: 'true', shape: 'long', drop_nulls: 'true' })
    expect(query).toMatchObject({ min_coverage: '0' })
    expect(JSON.parse(String(query.unit_targets))).toMatchObject({ temperature: 'degree_celsius', speed: 'meter_per_second' })
    await vi.waitFor(() => expect(wrapper.text()).toContain('12.3'))
  })

  it('keeps what the link names and the user changed while the answer was on its way', async () => {
    let release!: () => void
    const held = new Promise<void>((resolve) => {
      release = resolve
    })
    endpoints.push(registerEndpoint('/api/settings', async () => {
      settingsAsked += 1
      await held
      return serverSettings()
    }))
    const wrapper = await mountSuspended(ExplorerPage, { route: '/explorer?shape=long' })
    mounted.push(wrapper)
    const vm = wrapper.vm as any
    await vi.waitFor(() => expect(settingsAsked).toBe(1))

    vm.dataSettings.skipThreshold = 0.5
    vm.dataSettings.stationDistanceHomogeneous = 55
    release()
    await useServerSettings()
    await wrapper.vm.$nextTick()

    expect(vm.dataSettings).toEqual({
      ...SERVER_DEFAULTS,
      // the link's
      shape: 'long',
      // the user's
      skipThreshold: 0.5,
      stationDistanceHomogeneous: 55,
    })
  })

  it('names every setting of the values in the link, which reads back the same where the server\'s differ', async () => {
    endpoints.push(registerEndpoint('/api/settings', () => serverSettings()))
    const { wrapper, vm } = await mountWithSelection(() => ({ values: [VALUE_ROW] }))
    await vi.waitFor(() => expect(vm.dataSettings.skipEmpty).toBe(true))

    // wetterdienst's own, which a link that left it out would read back as the server's
    vm.dataSettings.skipEmpty = false
    await wrapper.vm.$nextTick()
    await vi.waitFor(() => expect(useRouter().currentRoute.value.query).toMatchObject({
      shape: 'wide',
      skipEmpty: 'false',
      dropNulls: 'false',
    }))
    // the names and units are the app settings', and no part of the link (GH-3878)
    expect(useRouter().currentRoute.value.query).not.toHaveProperty('humanize')
    expect(useRouter().currentRoute.value.query).not.toHaveProperty('convertUnits')

    const link = useRouter().currentRoute.value.fullPath
    const reopened = await mountSuspended(ExplorerPage, { route: link })
    mounted.push(reopened)
    await useServerSettings()
    await reopened.vm.$nextTick()
    expect((reopened.vm as any).dataSettings).toMatchObject({ shape: 'wide', skipEmpty: false, dropNulls: false })
  })

  // each setting, a value that is not the server's, the server's own, and its key and text in the address (GH-4842)
  it.each([
    ['skipThreshold', 0.5, 0.8, 'skipThreshold', '0.5'],
    ['skipCriteria', 'mean', 'max', 'skipCriteria', 'mean'],
    ['useNearbyStationDistance', 0, 2.5, 'useNearbyStationDistance', '0'],
    ['stationDistanceHomogeneous', 10, 60, 'stationDistanceHomogeneous', '10'],
    ['stationDistanceHeterogeneous', 20, 30, 'stationDistanceHeterogeneous', '20'],
    ['useStationDistancePerParameter', { temperature_air_max_2m: 12 }, {}, 'stationDistancePerParameter', 'temperature_air_max_2m:12'],
  ])('keeps %s in the link, which reads it back, and leaves the server\'s own out', async (key, value, own, name, text) => {
    endpoints.push(registerEndpoint('/api/settings', () => serverSettings()))
    const { wrapper, vm } = await mountWithSelection(() => ({ values: [VALUE_ROW] }))
    await vi.waitFor(() => expect(vm.dataSettings.skipEmpty).toBe(true))

    vm.dataSettings[key] = value
    await vi.waitFor(() => expect(useRouter().currentRoute.value.query[name]).toBe(text))
    const link = useRouter().currentRoute.value.fullPath

    vm.dataSettings[key] = own
    await vi.waitFor(() => expect(useRouter().currentRoute.value.query).not.toHaveProperty(name))

    const reopened = await mountSuspended(ExplorerPage, { route: link })
    mounted.push(reopened)
    await useServerSettings()
    await reopened.vm.$nextTick()
    expect((reopened.vm as any).dataSettings[key]).toEqual(value)
    await wrapper.vm.$nextTick()
  })

  it('keeps a link\'s setting that is wetterdienst\'s default while the server, whose own differs, has not answered', async () => {
    let release!: () => void
    const held = new Promise<void>((resolve) => {
      release = resolve
    })
    endpoints.push(registerEndpoint('/api/settings', async () => {
      await held
      return serverSettings()
    }))
    const wrapper = await mountSuspended(ExplorerPage, { route: '/explorer?provider=dwd&network=observation&stationDistanceHomogeneous=40&useNearbyStationDistance=-1' })
    mounted.push(wrapper)
    const vm = wrapper.vm as any
    vm.dataSettings.dropNulls = false
    await vi.waitFor(() => expect(useRouter().currentRoute.value.query).toMatchObject({ dropNulls: 'false', stationDistanceHomogeneous: '40' }))
    // one out of bounds is no setting of the link
    expect(useRouter().currentRoute.value.query).not.toHaveProperty('useNearbyStationDistance')
    release()
    await useServerSettings()
    expect(vm.dataSettings).toMatchObject({ stationDistanceHomogeneous: 40, useNearbyStationDistance: 2.5 })
  })

  // a link may name no parameters, which selects the whole dataset: its radius is kept for those, and dropped for a name the backend would refuse (GH-4842)
  it('keeps a link\'s radius once the selection is known, and drops one of no selected parameter', async () => {
    endpoints.push(registerEndpoint('/api/coverage', () => dailyClimateSummaryCoverage()))
    endpoints.push(registerEndpoint('/api/providers', () => networksAnswer({ dwd: { observation: {} } })))
    const wrapper = await mountSuspended(ExplorerPage, { route: '/explorer?provider=dwd&network=observation&resolution=daily&dataset=climate_summary&mode=interpolation&stationDistancePerParameter=temperature_air_max_2m:10,Temperature_Air_Max_2m:5,no_such:3' })
    mounted.push(wrapper)
    const vm = wrapper.vm as any
    await vi.waitFor(() => expect(vm.dataSettings.useStationDistancePerParameter).toEqual({ temperature_air_max_2m: 10 }), { timeout: 5000 })
    await vi.waitFor(() => expect(useRouter().currentRoute.value.query.stationDistancePerParameter).toBe('temperature_air_max_2m:10'))
  })

  it('keeps a link\'s radius where the reader completes the selection by hand', async () => {
    endpoints.push(registerEndpoint('/api/coverage', () => dailyClimateSummaryCoverage()))
    endpoints.push(registerEndpoint('/api/providers', () => networksAnswer({ dwd: { observation: {} } })))
    const wrapper = await mountSuspended(ExplorerPage, { route: '/explorer?provider=dwd&network=observation&mode=interpolation&stationDistancePerParameter=temperature_air_max_2m:10' })
    mounted.push(wrapper)
    const vm = wrapper.vm as any
    const selection = wrapper.findComponent(ParameterSelection).vm as any
    await vi.waitFor(() => expect(selection.isInitializing).toBe(false), { timeout: 5000 })
    // nothing is selected yet, and the address holds what the link named
    vm.dataSettings.dropNulls = false
    await vi.waitFor(() => expect(useRouter().currentRoute.value.query).toMatchObject({ dropNulls: 'false', stationDistancePerParameter: 'temperature_air_max_2m:10' }))

    selection.resolution = 'daily'
    await wrapper.vm.$nextTick()
    selection.dataset = 'climate_summary'
    await vi.waitFor(() => expect(vm.parameterSelectionState.selection.parameters).toContain('temperature_air_max_2m'))
    await wrapper.vm.$nextTick()
    expect(vm.dataSettings.useStationDistancePerParameter).toEqual({ temperature_air_max_2m: 10 })
  })

  it('keeps a setting the user changed and changed back while the answer was on its way', async () => {
    let release!: () => void
    const held = new Promise<void>((resolve) => {
      release = resolve
    })
    endpoints.push(registerEndpoint('/api/settings', async () => {
      settingsAsked += 1
      await held
      return serverSettings()
    }))
    const wrapper = await mountSuspended(ExplorerPage)
    mounted.push(wrapper)
    const vm = wrapper.vm as any
    await vi.waitFor(() => expect(settingsAsked).toBe(1))

    vm.dataSettings.skipCriteria = 'max'
    vm.dataSettings.skipCriteria = 'min'
    release()
    await useServerSettings()
    await wrapper.vm.$nextTick()

    expect(vm.dataSettings.skipCriteria).toBe('min')
    // one the user left alone is the server's
    expect(vm.dataSettings.shape).toBe('wide')
  })

  it('keeps an infinite radius the server reports, which the request then leaves to it', async () => {
    endpoints.push(registerEndpoint('/api/settings', () => {
      const settings = serverSettings()
      settings.interpolate.estimate_radius_smooth = 'Infinity'
      return settings
    }))
    const wrapper = await mountSuspended(ExplorerPage)
    mounted.push(wrapper)
    const vm = wrapper.vm as any

    await vi.waitFor(() => expect(vm.dataSettings.stationDistanceHomogeneous).toBe(Number.POSITIVE_INFINITY))
    expect(vm.dataSettings.stationDistanceHeterogeneous).toBe(30)
  })

  it('asks again after a failure, which is not asked twice for a 500', async () => {
    endpoints.push(registerEndpoint('/api/settings', () => {
      settingsAsked += 1
      if (settingsAsked === 1)
        throw createError({ statusCode: 500 })
      return serverSettings()
    }))

    await expect(useServerSettings()).resolves.toBeNull()
    expect(settingsAsked).toBe(1)
    // a backend that was still starting answers the next one
    await expect(useServerSettings()).resolves.toEqual(serverSettings())
    expect(settingsAsked).toBe(2)
  })

  it('does not ask a backend without the endpoint again', async () => {
    endpoints.push(registerEndpoint('/api/settings', () => {
      settingsAsked += 1
      throw createError({ statusCode: 404 })
    }))

    await expect(useServerSettings()).resolves.toBeNull()
    await expect(useServerSettings()).resolves.toBeNull()
    expect(settingsAsked).toBe(1)
  })

  it('starts a new parameter\'s radius at 20 km where the server\'s heterogeneous one is infinite', async () => {
    endpoints.push(registerEndpoint('/api/settings', () => {
      const settings = serverSettings()
      settings.interpolate.estimate_radius_patchy = 'Infinity'
      return settings
    }))
    const wrapper = await mountSuspended(ExplorerPage)
    mounted.push(wrapper)
    const vm = wrapper.vm as any
    await vi.waitFor(() => expect(vm.startingSettings.stationDistanceHeterogeneous).toBe(Number.POSITIVE_INFINITY))

    vm.addParameterDistance()
    expect(vm.parameterDistanceEntries.at(-1).distance).toBe(20)
  })
})

describe('explorer Page names and units are the app settings\' (GH-3878)', () => {
  beforeEach(() => {
    clearNuxtState('server-settings')
    // the settings line is read from the fold-out, which the test opens
  })

  afterEach(() => {
    mounted.splice(0).forEach(wrapper => wrapper.unmount())
    endpoints.splice(0).forEach(remove => remove())
    useSettings().reset()
    useToast().clear()
  })

  async function openSettings(wrapper: Awaited<ReturnType<typeof mountWithSelection>>['wrapper']) {
    await wrapper.findAll('button').find(b => b.text() === 'Settings')!.trigger('click')
    await vi.waitFor(() => expect(wrapper.find('[data-testid="app-settings-summary"]').exists()).toBe(true))
  }

  const show = async (wrapper: Awaited<ReturnType<typeof mountWithSelection>>['wrapper'], sent: Record<string, unknown>[], count: number) => {
    await wrapper.findAll('button').find(b => b.text() === 'Show')!.trigger('click')
    await vi.waitFor(() => expect(sent).toHaveLength(count))
    return sent[count - 1]!
  }

  it('tells the app settings in one line with a link to them, and has no copy of them', async () => {
    const { wrapper } = await mountWithSelection(() => ({ values: [VALUE_ROW] }))
    await openSettings(wrapper)

    expect(wrapper.find('[data-testid="app-settings-summary-text"]').text())
      .toBe('Readable names · Units: °C, hPa, m/s')
    const link = wrapper.find('[data-testid="app-settings-summary"] a')
    expect(link.attributes('href')).toBe('/settings')
    expect(link.text()).toBe('Change in the app settings')
    // the card, its two switches and its picker of the unit targets are gone
    expect(wrapper.find('[data-testid="unit-targets"]').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('Humanize parameters')
    expect(wrapper.text()).not.toContain('Convert to SI units')
    expect(wrapper.text()).not.toContain('Unit Targets')
    // the values options stay: they are options of one query
    expect(wrapper.text()).toContain('Values Options')
    // nothing says that a link was involved
    expect(wrapper.find('[data-testid="app-settings-override"]').exists()).toBe(false)
  })

  it('sends the names, the conversion and the units of the app settings, and the next request what they became', async () => {
    const sent: Record<string, unknown>[] = []
    const { wrapper } = await mountWithSelection((event) => {
      sent.push(getQuery(event))
      return { values: [VALUE_ROW] }
    })
    await openSettings(wrapper)

    const first = await show(wrapper, sent, 1)
    expect(first).toMatchObject({ humanize: 'true', convert_units: 'true' })
    expect(JSON.parse(String(first.unit_targets))).toEqual(SETTINGS_DEFAULTS.units)

    // changed on the settings page, which is the same store
    const { settings } = useSettings()
    settings.value.friendlyLabels = false
    settings.value.units.temperature = 'degree_fahrenheit'
    settings.value.units.speed = 'knots'
    await wrapper.vm.$nextTick()
    expect(wrapper.find('[data-testid="app-settings-summary-text"]').text())
      .toBe('Original names · Units: °F, hPa, kn')

    const second = await show(wrapper, sent, 2)
    expect(second).toMatchObject({ humanize: 'false', convert_units: 'true' })
    expect(JSON.parse(String(second.unit_targets))).toMatchObject({ temperature: 'degree_fahrenheit', speed: 'knots', pressure: 'hectopascal' })

    settings.value.convertUnits = false
    await wrapper.vm.$nextTick()
    expect(wrapper.find('[data-testid="app-settings-summary-text"]').text()).toBe('Original names · Units as published')
    expect(await show(wrapper, sent, 3)).toMatchObject({ convert_units: 'false' })
  })

  it('writes no names or units to the address, so that what the app settings hold then applies', async () => {
    const { vm } = await mountWithSelection(() => ({ values: [VALUE_ROW] }))
    vm.dataSettings.shape = 'wide'
    await vi.waitFor(() => expect(useRouter().currentRoute.value.query.shape).toBe('wide'))
    expect(useRouter().currentRoute.value.query).not.toHaveProperty('humanize')
    expect(useRouter().currentRoute.value.query).not.toHaveProperty('convertUnits')
    expect(vm.dataSettings).not.toHaveProperty('unitTargets')
  })

  describe('a link of an earlier version, which names them (GH-3878)', () => {
    const SELECTION = 'provider=dwd&network=observation&resolution=daily&dataset=climate_summary&parameters=temperature_air_max_2m'
    const LINK = `/explorer?${SELECTION}&humanize=false&convertUnits=false&shape=long`

    async function openLink(route: string) {
      endpoints.push(registerEndpoint('/api/coverage', () => dailyClimateSummaryCoverage()))
      endpoints.push(registerEndpoint('/api/providers', () => networksAnswer({ dwd: { observation: {} } })))
      endpoints.push(registerEndpoint('/api/stations', () => ({ stations: [] })))
      const wrapper = await mountSuspended(ExplorerWithApp, { route, attachTo: document.body })
      mounted.push(wrapper)
      return { wrapper, vm: wrapper.findComponent(ExplorerPage).vm as any }
    }

    it('applies to that view over the app settings, which it does not change, and stays in the link', async () => {
      const { wrapper, vm } = await openLink(LINK)
      expect(vm.dataSettings).toMatchObject({ humanize: false, convertUnits: false })
      // the choice is the link's: the app settings are not written by opening it
      expect(useSettings().settings.value).toMatchObject({ friendlyLabels: true, convertUnits: true })
      await vi.waitFor(() => expect(useRouter().currentRoute.value.query).toMatchObject({ humanize: 'false', convertUnits: 'false' }))

      await openSettings(wrapper)
      expect(wrapper.find('[data-testid="app-settings-summary-text"]').text()).toBe('Original names · Units as published')
      expect(wrapper.find('[data-testid="app-settings-override"]').text()).toContain('This link decides whether names are readable and values converted')
    })

    it('goes back to the app settings with "Use my app settings", and leaves the link', async () => {
      const { wrapper, vm } = await openLink(LINK)
      await openSettings(wrapper)

      await wrapper.find('[data-testid="app-settings-override"] button').trigger('click')
      expect(vm.dataSettings.humanize).toBeUndefined()
      expect(vm.dataSettings.convertUnits).toBeUndefined()
      await vi.waitFor(() => expect(useRouter().currentRoute.value.query).not.toHaveProperty('humanize'))
      expect(useRouter().currentRoute.value.query).not.toHaveProperty('convertUnits')
      expect(wrapper.find('[data-testid="app-settings-override"]').exists()).toBe(false)
      expect(wrapper.find('[data-testid="app-settings-summary-text"]').text()).toBe('Readable names · Units: °C, hPa, m/s')
    })

    it('takes no override from a link whose values are the app settings\' own, as every address the old page wrote has', async () => {
      const { wrapper, vm } = await openLink(`/explorer?${SELECTION}&humanize=true&convertUnits=true&shape=long`)
      expect(vm.dataSettings.humanize).toBeUndefined()
      expect(vm.dataSettings.convertUnits).toBeUndefined()
      // the address is rewritten without them
      await vi.waitFor(() => expect(useRouter().currentRoute.value.query).not.toHaveProperty('humanize'))
      expect(useRouter().currentRoute.value.query).not.toHaveProperty('convertUnits')
      expect(useRouter().currentRoute.value.query.shape).toBe('long')
      await openSettings(wrapper)
      expect(wrapper.find('[data-testid="app-settings-override"]').exists()).toBe(false)
    })

    it('takes the one that differs from the app settings, and not the one that does not', async () => {
      useSettings().settings.value.friendlyLabels = false
      const { vm } = await openLink('/explorer?humanize=true&convertUnits=true')
      expect(vm.dataSettings.humanize).toBe(true)
      expect(vm.dataSettings.convertUnits).toBeUndefined()
    })

    it('holds a link against the app settings once the server has answered for them, on a first visit', async () => {
      // the settings of a first visit whose seeding is under way, the server having made names plain, as the link has
      const { settings } = useSettings()
      settings.value.seededFromServer = false
      settings.value.friendlyLabels = false
      const { wrapper, vm } = await openLink(`/explorer?${SELECTION}&humanize=false&convertUnits=true&shape=long`)
      await vi.waitFor(() => expect(useRouter().currentRoute.value.query).not.toHaveProperty('humanize'))
      expect(useRouter().currentRoute.value.query).not.toHaveProperty('convertUnits')
      expect(vm.dataSettings.humanize).toBeUndefined()
      expect(vm.dataSettings.convertUnits).toBeUndefined()
      await openSettings(wrapper)
      expect(wrapper.find('[data-testid="app-settings-override"]').exists()).toBe(false)
    })

    it('reads a link that names only one of them', async () => {
      const { vm } = await openLink('/explorer?convertUnits=false')
      expect(vm.dataSettings.convertUnits).toBe(false)
      expect(vm.dataSettings.humanize).toBeUndefined()
    })
  })
})

// the answers the page has been given to its requests for a shape's settings, in the order asked
const shapeAnswers = vi.hoisted(() => [] as Promise<unknown>[])
mockNuxtImport('serverSettingsFor', original => (...args: unknown[]) => {
  const answer = original(...args)
  shapeAnswers.push(answer)
  return answer
})

describe('explorer Page settings of the shape the user switches to (GH-2398)', () => {
  // the shape each GET /api/settings asked for, undefined for the server's own
  const asked: unknown[] = []

  beforeEach(() => {
    clearNuxtState('server-settings')
    asked.length = 0
    shapeAnswers.length = 0
  })

  afterEach(() => {
    mounted.splice(0).forEach(wrapper => wrapper.unmount())
    endpoints.splice(0).forEach(remove => remove())
    useToast().clear()
  })

  // GET /api/settings on a server with WD_TS_SHAPE=wide, which turns drop_nulls off, where the long
  // shape a request names has `dropNullsLong`: WD_TS_DROP_NULLS, or wetterdienst's true
  function wideServer(event: H3Event, dropNullsLong = true) {
    const shape = getQuery(event).shape === 'long' ? 'long' : 'wide'
    return { values: { shape, drop_nulls: shape === 'long' ? dropNullsLong : false } }
  }

  // the explorer on that server, with its settings in and Settings open
  async function mountOnWideServer(sent: Record<string, unknown>[]) {
    const { wrapper, vm } = await mountWithSelection((event) => {
      sent.push(getQuery(event))
      return { values: [VALUE_ROW] }
    })
    await vi.waitFor(() => expect(vm.dataSettings).toMatchObject({ shape: 'wide', dropNulls: false }))
    await wrapper.findAll('button').find(b => b.text() === 'Settings')!.trigger('click')
    await vi.waitFor(() => expect(wrapper.findAll('button').some(b => b.text() === 'Long')).toBe(true))
    return { wrapper, vm }
  }

  async function switchShape(wrapper: Awaited<ReturnType<typeof mountWithSelection>>['wrapper'], label: string) {
    await wrapper.findAll('button').find(b => b.text() === label)!.trigger('click')
  }

  // the page done with the shape's answers: a request it would make is made once the tasks queued
  // have run, and each answer is taken in before an await on it made after the page's returns
  async function settle() {
    await new Promise(resolve => setTimeout(resolve))
    await Promise.all(shapeAnswers)
    await nextTick()
  }

  it.each([true, false])('takes the long shape\'s Drop nulls (%s) where the user switches to it, and sends it', async (dropNullsLong) => {
    endpoints.push(registerEndpoint('/api/settings', (event) => {
      asked.push(getQuery(event).shape)
      return wideServer(event, dropNullsLong)
    }))
    const sent: Record<string, unknown>[] = []
    const { wrapper, vm } = await mountOnWideServer(sent)

    await switchShape(wrapper, 'Long')
    await vi.waitFor(() => expect(asked).toEqual([undefined, 'long']))
    await vi.waitFor(() => expect(vm.dataSettings.dropNulls).toBe(dropNullsLong))

    await wrapper.findAll('button').find(b => b.text() === 'Show')!.trigger('click')
    await vi.waitFor(() => expect(sent).toHaveLength(1))
    expect(sent[0]).toMatchObject({ shape: 'long', drop_nulls: String(dropNullsLong) })
  })

  it('keeps a Drop nulls the user changed', async () => {
    endpoints.push(registerEndpoint('/api/settings', (event) => {
      asked.push(getQuery(event).shape)
      return wideServer(event)
    }))
    const { wrapper, vm } = await mountOnWideServer([])

    // changed and changed back, which is still the user's
    vm.dataSettings.dropNulls = true
    vm.dataSettings.dropNulls = false
    await switchShape(wrapper, 'Long')
    await vi.waitFor(() => expect(asked).toEqual([undefined, 'long']))
    await settle()
    expect(shapeAnswers).toHaveLength(1)

    expect(vm.dataSettings).toMatchObject({ shape: 'long', dropNulls: false })
  })

  // the page opened from the link it wrote on that server, as a reload does
  async function mountFromLink(query: string) {
    endpoints.push(registerEndpoint('/api/settings', (event) => {
      asked.push(getQuery(event).shape)
      return { values: { ...wideServer(event).values, humanize: false } }
    }))
    const wrapper = await mountSuspended(ExplorerPage, { route: `/explorer?shape=wide&${query}` })
    mounted.push(wrapper)
    const vm = wrapper.vm as any
    await expect(useServerSettings()).resolves.not.toBeNull()
    await settle()
    return vm
  }

  it('takes the link\'s Drop nulls on load, over the server\'s', async () => {
    const vm = await mountFromLink('dropNulls=true')

    expect(vm.dataSettings).toMatchObject({ shape: 'wide', dropNulls: true })
    expect(asked).toEqual([undefined])
  })

  it('takes the new shape\'s Drop nulls over the link\'s, and keeps the link\'s other settings (GH-2400)', async () => {
    const vm = await mountFromLink('dropNulls=false')

    vm.dataSettings.shape = 'long'
    await vi.waitFor(() => expect(asked).toEqual([undefined, 'long']))
    await settle()

    expect(vm.dataSettings).toMatchObject({ shape: 'long', dropNulls: true })
  })

  it('keeps a Drop nulls the link names and the user changed (GH-2400)', async () => {
    const vm = await mountFromLink('dropNulls=false')

    // changed and changed back, which is still the user's
    vm.dataSettings.dropNulls = true
    vm.dataSettings.dropNulls = false
    vm.dataSettings.shape = 'long'
    await vi.waitFor(() => expect(asked).toEqual([undefined, 'long']))
    await settle()
    expect(shapeAnswers).toHaveLength(1)

    expect(vm.dataSettings).toMatchObject({ shape: 'long', dropNulls: false })
  })

  it.each([404, 422, 500])('keeps Drop nulls where /api/settings answers the shape with a %i', async (status) => {
    endpoints.push(registerEndpoint('/api/settings', (event) => {
      asked.push(getQuery(event).shape)
      if (getQuery(event).shape)
        throw createError({ statusCode: status })
      return wideServer(event)
    }))
    const { wrapper, vm } = await mountOnWideServer([])

    await switchShape(wrapper, 'Long')
    await vi.waitFor(() => expect(asked).toEqual([undefined, 'long']))
    await settle()

    expect(vm.dataSettings).toMatchObject({ shape: 'long', dropNulls: false })
  })

  it('does not ask a backend without /api/settings for the shape', async () => {
    endpoints.push(registerEndpoint('/api/settings', (event) => {
      asked.push(getQuery(event).shape)
      throw createError({ statusCode: 404 })
    }))
    const wrapper = await mountSuspended(ExplorerPage)
    mounted.push(wrapper)
    const vm = wrapper.vm as any
    await expect(useServerSettings()).resolves.toBeNull()

    vm.dataSettings.shape = 'wide'
    await settle()

    expect(asked).toEqual([undefined])
    expect(vm.dataSettings).toMatchObject({ shape: 'wide', dropNulls: true })
  })

  it('lays the shape\'s Drop nulls over the first answer, where the user switched before it came', async () => {
    let release!: () => void
    const held = new Promise<void>((resolve) => {
      release = resolve
    })
    // a server of wetterdienst's long shape, whose wide one turns drop_nulls off
    endpoints.push(registerEndpoint('/api/settings', async (event) => {
      const shape = getQuery(event).shape
      asked.push(shape)
      if (!shape)
        await held
      return { values: { shape: shape ?? 'long', drop_nulls: shape !== 'wide' } }
    }))
    const wrapper = await mountSuspended(ExplorerPage)
    mounted.push(wrapper)
    const vm = wrapper.vm as any
    await vi.waitFor(() => expect(asked).toEqual([undefined]))

    vm.dataSettings.shape = 'wide'
    await settle()
    release()
    await vi.waitFor(() => expect(asked).toEqual([undefined, 'wide']))
    await settle()

    expect(vm.dataSettings).toMatchObject({ shape: 'wide', dropNulls: false })
  })

  it('takes no answer for a shape the user has switched away from since', async () => {
    let release!: () => void
    const held = new Promise<void>((resolve) => {
      release = resolve
    })
    endpoints.push(registerEndpoint('/api/settings', async (event) => {
      asked.push(getQuery(event).shape)
      if (getQuery(event).shape === 'long')
        await held
      return wideServer(event)
    }))
    const { wrapper, vm } = await mountOnWideServer([])

    await switchShape(wrapper, 'Long')
    await vi.waitFor(() => expect(asked).toEqual([undefined, 'long']))
    await switchShape(wrapper, 'Wide')
    await vi.waitFor(() => expect(asked).toEqual([undefined, 'long', 'wide']))
    expect(shapeAnswers).toHaveLength(2)
    await shapeAnswers[1]
    // the long shape's answer, drop_nulls on, comes in last
    release()
    await settle()

    expect(vm.dataSettings).toMatchObject({ shape: 'wide', dropNulls: false })
  })
})

describe('explorer Page point given by a station in a link (GH-2392)', () => {
  const HAMBURG = { station_id: '01975', name: 'Hamburg-Fuhlsbüttel', latitude: 53.6332, longitude: 9.9881, elevation: 11 }
  const LINK = 'provider=dwd&network=observation&resolution=daily&dataset=climate_summary&parameters=temperature_air_max_2m'
    + '&interpolationSource=station&interpolationStation=01975&startDate=2020-01-01&endDate=2020-01-31'

  // the requests /api/stations got
  let stationsAsked = 0
  // the gates a test holds answers on, opened after it, before its page goes
  const releases: (() => void)[] = []

  beforeEach(() => {
    stationsAsked = 0
    clearNuxtState('server-settings')
  })

  afterEach(() => {
    vi.restoreAllMocks()
    releases.splice(0).forEach(release => release())
    mounted.splice(0).forEach(wrapper => wrapper.unmount())
    endpoints.splice(0).forEach(remove => remove())
    useToast().clear()
  })

  // a gate the test opens: an answer held on it comes once `release` is called
  function gate() {
    let release!: () => void
    const held = new Promise<void>((resolve) => {
      release = resolve
    })
    releases.push(release)
    return { held, release }
  }

  // Open the link in `mode`, with the elevation it names; `stations` answers /api/stations
  async function open(stations: () => unknown, { mode = 'interpolation', elevation = '11' } = {}) {
    endpoints.push(registerEndpoint('/api/coverage', () => dailyClimateSummaryCoverage()))
    endpoints.push(registerEndpoint('/api/providers', () => networksAnswer({ dwd: { observation: {} } })))
    endpoints.push(registerEndpoint('/api/stations', () => {
      stationsAsked += 1
      return stations()
    }))
    const wrapper = await mountSuspended(ExplorerWithApp, { attachTo: document.body, route: `/explorer?${LINK}&mode=${mode}&elevation=${elevation}` })
    mounted.push(wrapper)
    return { wrapper, vm: wrapper.findComponent(ExplorerPage).vm as any }
  }

  const query = () => useRouter().currentRoute.value.query

  // the link once the page has written it, which the link it was opened at, naming no setting, is not
  async function written() {
    await vi.waitFor(() => expect(query().shape).toBeDefined())
    return query()
  }

  it.each(['interpolation', 'summary'])('restores the station as the point in %s mode, and keeps it in the link', async (mode) => {
    const { vm } = await open(() => ({ stations: [HAMBURG] }), { mode })

    await vi.waitFor(() => expect(vm.stationSelectionState.interpolation.station?.station_id).toBe('01975'))
    expect(vm.stationSelectionState.interpolation).toMatchObject({ source: 'station', latitude: 53.6332, longitude: 9.9881, elevation: 11 })
    expect(vm.hasLocationSelection).toBe(true)
    expect((await written()).interpolationStation).toBe('01975')
  })

  // a link made before GH-5158 holds the listed 0 or missing-value code as the station's height
  it.each([0, -999])('leaves out the listed %d m a link holds, and keeps a height typed over it', async (listed) => {
    const { vm } = await open(() => ({ stations: [{ ...HAMBURG, elevation: listed }] }), { elevation: String(listed) })
    await vi.waitFor(() => expect(vm.stationSelectionState.interpolation.station?.station_id).toBe('01975'))
    expect(vm.stationSelectionState.interpolation.elevation).toBeUndefined()
    await vi.waitFor(() => expect(query().elevation).toBeUndefined())
  })

  it('keeps a typed height at a station whose list gives none', async () => {
    const { vm } = await open(() => ({ stations: [{ ...HAMBURG, elevation: 0 }] }), { elevation: '830' })
    await vi.waitFor(() => expect(vm.stationSelectionState.interpolation.station?.station_id).toBe('01975'))
    expect(await written()).toMatchObject({ elevation: '830' })
  })

  it('keeps the elevation the link was copied with, typed over the station\'s', async () => {
    const { vm } = await open(() => ({ stations: [HAMBURG] }), { elevation: '500' })

    await vi.waitFor(() => expect(vm.stationSelectionState.interpolation.station?.station_id).toBe('01975'))
    expect(vm.stationSelectionState.interpolation).toMatchObject({ latitude: 53.6332, longitude: 9.9881, elevation: 500 })
    expect(await written()).toMatchObject({ interpolationStation: '01975', elevation: '500' })
  })

  it('keeps an elevation typed while the list is on its way', async () => {
    const { held, release } = gate()
    const { wrapper, vm } = await open(async () => {
      await held
      return { stations: [HAMBURG] }
    })
    await vi.waitFor(() => expect(stationsAsked).toBe(1))
    await wrapper.find('input[placeholder="e.g. 34"]').setValue('300')
    await vi.waitFor(() => expect(vm.stationSelectionState.interpolation.elevation).toBe(300))

    release()
    await vi.waitFor(() => expect(vm.stationSelectionState.interpolation.station?.station_id).toBe('01975'))
    expect(vm.stationSelectionState.interpolation.elevation).toBe(300)
  })

  it('keeps the id in the link while the list is on its way, and in every link written on the way', async () => {
    const replace = vi.spyOn(useRouter(), 'replace')
    const { held, release } = gate()
    const { vm } = await open(async () => {
      await held
      return { stations: [HAMBURG] }
    })
    await vi.waitFor(() => expect(stationsAsked).toBe(1))

    expect((await written()).interpolationStation).toBe('01975')
    expect(vm.stationSelectionState.interpolation.station).toBeUndefined()

    release()
    await vi.waitFor(() => expect(vm.stationSelectionState.interpolation.station?.station_id).toBe('01975'))
    expect(query().interpolationStation).toBe('01975')
    // the page's own: none, the one written as the station is restored included, went without it
    const links = replace.mock.calls.map(([to]) => (to as { query?: Record<string, string> }).query).filter(q => q?.mode)
    expect(links.length).toBeGreaterThan(1)
    expect(links.map(q => q!.interpolationStation)).toEqual(links.map(() => '01975'))
  })

  it('keeps the id in the link when the list fails, and restores the station on Retry', async () => {
    let fail = true
    const { wrapper, vm } = await open(() => {
      if (fail)
        throw createError({ statusCode: 400 })
      return { stations: [HAMBURG] }
    })
    await vi.waitFor(() => expect(wrapper.text()).toContain('Failed to load stations.'))

    expect((await written()).interpolationStation).toBe('01975')
    expect(vm.stationSelectionState.interpolation.station).toBeUndefined()

    fail = false
    await wrapper.findAll('button').find(b => b.text() === 'Retry')!.trigger('click')
    await vi.waitFor(() => expect(vm.stationSelectionState.interpolation.station?.station_id).toBe('01975'))
    expect(query().interpolationStation).toBe('01975')
  })

  it('keeps the id in the link while the server\'s settings are on their way, and once they come', async () => {
    const settings = gate()
    const stations = gate()
    endpoints.push(registerEndpoint('/api/settings', async () => {
      await settings.held
      return { values: { shape: 'wide' } }
    }))
    const { vm } = await open(async () => {
      await stations.held
      return { stations: [HAMBURG] }
    })

    expect((await written()).interpolationStation).toBe('01975')
    settings.release()
    await vi.waitFor(() => expect(query().shape).toBe('wide'))
    expect(query().interpolationStation).toBe('01975')

    stations.release()
    await vi.waitFor(() => expect(vm.stationSelectionState.interpolation.station?.station_id).toBe('01975'))
    expect(query().interpolationStation).toBe('01975')
  })

  // the picker offers neither: the point is left for the user to choose, as station mode leaves
  // out a station the list does not have, and the link no longer names it
  it.each([
    ['not in the list', { ...HAMBURG, station_id: '00001' }],
    ['without a position', { ...HAMBURG, latitude: null, longitude: null }],
  ])('leaves the point unset for a station %s, and drops it from the link', async (_, station) => {
    const { vm } = await open(() => ({ stations: [station] }))
    await vi.waitFor(() => expect(stationsAsked).toBe(1))

    await vi.waitFor(() => expect(query().interpolationStation).toBeUndefined())
    expect((await written()).interpolationSource).toBe('station')
    expect(vm.stationSelectionState.interpolation.station).toBeUndefined()
    expect(vm.hasLocationSelection).toBe(false)
  })

  it.each([
    ['', false],
    [', and back to a station', true],
  ])('gives the station up when the user switches to coordinates before the list came%s', async (_, back) => {
    const { held, release } = gate()
    const { wrapper, vm } = await open(async () => {
      await held
      return { stations: [HAMBURG] }
    })
    const source = (label: string) => wrapper.findAll('button').find(b => b.text() === label)!.trigger('click')
    await vi.waitFor(() => expect(stationsAsked).toBe(1))
    await source('Manual coordinates')
    await vi.waitFor(() => expect(query().interpolationSource).toBe('manual'))
    if (back) {
      await source('From station')
      await vi.waitFor(() => expect(query().interpolationSource).toBe('station'))
      expect(query().interpolationStation).toBeUndefined()
    }

    release()
    await vi.waitFor(() => expect(vm.stationSelectionState.interpolation.source).toBe(back ? 'station' : 'manual'))
    // the list has answered
    await vi.waitFor(() => expect((wrapper.findComponent(InterpolationSummarySelection).vm as any).stationsStatus).toBe('success'))
    expect(vm.stationSelectionState.interpolation.station).toBeUndefined()
    expect(vm.stationSelectionState.interpolation.latitude).toBeUndefined()
    expect(query().interpolationStation).toBeUndefined()
  })

  it('forgets the station when the dataset changes before the list came', async () => {
    const { held } = gate()
    const { vm } = await open(async () => {
      await held
      return { stations: [HAMBURG] }
    })
    await vi.waitFor(() => expect(stationsAsked).toBe(1))

    // the parameter selection takes back a resolution the provider does not have, which is a change too, and chooses the only one it has (GH-4868)
    vm.parameterSelectionState.selection.resolution = 'hourly'
    // the link is written twice, once with the resolution as it was set, and once more when the
    // parameter selection has read the provider's coverage and taken it back: wait for the second,
    // on both fields, as the first already names the point as unset
    await vi.waitFor(() => {
      expect(query().interpolationSource).toBe('manual')
      expect(query().resolution).toBe('daily')
    })
    vm.stationSelectionState.interpolation = { source: 'station' }
    await vi.waitFor(() => expect(query().interpolationSource).toBe('station'))
    expect(query().interpolationStation).toBeUndefined()
  })
})

describe('explorer Page date range from the stations\' span (GH-2439)', () => {
  afterEach(() => {
    mounted.splice(0).forEach(wrapper => wrapper.unmount())
    endpoints.splice(0).forEach(remove => remove())
    clearNuxtState('server-settings')
  })

  it('fills a required date range from the span the backend gives the chosen stations', async () => {
    endpoints.push(registerEndpoint('/api/providers', () => networksAnswer({ dwd: { observation: {} } })))
    const wrapper = await mountSuspended(ExplorerPage)
    mounted.push(wrapper)
    const vm = wrapper.vm as any
    // the parameter selection settles first, as its first choices clear the stations
    await vi.waitFor(
      () => expect((wrapper.findComponent(ParameterSelection).vm as any).isInitializing).toBe(false),
      { timeout: 5000 },
    )
    await nextTick()

    // interpolation needs a date range, which the page then takes from the stations
    vm.stationSelectionState.mode = 'interpolation'
    vm.stationSelectionState.selection.stations = [
      { station_id: '00001', name: 'Old', start_timestamp: '1950-01-01T00:00:00.000000+00:00', end_timestamp: '2020-12-31T00:00:00.000000+00:00' },
      { station_id: '00002', name: 'Young', start_timestamp: '1990-06-01T00:00:00.000000+00:00', end_timestamp: '2010-01-01T00:00:00.000000+00:00' },
    ]
    await vi.waitFor(() => expect(vm.stationSelectionState.dateRange).toMatchObject({ startDate: '1950-01-01', endDate: '2020-12-31' }))
  })
})

// Nuxt UI hands reka's number fields the app's bare locale code, `lb`, and Chrome has no data for Luxembourgish: the
// field then formats and parses in the system's language ("1,234.5", and a typed "1,5" is 15). The explorer gives each
// field the language tag, `de-LU` (GH-4037). `chromeWithoutLuxembourgish` stands in for Chrome, as Node has the data.
describe('explorer Page number fields in Luxembourgish', () => {
  let chrome: ChromeWithoutLuxembourgish | undefined

  afterEach(async () => {
    mounted.splice(0).forEach(wrapper => wrapper.unmount())
    endpoints.splice(0).forEach(remove => remove())
    useToast().clear()
    chrome?.restore()
    chrome = undefined
    await useNuxtApp().$i18n.setLocale('en')
  })

  async function interpolationSettings() {
    chrome = chromeWithoutLuxembourgish()
    await useNuxtApp().$i18n.setLocale('lb')
    const { wrapper, vm } = await mountWithSelection(() => ({ values: [] }))
    vm.stationSelectionState.mode = 'interpolation'
    await wrapper.vm.$nextTick()
    await wrapper.findAll('button').find(b => b.text() === 'Astellungen')!.trigger('click')
    await vi.waitFor(() => expect(wrapper.findAll('input[inputmode="decimal"]').length).toBeGreaterThan(0))
    return { wrapper, vm }
  }

  it('parses a typed "1,5" as 1.5 and writes it with German separators', async () => {
    const { wrapper, vm } = await interpolationSettings()
    const field = wrapper.findAllComponents(UInputNumber).find(c => (c.props() as Record<string, unknown>).step === 0.1)!
    const input = field.find('input')

    await input.setValue('1,5')
    await input.trigger('blur')
    await wrapper.vm.$nextTick()
    expect(vm.dataSettings.useNearbyStationDistance).toBe(1.5)

    await input.setValue('1.234,5')
    await input.trigger('blur')
    await wrapper.vm.$nextTick()
    expect(vm.dataSettings.useNearbyStationDistance).toBe(1234.5)
    expect((input.element as HTMLInputElement).value).toBe('1.234,5')
    expect(chrome!.passed.filter(language => /^lb(?:-|$)/i.test(language)), 'a language Chrome has no data for').toEqual([])
  })

  it('gives every number field the tag, not the code', async () => {
    const { wrapper } = await interpolationSettings()
    const fields = wrapper.findAllComponents(UInputNumber)
    expect(fields.length).toBeGreaterThan(0)
    for (const field of fields)
      expect((field.props() as Record<string, unknown>).locale).toBe('de-LU')
  })
})

describe('explorer Page URL state of the mode and the link\'s stations (GH-4773, GH-4774)', () => {
  const LIST = [
    { station_id: '00001', name: 'First', latitude: 52.5, longitude: 13.4 },
    { station_id: '00002', name: 'Second', latitude: 51.5, longitude: 12.4 },
  ]
  const LINK = 'provider=dwd&network=observation&resolution=daily&dataset=climate_summary&parameters=temperature_air_max_2m'
  const releases: (() => void)[] = []
  afterEach(() => {
    releases.splice(0).forEach(release => release())
    mounted.splice(0).forEach(wrapper => wrapper.unmount())
    endpoints.splice(0).forEach(remove => remove())
    useToast().clear()
  })

  // Open the link `search`; the station list is answered once `held` (a gate) is open, at once without it
  async function open(search: string, held?: Promise<void>) {
    endpoints.push(registerEndpoint('/api/coverage', () => dailyClimateSummaryCoverage()))
    endpoints.push(registerEndpoint('/api/providers', () => networksAnswer({ dwd: { observation: {} } })))
    endpoints.push(registerEndpoint('/api/stations', async () => {
      await held
      return { stations: LIST }
    }))
    const wrapper = await mountSuspended(ExplorerWithApp, { attachTo: document.body, route: `/explorer?${LINK}&${search}` })
    mounted.push(wrapper)
    return { wrapper, vm: wrapper.findComponent(ExplorerPage).vm as any }
  }

  const query = () => useRouter().currentRoute.value.query
  const chosen = (vm: any) => vm.stationSelectionState.selection.stations.map((s: any) => s.station_id)
  async function chooseMode(wrapper: any, label: string) {
    await wrapper.find('[role="group"][aria-label="Mode"]').findAll('button').find((b: any) => b.text() === label)!.trigger('click')
  }

  it('does not restore the link\'s stations over the user\'s when the picker is mounted again by a mode switch (GH-4773)', async () => {
    const { wrapper, vm } = await open('mode=station&stations=00001')
    await vi.waitFor(() => expect(chosen(vm)).toEqual(['00001']))

    // the user replaces the station of the link with another one
    vm.stationSelectionState.selection.stations = [{ station_id: '00002', name: 'Second' }]
    await vi.waitFor(() => expect(query().stations).toBe('00002'))

    await chooseMode(wrapper, 'Interpolation')
    await vi.waitFor(() => expect(wrapper.findComponent(StationPicker).exists()).toBe(false))
    await chooseMode(wrapper, 'Station')
    await vi.waitFor(() => expect(wrapper.findComponent(StationPicker).exists()).toBe(true))
    // the picker asks for its list again: let a restore that must not come, come
    await new Promise(resolve => setTimeout(resolve, 100))

    expect(chosen(vm)).toEqual(['00002'])
    expect(query().stations).toBe('00002')
  })

  it('restores the link\'s stations once, and not over a pick made before the station list arrived (GH-4773)', async () => {
    let release!: () => void
    const held = new Promise<void>((resolve) => {
      release = resolve
    })
    releases.push(release)
    const { wrapper, vm } = await open('mode=station&stations=00001', held)

    // the user picks while the list is on its way
    wrapper.findComponent(StationPicker).vm.$emit('update:selected', [{ station_id: '00002', name: 'Second' }])
    await vi.waitFor(() => expect(chosen(vm)).toEqual(['00002']))
    release()
    await new Promise(resolve => setTimeout(resolve, 100))

    expect(chosen(vm)).toEqual(['00002'])
  })

  it('writes the mode into the address when it is switched, with nothing else changed (GH-4774)', async () => {
    const { wrapper } = await open('mode=interpolation&interpolationSource=manual&lat=50&lon=10&startDate=2020-01-01&endDate=2020-01-31')
    await vi.waitFor(() => expect(query().shape).toBeDefined())
    const others = (q: Record<string, unknown>) => ({ ...q, mode: undefined })
    const before = others(query())
    expect(before).toMatchObject({ interpolationSource: 'manual', lat: '50', lon: '10', startDate: '2020-01-01', endDate: '2020-01-31' })

    await chooseMode(wrapper, 'Summary')
    await vi.waitFor(() => expect(query().mode).toBe('summary'))
    expect(others(query())).toEqual(before)
    await chooseMode(wrapper, 'Interpolation')
    await vi.waitFor(() => expect(query().mode).toBe('interpolation'))
    expect(others(query())).toEqual(before)
  })

  describe('the address keeps the stations (GH-4790)', () => {
    it('writes the link\'s stations while the station list has not arrived, and after it has', async () => {
      let release!: () => void
      const held = new Promise<void>((resolve) => {
        release = resolve
      })
      releases.push(release)
      const { vm } = await open('mode=station&stations=00001,00002&startDate=2020-01-01', held)

      // any write of the address (here the date range) while no station is selected yet
      vm.stationSelectionState.dateRange.endDate = '2020-01-31'
      await vi.waitFor(() => expect(query().endDate).toBe('2020-01-31'))
      expect(chosen(vm)).toEqual([])
      expect(query().stations).toBe('00001,00002')

      release()
      await vi.waitFor(() => expect(chosen(vm)).toEqual(['00001', '00002']))
      await nextTick()
      expect(query().stations).toBe('00001,00002')
    })

    it('leaves the stations out once the list has answered without any of them', async () => {
      const { vm } = await open('mode=station&stations=99999')
      // nothing of the link is in the list: nothing is selected, and the address says so
      await vi.waitFor(() => expect(vm.initialStationIds).toEqual([]))
      await vi.waitFor(() => expect(query().stations).toBeUndefined())
      expect(chosen(vm)).toEqual([])
    })

    it('keeps the stations of a link opened in another mode, and restores them when the mode is switched back', async () => {
      const { wrapper, vm } = await open('mode=interpolation&interpolationSource=manual&lat=50&lon=10&stations=00001')
      await vi.waitFor(() => expect(query().shape).toBeDefined())
      // the picker is not on screen, so the stations are the link's, waiting
      expect(wrapper.findComponent(StationPicker).exists()).toBe(false)
      expect(query().stations).toBe('00001')

      await chooseMode(wrapper, 'Summary')
      await vi.waitFor(() => expect(query().mode).toBe('summary'))
      expect(query().stations).toBe('00001')

      await chooseMode(wrapper, 'Station')
      await vi.waitFor(() => expect(chosen(vm)).toEqual(['00001']))
      await vi.waitFor(() => expect(query().mode).toBe('station'))
      expect(query().stations).toBe('00001')
    })

    it('keeps the stations picked in the station mode when another mode is chosen', async () => {
      const { wrapper, vm } = await open('mode=station&stations=00001')
      await vi.waitFor(() => expect(chosen(vm)).toEqual(['00001']))
      vm.stationSelectionState.selection.stations = [{ station_id: '00002', name: 'Second' }]
      await vi.waitFor(() => expect(query().stations).toBe('00002'))

      await chooseMode(wrapper, 'Interpolation')
      await vi.waitFor(() => expect(query().mode).toBe('interpolation'))
      expect(query().stations).toBe('00002')
      // not the link's, which the pick overruled
      await chooseMode(wrapper, 'Station')
      await vi.waitFor(() => expect(wrapper.findComponent(StationPicker).exists()).toBe(true))
      await new Promise(resolve => setTimeout(resolve, 100))
      expect(chosen(vm)).toEqual(['00002'])
      expect(query().stations).toBe('00002')
    })
  })
})

describe('explorer Page before any input (GH-4868)', () => {
  afterEach(() => {
    mounted.splice(0).forEach(wrapper => wrapper.unmount())
    endpoints.splice(0).forEach(remove => remove())
  })

  // a network that requires dates, with one network, one resolution and one dataset, and a station without a record of when it began: `wsv`, as a backend before 0.212.0 lists it
  function register() {
    endpoints.push(registerEndpoint('/api/coverage', () => dailyClimateSummaryCoverage()))
    endpoints.push(registerEndpoint('/api/providers', () => networksAnswer({ wsv: { pegel: { date_required: true } } })))
    endpoints.push(registerEndpoint('/api/stations', () => ({ stations: [{ station_id: '1', name: 'Celle' }] })))
    endpoints.push(registerEndpoint('/api/values', () => ({ values: [VALUE_ROW] })))
  }

  const dates = (wrapper: any) => wrapper.findAll('input[type="date"]').map((field: any) => field.element.value)
  const day = (ago: number) => new Date(Date.now() - ago * 86_400_000).toISOString().slice(0, 10)

  // GH-5282
  it('keeps a removed network in the address while it tells of it, so that a second visit tells it again', async () => {
    endpoints.push(registerEndpoint('/api/coverage', () => dailyClimateSummaryCoverage()))
    endpoints.push(registerEndpoint('/api/providers', () => networksAnswer({ imgw: { meteorology: {} } })))
    const wrapper = await mountSuspended(ExplorerWithApp, { attachTo: document.body, route: '/explorer?provider=imgw&network=hydrology' })
    mounted.push(wrapper)
    await vi.waitFor(() => expect(wrapper.find('[data-testid="removed-network"]').exists()).toBe(true), { timeout: 5000 })
    // the page has written its address
    await vi.waitFor(() => expect(useRouter().currentRoute.value.query.mode).toBe('station'))
    expect(useRouter().currentRoute.value.query).toMatchObject({ provider: 'imgw', network: 'hydrology' })
    const vm = wrapper.findComponent(ExplorerPage).vm as any
    expect(vm.parameterSelectionState.selection.network).toBeUndefined()

    // the reader chooses the network that is there: the address follows
    ;(wrapper.findComponent({ name: 'ParameterSelection' }).vm as any).network = 'meteorology'
    await vi.waitFor(() => expect(useRouter().currentRoute.value.query.network).toBe('meteorology'))
    expect(wrapper.find('[data-testid="removed-network"]').exists()).toBe(false)
  })

  it('chooses the options that are the only ones, starts with the last days and hands Show\'s result the focus', async () => {
    register()
    const wrapper = await mountSuspended(ExplorerWithApp, { attachTo: document.body, route: '/explorer?provider=wsv' })
    mounted.push(wrapper)
    const vm = wrapper.findComponent(ExplorerPage).vm as any
    await vi.waitFor(() => expect(vm.parameterSelectionState.selection).toMatchObject({ network: 'pegel', resolution: 'daily', dataset: 'climate_summary' }), { timeout: 5000 })

    vm.stationSelectionState.selection.stations = [{ station_id: '1', name: 'Celle' }]
    await vi.waitFor(() => expect(dates(wrapper)).toEqual([day(30), day(0)]))
    expect(wrapper.text()).not.toContain('Start date is required')
    await vi.waitFor(() => expect(wrapper.text()).toContain('The page filled in these dates.'))

    const show = wrapper.findAll('button').find(b => b.text() === 'Show')!
    await vi.waitFor(() => expect(show.attributes('disabled')).toBeUndefined())
    ;(show.element as HTMLElement).focus()
    await show.trigger('click')
    await vi.waitFor(() => expect((document.activeElement as HTMLElement).getAttribute('data-tour')).toBe('result'))
  })

  it('says a required date is missing only once Show is pressed, and puts the focus on the date range', async () => {
    register()
    const wrapper = await mountSuspended(ExplorerWithApp, { attachTo: document.body, route: '/explorer?provider=wsv' })
    mounted.push(wrapper)
    const vm = wrapper.findComponent(ExplorerPage).vm as any
    await vi.waitFor(() => expect(vm.parameterSelectionState.selection.dataset).toBe('climate_summary'), { timeout: 5000 })
    vm.stationSelectionState.selection.stations = [{ station_id: '1', name: 'Celle' }]
    await vi.waitFor(() => expect(dates(wrapper)[1]).toBe(day(0)))

    const [, end] = wrapper.findAll('input[type="date"]')
    await end!.setValue('')
    expect(wrapper.text()).not.toContain('End date is required')
    const show = wrapper.findAll('button').find(b => b.text() === 'Show')!
    expect(show.attributes('disabled')).toBeUndefined()
    await show.trigger('click')
    await vi.waitFor(() => expect(wrapper.text()).toContain('End date is required'))
    // the two fields as a group, not one of them: focusing a date input may open its picker (GH-3722)
    expect(document.activeElement).toBe(end!.element.closest('[role="group"]'))
  })

  it('starts with the last days of the record where the stations have all ended, until the reader changes them', async () => {
    register()
    const wrapper = await mountSuspended(ExplorerWithApp, { attachTo: document.body, route: '/explorer?provider=wsv' })
    mounted.push(wrapper)
    const vm = wrapper.findComponent(ExplorerPage).vm as any
    await vi.waitFor(() => expect(vm.parameterSelectionState.selection.dataset).toBe('climate_summary'), { timeout: 5000 })

    vm.stationSelectionState.selection.stations = [{ station_id: '1', name: 'Soesterberg', end_timestamp: '2008-11-17T00:00:00Z' }]
    await vi.waitFor(() => expect(dates(wrapper)).toEqual(['2008-10-18', '2008-11-17']))
    await vi.waitFor(() => expect(wrapper.text()).toContain('The page filled in these dates.'))

    await wrapper.findAll('input[type="date"]')[0]!.setValue('')
    await vi.waitFor(() => expect(wrapper.text()).not.toContain('The page filled in these dates.'))
    // both emptied, which is no range of the reader's: still no note under empty fields
    await wrapper.findAll('input[type="date"]')[1]!.setValue('')
    await flushPromises()
    expect(wrapper.text()).not.toContain('The page filled in these dates.')

    // a point has no record that ended: the station still selected says nothing of its last days
    vm.stationSelectionState.mode = 'interpolation'
    vm.stationSelectionState.interpolation = { source: 'manual', latitude: 50, longitude: 8.9 }
    await vi.waitFor(() => expect(dates(wrapper)).toEqual([day(30), day(0)]))

    // back to no station at all: the point's dates go with it, and are not left in the address
    vm.stationSelectionState.selection.stations = []
    vm.stationSelectionState.mode = 'station'
    await vi.waitFor(() => expect(vm.stationSelectionState.dateRange).toEqual({ startDate: undefined, endDate: undefined }))
  })

  it('keeps the point and the dates of a link whose coverage takes a Retry, with one resolution to choose from', async () => {
    let down = true
    register()
    endpoints.push(registerEndpoint('/api/coverage', (event) => {
      if (!down)
        return dailyClimateSummaryCoverage()
      setResponseStatus(event, 503)
      return { status: 503 }
    }))
    const wrapper = await mountSuspended(ExplorerWithApp, { attachTo: document.body, route: '/explorer?provider=wsv&network=pegel&resolution=daily&dataset=climate_summary&parameters=temperature_air_max_2m&mode=interpolation&lat=50&lon=8.9&startDate=2020-01-01&endDate=2020-01-05' })
    mounted.push(wrapper)
    const vm = wrapper.findComponent(ExplorerPage).vm as any
    await vi.waitFor(() => expect(wrapper.find('[data-testid="network-coverage-retry"]').exists()).toBe(true), { timeout: 5000 })

    down = false
    await wrapper.find('[data-testid="network-coverage-retry"]').trigger('click')
    await vi.waitFor(() => expect(vm.parameterSelectionState.selection.parameters).toEqual(['temperature_air_max_2m']), { timeout: 5000 })
    await flushPromises()
    expect(vm.stationSelectionState.interpolation).toMatchObject({ latitude: 50, longitude: 8.9 })
    expect(vm.stationSelectionState.dateRange).toEqual({ startDate: '2020-01-01', endDate: '2020-01-05' })
  })
})
