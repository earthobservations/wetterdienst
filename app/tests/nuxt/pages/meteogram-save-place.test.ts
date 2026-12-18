import type { VueWrapper } from '@vue/test-utils'
import { mountSuspended, registerEndpoint } from '@nuxt/test-utils/runtime'
import { getQuery } from 'h3'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { clearNuxtState } from '#app'
import MeteogramPage from '~/components/MeteogramTool.vue'

// The Save control of the Forecast (GH-4793): beside the name of the station the forecast is of, and, where the page shows a place found by its name, beside
// the place's name in its list (one control at a time: the place is what is kept, the station is how it is read).

vi.mock('~/components/Meteogram.vue', async () => {
  const { defineComponent, h } = await import('vue')
  return { __esModule: true, default: defineComponent({ name: 'MeteogramStub', render: () => h('div', { 'data-testid': 'meteogram-stub' }) }) }
})
vi.mock('~/components/UvPollenPanel.vue', async () => {
  const { defineComponent, h } = await import('vue')
  return { __esModule: true, default: defineComponent({ name: 'UvPollenPanelStub', render: () => h('div') }) }
})
vi.mock('~/components/WarningsBanner.vue', async () => {
  const { defineComponent, h } = await import('vue')
  return { __esModule: true, default: defineComponent({ name: 'WarningsBannerStub', render: () => h('div') }) }
})

const STATIONS: Record<string, unknown> = {
  M0814: { station_id: 'M0814', name: 'BAD TOELZ', region: null, latitude: 47.77, longitude: 11.55, elevation: 668 },
  M0818: { station_id: 'M0818', name: 'TEGERNSEE', region: null, latitude: 47.71, longitude: 11.76, elevation: 735 },
}
const LINK = 'lat=47.7610&lon=11.5596&placeName=Bad%20T%C3%B6lz&placeRegion=Bayern%2C%20Germany'

describe('the forecast\'s Save control', () => {
  let wrapper: VueWrapper | undefined
  const endpoints: Array<() => void> = []

  beforeEach(() => {
    clearNuxtState('saved-places')
    clearNuxtState('saved-places-kept')
    useToast().clear()
    globalThis.fetch = vi.fn(async () => new Response(JSON.stringify({ values: [{ station_id: 'M0814', parameter: 'temperature_air_mean_2m', date: '2026-10-03T06:00:00+00:00', value: 280, quality: null }] }), { status: 200, headers: { 'content-type': 'application/json' } }))
    endpoints.push(registerEndpoint('/api/stations', (event) => {
      const query = getQuery(event)
      if (query.latitude)
        return { stations: [STATIONS.M0814, STATIONS.M0818] }
      const station = STATIONS[String(query.stations)]
      return { stations: station ? [station] : [] }
    }))
    endpoints.push(registerEndpoint('/api/issues', () => ({ issues: [] })))
  })
  afterEach(() => {
    wrapper?.unmount()
    wrapper = undefined
    endpoints.splice(0).forEach(dispose => dispose())
  })

  const controls = () => wrapper!.findAll('[data-testid="save-place"]')

  it('is beside the name of the station the forecast is of, and keeps it as a station of MOSMIX', async () => {
    wrapper = await mountSuspended(MeteogramPage, { route: '/meteogram?station=M0814' })
    await vi.waitFor(() => expect(wrapper!.find('[data-testid="meteogram-stub"]').exists()).toBe(true))
    expect(controls()).toHaveLength(1)
    // in the head of the forecast, with the station's name
    const head = controls()[0]!.element.parentElement!.parentElement!
    expect(head.textContent).toContain('BAD TOELZ')
    expect(controls()[0]!.attributes('aria-label')).toBe('Save place: BAD TOELZ')
    await controls()[0]!.trigger('click')
    const saved = useSavedPlaces().places.value
    expect(saved).toHaveLength(1)
    expect(saved[0]).toMatchObject({ kind: 'station', name: 'BAD TOELZ', latitude: 47.77, longitude: 11.55, station: { provider: 'dwd', network: 'mosmix', id: 'M0814' } })
    expect(controls()[0]!.text()).toBe('Saved')
  })

  it('says Saved for a station that is the same site as a saved station of another network, and offers no second entry', async () => {
    useSavedPlaces().save({ kind: 'station', name: 'Bad Tölz', region: 'Bayern', latitude: 47.7705, longitude: 11.5505, station: { provider: 'dwd', network: 'observation', id: '00814' } })
    wrapper = await mountSuspended(MeteogramPage, { route: '/meteogram?station=M0814' })
    await vi.waitFor(() => expect(wrapper!.find('[data-testid="meteogram-stub"]').exists()).toBe(true))
    expect(controls()[0]!.text()).toBe('Saved')
    expect(controls()[0]!.attributes('aria-label')).toBe('Saved: Bad Tölz')
    // the station of the next one over, some kilometres away, is another place
    await navigateTo('/meteogram?station=M0818')
    await vi.waitFor(() => expect(controls()[0]!.attributes('aria-label')).toBe('Save place: TEGERNSEE'))
  })

  it('says Saved for the town that is shown where it is saved', async () => {
    useSavedPlaces().save({ kind: 'town', name: 'Bad Tölz', region: 'Bayern, Germany', latitude: 47.761, longitude: 11.5596, nearest: { id: 'x', name: 'x', latitude: 0, longitude: 0, distanceKm: 1 } })
    wrapper = await mountSuspended(MeteogramPage, { route: `/meteogram?station=M0814&${LINK}` })
    // a place is shown: its control is beside its name in the list, and is the town's
    await vi.waitFor(() => expect(wrapper!.find('[data-testid="place-stations"]').exists()).toBe(true))
    await vi.waitFor(() => expect(wrapper!.find('[data-testid="meteogram-stub"]').exists()).toBe(true))
    expect(controls()).toHaveLength(1)
    expect(wrapper!.find('[data-testid="place-stations"]').find('[data-testid="save-place"]').exists()).toBe(true)
    expect(controls()[0]!.text()).toBe('Saved')
    expect(controls()[0]!.attributes('aria-label')).toBe('Saved: Bad Tölz')
  })

  it('keeps the place, as a town with its own name and position, where the page shows one', async () => {
    wrapper = await mountSuspended(MeteogramPage, { route: `/meteogram?${LINK}` })
    await vi.waitFor(() => expect(wrapper!.find('[data-testid="meteogram-stub"]').exists()).toBe(true))
    expect(controls()).toHaveLength(1)
    expect(controls()[0]!.attributes('aria-label')).toBe('Save place: Bad Tölz')
    await controls()[0]!.trigger('click')
    expect(useSavedPlaces().places.value[0]).toMatchObject({ kind: 'town', name: 'Bad Tölz', origin: 'Bad Tölz', region: 'Bayern, Germany', latitude: 47.761, longitude: 11.5596 })
    expect(useSavedPlaces().places.value[0]!.station).toBeUndefined()
  })

  it('is not there before a station is shown', async () => {
    wrapper = await mountSuspended(MeteogramPage, { route: '/meteogram' })
    expect(controls()).toHaveLength(0)
  })
})
