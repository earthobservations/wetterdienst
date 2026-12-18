import { mountSuspended, registerEndpoint } from '@nuxt/test-utils/runtime'
import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest'
import { clearNuxtData, clearNuxtState } from '#imports'
import StripesPage from '~/components/StripesTool.vue'
import { stripesAnswer } from '../../helpers/stripes-answer'
import { asValues } from '../../helpers/stripes-backend'

// The Save control of the climate stripes (GH-4793): beside the name of the station of the stripes shown, which is none before there are stripes. In a file of its
// own, with the chart and the map as stand-ins: the page's other tests leave their endpoints and settings behind.

vi.mock('~/components/MapStations.vue', async () => {
  const { defineComponent: define, h: render } = await import('vue')
  return { __esModule: true, default: define({ name: 'MapStationsStub', render: () => render('div', { class: 'leaflet-container' }) }) }
})
vi.mock('~/components/StripesChart.vue', async () => {
  const { defineComponent: define, h: render } = await import('vue')
  return { __esModule: true, default: define({ name: 'StripesChartStub', setup: (_, { expose }) => {
    expose({ renderFailed: false })
    return () => render('div', { 'data-testid': 'chart-stub' })
  } }) }
})

const tempelhof = { station_id: '1048', name: 'Berlin-Tempelhof', region: 'Berlin', latitude: 52.47, longitude: 13.4, start_timestamp: '1950-01-01', end_timestamp: '2020-01-01' }
const record = Array.from({ length: 13 }, (_, index) => ({ year: 2008 + index, value: 9 + (index % 3) / 10 }))

beforeEach(() => {
  clearNuxtState('saved-places')
  clearNuxtState('saved-places-kept')
  registerEndpoint('/api/stations', () => ({ stations: [tempelhof] }))
  registerEndpoint('/api/values', asValues(() => ({ series: { station: { station_id: '1048', name: 'Berlin-Tempelhof' } }, ...stripesAnswer(record) })))
})
afterEach(() => {
  clearNuxtData()
})

describe('the Save control of the stripes', () => {
  it('is beside the name of the station of the stripes shown, and none before there are stripes', async () => {
    const wrapper = await mountSuspended(StripesPage, { attachTo: document.body })
    onTestFinished(() => wrapper.unmount())
    const vm = wrapper.vm as any
    await vi.waitFor(() => expect(vm.stations.length).toBe(1))
    vm.selectedStation = tempelhof
    await wrapper.vm.$nextTick()
    expect(wrapper.find('[data-testid="save-place"]').exists()).toBe(false)
    await wrapper.findAll('button').find(button => button.text() === 'Show')!.trigger('click')
    await vi.waitFor(() => expect(vm.hasPlot).toBe(true))

    const control = wrapper.find('[data-testid="save-place"]')
    expect(control.attributes('aria-label')).toBe('Save place: Berlin-Tempelhof')
    expect(wrapper.find('[data-testid="stripes-shown-station"]').text()).toBe('Berlin-Tempelhof')
    await control.trigger('click')
    // the station of the answer has no position: the list's has, and the entry is a station of DWD's observations
    expect(useSavedPlaces().places.value[0]).toMatchObject({ kind: 'station', name: 'Berlin-Tempelhof', region: 'Berlin', latitude: 52.47, longitude: 13.4, station: { provider: 'dwd', network: 'observation', id: '1048' } })
    expect(wrapper.find('[data-testid="save-place"]').text()).toBe('Saved')
  })

  it('keeps the station of the precipitation stripes as a place by its position: its list need not have the climate summary Ask the weather reads', async () => {
    const wrapper = await mountSuspended(StripesPage, { attachTo: document.body, route: '/stripes?kind=precipitation' })
    onTestFinished(() => wrapper.unmount())
    const vm = wrapper.vm as any
    await vi.waitFor(() => expect(vm.stations.length).toBe(1))
    vm.selectedStation = tempelhof
    await wrapper.vm.$nextTick()
    await wrapper.findAll('button').find(button => button.text() === 'Show')!.trigger('click')
    await vi.waitFor(() => expect(vm.hasPlot).toBe(true))
    await wrapper.find('[data-testid="save-place"]').trigger('click')
    expect(useSavedPlaces().places.value[0]).toMatchObject({ kind: 'town', name: 'Berlin-Tempelhof', latitude: 52.47, longitude: 13.4 })
    expect(useSavedPlaces().places.value[0]!.station).toBeUndefined()
  })
})
