import { mockNuxtImport, mountSuspended, registerEndpoint } from '@nuxt/test-utils/runtime'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { nextTick } from 'vue'
import { GetDataButton } from '#components'
import { providersAnswer } from '../fixtures/providers'

// "Get this data" (GH-4801): a button that is all a tool loads, a dialog (a lazy component) made by the first press, with the request as a link, curl,
// Python, a command and a citation. Nothing is asked for by the dialog: the version is the footer's request, the providers the page's.

const requested: string[] = []
registerEndpoint('/api/providers', () => {
  requested.push('/api/providers')
  return providersAnswer()
})
registerEndpoint('/api/version', () => {
  requested.push('/api/version')
  return { version: '0.160.0' }
})
// nothing here is the toasts' business: the dialog says what it copied itself
mockNuxtImport('useToast', () => () => ({ add: vi.fn(), clear: vi.fn() }))

const REQUEST = {
  operation: 'values' as const,
  query: {
    provider: 'dwd',
    network: 'observation',
    parameters: 'daily/climate_summary/temperature_air_mean_2m',
    timestamp: '2020-01-01/2020-01-31',
    stations: '00011',
    shape: 'long',
    humanize: true,
    with_metadata: true,
  },
}
const STATIONS = [{ id: '00011', name: 'Donaueschingen (Landeplatz)' }]

const writes: string[] = []
const originalClipboard = Object.getOwnPropertyDescriptor(navigator, 'clipboard')
const mounted: Array<{ unmount: () => void }> = []

beforeEach(() => {
  writes.length = 0
  requested.length = 0
  Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText: async (text: string) => void writes.push(text) } })
})
afterEach(() => {
  mounted.splice(0).forEach(wrapper => wrapper.unmount())
  if (originalClipboard)
    Object.defineProperty(navigator, 'clipboard', originalClipboard)
  else
    delete (navigator as any).clipboard
})

async function mountButton(props: Record<string, unknown> = { request: REQUEST, stations: STATIONS }) {
  const wrapper = await mountSuspended(GetDataButton, { props: props as never, attachTo: document.body })
  mounted.push(wrapper)
  return wrapper
}
const dialog = () => document.body.querySelector<HTMLElement>('[data-testid="get-data-dialog"]')
const codes = () => [...document.body.querySelectorAll<HTMLElement>('[data-testid="get-data-code"]')].map(code => code.textContent)
const ways = () => [...document.body.querySelectorAll<HTMLElement>('[data-testid="get-data-ways"] [role="radio"]')]
async function open(wrapper: Awaited<ReturnType<typeof mountButton>>) {
  await wrapper.get('[data-testid="get-data-button"]').trigger('click')
  await vi.waitFor(() => expect(dialog()).not.toBeNull())
}
async function choose(label: string) {
  ways().find(way => way.textContent?.trim() === label)!.click()
  await nextTick()
}

describe('the button', () => {
  it('is a labelled button, and has no dialog until it is pressed: nothing of it is in the page and nothing is asked for', async () => {
    const wrapper = await mountButton()
    expect(wrapper.get('[data-testid="get-data-button"]').text()).toBe('Get this data')
    expect(dialog()).toBeNull()
    expect(wrapper.findComponent({ name: 'GetThisData' }).exists()).toBe(false)
    expect(requested).toEqual([])
  })

  it('puts the class a page gives it on the button, which is no wrapper of its own (Kostra places it with self-start)', async () => {
    const wrapper = await mountSuspended(GetDataButton, { props: { request: REQUEST, stations: STATIONS }, attrs: { class: 'self-start' }, attachTo: document.body })
    mounted.push(wrapper)
    expect(wrapper.get('[data-testid="get-data-button"]').classes()).toContain('self-start')
  })

  it('is disabled where there is no request to describe', async () => {
    const wrapper = await mountButton({ request: null })
    expect(wrapper.get('[data-testid="get-data-button"]').attributes('disabled')).toBeDefined()
    await wrapper.get('[data-testid="get-data-button"]').trigger('click')
    expect(dialog()).toBeNull()
  })
})

