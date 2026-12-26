import type { VueWrapper } from '@vue/test-utils'
import { mountSuspended, registerEndpoint } from '@nuxt/test-utils/runtime'
import { flushPromises } from '@vue/test-utils'
import { getQuery, setHeader, setResponseStatus } from 'h3'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import MeteogramPage from '~/components/MeteogramTool.vue'
import { CATALOGUE_TIMEOUT_MS } from '~/utils/within-deadline'

// The Forecast when what a link names, or what it shows, could not be read (GH-4964). The station of a link that no answer came to (a 503, a 504) is told as that,
// "The station in the link could not be looked up just now.", with the address as it is, no other station in its place and a Retry that asks again and then loads
// the forecast; a station that is not there (an empty list) keeps its way. The forecast's values that failed have a Retry too. The backend answers as each test
// scripts it, and a request that the order of answers depends on waits at a gate.

const STATIONS: Record<string, { station_id: string, name: string, latitude: number, longitude: number, elevation: number }> = {
  M0814: { station_id: 'M0814', name: 'BAD TOELZ', latitude: 47.77, longitude: 11.55, elevation: 668 },
  M0818: { station_id: 'M0818', name: 'TEGERNSEE', latitude: 47.71, longitude: 11.76, elevation: 735 },
}
const LINK = 'lat=47.7610&lon=11.5596&placeName=Bad%20T%C3%B6lz&placeRegion=Bayern%2C%20Germany'
const OUTAGE = 'The station in the link could not be looked up just now.'
/** The request for the forecast itself: the snow and the UV index are requests of their own, which the page does not wait for */
const isForecast = (url: string) => url.includes('network=mosmix&parameters=hourly%2Flarge')

