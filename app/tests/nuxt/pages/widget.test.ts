import { mockNuxtImport, mountSuspended, registerEndpoint } from '@nuxt/test-utils/runtime'
import { setResponseHeader, setResponseStatus } from 'h3'
import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest'
import { defineComponent, h } from 'vue'
import { clearNuxtData } from '#app'
import { useSettings } from '#imports'
import Meteogram from '~/components/Meteogram.vue'
import WidgetPage from '~/pages/widget.vue'
import { CATALOGUE_TIMEOUT_MS } from '~/utils/within-deadline'
import { fill, messagesOf, OTHER_LANGUAGES } from '../fixtures/catalogs'
import { providersAnswer } from '../fixtures/providers'

// the page's $fetch, passed through to the real one unless a test makes it fail where nothing answered,
// which no endpoint can do
const lookup = vi.hoisted(() => ({ fetch: undefined as unknown as ReturnType<typeof vi.fn> }))
mockNuxtImport('$fetch', original => (lookup.fetch = vi.fn(original)))

describe('widget Page', () => {
  beforeEach(() => {
    globalThis.fetch = vi.fn()
  })

  it('renders the page', async () => {
    const wrapper = await mountSuspended(WidgetPage)
    expect(wrapper.exists()).toBe(true)
  })

  it('shows a hint when no station query param is given', async () => {
    const wrapper = await mountSuspended(WidgetPage)
    expect(wrapper.text()).toContain('No station specified')
  })

  it('loads the station and forecast when ?station= is present', async () => {
    registerEndpoint('/api/stations', () => ({
      stations: [{ station_id: '00001', name: 'Test Station', latitude: 52.5, longitude: 13.4 }],
    }))
    vi.mocked(globalThis.fetch).mockResolvedValue(
      new Response(JSON.stringify({ values: [] }), { status: 200 }),
    )

    const wrapper = await mountSuspended(WidgetPage, { route: '/widget?station=00001' })
    const vm = wrapper.vm as any
    await new Promise(resolve => setTimeout(resolve, 0))
    await wrapper.vm.$nextTick()

    expect(vm.station?.station_id).toBe('00001')
  })

  it('shows an error when the station lookup fails', async () => {
    onTestFinished(registerEndpoint('/api/stations', () => new Response('not found', { status: 404 })))

    const wrapper = await mountSuspended(WidgetPage, { route: '/widget?station=99999' })
    onTestFinished(() => wrapper.unmount())
    const vm = wrapper.vm as any
    // a body without a detail is left out
    await vi.waitFor(() => expect(vm.error).toMatch(/^Backend error 404/))
    expect(wrapper.text()).not.toContain('not found')
  })

  it('tells a failed forecast by the backend\'s detail', async () => {
    registerEndpoint('/api/stations', () => ({
      stations: [{ station_id: '00001', name: 'Test Station', latitude: 52.5, longitude: 13.4 }],
    }))
    vi.mocked(globalThis.fetch).mockImplementation(async () =>
      new Response(JSON.stringify({ detail: 'No forecast for station 00001' }), { status: 404, statusText: 'Not Found' }),
    )

    const wrapper = await mountSuspended(WidgetPage, { route: '/widget?station=00001' })
    const vm = wrapper.vm as any
    await vi.waitFor(() => expect(vm.error).toBe('Backend error 404: No forecast for station 00001'))
    expect(wrapper.text()).toContain('Backend error 404: No forecast for station 00001')
  })

  it('tells a failed forecast by its status when the body gives no detail', async () => {
    registerEndpoint('/api/stations', () => ({
      stations: [{ station_id: '00001', name: 'Test Station', latitude: 52.5, longitude: 13.4 }],
    }))
    // a proxy's error page: its status text is told, its body left out
    vi.mocked(globalThis.fetch).mockImplementation(async () =>
      new Response('<html>proxy page</html>', { status: 502, statusText: 'Bad Gateway' }),
    )

    const wrapper = await mountSuspended(WidgetPage, { route: '/widget?station=00001' })
    const vm = wrapper.vm as any
    await vi.waitFor(() => expect(vm.error).toBe('Backend error 502 Bad Gateway'))
    expect(wrapper.text()).not.toContain('proxy page')
  })

  describe('?theme=', () => {
    // The colour-mode module saves a `preference` to localStorage, which every page of the origin reads: a
    // widget embedded with ?theme=dark must not change what the app shows the next time it is opened (GH-3619)
    function colorModeState() {
      return useNuxtApp().$colorMode as { preference: string, value: string, forced: boolean }
    }

    // the visitor's saved choice, the one the widget must leave as it is: the system's
    beforeEach(async () => {
      colorModeState().preference = 'system'
      await navigateTo('/')
    })

    afterEach(async () => {
      // leaves the widget, as a navigation does, for the scheme of the preference
      await navigateTo('/')
    })

    it('shows the widget in the scheme of the query param', async () => {
      registerEndpoint('/api/stations', () => ({ stations: [] }))
      const wrapper = await mountSuspended(WidgetPage, { route: '/widget?theme=dark' })
      onTestFinished(() => wrapper.unmount())
      await wrapper.vm.$nextTick()

      expect(colorModeState().value).toBe('dark')
    })

    it('leaves the saved preference of the app as it is', async () => {
      registerEndpoint('/api/stations', () => ({ stations: [] }))

      const wrapper = await mountSuspended(WidgetPage, { route: '/widget?theme=dark' })
      onTestFinished(() => wrapper.unmount())
      await wrapper.vm.$nextTick()

      expect(colorModeState().value).toBe('dark')
      // the module saves a preference to localStorage when it changes (tests/e2e/chart-theme.spec.ts reads
      // it there), and so would a widget that changed it
      expect(colorModeState().preference).toBe('system')
    })

    it('puts the app\'s scheme back where the widget is left', async () => {
      registerEndpoint('/api/stations', () => ({ stations: [] }))
      const wrapper = await mountSuspended(WidgetPage, { route: '/widget?theme=dark' })
      onTestFinished(() => wrapper.unmount())
      await wrapper.vm.$nextTick()
      expect(colorModeState().value).toBe('dark')

      await navigateTo('/')

      expect(colorModeState().forced).toBe(false)
      expect(colorModeState().value).toBe('light')
    })

    it('keeps the scheme through a change of another param of the query', async () => {
      registerEndpoint('/api/stations', () => ({ stations: [] }))
      const wrapper = await mountSuspended(WidgetPage, { route: '/widget?theme=dark' })
      onTestFinished(() => wrapper.unmount())
      await wrapper.vm.$nextTick()

      await navigateTo('/widget?theme=dark&station=00001')
      await vi.waitFor(() => expect(colorModeState().value).toBe('dark'))
    })
  })

  it('links back to the full meteogram page', async () => {
    registerEndpoint('/api/stations', () => ({
      stations: [{ station_id: '00001', name: 'Test Station', latitude: 52.5, longitude: 13.4 }],
    }))
    vi.mocked(globalThis.fetch).mockResolvedValue(
      new Response(JSON.stringify({ values: [] }), { status: 200 }),
    )

    const wrapper = await mountSuspended(WidgetPage, { route: '/widget?station=00001' })
    await new Promise(resolve => setTimeout(resolve, 0))
    await wrapper.vm.$nextTick()

    expect(wrapper.html()).toContain('/meteogram?station=00001')
  })
})