describe('the dialog', () => {
  it('has five ways, the link first, as the query of the page without what is the page\'s own', async () => {
    const wrapper = await mountButton()
    await open(wrapper)
    expect(ways().map(way => way.textContent?.trim())).toEqual(['Link', 'curl', 'Python', 'CLI', 'Cite'])
    expect(ways()[0]!.getAttribute('aria-checked')).toBe('true')
    expect(codes()).toEqual([`${window.location.origin}/api/v1/values?provider=dwd&network=observation&parameters=daily/climate_summary/temperature_air_mean_2m&timestamp=2020-01-01/2020-01-31&stations=00011&shape=long&humanize=true`])
  })

  it('shows curl, Python and the command of the same request', async () => {
    const wrapper = await mountButton()
    await open(wrapper)
    await choose('curl')
    expect(codes()[0]).toContain('curl --get')
    expect(codes()[0]).toContain('--data-urlencode stations=00011')
    await choose('Python')
    expect(codes()[0]).toContain('from wetterdienst.provider.dwd.observation import DwdObservationRequest')
    expect(codes()[0]).toContain('request = DwdObservationRequest(')
    expect(codes()[0]).toContain('filter_by_station_id(station_id=("00011",))')
    await choose('CLI')
    expect(codes()[0]).toContain('wetterdienst values')
    expect(codes()[0]).toContain('--stations=00011')
    expect(document.body.textContent).toContain('pip install wetterdienst')
  })

  it('cites the data with the provider\'s own credit line and licence, the version of wetterdienst and the day, and as BibTeX', async () => {
    const wrapper = await mountButton()
    await open(wrapper)
    await choose('Cite')
    await vi.waitFor(() => expect(codes()[0]).toContain('0.160.0'))
    const [text, bibtex] = codes()
    expect(text).toContain('Source: Deutscher Wetterdienst')
    expect(text).toContain('Donaueschingen (Landeplatz) (00011)')
    expect(text).toContain('Creative Commons Attribution 4.0 International (https://creativecommons.org/licenses/by/4.0/)')
    expect(text).toMatch(/Retrieved: .*2026|Retrieved: .*20\d\d, with wetterdienst 0\.160\.0/)
    expect(bibtex).toMatch(/^@misc\{/)
    expect(bibtex).toContain('author = {{Deutscher Wetterdienst}}')
    expect(bibtex).toContain('howpublished = {Retrieved with wetterdienst 0.160.0}')
    expect(bibtex).toContain('urldate = {')
    // the request is for the data, the providers and the version are the page's and the footer's, which share their request
    expect(requested.filter(url => url === '/api/version').length).toBeLessThanOrEqual(1)
  })

  it('copies the one shown and says so in a status of the dialog, which a screen reader reaches (a toast is outside the dialog)', async () => {
    const wrapper = await mountButton()
    await open(wrapper)
    await choose('curl')
    const copy = document.body.querySelector<HTMLElement>('[data-testid="get-data-copy"]')!
    expect(copy.getAttribute('aria-label')).toBe('Copy curl')
    copy.click()
    await vi.waitFor(() => expect(writes).toHaveLength(1))
    expect(writes[0]).toContain('curl --get')
    await vi.waitFor(() => expect(document.body.querySelector('[data-testid="get-data-status"]')!.textContent).toBe('curl copied'))
    expect(document.body.querySelector('[data-testid="get-data-status"]')!.getAttribute('role')).toBe('status')
  })

  it('says that the values of an estimate were calculated, and names the provider where it states no credit line', async () => {
    const wrapper = await mountButton({ request: { operation: 'interpolate', query: { provider: 'dwd', network: 'observation', parameters: 'daily/climate_summary/temperature_air_mean_2m', latitude: 50.79, longitude: 13.79 } } })
    await open(wrapper)
    await choose('Cite')
    await vi.waitFor(() => expect(codes()[0]).toContain('Source: Deutscher Wetterdienst'))
    expect(codes()[0]).toContain('calculated')
    expect(codes()[1]).toContain('Values selected or calculated by wetterdienst from the stations around the point')
  })

  it('names the provider where it states no credit line', async () => {
    const wrapper = await mountButton({ request: { operation: 'values', query: { provider: 'aemet', network: 'observation', parameters: 'daily/climate_summary/temperature_air_mean_2m', stations: '1' } } })
    await open(wrapper)
    await choose('Cite')
    await vi.waitFor(() => expect(codes()[0]!.split('\n')[0]).toBe('Agencia Estatal de Meteorología'))
  })

  it('names its box that scrolls and makes it reachable by the keyboard', async () => {
    const wrapper = await mountButton()
    await open(wrapper)
    const code = document.body.querySelector<HTMLElement>('[data-testid="get-data-code"]')!
    expect(code.getAttribute('tabindex')).toBe('0')
    expect(code.getAttribute('role')).toBe('region')
    expect(code.getAttribute('aria-label')).toBe('Link')
  })

  it('describes the request as it was at the press, not what is chosen after', async () => {
    const wrapper = await mountButton()
    await open(wrapper)
    await wrapper.setProps({ request: { ...REQUEST, query: { ...REQUEST.query, stations: '99999' } } })
    expect(codes()[0]).toContain('stations=00011')
    expect(codes()[0]).not.toContain('99999')
  })

  it('offers the extra the library needs for an interpolation', async () => {
    const wrapper = await mountButton({ request: { operation: 'interpolate', query: { provider: 'dwd', network: 'observation', parameters: 'daily/climate_summary/temperature_air_mean_2m', latitude: 50.79, longitude: 13.79 } } })
    await open(wrapper)
    await choose('Python')
    expect(document.body.textContent).toContain('pip install "wetterdienst[interpolation]"')
  })
})
