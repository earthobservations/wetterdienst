import type { VueWrapper } from '@vue/test-utils'
import { mountSuspended, registerEndpoint } from '@nuxt/test-utils/runtime'
import { flushPromises } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import MeteogramPage from '~/components/MeteogramTool.vue'
import { forgetSnowStations } from '~/utils/snow-stations'
import { FORECAST_UNITS, forecastValues, SNOW_UNITS, snowForecastValues } from '../../helpers/meteogram-forecast'

// The requests of the Forecast that a quick change of the station overtakes (GH-4943): the forecast's `values` and the snow's are given up
// with an abort, so that they do not keep their place under the server's cap on a client's requests in flight (the backend finishes
// a request whose client has gone, GH-4936); the abort is no error, and an older answer never replaces a newer one; a 429, 502 or 503 is asked for once more, as the requests
// of `$fetch` are (GH-4960: not a 504, nor a 429 or 503 that asks for more than 10 s), and the wait for a 429 or 503 that asks for a few seconds
// ends with the pick that made it useless.

const echarts = vi.hoisted(() => ({ ssr: null as any }))
vi.mock('~/utils/echarts-loader', async () => {
  const { createSsrEcharts } = await import('../../helpers/ssr-echarts')
  echarts.ssr = createSsrEcharts()
  return { loadEcharts: () => echarts.ssr }
})

const HOERMOOS = { station_id: 'Z901', name: 'HOERMOOS', latitude: 47.5, longitude: 12.0, elevation: 1060 }
const ZUGSPITZPLATT = { station_id: 'Z914', name: 'ZUGSPITZPLATT', latitude: 47.4, longitude: 11.0, elevation: 2420 }

const json = (body: unknown, status = 200, headers: Record<string, string> = {}) => new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json', ...headers } })
const metadata = (units: Record<string, string>) => ({ metadata: { parameters: Object.entries(units).map(([name, unit_symbol]) => ({ name, unit: 'unit', unit_symbol })) } })
const forecastAnswer = () => json({ values: forecastValues({ hours: 23 }).map(value => ({ ...value, dataset: 'large' })), ...metadata(FORECAST_UNITS) })
const snowAnswer = () => json({ values: snowForecastValues({ hours: 23, offGrid: true }), ...metadata(SNOW_UNITS) })

/** One request of `/api/values` that is held until the test answers it, and rejects as `fetch` does when its signal aborts */
interface Held {
  kind: 'snow' | 'forecast'
  station: string
  signal: AbortSignal | undefined
  answer: (response: Response) => void
}
/** Whether the held requests reject when their signal aborts, as `fetch` does; off for the test of an answer that no abort reaches */
let rejectsOnAbort = true

