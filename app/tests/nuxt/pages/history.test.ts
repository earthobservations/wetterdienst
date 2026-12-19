import { mountSuspended, registerEndpoint } from '@nuxt/test-utils/runtime'
import { createError, getQuery, setResponseStatus } from 'h3'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { nextTick } from 'vue'
import { useRouter } from '#imports'
import HistoryPage from '~/components/HistoryTool.vue'
import ParameterSelection from '~/components/ParameterSelection.vue'
import StationPicker from '~/components/StationPicker.vue'
import { coverageAnswer, dailyClimateSummaryCoverage } from '../fixtures/coverage'
import { networksAnswer, providersAnswer } from '../fixtures/providers'

// pages mounted by a test, unmounted after it: a page left mounted can share its fetch with the next
// test's, useFetch keying a fetch by where it is called and what it asks for
const mounted: Array<{ unmount: () => void }> = []

// ParameterSelection fires its /api/providers request without awaiting it in setup, so mounting no
// longer implies it has restored provider/network. Driving `paramSel` before that has settled
// would be clobbered by the component's own initial emit. The page's own `paramSel.provider` is
// no signal here -- it starts out as 'dwd' -- so this waits on the child's initialization flag.
async function mountHistory(options?: Record<string, unknown>) {
  const wrapper = await mountSuspended(HistoryPage, options)
  mounted.push(wrapper)
  await vi.waitFor(
    () => expect((wrapper.findComponent(ParameterSelection).vm as any).isInitializing).toBe(false),
    { timeout: 5000 },
  )
  return wrapper
}

const HISTORY = {
  histories: [
    { station_id: '00001', parameter: [{ station_id: '00001', station_name: 'Foo Station', valid_from: '2000-01-01', valid_to: null, parameter: 'temperature_air_mean_2m', description: 'Air temp', unit: '°C' }] },
  ],
}

// disposers of the /api/history endpoints the tests below register, so none answers the next test
const endpoints: Array<() => void> = []

// the page with a dataset and a station chosen, and /api/history answered by `history`
async function mountWithSelection(history: Parameters<typeof registerEndpoint>[1]) {
  endpoints.push(registerEndpoint('/api/history', history))
  const wrapper = await mountHistory({ attachTo: document.body })
  const vm = wrapper.vm as any
  // Resolution and dataset get a tick of their own: each has a watcher that clears the station selection
  vm.paramSel.resolution = 'daily'
  vm.paramSel.dataset = 'climate_summary'
  await wrapper.vm.$nextTick()
  vm.stationSelectionState.selection.stations = [{ station_id: '00001', name: 'Test' }]
  await wrapper.vm.$nextTick()
  const showButton = () => wrapper.findAll('button').find(b => b.text() === 'Show')!
  return { wrapper, vm, showButton }
}