describe('the forecast page, a link\'s station that could not be looked up', () => {
  let wrapper: VueWrapper | undefined
  const endpoints: Array<() => void> = []
  /** Each request of the station by id: `up` where it is answered, and the gate that holds it */
  const lookup = { up: false, asked: 0, gate: null as Promise<void> | null, empty: false, nearDown: false }
  /** The requests of the values, which are made with `fetch` */
  let valuesAsked: string[] = []

  beforeEach(() => {
    Object.assign(lookup, { up: false, asked: 0, gate: null, empty: false, nearDown: false })
    valuesAsked = []
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
      if (isForecast(String(input)))
        valuesAsked.push(String(input))
      return new Response(JSON.stringify({ values: [] }), { status: 200, headers: { 'content-type': 'application/json' } })
    })
    endpoints.push(registerEndpoint('/api/stations', async (event) => {
      const query = getQuery(event)
      if (query.latitude) {
        if (lookup.nearDown) {
          setHeader(event, 'retry-after', 30)
          setResponseStatus(event, 503)
          return { detail: 'The server is busy.' }
        }
        return { stations: [STATIONS.M0814, STATIONS.M0818] }
      }
      // only the lookup of the link's station is the test's: the other lists (the snow's) are not
      if (!query.stations || query.network !== 'mosmix')
        return { stations: [] }
      lookup.asked++
      if (lookup.gate)
        await lookup.gate
      if (!lookup.up && !lookup.empty) {
        // a Retry-After of 30 s is not waited out: one request is one attempt
        setHeader(event, 'retry-after', 30)
        setResponseStatus(event, 503)
        return { type: 'urn:wetterdienst:problem:unavailable', title: 'Unavailable', status: 503, detail: 'The server is busy.' }
      }
      const station = lookup.empty ? undefined : STATIONS[String(query.stations)]
      return { stations: station ? [station] : [] }
    }))
    endpoints.push(registerEndpoint('/api/issues', () => ({ issues: [] })))
  })
  afterEach(() => {
    wrapper?.unmount()
    wrapper = undefined
    endpoints.splice(0).forEach(dispose => dispose())
    document.body.innerHTML = ''
  })

  const vm = () => wrapper!.vm as any
  const mount = async (route: string) => {
    wrapper = await mountSuspended(MeteogramPage, { route, attachTo: document.body })
    return wrapper
  }
  const notice = () => wrapper!.find('[data-testid="forecast-station-outage"]')
  const text = () => wrapper!.find('[data-testid="forecast-station-outage-text"]')
  const retry = () => wrapper!.find('[data-testid="forecast-station-retry"]')
  const gate = () => {
    let open!: () => void
    const closed = new Promise<void>((resolve) => {
      open = resolve
    })
    return { closed, open }
  }
  const settle = async () => {
    await flushPromises()
    await flushPromises()
  }

  it('says so, leaves the address as it is, shows no station and offers a Retry', async () => {
    await mount('/meteogram?station=M0818&issue=2026-10-03T06:00:00&horizon=3d')
    await vi.waitFor(() => expect(text().text()).toBe(OUTAGE))
    expect(retry().text()).toBe('Retry')
    await settle()
    expect(vm().selectedStation).toBeNull()
    // the link is as it came: the station, the run and the display are not written over
    expect(useRoute().query).toMatchObject({ station: 'M0818', issue: '2026-10-03T06:00:00', horizon: '3d' })
    expect(valuesAsked).toEqual([])
    // the page has not started fresh: no empty-state placeholder stands where the notice is
    expect(wrapper!.find('[data-testid="tool-placeholder"]').exists()).toBe(false)
  })

  it('does not fall back to the closest station of a place in the link, which would be another station in the place of the link\'s', async () => {
    await mount(`/meteogram?station=M0818&${LINK}`)
    await vi.waitFor(() => expect(text().text()).toBe(OUTAGE))
    await vi.waitFor(() => expect(vm().nearState).toBe('ready'))
    await settle()
    expect(vm().selectedStation).toBeNull()
    expect(vm().stationMissing).toBe('')
    expect(wrapper!.find('[data-testid="place-station-missing"]').exists()).toBe(false)
    expect(useRoute().query).toMatchObject({ station: 'M0818', lat: '47.7610', lon: '11.5596', placeName: 'Bad Tölz' })
    expect(valuesAsked).toEqual([])
  })

  it('falls back to the closest station once the connection returns, where the link\'s station was not found and the stations near the place could not be asked (GH-4866)', async () => {
    Object.assign(lookup, { empty: true, nearDown: true })
    await mount(`/meteogram?station=BAD&${LINK}`)
    await vi.waitFor(() => expect(vm().nearState).toBe('failed'))
    await settle()
    expect(vm().selectedStation).toBeNull()
    lookup.nearDown = false
    window.dispatchEvent(new Event('online'))
    await vi.waitFor(() => expect(vm().selectedStation?.station_id).toBe('M0814'))
    expect(vm().stationMissing).toBe('BAD')
  })

  it('keeps its ways for a station that is not there: the list is empty, no notice and no Retry', async () => {
    lookup.empty = true
    await mount('/meteogram?station=XXXX')
    await vi.waitFor(() => expect(lookup.asked).toBeGreaterThan(0))
    await settle()
    expect(notice().exists()).toBe(false)
    expect(vm().selectedStation).toBeNull()
    expect(vm().stationOutage).toBe(false)
  })

  it('looks the station up again on Retry, loads its forecast, and keeps the address as it was', async () => {
    await mount('/meteogram?station=M0818&issue=2026-10-03T06:00:00&horizon=3d')
    await vi.waitFor(() => expect(retry().exists()).toBe(true))
    const before = lookup.asked
    lookup.up = true
    ;(retry().element as HTMLElement).focus()
    await retry().trigger('click')
    await vi.waitFor(() => expect(vm().selectedStation?.station_id).toBe('M0818'))
    expect(lookup.asked).toBe(before + 1)
    expect(notice().exists()).toBe(false)
    // the forecast of that station, for the run of the link
    await vi.waitFor(() => expect(valuesAsked.length).toBeGreaterThan(0))
    expect(valuesAsked[0]).toContain('stations=M0818')
    expect(vm().selectedIssue).toBe('2026-10-03T06:00:00')
    await settle()
    expect(useRoute().query).toMatchObject({ station: 'M0818', issue: '2026-10-03T06:00:00', horizon: '3d' })
    // the button went with its notice: the focus is on the result, not on the body
    expect(document.activeElement).toBe(wrapper!.find({ ref: 'resultRegion' }).element)
  })

  it('looks the station up again, once, when the connection returns (GH-4866), as the Retry would', async () => {
    await mount('/meteogram?station=M0818')
    await vi.waitFor(() => expect(retry().exists()).toBe(true))
    const before = lookup.asked
    lookup.up = true
    window.dispatchEvent(new Event('online'))
    window.dispatchEvent(new Event('online'))
    await vi.waitFor(() => expect(vm().selectedStation?.station_id).toBe('M0818'))
    expect(lookup.asked).toBe(before + 1)
    expect(notice().exists()).toBe(false)
    // nothing failed any more: another `online` asks for nothing
    window.dispatchEvent(new Event('online'))
    await settle()
    expect(lookup.asked).toBe(before + 1)
  })

  it('keeps the notice and its button, with the text said again, after a Retry that fails too', async () => {
    await mount('/meteogram?station=M0818')
    await vi.waitFor(() => expect(retry().exists()).toBe(true))
    const first = text().element
    const button = retry().element as HTMLElement
    const before = lookup.asked
    button.focus()
    await retry().trigger('click')
    await vi.waitFor(() => expect(lookup.asked).toBeGreaterThan(before))
    await vi.waitFor(() => expect(text().element).not.toBe(first))
    expect(retry().element).toBe(button)
    expect(document.activeElement).toBe(button)
    expect(vm().selectedStation).toBeNull()
  })

  it('asks once for presses made while the first is under way', async () => {
    await mount('/meteogram?station=M0818')
    await vi.waitFor(() => expect(retry().exists()).toBe(true))
    const before = lookup.asked
    lookup.up = true
    const held = gate()
    lookup.gate = held.closed
    await retry().trigger('click')
    await vi.waitFor(() => expect(lookup.asked).toBe(before + 1))
    expect(retry().attributes('aria-busy')).toBe('true')
    await retry().trigger('click')
    await retry().trigger('click')
    await settle()
    expect(lookup.asked).toBe(before + 1)
    held.open()
    await vi.waitFor(() => expect(vm().selectedStation?.station_id).toBe('M0818'))
    expect(lookup.asked).toBe(before + 1)
  })

  it('is not told by the answer of a lookup that the reader has moved on from', async () => {
    const held = gate()
    lookup.gate = held.closed
    await mount('/meteogram?station=M0818')
    await vi.waitFor(() => expect(lookup.asked).toBe(1))
    // the reader picks a station while the link's is looked up
    vm().onPick([STATIONS.M0814])
    await vi.waitFor(() => expect(vm().selectedStation?.station_id).toBe('M0814'))
    held.open()
    await settle()
    expect(vm().stationOutage).toBe(false)
    expect(notice().exists()).toBe(false)
    expect(vm().selectedStation?.station_id).toBe('M0814')
  })

  it('takes the notice away at once when the reader picks a station while the Retry is under way, not when its request has answered', async () => {
    await mount('/meteogram?station=M0818')
    await vi.waitFor(() => expect(retry().exists()).toBe(true))
    const held = gate()
    lookup.gate = held.closed
    const before = lookup.asked
    await retry().trigger('click')
    await vi.waitFor(() => expect(lookup.asked).toBe(before + 1))
    expect(notice().exists()).toBe(true)
    vm().onPick([STATIONS.M0814])
    await vi.waitFor(() => expect(vm().selectedStation?.station_id).toBe('M0814'))
    expect(notice().exists()).toBe(false)
    held.open()
    await settle()
    expect(notice().exists()).toBe(false)
    expect(vm().selectedStation?.station_id).toBe('M0814')
  })

  it('takes the notice away when the header\'s search goes to another station while the Retry is under way', async () => {
    await mount('/meteogram?station=M0818')
    await vi.waitFor(() => expect(retry().exists()).toBe(true))
    const held = gate()
    lookup.gate = held.closed
    const before = lookup.asked
    await retry().trigger('click')
    await vi.waitFor(() => expect(lookup.asked).toBe(before + 1))
    expect(notice().exists()).toBe(true)
    lookup.up = true
    await navigateTo('/meteogram?station=M0814')
    await vi.waitFor(() => expect(lookup.asked).toBe(before + 2))
    expect(notice().exists()).toBe(false)
    held.open()
    await vi.waitFor(() => expect(vm().selectedStation?.station_id).toBe('M0814'))
    expect(notice().exists()).toBe(false)
  })

  it('shows the chart of the station that is shown again when the reader picks it, after the lookup of another failed', async () => {
    await mount('/meteogram?station=M0818')
    await vi.waitFor(() => expect(retry().exists()).toBe(true))
    // M0814 is the station shown: the header's search then goes to M0818, whose lookup fails
    lookup.up = true
    await navigateTo('/meteogram?station=M0814')
    await vi.waitFor(() => expect(vm().selectedStation?.station_id).toBe('M0814'))
    lookup.up = false
    await navigateTo('/meteogram?station=M0818')
    await vi.waitFor(() => expect(notice().exists()).toBe(true))
    expect(vm().selectedStation?.station_id).toBe('M0814')
    // the very object that is shown: no change of it for a watcher to see
    vm().onPick([vm().selectedStation])
    await vi.waitFor(() => expect(notice().exists()).toBe(false))
    await vi.waitFor(() => expect(useRoute().query.station).toBe('M0814'))
  })

  it('takes the notice away when the link no longer names a station (the tab bar\'s link), whose Retry would have nothing to ask for', async () => {
    await mount('/meteogram?station=M0818')
    await vi.waitFor(() => expect(retry().exists()).toBe(true))
    await navigateTo('/meteogram')
    await vi.waitFor(() => expect(notice().exists()).toBe(false))
  })

  it('takes the notice away when the reader picks a station', async () => {
    await mount('/meteogram?station=M0818')
    await vi.waitFor(() => expect(text().exists()).toBe(true))
    vm().onPick([STATIONS.M0814])
    await vi.waitFor(() => expect(notice().exists()).toBe(false))
    expect(vm().selectedStation?.station_id).toBe('M0814')
  })
})