describe('widget Page station lookup answered with a 500', () => {
  it('asks /api/stations once', async () => {
    // counted at the endpoint, which a request reaches however it is made
    let asked = 0
    onTestFinished(registerEndpoint('/api/stations', (event) => {
      asked++
      setResponseStatus(event, 500)
      return { detail: 'Upstream failed' }
    }))
    globalThis.fetch = vi.fn()
    const wrapper = await mountSuspended(WidgetPage, { route: '/widget?station=00001' })
    onTestFinished(() => wrapper.unmount())
    // set once the lookup has failed, which a request asked again does after its second answer
    await vi.waitFor(() => expect((wrapper.vm as any).error).not.toBeNull())
    expect(asked).toBe(1)
  })
})

describe('widget Page station lookup answered with a 503 once', () => {
  it('asks /api/stations once more, and shows the station that answer brings', async () => {
    // a 503 the first time only, as a proxy gives while the backend restarts
    let asked = 0
    onTestFinished(registerEndpoint('/api/stations', (event) => {
      asked++
      if (asked === 1) {
        setResponseStatus(event, 503)
        return { detail: 'Service Unavailable' }
      }
      return { stations: [{ station_id: '00001', name: 'Test Station', latitude: 52.5, longitude: 13.4 }] }
    }))
    globalThis.fetch = vi.fn(async () => new Response(JSON.stringify({ values: [] }), { status: 200 }))
    const wrapper = await mountSuspended(WidgetPage, { route: '/widget?station=00001' })
    onTestFinished(() => wrapper.unmount())
    const vm = wrapper.vm as any
    await vi.waitFor(() => expect(vm.station?.station_id).toBe('00001'))
    expect(asked).toBe(2)
    expect(vm.error).toBeNull()
  })
})

// what the backend answers a failure of its own: the exception's type, never its text (GH-2767)
const backendDetail = 'Internal server error (RuntimeError). The cause is in the server log.'
// what a visitor reads of it: the sentence for the operator is left out (GH-4866)
const readDetail = 'Internal server error (RuntimeError).'

