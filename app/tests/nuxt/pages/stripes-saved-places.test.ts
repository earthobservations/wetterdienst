import { mountSuspended, registerEndpoint } from '@nuxt/test-utils/runtime'
import { createError } from 'h3'
import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest'
import { clearNuxtData, clearNuxtState } from '#imports'
import StripesPage from '~/pages/stripes.vue'

// The saved places on the climate stripes (GH-4618), as the page wires its picker: the stations of the source and kind chosen come from the
// page's own request, which can fail, and a place chosen then is told as what it is, never as "no station near".

vi.mock('~/components/MapStations.vue', async () => {
  const { defineComponent: define, h: render } = await import('vue')
  return { __esModule: true, default: define({ name: 'MapStationsStub', render: () => render('div', { class: 'leaflet-container' }) }) }
})

const berlin = { station_id: '00433', name: 'Berlin-Tempelhof', region: 'Berlin', latitude: 52.47, longitude: 13.4, start_timestamp: '1950-01-01T00:00:00+00:00', end_timestamp: '2025-12-31T00:00:00+00:00' }
const babelsberg = { kind: 'town' as const, name: 'Babelsberg', region: 'Brandenburg', latitude: 52.39, longitude: 13.09 }

let failing = false
/** The list is held back until the test lets it go */
let gate: Promise<void> | null = null
registerEndpoint('/api/stations', async () => {
  if (gate)
    await gate
  if (failing)
    throw createError({ statusCode: 502, statusMessage: 'Bad Gateway' })
  return { stations: [berlin] }
})

const items = () => [...document.body.querySelectorAll<HTMLElement>('[role="menuitem"]')]

beforeEach(() => {
  failing = false
  gate = null
  clearNuxtState('saved-places')
})
afterEach(() => {
  clearNuxtData()
})

async function chooseBabelsberg(wrapper: Awaited<ReturnType<typeof mountSuspended>>) {
  await wrapper.find('[data-testid="saved-places-button"]').trigger('keydown', { key: 'Enter' })
  await vi.waitFor(() => expect(items().length).toBeGreaterThan(0))
  items().find(entry => entry.textContent?.includes('Babelsberg'))!.click()
}

describe('the stripes\' list of stations', () => {
  it('that fails to load is told as that to a place that was chosen meanwhile, and nothing is picked: not "no station was found"', async () => {
    failing = true
    let release!: () => void
    gate = new Promise<void>((resolve) => {
      release = resolve
    })
    useSavedPlaces().save(babelsberg)
    const wrapper = await mountSuspended(StripesPage, { attachTo: document.body })
    onTestFinished(() => wrapper.unmount())
    await chooseBabelsberg(wrapper)
    await vi.waitFor(() => expect(wrapper.find('[data-testid="saved-places-result"]').text()).toBe('Loading stations …'))
    expect(wrapper.find('[data-testid="saved-places-problem"]').exists()).toBe(false)

    release()
    const problem = () => wrapper.find('[data-testid="saved-places-problem"]')
    await vi.waitFor(() => expect(problem().exists()).toBe(true))
    expect(problem().text()).toBe('The stations could not be loaded.')
    // the picker offers to ask for the list again (GH-5094)
    expect(wrapper.find('[data-testid="station-list-retry"]').exists()).toBe(true)
    expect(problem().text()).not.toContain('No station was found')
    expect((wrapper.vm as any).selectedStation).toBeFalsy()
  })

  it('that loads is used once it is in: the entry is applied, and no error is told', async () => {
    let release!: () => void
    gate = new Promise<void>((resolve) => {
      release = resolve
    })
    useSavedPlaces().save(babelsberg)
    const wrapper = await mountSuspended(StripesPage, { attachTo: document.body })
    onTestFinished(() => wrapper.unmount())
    await chooseBabelsberg(wrapper)
    await vi.waitFor(() => expect(wrapper.find('[data-testid="saved-places-result"]').text()).toBe('Loading stations …'))
    release()
    await vi.waitFor(() => expect(wrapper.find('[data-testid="saved-places-result"]').text()).toMatch(/^Nearest station to Babelsberg: Berlin-Tempelhof \(00433\), \d+(\.\d)? km away\.$/))
    expect(wrapper.find('[data-testid="saved-places-problem"]').exists()).toBe(false)
  })
})