describe('history Page', () => {
  beforeEach(() => {
    // Two answers: the providers and their networks, and -- once a provider+network is picked -- the
    // coverage of that network, its resolution/dataset/parameter tree.
    registerEndpoint('/api/coverage', () => dailyClimateSummaryCoverage())
    registerEndpoint('/api/providers', () => networksAnswer({ dwd: { observation: {} } }))
  })

  afterEach(() => {
    mounted.splice(0).forEach(wrapper => wrapper.unmount())
    endpoints.splice(0).forEach(dispose => dispose())
  })

  // the link follows the choices, and the browser's back button is not a step of each of them: the address is replaced (GH-4405)
  it('writes the choices into the address with `replace`, and adds no entry to the browser history', async () => {
    const { wrapper, vm } = await mountWithSelection(() => HISTORY)
    const router = useRouter()
    await vi.waitFor(() => expect(router.currentRoute.value.query.stations).toBe('00001'))
    const replaced: unknown[] = []
    const pushed: unknown[] = []
    const { replace, push } = router
    router.replace = (async (to: unknown) => {
      replaced.push(to)
      return replace.call(router, to as never)
    }) as typeof router.replace
    router.push = (async (to: unknown) => {
      pushed.push(to)
      return push.call(router, to as never)
    }) as typeof router.push
    const entries = window.history.length
    try {
      vm.selectedSections = ['parameter', 'name']
      await wrapper.vm.$nextTick()
      await vi.waitFor(() => expect(router.currentRoute.value.query.sections).toBe('parameter,name'))
    }
    finally {
      router.replace = replace
      router.push = push
    }

    const written = { provider: 'dwd', network: 'observation', resolution: 'daily', dataset: 'climate_summary', stations: '00001', sections: 'parameter,name' }
    expect(replaced).toEqual([{ query: written }])
    expect(pushed).toEqual([])
    expect(router.currentRoute.value.query).toEqual(written)
    expect(window.history.length).toBe(entries)
  })

  it('renders the page', async () => {
    const wrapper = await mountHistory()
    expect(wrapper.exists()).toBe(true)
  })

  it('restricts provider/network to dwd/observation', async () => {
    const wrapper = await mountHistory()
    const vm = wrapper.vm as any

    expect(vm.paramSel.provider).toBe('dwd')
    expect(vm.paramSel.network).toBe('observation')
  })

  it('prompts to select resolution/dataset before station selection', async () => {
    const wrapper = await mountHistory()
    expect(wrapper.text()).toContain('Please select resolution and dataset first')
  })

  it('picks its stations with the shared station picker, a toggle of the list and the map that is its own', async () => {
    const wrapper = await mountHistory()
    expect(wrapper.findComponent(StationPicker).exists()).toBe(false)

    const vm = wrapper.vm as any
    vm.paramSel.resolution = 'daily'
    vm.paramSel.dataset = 'climate_summary'
    await vi.waitFor(() => expect(wrapper.findComponent(StationPicker).exists()).toBe(true))
    const picker = wrapper.findComponent(StationPicker)
    expect((picker.props() as any).tool).toBe('history')
    expect((picker.props() as any).multiple).toBe(true)
    expect(picker.findAll('[role="radio"]').map(radio => radio.text())).toEqual(['List', 'Map'])
  })

  it('shows the history sections selector', async () => {
    const wrapper = await mountHistory()
    expect(wrapper.text()).toContain('History sections')
  })

  it('disables fetching until resolution, dataset and a station are selected', async () => {
    const wrapper = await mountHistory()
    const vm = wrapper.vm as any

    expect(vm.canFetch).toBe(false)

    vm.paramSel.resolution = 'daily'
    vm.paramSel.dataset = 'climate_summary'
    await wrapper.vm.$nextTick()
    expect(vm.canFetch).toBe(false)

    vm.stationSelectionState.selection.stations = [{ station_id: '00001', name: 'Test' }]
    await wrapper.vm.$nextTick()
    expect(vm.canFetch).toBe(true)
  })

  it('shows the placeholder of the tools, and no result card, before any query has run', async () => {
    const wrapper = await mountHistory()
    expect(wrapper.find('[data-testid="tool-placeholder"]').attributes('data-tool')).toBe('history')
    expect(wrapper.text()).toContain('Search for stations or pick them on the map, then click “Show” to load their histories')
    expect(wrapper.text()).not.toContain('backend')
    expect(wrapper.text()).not.toContain('Results')
  })

  it('titles the cards by what they hold: the data, and the station', async () => {
    const wrapper = await mountHistory()
    expect(wrapper.findAll('h2').map(h => h.text()).slice(0, 2)).toEqual(['Data', 'Station'])
  })

  it('says that nothing was found, and not that nothing was asked, where a query came back with no histories', async () => {
    const { wrapper, showButton } = await mountWithSelection(() => ({ histories: [] }))
    await showButton().trigger('click')
    await vi.waitFor(() => expect(wrapper.text()).toContain('No history was found for the selected stations.'), { timeout: 5000 })
    expect(wrapper.find('[data-testid="tool-placeholder"]').exists()).toBe(false)
  })

  it('keeps the card of an answer that found nothing as the next Show goes out, and shows it for the first Show under way', async () => {
    let calls = 0
    let release!: () => void
    const held = new Promise<void>(resolve => (release = resolve))
    const { wrapper, vm, showButton } = await mountWithSelection(async () => {
      calls++
      if (calls === 1)
        return { histories: [] }
      await held
      return { histories: [] }
    })
    const card = () => wrapper.findAll('h2').map(h => h.text()).includes('Results')

    // the first Show, until it answers: the card, with the spinner in it, not the placeholder
    expect(card()).toBe(false)
    await showButton().trigger('click')
    await vi.waitFor(() => expect(wrapper.text()).toContain('No history was found for the selected stations.'), { timeout: 5000 })

    // another station, and Show again: the answer found nothing, and the card stays while the next is fetched
    vm.stationSelectionState.selection.stations = [{ station_id: '00001', name: 'Test' }, { station_id: '00002', name: 'Test 2' }]
    await wrapper.vm.$nextTick()
    await showButton().trigger('click')
    await vi.waitFor(() => expect(calls).toBe(2), { timeout: 5000 })
    expect(card()).toBe(true)
    expect(wrapper.find('[data-testid="tool-placeholder"]').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('No history was found')

    release()
    await vi.waitFor(() => expect(wrapper.text()).toContain('No history was found for the selected stations.'), { timeout: 5000 })

    // Reset ends the answer: the placeholder again
    await wrapper.findAll('button').find(b => b.text() === 'Reset')!.trigger('click')
    await wrapper.vm.$nextTick()
    expect(wrapper.find('[data-testid="tool-placeholder"]').exists()).toBe(true)
  })

  it('shows the card with a spinner while the first Show is under way', async () => {
    const held = new Promise<void>(() => {})
    const { wrapper, showButton } = await mountWithSelection(async () => {
      await held
      return { histories: [] }
    })
    await showButton().trigger('click')
    await vi.waitFor(() => expect(wrapper.findAll('h2').map(h => h.text())).toContain('Results'), { timeout: 5000 })
    expect(wrapper.find('[data-testid="tool-placeholder"]').exists()).toBe(false)
    expect(wrapper.find('.animate-spin').exists()).toBe(true)
    expect(wrapper.text()).not.toContain('No history was found')
  })

  it('clear() resets fetched history data', async () => {
    const wrapper = await mountHistory()
    const vm = wrapper.vm as any

    vm.data = { histories: [{ station_id: '00001', name: { station: [{ station_name: 'Foo' }] } }] }
    await wrapper.vm.$nextTick()

    vm.clear()
    await wrapper.vm.$nextTick()

    expect(vm.data).toEqual({ histories: [], stations: [] })
  })

  it('clicking Show fetches history, and clicking Reset clears it again', async () => {
    endpoints.push(registerEndpoint('/api/history', () => ({
      histories: [
        {
          station_id: '00001',
          parameter: [{ station_id: '00001', station_name: 'Foo Station', valid_from: '2000-01-01', valid_to: null, parameter: 'temperature_air_mean_2m', description: 'Air temp', unit: '°C' }],
          name: { station: [{ valid_from: '2000-01-01', valid_to: null, station_name: 'Foo Station' }] },
        },
      ],
    })))

    const wrapper = await mountHistory({ attachTo: document.body })
    const vm = wrapper.vm as any

    // mountHistory() already waited for ParameterSelection's initialization, whose own emitUpdate()
    // would otherwise clobber what is set here. Resolution and dataset go first and get a tick of
    // their own: each has a watcher that clears the station selection, so a station set in the
    // same tick would be wiped again.
    vm.paramSel.resolution = 'daily'
    vm.paramSel.dataset = 'climate_summary'
    await wrapper.vm.$nextTick()

    vm.stationSelectionState.selection.stations = [{ station_id: '00001', name: 'Test' }]
    await wrapper.vm.$nextTick()
    expect(vm.canFetch).toBe(true)

    const runButton = wrapper.findAll('button').find(b => b.text() === 'Show')
    await runButton!.trigger('click')
    // Waiting on the rendered result rather than on a fixed sleep: under a parallel test run no
    // sleep short enough to be worth having is reliably long enough.
    await vi.waitFor(() => expect(wrapper.text()).toContain('Station ID: 00001'), { timeout: 5000 })

    const nameHistoryButton = wrapper.findAll('button').find(b => b.text().includes('Name history'))
    await nameHistoryButton!.trigger('click')
    await wrapper.vm.$nextTick()

    expect(wrapper.text()).toContain('Foo Station')

    const resetButton = wrapper.findAll('button').find(b => b.text() === 'Reset')
    await resetButton!.trigger('click')
    await wrapper.vm.$nextTick()

    expect(wrapper.text()).not.toContain('Foo Station')
    expect(wrapper.find('[data-testid="tool-placeholder"]').exists()).toBe(true)
    expect(vm.canFetch).toBe(true)
  })

  // whose records the station histories are, and what was done to them (GH-4255): DWD's credit line, its licence and the note
  it('credits DWD under the histories, with the note directly under the credit line, and under no card before them', async () => {
    registerEndpoint('/api/providers', () => providersAnswer())
    const { wrapper, showButton } = await mountWithSelection(() => HISTORY)
    expect(wrapper.find('[data-testid="history-credit"]').exists()).toBe(false)
    await showButton().trigger('click')
    await vi.waitFor(() => expect(wrapper.find('[data-testid="history-credit"]').text()).toContain('Source: Deutscher Wetterdienst'), { timeout: 5000 })
    const credit = wrapper.find('[data-testid="history-credit"]')
    expect(credit.find('[data-testid="provider-credit-licence"]').attributes('href')).toBe('https://creativecommons.org/licenses/by/4.0/')
    const note = credit.find('[data-testid="processing-note"]')
    expect(note.text()).toMatch(/^Processed by wetterdienst/)
    expect(note.element.previousElementSibling).toBe(credit.find('[data-testid="provider-credit-line"]').element)
  })

  it('offers Show again for the same selection after the fetch failed', async () => {
    // failing until the test lets it answer, then held until the test lets it go
    let failing = true
    let release!: () => void
    const held = new Promise<void>(resolve => (release = resolve))
    const { wrapper, vm, showButton } = await mountWithSelection(async () => {
      if (failing)
        throw createError({ statusCode: 502, statusMessage: 'Bad Gateway' })
      await held
      return HISTORY
    })

    await showButton().trigger('click')
    // told by its status, not by ofetch's message with the whole request in front
    await vi.waitFor(() => expect(wrapper.text()).toContain('Error: 502 Bad Gateway'), { timeout: 5000 })
    expect(wrapper.text()).not.toContain('/api/history')
    await vi.waitFor(() => expect(showButton().attributes('disabled')).toBeUndefined(), { timeout: 5000 })

    failing = false
    await showButton().trigger('click')
    // the failed fetch's error goes once Show is pressed again, not when that fetch answers
    await vi.waitFor(() => expect(wrapper.text()).toContain('Loading'), { timeout: 5000 })
    expect(wrapper.text()).not.toContain('Error:')
    release()
    await vi.waitFor(() => expect(wrapper.text()).toContain('Station ID: 00001'), { timeout: 5000 })
    expect(vm.canFetch).toBe(false)
  })

  it('tells a refused request by the backend\'s detail', async () => {
    // answered as FastAPI answers a lookup that failed: the reason under `detail`, nothing around it
    const { wrapper, showButton } = await mountWithSelection((event) => {
      setResponseStatus(event, 400)
      return { detail: 'No stations found for the given ids' }
    })

    await showButton().trigger('click')
    await vi.waitFor(() => expect(wrapper.text()).toContain('Error: No stations found for the given ids'), { timeout: 5000 })
  })

  it('keeps Show disabled for the selection fetched, while under way and once answered', async () => {
    // the answer is held until the test lets it go
    let release!: () => void
    const held = new Promise<void>(resolve => (release = resolve))
    const sent: unknown[] = []
    const { wrapper, vm, showButton } = await mountWithSelection(async (event) => {
      sent.push(getQuery(event).sections)
      await held
      return HISTORY
    })
    vm.selectedSections = ['parameter', 'name']
    await wrapper.vm.$nextTick()

    await showButton().trigger('click')
    expect(vm.canFetch).toBe(false)
    release()
    await vi.waitFor(() => expect(wrapper.text()).toContain('Station ID: 00001'), { timeout: 5000 })
    expect(vm.canFetch).toBe(false)

    // the sections are sent sorted, and the user's own order is left alone
    expect(sent).toEqual([['name', 'parameter']])
    expect(vm.selectedSections).toEqual(['parameter', 'name'])
    // so picking the same sections in another order is nothing new to fetch
    vm.selectedSections = ['name', 'parameter']
    await wrapper.vm.$nextTick()
    expect(vm.canFetch).toBe(false)

    vm.selectedSections = ['name', 'parameter', 'device']
    await wrapper.vm.$nextTick()
    expect(vm.canFetch).toBe(true)
    // and back to the sections the table shows
    vm.selectedSections = ['parameter', 'name']
    await wrapper.vm.$nextTick()
    expect(vm.canFetch).toBe(false)
  })

  it('lists the stations the histories shown were fetched for, not the live selection', async () => {
    // each answer is for the station asked for, and held until the test lets it go
    const gates: Array<() => void> = []
    const { wrapper, vm, showButton } = await mountWithSelection(async (event) => {
      const station = String(getQuery(event).stations)
      await new Promise<void>(resolve => gates.push(resolve))
      return { histories: [{ station_id: station, parameter: [{ ...HISTORY.histories[0]!.parameter[0], station_id: station }] }] }
    })
    // the id and name of each station in the Selected stations overview
    const overview = () => {
      const heading = wrapper.findAll('h3').find(h => h.text() === 'Selected stations')
      return heading
        ? [...heading.element.parentElement!.querySelectorAll('tbody tr')].map(tr =>
            [...tr.querySelectorAll('td')].slice(0, 2).map(td => td.textContent!.trim()).join(' '))
        : []
    }

    await showButton().trigger('click')
    await vi.waitFor(() => expect(gates).toHaveLength(1), { timeout: 5000 })
    gates[0]!()
    await vi.waitFor(() => expect(wrapper.text()).toContain('Station ID: 00001'), { timeout: 5000 })
    expect(overview()).toEqual(['00001 Test'])

    vm.stationSelectionState.selection.stations = [{ station_id: '00044', name: 'Other' }]
    await wrapper.vm.$nextTick()
    expect(overview()).toEqual(['00001 Test'])

    // nor while the next fetch is under way, beside the answer before it
    await showButton().trigger('click')
    await vi.waitFor(() => expect(gates).toHaveLength(2), { timeout: 5000 })
    expect(overview()).toEqual(['00001 Test'])
    // and the answer is for the stations sent, whatever is selected by the time it comes
    vm.stationSelectionState.selection.stations = [{ station_id: '00099', name: 'Third' }]
    await wrapper.vm.$nextTick()
    gates[1]!()
    await vi.waitFor(() => expect(wrapper.text()).toContain('Station ID: 00044'), { timeout: 5000 })
    expect(overview()).toEqual(['00044 Other'])
  })

  it('shows a station\'s position by the periods it held, as its geography gives them', async () => {
    // shaped as the backend answers the name and geography sections, with positions of 01048's: the
    // position is in `geography`, one record per period, and nowhere at the top of the history
    const { wrapper, vm, showButton } = await mountWithSelection(() => ({
      histories: [{
        station_id: '00001',
        name: {
          station: [{ station_id: '00001', station_name: 'Foo Station', valid_from: '1926-05-01T00:00:00.000000+00:00', valid_to: null }],
          operator: [],
        },
        geography: [
          { station_id: '00001', station_name: 'Foo Station', latitude: 51.0883, longitude: 13.7601, station_elevation: 152, valid_from: '1926-05-01T00:00:00.000000+00:00', valid_to: '1935-07-10T00:00:00.000000+00:00' },
          { station_id: '00001', station_name: 'Foo Station', latitude: 51.1278, longitude: 13.7543, station_elevation: 227.57, valid_from: '2019-08-14T00:00:00.000000+00:00', valid_to: null },
        ],
      }],
    }))
    vm.selectedSections = ['name', 'geography']
    await wrapper.vm.$nextTick()

    await showButton().trigger('click')
    await vi.waitFor(() => expect(wrapper.text()).toContain('Station ID: 00001'), { timeout: 5000 })
    await wrapper.findAll('button').find(b => b.text().includes('Geography history'))!.trigger('click')

    // each period a row of its own: from, to, latitude, longitude, elevation. The current position has no
    // end (GH-2474), shown as a dash
    const rows = () => {
      const table = wrapper.findAll('table').find(t => t.text().includes('1935-07-10'))
      return table
        ? [...table.element.querySelectorAll('tbody tr')].map(tr =>
            [...tr.querySelectorAll('td')].map(td => td.textContent!.trim()))
        : []
    }
    await vi.waitFor(() => expect(rows()).toEqual([
      ['1926-05-01T00:00:00Z', '1935-07-10T00:00:00Z', '51.0883', '13.7601', '152'],
      ['2019-08-14T00:00:00Z', '-', '51.1278', '13.7543', '227.57'],
    ]), { timeout: 5000 })
  })

  it('shows the answer to a fetch under way when the selection changes before it answers', async () => {
    // the answer is held until the test lets it go
    let release!: () => void
    const held = new Promise<void>(resolve => (release = resolve))
    const { wrapper, vm, showButton } = await mountWithSelection(async () => {
      await held
      return HISTORY
    })

    await showButton().trigger('click')
    vm.selectedSections = ['device']
    await wrapper.vm.$nextTick()
    release()
    await vi.waitFor(() => expect(wrapper.text()).toContain('Station ID: 00001'), { timeout: 5000 })
    // what the table shows isn't the selection, so Show is offered for it
    expect(vm.canFetch).toBe(true)
  })
})

describe('history Page results', () => {
  beforeEach(() => {
    registerEndpoint('/api/coverage', () => dailyClimateSummaryCoverage())
    registerEndpoint('/api/providers', () => networksAnswer({ dwd: { observation: {} } }))
  })

  afterEach(() => {
    mounted.splice(0).forEach(wrapper => wrapper.unmount())
    endpoints.splice(0).forEach(dispose => dispose())
  })

  it('shows a number of 0 as 0, and one the backend has no value for as -', async () => {
    const period = { station_id: '00001', station_name: 'Foo Station', valid_from: '2000-01-01T00:00:00.000000+00:00', valid_to: '2001-01-01T00:00:00.000000+00:00' }
    // each table a row with its numbers at 0, and one with them null, as the backend sends a field it has no value for
    const { wrapper, showButton } = await mountWithSelection(() => ({
      histories: [{
        station_id: '00001',
        device: [
          { ...period, device_type: 'Thermometer', device_height: 0, latitude: 0, longitude: 0, station_elevation: 0, method: 'M' },
          { ...period, device_type: 'Thermometer', device_height: null, latitude: null, longitude: null, station_elevation: null, method: 'M' },
        ],
        geography: [
          { ...period, latitude: 0, longitude: 0, station_elevation: 0 },
          { ...period, latitude: null, longitude: null, station_elevation: null },
        ],
        missing_data: {
          summary: [
            { ...period, parameter: 'TMK', missing_count: 0, description: null },
            { ...period, parameter: 'TMK', missing_count: null, description: null },
          ],
          periods: [
            { ...period, parameter: 'TXK', missing_count: 0, description: null },
            { ...period, parameter: 'TXK', missing_count: null, description: null },
          ],
        },
      }],
    }))

    await showButton().trigger('click')
    await vi.waitFor(() => expect(wrapper.text()).toContain('Station ID: 00001'), { timeout: 5000 })
    for (const section of ['Device history', 'Geography history', 'Missing data history'])
      await wrapper.findAll('button').find(b => b.text().includes(section))!.trigger('click')

    // each row's cells after its start and end date, in the table headed by `column` that holds `text`
    const cells = (column: string, text = '') => {
      const table = wrapper.findAll('table').find(t =>
        t.find('thead').exists() && t.find('thead').text().includes(column) && t.text().includes(text))
      return table
        ? [...table.element.querySelectorAll('tbody tr')].map(tr =>
            [...tr.querySelectorAll('td')].slice(2).map(td => td.textContent!.trim()))
        : []
    }
    await vi.waitFor(() => expect(cells('Station elevation')).toEqual([['0', '0', '0'], ['-', '-', '-']]), { timeout: 5000 })
    expect(cells('Device height')).toEqual([['Thermometer', '0', 'M'], ['Thermometer', '-', 'M']])
    expect(cells('Missing count', 'TMK')).toEqual([['TMK', '0'], ['TMK', '-']])
    expect(cells('Missing count', 'TXK')).toEqual([['TXK', '0'], ['TXK', '-']])
  })

  // a station name record, as the backend's name section has them
  const named = (station_name: string, valid_from: string, valid_to: string | null) =>
    ({ station_id: '00001', station_name, valid_from, valid_to })
  // a geography record, with the station's name at the time
  const placed = (station_name: string, valid_from: string, valid_to: string) =>
    ({ station_id: '00001', station_name, latitude: 51.1, longitude: 13.8, station_elevation: 227, valid_from, valid_to })
  // a parameter record of `parameter`, with the station's name at the time
  const measured = (parameter: string, station_name: string, valid_from: string, valid_to: string) =>
    ({ station_id: '00001', station_name, parameter, valid_from, valid_to, description: null, unit: null, data_source: null, extra_info: null, special: null, literature: null })

  // the station card's header, after Show has answered with `history` of station 00001
  async function cardHeader(history: Record<string, unknown>) {
    const { wrapper, showButton } = await mountWithSelection(() => ({ histories: [{ station_id: '00001', ...history }] }))
    await showButton().trigger('click')
    await vi.waitFor(() => expect(wrapper.text()).toContain('Station ID: 00001'), { timeout: 5000 })
    return { wrapper, header: wrapper.findAll('h3').find(h => h.text().startsWith('Station ID'))!.text() }
  }

  it('names the card by the name the station holds now, as its name history gives it', async () => {
    // 01048's names: Dresden-Heller until 1935, Dresden-Klotzsche since; the other sections name it too
    const { wrapper, header } = await cardHeader({
      name: {
        station: [
          named('Dresden-Heller', '1926-05-01T00:00:00.000000+00:00', '1935-07-10T00:00:00.000000+00:00'),
          named('Dresden-Klotzsche', '1934-01-01T00:00:00.000000+00:00', null),
        ],
        operator: [],
      },
      geography: [placed('Elsewhere', '1926-05-01T00:00:00.000000+00:00', '2026-09-30T00:00:00.000000+00:00')],
    })

    expect(header).toBe('Station ID: 00001 Dresden-Klotzsche')
    // told once, in the header: the card has no row of its own for it
    expect(wrapper.text().split('Dresden-Klotzsche')).toHaveLength(2)
    expect(wrapper.text()).not.toContain('Dresden-Heller')
  })

  it('takes the name still held over the one listed last', async () => {
    const { header } = await cardHeader({
      name: {
        station: [
          named('Dresden-Klotzsche', '1934-01-01T00:00:00.000000+00:00', null),
          named('Dresden-Heller', '1926-05-01T00:00:00.000000+00:00', '1935-07-10T00:00:00.000000+00:00'),
        ],
        operator: [],
      },
      geography: [placed('Elsewhere', '1926-05-01T00:00:00.000000+00:00', '2026-09-30T00:00:00.000000+00:00')],
    })

    expect(header).toBe('Station ID: 00001 Dresden-Klotzsche')
  })

  it('takes the name begun last of two still held', async () => {
    const { header } = await cardHeader({
      name: {
        station: [
          named('Dresden-Klotzsche', '1934-01-01T00:00:00.000000+00:00', null),
          named('Dresden-Heller', '1926-05-01T00:00:00.000000+00:00', null),
        ],
        operator: [],
      },
      geography: [placed('Elsewhere', '1926-05-01T00:00:00.000000+00:00', '2026-09-30T00:00:00.000000+00:00')],
    })

    expect(header).toBe('Station ID: 00001 Dresden-Klotzsche')
  })

  it('takes the name that ended last where none is still held, wherever it is listed', async () => {
    const { header } = await cardHeader({
      name: {
        station: [
          named('Dresden-Klotzsche', '1934-01-01T00:00:00.000000+00:00', '2020-01-01T00:00:00.000000+00:00'),
          named('Dresden-Heller', '1926-05-01T00:00:00.000000+00:00', '1935-07-10T00:00:00.000000+00:00'),
        ],
        operator: [],
      },
      geography: [placed('Elsewhere', '1926-05-01T00:00:00.000000+00:00', '2026-09-30T00:00:00.000000+00:00')],
    })

    expect(header).toBe('Station ID: 00001 Dresden-Klotzsche')
  })

  it('names the card from the other sections where the name history has no name', async () => {
    const { header } = await cardHeader({
      name: { station: [], operator: [] },
      geography: [
        placed('Dresden-Heller', '1926-05-01T00:00:00.000000+00:00', '1935-07-10T00:00:00.000000+00:00'),
        placed('Dresden-Klotzsche', '1935-07-10T00:00:00.000000+00:00', '2026-09-30T00:00:00.000000+00:00'),
      ],
    })

    expect(header).toBe('Station ID: 00001 Dresden-Klotzsche')
  })

  it('names the card by the parameter record that ended last, listed per parameter as they are', async () => {
    // TMK's periods, then TXK's: the last record listed is an old one
    const { header } = await cardHeader({
      parameter: [
        measured('TMK', 'Dresden-Heller', '1926-05-01T00:00:00.000000+00:00', '1935-07-10T00:00:00.000000+00:00'),
        measured('TMK', 'Dresden-Klotzsche', '1935-07-10T00:00:00.000000+00:00', '2026-09-30T00:00:00.000000+00:00'),
        measured('TXK', 'Dresden-Heller', '1926-05-01T00:00:00.000000+00:00', '1935-07-10T00:00:00.000000+00:00'),
      ],
    })

    expect(header).toBe('Station ID: 00001 Dresden-Klotzsche')
  })

  it('names the card from the missing data section where no other section names it', async () => {
    const missing = (station_name: string, valid_to: string) =>
      ({ station_id: '00001', station_name, parameter: 'TMK', valid_from: '1926-05-01T00:00:00.000000+00:00', valid_to, missing_count: 3, description: null })
    const { header } = await cardHeader({
      // a section before it whose record has no name
      device: [{ ...placed('', '1926-05-01T00:00:00.000000+00:00', '2026-09-30T00:00:00.000000+00:00'), station_name: null, device_type: null, device_height: null, method: null }],
      missing_data: {
        summary: [missing('Dresden-Klotzsche', '2026-09-30T00:00:00.000000+00:00'), missing('Dresden-Heller', '1935-07-10T00:00:00.000000+00:00')],
        periods: [],
      },
    })

    expect(header).toBe('Station ID: 00001 Dresden-Klotzsche')
  })
})

describe('history Page station card id', () => {
  beforeEach(() => {
    registerEndpoint('/api/coverage', () => coverageAnswer({ daily: { description: null, datasets: { climate_summary: { description: null, parameters: [{ name: 'temperature_air_max_200' }] as never } } } }))
    registerEndpoint('/api/providers', () => networksAnswer({ dwd: { observation: {} } }))
  })

  afterEach(() => {
    mounted.splice(0).forEach(wrapper => wrapper.unmount())
    endpoints.splice(0).forEach(dispose => dispose())
  })

  // the station card's header, once Show has answered with `history`
  async function cardHeader(history: Record<string, unknown>) {
    const { wrapper, showButton } = await mountWithSelection(() => ({ histories: [history] }))
    await showButton().trigger('click')
    const header = () => wrapper.findAll('h3').find(h => h.text().startsWith('Station ID'))
    await vi.waitFor(() => expect(header()).toBeDefined(), { timeout: 5000 })
    return header()!.text()
  }

  it('takes the id from the history where its sections hold no records', async () => {
    // as the backend answers the name and missing data sections for a station with no gaps and no
    // name records: the id only at the top of the history
    const header = await cardHeader({
      station_id: '01048',
      name: { station: [], operator: [] },
      missing_data: { summary: [], periods: [] },
    })

    expect(header).toBe('Station ID: 01048')
  })

  it('takes the id from the history over its records\' spelling', async () => {
    // a record whose id is spelt otherwise than the history's, so the header tells which it reads
    const header = await cardHeader({
      station_id: '01048',
      parameter: [{ station_id: '1048', station_name: 'Dresden-Klotzsche', parameter: 'TMK', valid_from: '1934-01-01T00:00:00.000000+00:00', valid_to: '2026-09-30T00:00:00.000000+00:00', description: null, unit: null, data_source: null, extra_info: null, special: null, literature: null }],
    })

    expect(header).toBe('Station ID: 01048 Dresden-Klotzsche')
  })
})

describe('history Page request answered with a 500', () => {
  beforeEach(() => {
    registerEndpoint('/api/coverage', () => dailyClimateSummaryCoverage())
    registerEndpoint('/api/providers', () => networksAnswer({ dwd: { observation: {} } }))
  })

  afterEach(() => {
    mounted.splice(0).forEach(wrapper => wrapper.unmount())
    endpoints.splice(0).forEach(dispose => dispose())
  })

  it('asks /api/history once, and tells its error', async () => {
    // counted at the endpoint, which a request reaches however it is made
    let asked = 0
    const { wrapper, showButton } = await mountWithSelection((event) => {
      asked++
      setResponseStatus(event, 500)
      return { detail: 'Upstream failed' }
    })

    await showButton().trigger('click')
    await vi.waitFor(() => expect(wrapper.text()).toContain('Error: Upstream failed'), { timeout: 5000 })
    expect(asked).toBe(1)
  })
})

describe('history Page request answered with a 503 once', () => {
  beforeEach(() => {
    registerEndpoint('/api/coverage', () => dailyClimateSummaryCoverage())
    registerEndpoint('/api/providers', () => networksAnswer({ dwd: { observation: {} } }))
  })

  afterEach(() => {
    mounted.splice(0).forEach(wrapper => wrapper.unmount())
    endpoints.splice(0).forEach(dispose => dispose())
  })

  it('asks /api/history once more, and shows what that answer brings', async () => {
    // a 503 the first time only, as a proxy gives while the backend restarts
    let asked = 0
    const { wrapper, showButton } = await mountWithSelection((event) => {
      asked++
      if (asked === 1) {
        setResponseStatus(event, 503)
        return { detail: 'Service Unavailable' }
      }
      return HISTORY
    })

    await showButton().trigger('click')
    await vi.waitFor(() => expect(wrapper.text()).toContain('Station ID: 00001'), { timeout: 5000 })
    expect(asked).toBe(2)
    expect(wrapper.text()).not.toContain('Error:')
  })
})

describe('history Page link\'s stations (GH-4773)', () => {
  const LIST = [
    { station_id: '00001', name: 'First', latitude: 52.5, longitude: 13.4 },
    { station_id: '00002', name: 'Second', latitude: 51.5, longitude: 12.4 },
  ]

  // a gate the station list is answered on, set by a test that holds it
  let held: Promise<void> | undefined
  let release: (() => void) | undefined

  beforeEach(() => {
    held = undefined
    release = undefined
    registerEndpoint('/api/coverage', () => dailyClimateSummaryCoverage())
    registerEndpoint('/api/providers', () => networksAnswer({ dwd: { observation: {} } }))
    registerEndpoint('/api/stations', async () => {
      await held
      return { stations: LIST }
    })
  })

  afterEach(() => {
    release?.()
    mounted.splice(0).forEach(wrapper => wrapper.unmount())
  })

  it('does not restore them after a dataset change made before the station list arrived', async () => {
    held = new Promise<void>((resolve) => {
      release = resolve
    })
    const wrapper = await mountHistory({ route: '/history?provider=dwd&network=observation&resolution=daily&dataset=climate_summary&stations=00001' })
    const vm = wrapper.vm as any

    vm.paramSel.dataset = ''
    await vi.waitFor(() => expect(wrapper.findComponent(StationPicker).exists()).toBe(false))
    vm.paramSel.dataset = 'climate_summary'
    await vi.waitFor(() => expect(wrapper.findComponent(StationPicker).exists()).toBe(true))
    release!()
    await new Promise(resolve => setTimeout(resolve, 100))

    expect(vm.stationSelectionState.selection.stations).toEqual([])
  })

  it('restores them once, and not again when the resolution is changed and a dataset picked', async () => {
    const wrapper = await mountHistory({ route: '/history?provider=dwd&network=observation&resolution=daily&dataset=climate_summary&stations=00001' })
    const vm = wrapper.vm as any
    const chosen = () => vm.stationSelectionState.selection.stations.map((s: any) => s.station_id)
    await vi.waitFor(() => expect(chosen()).toEqual(['00001']))

    // another resolution empties the stations, the picker goes with the dataset and comes back with the next one
    vm.paramSel.resolution = 'hourly'
    vm.paramSel.dataset = ''
    await vi.waitFor(() => expect(wrapper.findComponent(StationPicker).exists()).toBe(false))
    expect(chosen()).toEqual([])
    vm.paramSel.dataset = 'climate_summary'
    await vi.waitFor(() => expect(wrapper.findComponent(StationPicker).exists()).toBe(true))
    await new Promise(resolve => setTimeout(resolve, 100))

    expect(chosen()).toEqual([])
    expect(vm.initialStationIds).toEqual([])
  })

  describe('the address keeps them until the picker has restored them (GH-4790)', () => {
    const LINK = '/history?provider=dwd&network=observation&resolution=daily&dataset=climate_summary&stations=00001,00002'
    const query = () => useRouter().currentRoute.value.query

    it('writes the link\'s stations while the station list has not arrived, and after it has', async () => {
      held = new Promise<void>((resolve) => {
        release = resolve
      })
      const wrapper = await mountHistory({ route: LINK })
      const vm = wrapper.vm as any

      // any write of the address while no station is selected yet
      vm.selectedSections = ['name']
      await vi.waitFor(() => expect(query().sections).toBe('name'))
      expect(vm.stationSelectionState.selection.stations).toEqual([])
      expect(query().stations).toBe('00001,00002')

      release!()
      await vi.waitFor(() => expect(vm.stationSelectionState.selection.stations.map((s: any) => s.station_id)).toEqual(['00001', '00002']))
      await nextTick()
      expect(query().stations).toBe('00001,00002')
    })

    it('leaves them out once the list has answered without any of them', async () => {
      const wrapper = await mountHistory({ route: LINK.replace('00001,00002', '99999') })
      const vm = wrapper.vm as any
      await vi.waitFor(() => expect(vm.initialStationIds).toEqual([]))
      await vi.waitFor(() => expect(query().stations).toBeUndefined())
    })
  })
})