describe('widget Page station lookup', () => {
  it('tells a failed lookup by the backend\'s detail, not as a station not found', async () => {
    onTestFinished(registerEndpoint('/api/stations', (event) => {
      setResponseStatus(event, 500)
      return { detail: backendDetail }
    }))
    globalThis.fetch = vi.fn()
    const wrapper = await mountSuspended(WidgetPage, { route: '/widget?station=01001' })
    onTestFinished(() => wrapper.unmount())
    const vm = wrapper.vm as any

    await vi.waitFor(() => expect(vm.error).toBe(`Backend error 500: ${readDetail}`))
    expect(wrapper.text()).toContain(`Backend error 500: ${readDetail}`)
    expect(wrapper.text()).not.toContain('server log')
    expect(wrapper.text()).not.toContain('Station not found')
  })

  it('tells a failed lookup by its status when the body gives no detail', async () => {
    // a proxy's error page: its status text is told, its body left out
    onTestFinished(registerEndpoint('/api/stations', (event) => {
      setResponseStatus(event, 502, 'Bad Gateway')
      return '<html>proxy page</html>'
    }))
    globalThis.fetch = vi.fn()
    const wrapper = await mountSuspended(WidgetPage, { route: '/widget?station=01001' })
    onTestFinished(() => wrapper.unmount())
    const vm = wrapper.vm as any

    await vi.waitFor(() => expect(vm.error).toBe('Backend error 502 Bad Gateway'))
    expect(wrapper.text()).not.toContain('proxy page')
    expect(wrapper.text()).not.toContain('Station not found')
  })

  it('tells a 200 page of HTML as a failure, not as a station not found (GH-3841)', async () => {
    onTestFinished(registerEndpoint('/api/stations', (event) => {
      setResponseHeader(event, 'content-type', 'text/html')
      return '<!doctype html><html><body>Bad gateway</body></html>'
    }))
    globalThis.fetch = vi.fn()
    const wrapper = await mountSuspended(WidgetPage, { route: '/widget?station=01001' })
    onTestFinished(() => wrapper.unmount())
    const vm = wrapper.vm as any

    await vi.waitFor(() => expect(vm.error).toMatch(/^Backend error 502: The API answered with a web page, not data/))
    expect(wrapper.text()).not.toContain('Station not found')
  })

  // The forecast is a plain fetch that asks once more for an answer the requests of $fetch ask once more for (GH-4943)
  it('asks once more for the forecast that is refused with a 429, and shows the answer of the second request', async () => {
    onTestFinished(registerEndpoint('/api/stations', () => ({
      stations: [{ station_id: '01001', name: 'Jan Mayen', latitude: 70.9, longitude: -8.7 }],
    })))
    let calls = 0
    globalThis.fetch = vi.fn().mockImplementation(async () => ++calls === 1
      ? new Response(JSON.stringify({ detail: 'busy' }), { status: 429, headers: { 'retry-after': 'soon' } })
      : new Response(JSON.stringify({ values: [] }), { status: 200 }))
    const wrapper = await mountSuspended(WidgetPage, { route: '/widget?station=01001' })
    onTestFinished(() => wrapper.unmount())
    const vm = wrapper.vm as any

    await vi.waitFor(() => expect(calls).toBe(2))
    await vi.waitFor(() => expect(vm.pending).toBe(false))
    expect(vm.error).toBeNull()
  })

  it('tells the failure where the second request is refused too, after two requests and no more', async () => {
    onTestFinished(registerEndpoint('/api/stations', () => ({
      stations: [{ station_id: '01001', name: 'Jan Mayen', latitude: 70.9, longitude: -8.7 }],
    })))
    globalThis.fetch = vi.fn().mockImplementation(async () =>
      new Response(JSON.stringify({ detail: 'This client has 12 requests under way already.' }), { status: 429 }),
    )
    const wrapper = await mountSuspended(WidgetPage, { route: '/widget?station=01001' })
    onTestFinished(() => wrapper.unmount())
    const vm = wrapper.vm as any

    await vi.waitFor(() => expect(vm.error).toBe('Backend error 429: This client has 12 requests under way already.'))
    expect(globalThis.fetch).toHaveBeenCalledTimes(2)
  })

  it('tells a 200 page of HTML for the forecast as a failure, not as a forecast with no values (GH-3841)', async () => {
    onTestFinished(registerEndpoint('/api/stations', () => ({
      stations: [{ station_id: '01001', name: 'Jan Mayen', latitude: 70.9, longitude: -8.7 }],
    })))
    globalThis.fetch = vi.fn().mockImplementation(async () =>
      new Response('<!doctype html><html><body>Bad gateway</body></html>', { status: 200, headers: { 'content-type': 'text/html' } }),
    )
    const wrapper = await mountSuspended(WidgetPage, { route: '/widget?station=01001' })
    onTestFinished(() => wrapper.unmount())
    const vm = wrapper.vm as any

    await vi.waitFor(() => expect(vm.error).toMatch(/^Backend error 502: The API answered with a web page, not data/))
  })

  it('says the station is not found when the answer holds no station', async () => {
    onTestFinished(registerEndpoint('/api/stations', () => ({ stations: [] })))
    globalThis.fetch = vi.fn()
    const wrapper = await mountSuspended(WidgetPage, { route: '/widget?station=99999' })
    onTestFinished(() => wrapper.unmount())
    const vm = wrapper.vm as any

    await vi.waitFor(() => expect(vm.error).toBe('Station not found'))
    expect(vm.station).toBeNull()
    expect(wrapper.text()).toContain('Station not found')
  })

  it('tells a lookup nothing answered by the error, not as a station not found', async () => {
    // what ofetch throws where no answer came: no response on it, its request in front of the message
    const unanswered = new TypeError('[GET] "/api/stations?stations=01001": <no response> Failed to fetch')
    lookup.fetch.mockRejectedValueOnce(unanswered)
    // back to the real $fetch should the failure not be asked for, so it cannot reach a later test
    onTestFinished(() => {
      lookup.fetch.mockReset()
    })
    globalThis.fetch = vi.fn()
    const wrapper = await mountSuspended(WidgetPage, { route: '/widget?station=01001' })
    onTestFinished(() => wrapper.unmount())
    const vm = wrapper.vm as any

    // in the app's words, not the browser's or ofetch's (GH-4981)
    await vi.waitFor(() => expect(vm.error).toBe('Request failed'))
    expect(wrapper.text()).not.toContain('Failed to fetch')
    expect(wrapper.text()).not.toContain('Station not found')
  })

  it('shows a found station without an error', async () => {
    onTestFinished(registerEndpoint('/api/stations', () => ({
      stations: [{ station_id: '01001', name: 'Jan Mayen', latitude: 70.9, longitude: -8.7 }],
    })))
    globalThis.fetch = vi.fn().mockImplementation(async () =>
      new Response(JSON.stringify({ values: [] }), { status: 200 }),
    )
    const wrapper = await mountSuspended(WidgetPage, { route: '/widget?station=01001' })
    onTestFinished(() => wrapper.unmount())
    const vm = wrapper.vm as any

    // set once the forecast has been asked for, which follows the found station
    await vi.waitFor(() => expect(globalThis.fetch).toHaveBeenCalled())
    await vi.waitFor(() => expect(vm.pending).toBe(false))
    expect(vm.station?.station_id).toBe('01001')
    expect(vm.error).toBeNull()
    expect(wrapper.text()).toContain('Jan Mayen')
    expect(wrapper.text()).not.toContain('Station not found')
  })
})