describe('the forecast page, a forecast whose values could not be read', () => {
  let wrapper: VueWrapper | undefined
  const endpoints: Array<() => void> = []
  /** The requests for the forecast itself (the snow and the UV index are requests of their own, which the page does not wait for) */
  let asked: string[] = []
  let up = false

  beforeEach(() => {
    asked = []
    up = false
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
      if (isForecast(String(input)))
        asked.push(String(input))
      if (!up)
        return new Response(JSON.stringify({ detail: 'The weather service took too long.' }), { status: 504, headers: { 'content-type': 'application/json' } })
      return new Response(JSON.stringify({ values: [] }), { status: 200, headers: { 'content-type': 'application/json' } })
    })
    endpoints.push(registerEndpoint('/api/stations', () => ({ stations: [STATIONS.M0818] })))
    endpoints.push(registerEndpoint('/api/issues', () => ({ issues: [] })))
  })
  afterEach(() => {
    wrapper?.unmount()
    wrapper = undefined
    endpoints.splice(0).forEach(dispose => dispose())
    document.body.innerHTML = ''
  })

  const failed = () => wrapper!.find('[data-testid="forecast-values-failed"]')
  const retry = () => wrapper!.find('[data-testid="forecast-values-retry"]')

  it('keeps the text it has, the backend\'s own words, and has a Retry that asks for the values of the same station again', async () => {
    wrapper = await mountSuspended(MeteogramPage, { route: '/meteogram?station=M0818', attachTo: document.body })
    await vi.waitFor(() => expect(failed().text()).toContain('Backend error 504: The weather service took too long.'))
    expect(retry().text()).toBe('Retry')
    const before = asked.length
    up = true
    await retry().trigger('click')
    await vi.waitFor(() => expect(asked.length).toBe(before + 1))
    expect(asked.at(-1)).toContain('stations=M0818')
    await vi.waitFor(() => expect(failed().exists()).toBe(false))
    expect((wrapper.vm as any).selectedStation.station_id).toBe('M0818')
  })

  it('asks for the values again, once, when the connection returns (GH-4866), and not when nothing failed', async () => {
    wrapper = await mountSuspended(MeteogramPage, { route: '/meteogram?station=M0818', attachTo: document.body })
    await vi.waitFor(() => expect(retry().exists()).toBe(true))
    const before = asked.length
    up = true
    window.dispatchEvent(new Event('online'))
    window.dispatchEvent(new Event('online'))
    await vi.waitFor(() => expect(failed().exists()).toBe(false))
    expect(asked.length).toBe(before + 1)
    window.dispatchEvent(new Event('online'))
    await new Promise(resolve => setTimeout(resolve, 50))
    expect(asked.length).toBe(before + 1)
  })

  it('says that the request failed, in the app\'s words, where nothing answered (GH-4981), and not the browser\'s', async () => {
    globalThis.fetch = vi.fn(async () => {
      throw new TypeError('Failed to fetch')
    })
    wrapper = await mountSuspended(MeteogramPage, { route: '/meteogram?station=M0818', attachTo: document.body })
    await vi.waitFor(() => expect(failed().text()).toContain('Request failed'))
    expect(failed().text()).not.toContain('Failed to fetch')
    expect(retry().exists()).toBe(true)
  })

  it('moves the focus to the result when a Retry that works takes the button it was on away', async () => {
    wrapper = await mountSuspended(MeteogramPage, { route: '/meteogram?station=M0818', attachTo: document.body })
    await vi.waitFor(() => expect(retry().exists()).toBe(true))
    ;(retry().element as HTMLElement).focus()
    expect(document.activeElement).toBe(retry().element)
    up = true
    await retry().trigger('click')
    await vi.waitFor(() => expect(failed().exists()).toBe(false))
    await vi.waitFor(() => expect(document.activeElement).toBe(wrapper!.find({ ref: 'resultRegion' }).element))
  })

  it('gives the focus to the Retry of the notice that comes back after a Retry that fails too', async () => {
    wrapper = await mountSuspended(MeteogramPage, { route: '/meteogram?station=M0818', attachTo: document.body })
    await vi.waitFor(() => expect(retry().exists()).toBe(true))
    ;(retry().element as HTMLElement).focus()
    const before = asked.length
    await retry().trigger('click')
    await vi.waitFor(() => expect(asked.length).toBe(before + 1))
    await vi.waitFor(() => expect(failed().exists()).toBe(true))
    await vi.waitFor(() => expect(document.activeElement).toBe(retry().element))
  })

  it('shows the notice again, with its Retry, after a Retry that fails too', async () => {
    wrapper = await mountSuspended(MeteogramPage, { route: '/meteogram?station=M0818', attachTo: document.body })
    await vi.waitFor(() => expect(retry().exists()).toBe(true))
    const before = asked.length
    await retry().trigger('click')
    await vi.waitFor(() => expect(asked.length).toBe(before + 1))
    await vi.waitFor(() => expect(failed().exists()).toBe(true))
    expect(retry().exists()).toBe(true)
    expect(failed().text()).toContain('Backend error 504')
  })
})

