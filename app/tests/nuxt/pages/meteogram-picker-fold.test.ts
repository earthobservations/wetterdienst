import type { VueWrapper } from '@vue/test-utils'
import { mountSuspended, registerEndpoint } from '@nuxt/test-utils/runtime'
import { getQuery } from 'h3'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { clearNuxtState } from '#app'
import MeteogramTool from '~/components/MeteogramTool.vue'
import StationPicker from '~/components/StationPicker.vue'

// The Forecast's picker folded into one line once a station is shown (GH-4877): its name, "Change" and Save, with the keyboard focus going along.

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

const STATIONS = {
  M0814: { station_id: 'M0814', name: 'BAD TOELZ', region: null, latitude: 47.77, longitude: 11.55, elevation: 668 },
  M0818: { station_id: 'M0818', name: 'TEGERNSEE', region: null, latitude: 47.71, longitude: 11.76, elevation: 735 },
  FAR: { station_id: 'FAR', name: 'HAMBURG', region: null, latitude: 53.63, longitude: 9.99, elevation: 11 },
} as const
const PLACE = 'lat=47.7610&lon=11.5596&placeName=Bad%20T%C3%B6lz&placeRegion=Bayern%2C%20Germany'

describe('the forecast\'s picker folded into a line', () => {
  let wrapper: VueWrapper | undefined
  const endpoints: Array<() => void> = []

  beforeEach(() => {
    clearNuxtState('saved-places')
    clearNuxtState('saved-places-kept')
    localStorage.setItem('wd-station-picker', JSON.stringify({ forecast: 'list' }))
    globalThis.fetch = vi.fn(async () => new Response(JSON.stringify({ values: [{ station_id: 'M0814', parameter: 'temperature_air_mean_2m', date: '2026-10-03T06:00:00+00:00', value: 280, quality: null }] }), { status: 200, headers: { 'content-type': 'application/json' } }))
    endpoints.push(registerEndpoint('/api/stations', (event) => {
      const query = getQuery(event)
      if (query.latitude)
        return { stations: [STATIONS.M0814, STATIONS.M0818] }
      if (query.all)
        return { stations: Object.values(STATIONS) }
      const station = STATIONS[String(query.stations) as keyof typeof STATIONS]
      return { stations: station ? [station] : [] }
    }))
    endpoints.push(registerEndpoint('/api/issues', () => ({ issues: [] })))
  })
  afterEach(() => {
    wrapper?.unmount()
    wrapper = undefined
    endpoints.splice(0).forEach(dispose => dispose())
    localStorage.clear()
  })

  async function open(route: string) {
    wrapper = await mountSuspended(MeteogramTool, { route, attachTo: document.body })
    return wrapper
  }
  const byId = (id: string) => wrapper!.find(`[data-testid="${id}"]`)
  const line = () => byId('forecast-station-line')
  const toggle = () => byId('forecast-station-change')
  const hidden = () => byId('forecast-picker').classes().includes('invisible')
  const shown = () => vi.waitFor(() => expect(byId('meteogram-stub').exists()).toBe(true))
  const picker = () => wrapper!.findComponent(StationPicker)

  it('is not there before a station is shown, and the picker is open', async () => {
    await open('/meteogram')
    expect(line().exists()).toBe(false)
    expect(hidden()).toBe(false)
  })

  it('folds to the name, "Change" and Save, and opens and closes with the focus', async () => {
    await open('/meteogram?station=M0814')
    await shown()
    expect(line().text()).toContain('BAD TOELZ')
    expect(line().find('[data-testid="save-place"]').exists()).toBe(true)
    expect(toggle().text()).toBe('Change')
    expect(toggle().attributes('aria-expanded')).toBe('false')
    expect(hidden()).toBe(true)

    await toggle().trigger('click')
    await vi.waitFor(() => expect(document.activeElement?.getAttribute('aria-haspopup')).toBe('listbox'))
    expect(hidden()).toBe(false)
    expect(toggle().text()).toBe('Done')
    expect(toggle().attributes('aria-expanded')).toBe('true')

    await toggle().trigger('click')
    await vi.waitFor(() => expect(document.activeElement).toBe(toggle().element))
    expect(hidden()).toBe(true)
  })

  it('folds again after a pick in the picker, with the focus on "Change"', async () => {
    await open('/meteogram?station=M0814')
    await shown()
    await toggle().trigger('click')
    await vi.waitFor(() => expect(hidden()).toBe(false))
    picker().vm.$emit('update:selected', [STATIONS.M0818])
    await vi.waitFor(() => expect(line().text()).toContain('TEGERNSEE'))
    await vi.waitFor(() => expect(hidden()).toBe(true))
    await vi.waitFor(() => expect(document.activeElement).toBe(toggle().element))
  })

  it('names the place with its station and how far that is', async () => {
    await open(`/meteogram?station=M0814&${PLACE}`)
    await shown()
    await vi.waitFor(() => expect(line().text()).toMatch(/Bad Tölz \(BAD TOELZ, [\d.]+\s?k?m\)/))
    expect(hidden()).toBe(true)
  })

  it('stays open for a place just chosen, whose other stations are chosen under it', async () => {
    await open('/meteogram')
    picker().vm.$emit('update:place', { id: 'x', name: 'Bad Tölz', region: 'Bayern, Germany', latitude: 47.761, longitude: 11.5596, kind: 'town' })
    await shown()
    expect(hidden()).toBe(false)
    expect(toggle().text()).toBe('Done')
    expect(byId('place-stations').find('[data-testid="save-place"]').exists()).toBe(false)
  })

  it('stays open, with nothing to close, for a station out of the place\'s reach', async () => {
    await open(`/meteogram?station=FAR&${PLACE}`)
    await shown()
    await vi.waitFor(() => expect(toggle().exists()).toBe(false))
    expect(hidden()).toBe(false)
  })

  it.each(['focusin', 'click'])('does not fold from under a reader who has gone into it (%s) when the link\'s station arrives', async (event) => {
    let arrive = () => {}
    const gate = new Promise<void>((resolve) => {
      arrive = resolve
    })
    endpoints.push(registerEndpoint('/api/stations', async (request) => {
      if (getQuery(request).all)
        return { stations: Object.values(STATIONS) }
      await gate
      return { stations: [STATIONS.M0814] }
    }))
    await open('/meteogram?station=M0814')
    expect(line().exists()).toBe(false)
    await byId('forecast-picker').trigger(event)
    arrive()
    await shown()
    expect(hidden()).toBe(false)
    expect(toggle().text()).toBe('Done')
  })

  it('folds for a station that a link from elsewhere names', async () => {
    await open('/meteogram?station=M0814')
    await shown()
    await toggle().trigger('click')
    await vi.waitFor(() => expect(document.activeElement?.getAttribute('aria-haspopup')).toBe('listbox'))
    await navigateTo('/meteogram?station=M0818')
    await vi.waitFor(() => expect(line().text()).toContain('TEGERNSEE'))
    expect(hidden()).toBe(true)
    // the focus was in what is folded away
    await vi.waitFor(() => expect(document.activeElement).toBe(toggle().element))
  })
})