describe('widget Page values request', () => {
  it('asks for the layout and units the meteogram reads, whatever the server\'s WD_TS_* say', async () => {
    onTestFinished(registerEndpoint('/api/stations', () => ({
      stations: [{ station_id: '01001', name: 'Jan Mayen', latitude: 70.9, longitude: -8.7 }],
    })))
    globalThis.fetch = vi.fn(async () => new Response(JSON.stringify({ values: [] }), { status: 200 }))
    const wrapper = await mountSuspended(WidgetPage, { route: '/widget?station=01001' })
    onTestFinished(() => wrapper.unmount())
    await vi.waitFor(() => expect(globalThis.fetch).toHaveBeenCalledWith(expect.stringContaining('/api/values?'), expect.anything()))

    const asked = vi.mocked(globalThis.fetch).mock.calls.map(([input]) => String(input)).find(input => input.includes('/api/values?'))!
    const query = new URL(asked, 'http://localhost').searchParams
    expect(query.get('stations')).toBe('01001')
    expect(query.get('shape')).toBe('long')
    expect(query.get('humanize')).toBe('true')
    expect(query.get('convert_units')).toBe('true')
    expect(query.get('min_coverage')).toBe('0')
    expect(query.get('with_metadata')).toBe('true')
    // each quantity the charts give a unit for, in the unit the app settings choose (the app's defaults here), and every
    // other type the settings page lists, as the server's own targets are merged into the request's
    expect(JSON.parse(query.get('unit_targets')!)).toMatchObject({
      angle: 'degree',
      fraction: 'percent',
      precipitation: 'millimeter',
      pressure: 'hectopascal',
      speed: 'meter_per_second',
      temperature: 'degree_celsius',
    })
  })
})

// The widget follows the app settings' units (GH-3980), as the forecast page does: it has no unit parameter of its own
describe('widget Page units', () => {
  const row = (parameter: string, value: number) => ({ station_id: '70001', resolution: 'hourly', dataset: 'large', parameter, timestamp: '2026-10-01T00:00:00+00:00', value, quality_flags: null })
  const answer = (query: URLSearchParams) => {
    const fahrenheit = JSON.parse(query.get('unit_targets')!).temperature === 'degree_fahrenheit'
    return {
      values: [row('temperature_air_2m', fahrenheit ? 50 : 10)],
      metadata: { parameters: [{ name: 'temperature_air_2m', unit_type: 'temperature', unit: fahrenheit ? 'degree_fahrenheit' : 'degree_celsius', unit_symbol: fahrenheit ? '°F' : '°C' }] },
    }
  }
  const valuesRequests = () => vi.mocked(globalThis.fetch).mock.calls.map(([input]) => new URL(String(input), 'http://localhost')).filter(url => url.pathname === '/api/values' && url.searchParams.get('stations') === '70001')
  let wrapper: Awaited<ReturnType<typeof mountSuspended>> | undefined
  let gate: Promise<void> | null = null

  beforeEach(() => {
    onTestFinished(registerEndpoint('/api/stations', () => ({ stations: [{ station_id: '70001', name: 'Test Island', latitude: 70.9, longitude: -8.7 }] })))
    globalThis.fetch = vi.fn(async (input) => {
      const url = new URL(String(input), 'http://localhost')
      await gate
      return new Response(JSON.stringify(answer(url.searchParams)), { status: 200 })
    })
  })
  afterEach(() => {
    wrapper?.unmount()
    wrapper = undefined
    gate = null
    useSettings().settings.value.units.temperature = 'degree_celsius'
  })

  const chartUnits = () => wrapper!.findComponent(Meteogram).props('units')

  it('asks in the unit the settings choose, and tells the chart the unit the answer reports', async () => {
    useSettings().settings.value.units.temperature = 'degree_fahrenheit'
    wrapper = await mountSuspended(WidgetPage, { route: '/widget?station=70001' })
    await vi.waitFor(() => expect(valuesRequests()).toHaveLength(1))
    expect(JSON.parse(valuesRequests()[0]!.searchParams.get('unit_targets')!).temperature).toBe('degree_fahrenheit')
    await vi.waitFor(() => expect(chartUnits()).toEqual({ temperature_air_2m: '°F' }))
  })

  // the widget's footer keeps its "Powered by wetterdienst", and the forecast carries DWD's credit line, compactly, with the note under it (GH-4255)
  it('credits DWD under the forecast, compactly, beside the Powered by Wetterdienst footer', async () => {
    registerEndpoint('/api/providers', () => providersAnswer())
    clearNuxtData('providers')
    wrapper = await mountSuspended(WidgetPage, { route: '/widget?station=70001', attachTo: document.body })
    await vi.waitFor(() => expect(wrapper!.findComponent(Meteogram).exists()).toBe(true))
    const credit = () => wrapper!.find('[data-testid="meteogram-provider-credit"]')
    await vi.waitFor(() => expect(credit().text()).toContain('Source: Deutscher Wetterdienst'))
    expect(credit().find('[data-testid="provider-credit-licence"]').attributes('href')).toBe('https://creativecommons.org/licenses/by/4.0/')
    expect(credit().find('[data-testid="provider-credit-line"]').classes()).toContain('text-xs')
    expect(credit().find('[data-testid="processing-note"]').classes()).toContain('text-[11px]')
    expect(wrapper.text()).toContain('Powered by Wetterdienst · DWD MOSMIX')
  })

  it('takes no unit from its address: a parameter of the address that names one is not read', async () => {
    wrapper = await mountSuspended(WidgetPage, { route: '/widget?station=70001&unit_targets=%7B%22temperature%22%3A%22degree_kelvin%22%7D&units=imperial' })
    await vi.waitFor(() => expect(valuesRequests()).toHaveLength(1))
    expect(JSON.parse(valuesRequests()[0]!.searchParams.get('unit_targets')!).temperature).toBe('degree_celsius')
  })

  it('fetches the forecast again, once, in the new unit where the settings change while it is shown', async () => {
    wrapper = await mountSuspended(WidgetPage, { route: '/widget?station=70001' })
    await vi.waitFor(() => expect(chartUnits()).toEqual({ temperature_air_2m: '°C' }))
    useSettings().settings.value.units.temperature = 'degree_fahrenheit'
    await vi.waitFor(() => expect(valuesRequests()).toHaveLength(2))
    await vi.waitFor(() => expect(chartUnits()).toEqual({ temperature_air_2m: '°F' }))
    await new Promise(resolve => setTimeout(resolve, 30))
    expect(valuesRequests()).toHaveLength(2)
  })

  it('shows the answer of the newest request where the settings change while one is under way, which is followed by one more', async () => {
    let release!: () => void
    gate = new Promise<void>((resolve) => {
      release = resolve
    })
    wrapper = await mountSuspended(WidgetPage, { route: '/widget?station=70001' })
    await vi.waitFor(() => expect(valuesRequests()).toHaveLength(1))
    useSettings().settings.value.units.temperature = 'degree_fahrenheit'
    await vi.waitFor(() => expect(valuesRequests()).toHaveLength(2))
    release()
    await vi.waitFor(() => expect(chartUnits()).toEqual({ temperature_air_2m: '°F' }))
    expect(valuesRequests()).toHaveLength(2)
    expect((wrapper.vm as any).values[0].value).toBe(50)
  })

  // the wait for a 429 that asks for a second (GH-4943): the request that was refused is asked once more only if its answer is still wanted
  it('does not ask once more for a request that a change of the units overtook while its 429 was waited for', async () => {
    let first = true
    globalThis.fetch = vi.fn(async (input) => {
      const url = new URL(String(input), 'http://localhost')
      if (first) {
        first = false
        return new Response(JSON.stringify({ detail: 'busy' }), { status: 429, headers: { 'retry-after': '1' } })
      }
      return new Response(JSON.stringify(answer(url.searchParams)), { status: 200 })
    })
    wrapper = await mountSuspended(WidgetPage, { route: '/widget?station=70001' })
    await vi.waitFor(() => expect(valuesRequests()).toHaveLength(1))
    useSettings().settings.value.units.temperature = 'degree_fahrenheit'
    await vi.waitFor(() => expect(chartUnits()).toEqual({ temperature_air_2m: '°F' }))
    // past the second the overtaken request was to be asked once more: it is not
    await new Promise(resolve => setTimeout(resolve, 1300))
    expect(valuesRequests()).toHaveLength(2)
    expect((wrapper.vm as any).error).toBeNull()
  })
})