// Reads that neither answer nor fail are given up, and told as the ones that failed are (GH-5137)
describe('the forecast page, a server that hangs', () => {
  let wrapper: VueWrapper | undefined
  let remove: (() => void) | undefined
  beforeEach(() => {
    globalThis.fetch = vi.fn(async () => new Response(JSON.stringify({ values: [] }), { status: 200, headers: { 'content-type': 'application/json' } }))
    remove = registerEndpoint('/api/stations', () => new Promise(() => {}))
    vi.useFakeTimers({ shouldAdvanceTime: true, toFake: ['setTimeout', 'clearTimeout'] })
  })
  afterEach(() => {
    wrapper?.unmount()
    wrapper = undefined
    remove?.()
    vi.useRealTimers()
    document.body.innerHTML = ''
  })

  const mount = async (route: string) => {
    wrapper = await mountSuspended(MeteogramPage, { route, attachTo: document.body })
    return wrapper.vm as any
  }

  it('gives up the lookup of the link\'s station, and says it could not be looked up, with a Retry', async () => {
    const vm = await mount('/meteogram?station=M0818')
    await vi.advanceTimersByTimeAsync(CATALOGUE_TIMEOUT_MS + 1000)
    await vi.waitFor(() => expect(vm.stationOutage).toBe(true))
    expect(wrapper!.find('[data-testid="forecast-station-retry"]').exists()).toBe(true)
  })

  it('gives up the stations near a place', async () => {
    const vm = await mount(`/meteogram?${LINK}`)
    await vi.advanceTimersByTimeAsync(CATALOGUE_TIMEOUT_MS + 1000)
    await vi.waitFor(() => expect(vm.nearState).toBe('failed'))
  })

  it('changes nothing when the lookup of a place picked before is given up after another one', async () => {
    const vm = await mount('/meteogram')
    const place = { name: 'Bad Tölz', region: 'Bayern', latitude: 47.761, longitude: 11.5596 }
    void vm.onPlace(place)
    await vi.advanceTimersByTimeAsync(1000)
    remove!()
    remove = registerEndpoint('/api/stations', () => ({ stations: [STATIONS.M0814, STATIONS.M0818] }))
    await vm.onPlace(place)
    expect(vm.selectedStation?.station_id).toBe('M0814')
    vm.onPickNear(STATIONS.M0818)

    await vi.advanceTimersByTimeAsync(CATALOGUE_TIMEOUT_MS + 1000)
    expect(vm.selectedStation?.station_id).toBe('M0818')
  })

  it('gives up the list of the stations', async () => {
    const vm = await mount('/meteogram')
    vm.onPickerWants(true)
    await vi.advanceTimersByTimeAsync(CATALOGUE_TIMEOUT_MS + 1000)
    await vi.waitFor(() => expect(vm.stationsFailed).toBe(true))
    expect(vm.stationsLoading).toBe(false)
  })
})