describe('the forecast page\'s requests of values that a quick change overtakes', () => {
  let wrapper: VueWrapper | undefined
  const endpoints: Array<() => void> = []
  let held: Held[]
  /** What answers a request at once instead of holding it, by call: for the tests of the one more try */
  let immediate: ((request: { kind: 'snow' | 'forecast', station: string, call: number }) => Response | undefined) | undefined
  const calls = new Map<string, number>()

  const until = <T>(check: () => T) => vi.waitFor(check, { timeout: 10_000 })
  const heldFor = (kind: Held['kind'], station: string) => held.filter(request => request.kind === kind && request.station === station)
  const failureShown = () => (wrapper!.vm as any).failure ?? null

  beforeEach(() => {
    forgetSnowStations()
    held = []
    calls.clear()
    immediate = undefined
    rejectsOnAbort = true
    endpoints.push(registerEndpoint('/api/stations', () => ({ stations: [HOERMOOS, ZUGSPITZPLATT] })))
    globalThis.fetch = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const params = new URL(String(input), 'http://localhost').searchParams
      const kind = params.get('parameters')?.startsWith('hourly/snow/') ? 'snow' : 'forecast'
      const station = params.get('stations')!
      const key = `${kind}|${station}`
      const call = (calls.get(key) ?? 0) + 1
      calls.set(key, call)
      const direct = immediate?.({ kind, station, call })
      if (direct)
        return Promise.resolve(direct)
      return new Promise<Response>((resolve, reject) => {
        const signal = init?.signal ?? undefined
        held.push({ kind, station, signal, answer: resolve })
        signal?.addEventListener('abort', () => {
          if (rejectsOnAbort)
            reject(new DOMException('The operation was aborted.', 'AbortError'))
        }, { once: true })
      })
    }) as typeof fetch
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = undefined
    endpoints.splice(0).forEach(dispose => dispose())
    vi.restoreAllMocks()
    document.body.innerHTML = ''
  })

  async function pick(station: typeof HOERMOOS) {
    wrapper ??= await mountSuspended(MeteogramPage, { attachTo: document.body })
    ;(wrapper.vm as any).selectedStation = station
    await until(() => expect(heldFor('forecast', station.station_id).length + (calls.get(`forecast|${station.station_id}`) ?? 0)).toBeGreaterThan(0))
  }

  it('gives up the forecast and the snow of the station before when another is picked, and no request of the new one', async () => {
    await pick(HOERMOOS)
    await until(() => expect(heldFor('snow', 'Z901')).toHaveLength(1))
    await pick(ZUGSPITZPLATT)
    await until(() => expect(heldFor('snow', 'Z914')).toHaveLength(1))
    expect(heldFor('forecast', 'Z901')[0]!.signal!.aborted).toBe(true)
    expect(heldFor('snow', 'Z901')[0]!.signal!.aborted).toBe(true)
    expect(heldFor('forecast', 'Z914')[0]!.signal!.aborted).toBe(false)
    expect(heldFor('snow', 'Z914')[0]!.signal!.aborted).toBe(false)
  })

  it('shows the abort as no failure, and the answer of the station now shown with its snow', async () => {
    await pick(HOERMOOS)
    await until(() => expect(heldFor('snow', 'Z901')).toHaveLength(1))
    await pick(ZUGSPITZPLATT)
    await until(() => expect(heldFor('snow', 'Z914')).toHaveLength(1))
    // the aborted requests have rejected by now: nothing of it is on the page
    await flushPromises()
    expect(failureShown()).toBeNull()
    expect(wrapper!.find('[role="alert"]').exists()).toBe(false)
    expect((wrapper!.vm as any).pending).toBe(true)
    heldFor('forecast', 'Z914')[0]!.answer(forecastAnswer())
    heldFor('snow', 'Z914')[0]!.answer(snowAnswer())
    await until(() => expect(wrapper!.find('button[data-panel="snow"]').exists()).toBe(true))
    expect((wrapper!.vm as any).pending).toBe(false)
    expect(failureShown()).toBeNull()
  })

  it('does not let the answer of the station before replace the newer one, which a fetch that no abort reaches may still deliver', async () => {
    rejectsOnAbort = false
    await pick(HOERMOOS)
    await pick(ZUGSPITZPLATT)
    heldFor('forecast', 'Z914')[0]!.answer(forecastAnswer())
    await until(() => expect((wrapper!.vm as any).pending).toBe(false))
    const shown = (wrapper!.vm as any).values
    expect(shown.length).toBeGreaterThan(0)
    // the answer of the first one, come late (a response that was already on its way when the abort came): no effect
    heldFor('forecast', 'Z901')[0]!.answer(json({ values: forecastValues({ hours: 5 }).map(value => ({ ...value, dataset: 'large' })), ...metadata(FORECAST_UNITS) }))
    await flushPromises()
    expect((wrapper!.vm as any).values).toBe(shown)
    expect(failureShown()).toBeNull()
  })

  it('gives the requests up where the station is cleared, and where the page is left', async () => {
    await pick(HOERMOOS)
    await until(() => expect(heldFor('snow', 'Z901')).toHaveLength(1))
    ;(wrapper!.vm as any).selectedStation = null
    await until(() => expect(heldFor('forecast', 'Z901')[0]!.signal!.aborted).toBe(true))
    expect(heldFor('snow', 'Z901')[0]!.signal!.aborted).toBe(true)
    expect(failureShown()).toBeNull()
    expect((wrapper!.vm as any).pending).toBe(false)

    await pick(ZUGSPITZPLATT)
    await until(() => expect(heldFor('snow', 'Z914')).toHaveLength(1))
    const page = wrapper!.vm as any
    wrapper!.unmount()
    wrapper = undefined
    expect(heldFor('forecast', 'Z914')[0]!.signal!.aborted).toBe(true)
    expect(heldFor('snow', 'Z914')[0]!.signal!.aborted).toBe(true)
    // the abort that leaving the page makes is no failure either: the ticket is still the page's, so the abort itself says it
    await flushPromises()
    expect(page.failure).toBeNull()
  })

  it('gives up the requests of the run before where another run is chosen', async () => {
    await pick(HOERMOOS)
    await until(() => expect(heldFor('snow', 'Z901')).toHaveLength(1))
    ;(wrapper!.vm as any).selectedIssue = '2026-10-01T09:00:00'
    await until(() => expect(heldFor('forecast', 'Z901')).toHaveLength(2))
    expect(heldFor('forecast', 'Z901')[0]!.signal!.aborted).toBe(true)
    expect(heldFor('snow', 'Z901')[0]!.signal!.aborted).toBe(true)
    expect(heldFor('forecast', 'Z901')[1]!.signal!.aborted).toBe(false)
  })

  it('asks once more for a forecast that is refused with a 429 at once, and shows it', async () => {
    immediate = ({ kind, call }) => kind === 'forecast' ? (call === 1 ? json({ detail: 'busy' }, 429) : forecastAnswer()) : undefined
    await pick(HOERMOOS)
    await until(() => expect(calls.get('forecast|Z901')).toBe(2))
    await until(() => expect((wrapper!.vm as any).values.length).toBeGreaterThan(0))
    expect(failureShown()).toBeNull()
  })

  it('says it failed where the second request is refused too, after two requests and no more', async () => {
    immediate = ({ kind }) => kind === 'forecast' ? json({ detail: 'busy' }, 429) : undefined
    await pick(HOERMOOS)
    await until(() => expect(failureShown()).not.toBeNull())
    expect(calls.get('forecast|Z901')).toBe(2)
  })

  it('asks once more for the snow that is refused with a 503, and shows the panel', async () => {
    immediate = ({ kind, call }) => kind === 'snow' ? (call === 1 ? json({ detail: 'busy' }, 503) : snowAnswer()) : forecastAnswer()
    await pick(HOERMOOS)
    await until(() => expect(wrapper!.find('button[data-panel="snow"]').exists()).toBe(true))
    expect(calls.get('snow|Z901')).toBe(2)
  })

  // GH-4960: a 503 that asks for more than 10 seconds and a 504 are not asked again, the snow's as the forecast's
  it('does not ask again for a snow that is refused with a 503 that asks for 30 seconds, and says nothing of it', async () => {
    immediate = ({ kind }) => kind === 'snow' ? json({ detail: 'busy' }, 503, { 'retry-after': '30' }) : forecastAnswer()
    await pick(HOERMOOS)
    await until(() => expect(calls.get('snow|Z901')).toBe(1))
    await new Promise(resolve => setTimeout(resolve, 50))
    expect(calls.get('snow|Z901')).toBe(1)
    expect(wrapper!.find('button[data-panel="snow"]').exists()).toBe(false)
    expect(failureShown()).toBeNull()
  })

  it.each([
    [503, '30', 'The backend is busy.'],
    [504, undefined, 'The data source did not answer in time.'],
  ])('tells the forecast that is refused with a %i (Retry-After %j) at once, and asks no more', async (status, retryAfter, detail) => {
    immediate = ({ kind }) => kind === 'forecast' ? json({ detail }, status, retryAfter ? { 'retry-after': retryAfter } : {}) : snowAnswer()
    await pick(HOERMOOS)
    await until(() => expect(failureShown()).toEqual({ kind: 'backendDetail', status, detail }))
    await new Promise(resolve => setTimeout(resolve, 50))
    expect(calls.get('forecast|Z901')).toBe(1)
  })

  it('waits the second a 429 asks for, and does not ask again for a station that was left meanwhile', async () => {
    immediate = ({ kind, station, call }) => station === 'Z901' && kind === 'forecast' && call === 1 ? json({ detail: 'busy' }, 429, { 'retry-after': '1' }) : undefined
    await pick(HOERMOOS)
    await until(() => expect(calls.get('forecast|Z901')).toBe(1))
    await pick(ZUGSPITZPLATT)
    // past the second: the first station's wait is over, and no request is made for it
    await new Promise(resolve => setTimeout(resolve, 1300))
    expect(calls.get('forecast|Z901')).toBe(1)
    expect(failureShown()).toBeNull()
    expect(heldFor('forecast', 'Z914')[0]!.signal!.aborted).toBe(false)
  })

  it.each([429, 503])('waits the second a %i asks for before the one more request, for the station that is still shown', async (status) => {
    let answeredAt = 0
    immediate = ({ kind, call }) => {
      if (kind !== 'forecast')
        return undefined
      if (call === 1) {
        answeredAt = Date.now()
        return json({ detail: 'busy' }, status, { 'retry-after': '1' })
      }
      expect(Date.now() - answeredAt).toBeGreaterThanOrEqual(900)
      return forecastAnswer()
    }
    await pick(HOERMOOS)
    await until(() => expect(calls.get('forecast|Z901')).toBe(2))
    await until(() => expect((wrapper!.vm as any).values.length).toBeGreaterThan(0))
  })
})