describe('widget Page failures in the active language', () => {
  beforeEach(() => {
    globalThis.fetch = vi.fn()
    registerEndpoint('/api/stations', () => ({
      stations: [{ station_id: '00001', name: 'Test Station', latitude: 52.5, longitude: 13.4 }],
    }))
  })

  // the language switched to for the test, and back (GH-2971)
  async function inLanguage(language: string) {
    const harness = await mountSuspended(defineComponent({
      setup: () => ({ setLocale: useI18n().setLocale }),
      render: () => h('div'),
    }))
    await (harness.vm as any).setLocale(language)
    onTestFinished(async () => {
      await (harness.vm as any).setLocale('en')
      harness.unmount()
    })
  }

  it.each([
    ['en', 'Request failed'],
    ['de', 'Anfrage fehlgeschlagen'],
    ['fr', 'La requête a échoué'],
    ['pl', 'Żądanie nie powiodło się'],
  ])('says in %s that a request threw with no message', async (language, expected) => {
    await inLanguage(language)
    // a rejection that carries no message, as a request aborted by the browser can
    vi.mocked(globalThis.fetch).mockRejectedValue({})

    const wrapper = await mountSuspended(WidgetPage, { route: '/widget?station=00001' })
    onTestFinished(() => wrapper.unmount())
    await vi.waitFor(() => expect((wrapper.vm as any).error).toBe(expected))
  })

  it.each([
    ['en', 'Backend error 404: No forecast', 'Backend error 502 Bad Gateway'],
    ['de', 'Backend-Fehler 404: No forecast', 'Backend-Fehler 502 Bad Gateway'],
    ['fr', 'Erreur du backend 404\u00A0: No forecast', 'Erreur du backend 502 Bad Gateway'],
    ['pl', 'Błąd backendu 404: No forecast', 'Błąd backendu 502 Bad Gateway'],
  ])('names the backend\'s error in %s', async (language, withDetail, withStatus) => {
    await inLanguage(language)
    vi.mocked(globalThis.fetch).mockImplementationOnce(async () =>
      new Response(JSON.stringify({ detail: 'No forecast' }), { status: 404, statusText: 'Not Found' }),
    )
    const wrapper = await mountSuspended(WidgetPage, { route: '/widget?station=00001' })
    onTestFinished(() => wrapper.unmount())
    await vi.waitFor(() => expect((wrapper.vm as any).error).toBe(withDetail))

    // a 502 is asked for once more (GH-4943), so both requests are answered with it
    vi.mocked(globalThis.fetch).mockImplementation(async () =>
      new Response('<html>proxy page</html>', { status: 502, statusText: 'Bad Gateway' }),
    )
    const refused = await mountSuspended(WidgetPage, { route: '/widget?station=00001' })
    onTestFinished(() => refused.unmount())
    await vi.waitFor(() => expect((refused.vm as any).error).toBe(withStatus))
  })
})

// the failure on show is written again in the language switched to, not kept in the one it was made in (GH-3052)
describe('widget Page failure after a language switch', () => {
  const messages = (code: string) => messagesOf(code, 'common')
  const station = { station_id: '00001', name: 'Test Station', latitude: 52.5, longitude: 13.4 }

  let harness: Awaited<ReturnType<typeof mountSuspended>> | undefined
  const setLocale = (code: string) => (harness!.vm as any).setLocale(code)

  beforeEach(async () => {
    globalThis.fetch = vi.fn()
    registerEndpoint('/api/stations', () => ({ stations: [station] }))
    harness = await mountSuspended(defineComponent({
      setup: () => ({ setLocale: useI18n().setLocale }),
      render: () => h('div'),
    }))
    await setLocale('en')
  })

  afterEach(async () => {
    await setLocale('en')
    harness?.unmount()
    harness = undefined
  })

  // the page shows the failure in English, the language is switched, and the same failure is shown again
  async function failedThenSwitched(code: string, answer: () => Promise<Response>) {
    vi.mocked(globalThis.fetch).mockImplementation(answer)
    const wrapper = await mountSuspended(WidgetPage, { route: '/widget?station=00001' })
    onTestFinished(() => wrapper.unmount())
    const vm = wrapper.vm as any
    await vi.waitFor(() => expect(vm.error).not.toBeNull())
    const before = vm.error
    await setLocale(code)
    await vi.waitFor(() => expect(wrapper.text()).toContain(vm.error))
    return { before, after: vm.error as string, requests: vi.mocked(globalThis.fetch).mock.calls.length }
  }

  it.each(OTHER_LANGUAGES)('writes the failure of a request with no message in %s', async (code) => {
    const { before, after, requests } = await failedThenSwitched(code, async () => Promise.reject(Object.assign(new Error('aborted'), { message: '' })))
    expect(before).toBe(messages('en').requestFailed)
    expect(after).toBe(messages(code).requestFailed)
    expect(after).not.toBe(before)
    // the message was translated, not asked for again
    expect(requests).toBe(1)
  })

  it.each(OTHER_LANGUAGES)('writes the backend\'s error with its reason in %s', async (code) => {
    const { before, after } = await failedThenSwitched(code, async () =>
      new Response(JSON.stringify({ detail: 'No forecast' }), { status: 404, statusText: 'Not Found' }))
    expect(before).toBe('Backend error 404: No forecast')
    expect(after).toBe(fill(messages(code).backendErrorDetail!, { status: '404', detail: 'No forecast' }))
    expect(after).not.toBe(before)
  })

  it.each(OTHER_LANGUAGES)('writes the backend\'s error with its status in %s, the status text as the server wrote it', async (code) => {
    const { before, after } = await failedThenSwitched(code, async () =>
      new Response('<html>proxy page</html>', { status: 502, statusText: 'Bad Gateway' }))
    expect(before).toBe('Backend error 502 Bad Gateway')
    expect(after).toBe(`${fill(messages(code).backendError!, { status: '502' })} Bad Gateway`)
    expect(after).not.toBe(before)
  })

  it.each(OTHER_LANGUAGES)('writes the failure of a station lookup that found no station in %s', async (code) => {
    registerEndpoint('/api/stations', () => ({ stations: [] }))
    const { before, after } = await failedThenSwitched(code, async () => new Response('{}'))
    expect(before).toBe('Station not found')
    expect(after).toBe(messagesOf(code, 'widget').stationNotFound)
    expect(after).not.toBe(before)
  })

  it('writes a request that nothing answered in the app\'s words, not the browser\'s, and in the language of the moment (GH-4981)', async () => {
    const { before, after } = await failedThenSwitched('de', async () => Promise.reject(new TypeError('Failed to fetch')))
    expect(before).toBe('Request failed')
    expect(after).toBe(messages('de').requestFailed)
    expect(after).not.toBe('Failed to fetch')
  })
})

// A failure of the widget has a Retry (GH-4964) that repeats what failed: the lookup of the station, or its forecast for the station that was found. "Station not found"
// is no failure to try again and has none. The widget is small and embedded, so the notice is the text and the button under it, wrapped.
describe('widget Page Retry', () => {
  const STATION = { station_id: '01001', name: 'Jan Mayen', latitude: 70.9, longitude: -8.7 }
  const retry = (wrapper: { find: (selector: string) => { exists: () => boolean, trigger: (event: string) => Promise<unknown>, element: Element } }) => wrapper.find('[data-testid="widget-retry"]')

  /** What the stations endpoint does: refuses (a 503 that asks for 30 s, which is not waited out) while `down`; the lookups it was asked are counted; a gate may hold an answer */
  const stations = { down: true, asked: 0, gate: null as Promise<void> | null, empty: false }
  beforeEach(() => {
    Object.assign(stations, { down: true, asked: 0, gate: null, empty: false })
    onTestFinished(registerEndpoint('/api/stations', async (event) => {
      stations.asked++
      if (stations.gate)
        await stations.gate
      if (stations.down) {
        setResponseHeader(event, 'retry-after', 30)
        setResponseStatus(event, 503)
        return { detail: 'The server is busy.' }
      }
      return { stations: stations.empty ? [] : [STATION] }
    }))
  })

  it('has one for a lookup of the station that failed, and asks the lookup again, then the forecast', async () => {
    let forecasts = 0
    globalThis.fetch = vi.fn().mockImplementation(async () => {
      forecasts++
      return new Response(JSON.stringify({ values: [] }), { status: 200 })
    })
    const wrapper = await mountSuspended(WidgetPage, { route: '/widget?station=01001', attachTo: document.body })
    onTestFinished(() => wrapper.unmount())
    await vi.waitFor(() => expect(wrapper.find('[data-testid="widget-failure"]').text()).toContain('Backend error 503: The server is busy.'))
    expect(retry(wrapper).exists()).toBe(true)
    expect(forecasts).toBe(0)
    const before = stations.asked
    stations.down = false
    ;(retry(wrapper).element as HTMLElement).focus()
    await retry(wrapper).trigger('click')
    await vi.waitFor(() => expect(forecasts).toBe(1))
    expect(stations.asked).toBe(before + 1)
    expect((wrapper.vm as any).station.station_id).toBe('01001')
    await vi.waitFor(() => expect(wrapper.find('[data-testid="widget-failure"]').exists()).toBe(false))
    // the button went with its notice: the focus is on the widget's content, not on the body
    expect(document.activeElement).toBe(wrapper.find('main').element)
  })

  it('has one for a forecast that failed, and asks the forecast again for the station that was found, not the station', async () => {
    stations.down = false
    let up = false
    globalThis.fetch = vi.fn().mockImplementation(async () => up
      ? new Response(JSON.stringify({ values: [] }), { status: 200 })
      : new Response(JSON.stringify({ detail: 'The weather service took too long.' }), { status: 504 }))
    const wrapper = await mountSuspended(WidgetPage, { route: '/widget?station=01001', attachTo: document.body })
    onTestFinished(() => wrapper.unmount())
    await vi.waitFor(() => expect(wrapper.find('[data-testid="widget-failure"]').text()).toContain('Backend error 504: The weather service took too long.'))
    const lookups = stations.asked
    const forecasts = vi.mocked(globalThis.fetch).mock.calls.length
    up = true
    await retry(wrapper).trigger('click')
    await vi.waitFor(() => expect(vi.mocked(globalThis.fetch).mock.calls.length).toBe(forecasts + 1))
    await vi.waitFor(() => expect(wrapper.find('[data-testid="widget-failure"]').exists()).toBe(false))
    expect(stations.asked).toBe(lookups)
  })

  it('asks again, once, when the connection returns (GH-4866), as the Retry would, and not when nothing failed', async () => {
    let forecasts = 0
    globalThis.fetch = vi.fn().mockImplementation(async () => {
      forecasts++
      return new Response(JSON.stringify({ values: [] }), { status: 200 })
    })
    const wrapper = await mountSuspended(WidgetPage, { route: '/widget?station=01001', attachTo: document.body })
    onTestFinished(() => wrapper.unmount())
    await vi.waitFor(() => expect(retry(wrapper).exists()).toBe(true))
    const before = stations.asked
    stations.down = false
    window.dispatchEvent(new Event('online'))
    window.dispatchEvent(new Event('online'))
    await vi.waitFor(() => expect(forecasts).toBe(1))
    await vi.waitFor(() => expect(wrapper.find('[data-testid="widget-failure"]').exists()).toBe(false))
    expect(stations.asked).toBe(before + 1)
    window.dispatchEvent(new Event('online'))
    await new Promise(resolve => setTimeout(resolve, 50))
    expect(stations.asked).toBe(before + 1)
    expect(forecasts).toBe(1)
  })

  it('gives the focus to the Retry of the notice that comes back after a Retry that fails too', async () => {
    const wrapper = await mountSuspended(WidgetPage, { route: '/widget?station=01001', attachTo: document.body })
    onTestFinished(() => wrapper.unmount())
    await vi.waitFor(() => expect(retry(wrapper).exists()).toBe(true))
    ;(retry(wrapper).element as HTMLElement).focus()
    const before = stations.asked
    await retry(wrapper).trigger('click')
    await vi.waitFor(() => expect(stations.asked).toBeGreaterThan(before))
    await vi.waitFor(() => expect(retry(wrapper).exists()).toBe(true))
    await vi.waitFor(() => expect(document.activeElement).toBe(retry(wrapper).element))
  })

  it('keeps the notice, and a Retry, after one that fails too', async () => {
    const wrapper = await mountSuspended(WidgetPage, { route: '/widget?station=01001', attachTo: document.body })
    onTestFinished(() => wrapper.unmount())
    await vi.waitFor(() => expect(retry(wrapper).exists()).toBe(true))
    const before = stations.asked
    await retry(wrapper).trigger('click')
    await vi.waitFor(() => expect(stations.asked).toBeGreaterThan(before))
    await vi.waitFor(() => expect(retry(wrapper).exists()).toBe(true))
    expect(wrapper.find('[data-testid="widget-failure"]').text()).toContain('Backend error 503')
  })

  it('asks once for presses made while the first is under way', async () => {
    globalThis.fetch = vi.fn().mockImplementation(async () => new Response(JSON.stringify({ values: [] }), { status: 200 }))
    const wrapper = await mountSuspended(WidgetPage, { route: '/widget?station=01001', attachTo: document.body })
    onTestFinished(() => wrapper.unmount())
    await vi.waitFor(() => expect(retry(wrapper).exists()).toBe(true))
    const before = stations.asked
    stations.down = false
    let open!: () => void
    stations.gate = new Promise<void>((resolve) => {
      open = resolve
    })
    const vm = wrapper.vm as any
    // pressed three times in one go: the button is replaced by the loading line only when the page has rendered
    void vm.retryFailed()
    void vm.retryFailed()
    void vm.retryFailed()
    await vi.waitFor(() => expect(stations.asked).toBe(before + 1))
    open()
    await vi.waitFor(() => expect(vm.station?.station_id).toBe('01001'))
    expect(stations.asked).toBe(before + 1)
  })

  it('shows the loading line, not "no data", while the forecast of a station that a Retry found is on its way', async () => {
    let open!: () => void
    const held = new Promise<void>((resolve) => {
      open = resolve
    })
    globalThis.fetch = vi.fn().mockImplementation(async () => {
      await held
      return new Response(JSON.stringify({ values: [] }), { status: 200 })
    })
    const wrapper = await mountSuspended(WidgetPage, { route: '/widget?station=01001', attachTo: document.body })
    onTestFinished(() => wrapper.unmount())
    await vi.waitFor(() => expect(retry(wrapper).exists()).toBe(true))
    stations.down = false
    await retry(wrapper).trigger('click')
    await vi.waitFor(() => expect(globalThis.fetch).toHaveBeenCalledTimes(1))
    await wrapper.vm.$nextTick()
    // the values are on their way: the page says it loads, and does not say there is nothing
    expect((wrapper.vm as any).pending).toBe(true)
    expect(wrapper.text()).toContain('Loading forecas')
    expect(wrapper.text()).not.toContain('No data available')
    open()
    await vi.waitFor(() => expect((wrapper.vm as any).pending).toBe(false))
  })

  it('has none for a station that is not there: that is no failure to try again', async () => {
    stations.down = false
    stations.empty = true
    globalThis.fetch = vi.fn()
    const wrapper = await mountSuspended(WidgetPage, { route: '/widget?station=99999' })
    onTestFinished(() => wrapper.unmount())
    await vi.waitFor(() => expect(wrapper.find('[data-testid="widget-failure"]').text()).toBe('Station not found'))
    expect(retry(wrapper).exists()).toBe(false)
  })
})

// The lookup of the station is given up after the catalogue's limit (GH-5199): one that neither answers nor fails held the loading line until a reload
describe('widget Page, a station lookup that nothing answers', () => {
  afterEach(() => {
    vi.useRealTimers()
  })

  it('is told as a failed request with a Retry, which asks again', async () => {
    let held: Promise<void> | null = new Promise(() => {})
    let asked = 0
    onTestFinished(registerEndpoint('/api/stations', async () => {
      asked++
      await held
      return { stations: [] }
    }))
    vi.useFakeTimers({ shouldAdvanceTime: true, toFake: ['setTimeout', 'clearTimeout'] })
    const wrapper = await mountSuspended(WidgetPage, { route: '/widget?station=00001' })
    onTestFinished(() => wrapper.unmount())
    await vi.waitFor(() => expect(asked).toBe(1))
    await vi.advanceTimersByTimeAsync(CATALOGUE_TIMEOUT_MS + 1000)
    await vi.waitFor(() => expect(wrapper.find('[data-testid="widget-failure"] [role="alert"]').text()).toBe('Request failed'))
    held = null
    await wrapper.find('[data-testid="widget-retry"]').trigger('click')
    await vi.waitFor(() => expect(asked).toBe(2))
    await vi.waitFor(() => expect(wrapper.text()).toContain('Station not found'))
  })
})

// The loading line is there from the first moment, and the values are given up as the station's lookup is (GH-5230)
describe('widget Page, waiting', () => {
  afterEach(() => {
    vi.useRealTimers()
  })

  it('shows the loading line while the station is looked up', async () => {
    let answer!: () => void
    const held = new Promise<void>((resolve) => {
      answer = resolve
    })
    onTestFinished(registerEndpoint('/api/stations', async () => {
      await held
      return { stations: [] }
    }))
    const wrapper = await mountSuspended(WidgetPage, { route: '/widget?station=00001' })
    onTestFinished(() => wrapper.unmount())
    expect(wrapper.find('main').text()).toMatch(/^Loading forecast\s?…$/)
    answer()
    await vi.waitFor(() => expect(wrapper.find('main').text()).toContain('Station not found'))
    expect(wrapper.find('main').text()).not.toContain('Loading forecast')
  })

  it('shows none without a station', async () => {
    const wrapper = await mountSuspended(WidgetPage, { route: '/widget' })
    onTestFinished(() => wrapper.unmount())
    expect((wrapper.vm as any).pending).toBe(false)
  })

  it('tells values that nothing answers as a failed request with a Retry, which asks again', async () => {
    onTestFinished(registerEndpoint('/api/stations', () => ({
      stations: [{ station_id: '01001', name: 'Jan Mayen', latitude: 70.9, longitude: -8.7 }],
    })))
    const signals: AbortSignal[] = []
    // a fetch that does not heed its signal: the wait ends all the same
    globalThis.fetch = vi.fn().mockImplementation((_input, init) => {
      signals.push(init.signal)
      return signals.length === 1 ? new Promise(() => {}) : Promise.resolve(new Response(JSON.stringify({ values: [] }), { status: 200 }))
    })
    vi.useFakeTimers({ shouldAdvanceTime: true, toFake: ['setTimeout', 'clearTimeout'] })
    const wrapper = await mountSuspended(WidgetPage, { route: '/widget?station=01001' })
    onTestFinished(() => wrapper.unmount())
    await vi.waitFor(() => expect(signals).toHaveLength(1))
    expect(wrapper.find('main').text()).toMatch(/^Loading forecast\s?…$/)
    await vi.advanceTimersByTimeAsync(CATALOGUE_TIMEOUT_MS + 1000)
    await vi.waitFor(() => expect(wrapper.find('[data-testid="widget-failure"] [role="alert"]').text()).toBe('Request failed'))
    expect(signals[0]!.aborted).toBe(true)
    await wrapper.find('[data-testid="widget-retry"]').trigger('click')
    await vi.waitFor(() => expect(signals).toHaveLength(2))
    await vi.waitFor(() => expect(wrapper.find('[data-testid="widget-failure"]').exists()).toBe(false))
  })
})
