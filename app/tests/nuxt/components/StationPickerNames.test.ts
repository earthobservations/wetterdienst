import { mountSuspended, registerEndpoint } from '@nuxt/test-utils/runtime'
import { createError, getQuery } from 'h3'
import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest'
import { nextTick } from 'vue'
import StationPicker from '~/components/StationPicker.vue'
import { FEW_MATCHES, LOOKUP_ANNOUNCE_WAIT_MS, LOOKUP_DEBOUNCE_MS } from '~/composables/useStationNameLookup'
import { CATALOGUE_TIMEOUT_MS } from '~/utils/within-deadline'

// The other names of a station's place in the search of the picker (GH-5108): asked of the backend where the list matches
// few stations, and put behind the list's own matches.

const station = (station_id: string, name: string) => ({ station_id, name, region: null, latitude: 50, longitude: 10 })
const muenchen = station('10865', 'München Stadt')
const flughafen = station('10870', 'München-Fl.')
const munichOwn = station('00001', 'Munich Road')
const hamburgs = Array.from({ length: FEW_MATCHES }, (_, index) => station(`2000${index}`, `Hamburg ${index}`))
const stations = [muenchen, flughafen, munichOwn, ...hamburgs]
const NAME_QUERY = { provider: 'dwd', network: 'mosmix', parameters: 'hourly/large' }

const asked: Array<Record<string, string>> = []
let respond: (query: Record<string, string>) => unknown
registerEndpoint('/api/stations', (event) => {
  const query = getQuery(event) as Record<string, string>
  asked.push(query)
  return respond(query)
})

beforeEach(() => {
  asked.length = 0
  // a station the list has not is named too, and one the list matched itself
  respond = () => ({ stations: [muenchen, station('99999', 'Elsewhere'), flughafen, munichOwn] })
  vi.useFakeTimers({ shouldAdvanceTime: true, toFake: ['setTimeout', 'clearTimeout'] })
})

afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
})

async function mountPicker(props: Record<string, unknown> = {}) {
  const wrapper = await mountSuspended(StationPicker as any, {
    props: { tool: 'explorer', stations, selected: [], multiple: true, nameQuery: NAME_QUERY, ...props },
    attachTo: document.body,
  })
  onTestFinished(() => wrapper.unmount())
  const picker = wrapper.vm as any
  picker.open = true
  await nextTick()
  return { wrapper, picker }
}

const shown = (picker: any) => picker.shownStations.map((item: { value: string }) => item.value)
const announced = (wrapper: Awaited<ReturnType<typeof mountPicker>>['wrapper']) => wrapper.find('[data-testid="station-picker-results"]').text()

async function type(picker: any, text: string) {
  picker.searchTerm = text
  await nextTick()
}

describe('the search of the picker and other names of a place', () => {
  it('puts the stations the backend finds behind the list\'s own, only those the list has, after a pause', async () => {
    const { picker } = await mountPicker()
    await type(picker, 'Munich')
    expect(shown(picker)).toEqual(['00001'])
    await vi.advanceTimersByTimeAsync(LOOKUP_DEBOUNCE_MS - 100)
    expect(asked).toHaveLength(0)
    await vi.advanceTimersByTimeAsync(200)
    await vi.waitFor(() => expect(shown(picker)).toEqual(['00001', '10865', '10870']))
    expect(asked).toEqual([{ ...NAME_QUERY, name: 'Munich', name_threshold: '0.99', rank: '1000' }])
  })

  it('asks once for a text typed in steps, and not again for one typed before', async () => {
    const { picker } = await mountPicker()
    for (const text of ['Mun', 'Muni', 'Munic', 'Munich']) {
      await type(picker, text)
      await vi.advanceTimersByTimeAsync(100)
    }
    await vi.advanceTimersByTimeAsync(LOOKUP_DEBOUNCE_MS)
    await vi.waitFor(() => expect(shown(picker)).toHaveLength(3))
    await type(picker, '')
    await type(picker, 'Munich')
    await vi.advanceTimersByTimeAsync(LOOKUP_DEBOUNCE_MS * 2)
    expect(shown(picker)).toHaveLength(3)
    expect(asked.map(query => query.name)).toEqual(['Munich'])
  })

  it.each([
    ['the list matches enough itself', 'Hamburg', {}],
    ['the text is too short', 'Mu', {}],
    ['the text is a number', '10865', {}],
    ['the list is not there', 'Munich', { stations: [] }],
    ['the caller names no network', 'Munich', { nameQuery: undefined }],
  ])('asks nothing where %s', async (_, text, props) => {
    const { picker } = await mountPicker(props)
    await type(picker, text)
    await vi.advanceTimersByTimeAsync(LOOKUP_DEBOUNCE_MS * 2)
    expect(asked).toHaveLength(0)
  })

  it('asks nothing where the browser is offline, and keeps the list', async () => {
    vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(false)
    const { picker } = await mountPicker()
    await type(picker, 'Munich')
    await vi.advanceTimersByTimeAsync(LOOKUP_DEBOUNCE_MS * 2)
    expect(asked).toHaveLength(0)
    expect(shown(picker)).toEqual(['00001'])
  })

  it('leaves the list as it is where the lookup fails', async () => {
    respond = () => {
      throw createError({ statusCode: 500 })
    }
    const { wrapper, picker } = await mountPicker()
    await type(picker, 'Munich')
    await vi.advanceTimersByTimeAsync(LOOKUP_DEBOUNCE_MS + 1000)
    await vi.waitFor(() => expect(asked).toHaveLength(1))
    await vi.waitFor(() => expect(announced(wrapper)).toBe('1 result'))
    expect(shown(picker)).toEqual(['00001'])
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
  })

  it('tells a screen reader the count once, with the other names in it', async () => {
    let release!: () => void
    const gate = new Promise<void>(resolve => release = resolve)
    respond = async () => {
      await gate
      return { stations: [muenchen, flughafen] }
    }
    const { wrapper, picker } = await mountPicker()
    await type(picker, 'Munich')
    await vi.advanceTimersByTimeAsync(2000)
    expect(announced(wrapper)).toBe('')
    release()
    await vi.waitFor(() => expect(shown(picker)).toHaveLength(3))
    await vi.advanceTimersByTimeAsync(700)
    await vi.waitFor(() => expect(announced(wrapper)).toBe('3 results'))
  })

  it('tells the list\'s own count where the answer is slow, and gives the request up in the end', async () => {
    respond = () => new Promise(() => {})
    const aborted = vi.spyOn(AbortController.prototype, 'abort')
    const { wrapper, picker } = await mountPicker()
    await type(picker, 'Munich')
    await vi.advanceTimersByTimeAsync(LOOKUP_ANNOUNCE_WAIT_MS + 700)
    await vi.waitFor(() => expect(announced(wrapper)).toBe('1 result'))
    expect(shown(picker)).toEqual(['00001'])
    const before = aborted.mock.calls.length
    await vi.advanceTimersByTimeAsync(CATALOGUE_TIMEOUT_MS)
    expect(aborted.mock.calls.length).toBeGreaterThan(before)
  })

  it('drops the answer for a text that has been typed over', async () => {
    let release!: () => void
    const gate = new Promise<void>(resolve => release = resolve)
    respond = async (query) => {
      if (query.name === 'Munich') {
        await gate
        return { stations: [muenchen] }
      }
      return { stations: [flughafen] }
    }
    const { picker } = await mountPicker()
    await type(picker, 'Munich')
    await vi.advanceTimersByTimeAsync(LOOKUP_DEBOUNCE_MS + 100)
    await vi.waitFor(() => expect(asked).toHaveLength(1))
    await type(picker, 'Monaco')
    await vi.advanceTimersByTimeAsync(LOOKUP_DEBOUNCE_MS + 100)
    await vi.waitFor(() => expect(shown(picker)).toEqual(['10870']))
    release()
    await vi.advanceTimersByTimeAsync(500)
    expect(shown(picker)).toEqual(['10870'])
  })

  it('keeps what was found when the connection drops, and asks what it could not when it returns', async () => {
    const online = vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(true)
    const { picker } = await mountPicker()
    await type(picker, 'Munich')
    await vi.advanceTimersByTimeAsync(LOOKUP_DEBOUNCE_MS + 100)
    await vi.waitFor(() => expect(shown(picker)).toHaveLength(3))
    online.mockReturnValue(false)
    window.dispatchEvent(new Event('offline'))
    await nextTick()
    expect(shown(picker)).toEqual(['00001', '10865', '10870'])
    await type(picker, 'Monaco')
    await vi.advanceTimersByTimeAsync(LOOKUP_DEBOUNCE_MS * 2)
    expect(asked).toHaveLength(1)
    online.mockReturnValue(true)
    window.dispatchEvent(new Event('online'))
    await vi.advanceTimersByTimeAsync(LOOKUP_DEBOUNCE_MS + 100)
    await vi.waitFor(() => expect(asked.map(query => query.name)).toEqual(['Munich', 'Monaco']))
  })

  it('goes on saying it is loading, and no count, where the list has no match of its own and the answer is slow', async () => {
    respond = () => new Promise(() => {})
    const { wrapper, picker } = await mountPicker()
    await type(picker, 'Monaco')
    await vi.advanceTimersByTimeAsync(LOOKUP_ANNOUNCE_WAIT_MS + 1000)
    expect(announced(wrapper)).toBe('')
    expect(document.body.textContent).toContain('Loading')
    await vi.advanceTimersByTimeAsync(CATALOGUE_TIMEOUT_MS)
    await vi.waitFor(() => expect(announced(wrapper)).toBe('0 results'))
  })

  it('says the count of another text again, where it is the same', async () => {
    respond = () => ({ stations: [muenchen] })
    const { wrapper, picker } = await mountPicker()
    await type(picker, 'Monaco')
    await vi.advanceTimersByTimeAsync(LOOKUP_DEBOUNCE_MS + 100)
    await vi.waitFor(() => expect(shown(picker)).toHaveLength(1))
    await vi.advanceTimersByTimeAsync(700)
    await vi.waitFor(() => expect(announced(wrapper)).toBe('1 result'))
    await type(picker, 'Muenchner')
    expect(announced(wrapper)).toBe('')
    await vi.advanceTimersByTimeAsync(LOOKUP_DEBOUNCE_MS + 800)
    await vi.waitFor(() => expect(announced(wrapper)).toBe('1 result'))
  })

  it('says the count again for a text typed before, whose answer is kept', async () => {
    respond = () => ({ stations: [muenchen] })
    const { wrapper, picker } = await mountPicker()
    for (const text of ['Monac', 'Monaco', 'Monac']) {
      await type(picker, text)
      expect(announced(wrapper)).toBe('')
      await vi.advanceTimersByTimeAsync(LOOKUP_DEBOUNCE_MS + 800)
      await vi.waitFor(() => expect(announced(wrapper)).toBe('1 result'))
    }
    expect(asked).toHaveLength(2)
  })

  it('says that the places could not be searched while the lookup is out, and again after a Retry that fails', async () => {
    let failures = 0
    let release: (() => void) | null = null
    registerEndpoint('/_search/places', async () => {
      failures++
      if (failures > 1)
        await new Promise<void>(resolve => release = resolve)
      throw createError({ statusCode: 502 })
    })
    respond = () => new Promise(() => {})
    const { wrapper, picker } = await mountPicker({ places: true })
    await type(picker, 'Monaco')
    await vi.advanceTimersByTimeAsync(2000)
    await vi.waitFor(() => expect(announced(wrapper)).toBe('Places could not be searched just now.'))
    picker.retryPlaces()
    await vi.advanceTimersByTimeAsync(100)
    await vi.waitFor(() => expect(announced(wrapper)).toBe(''))
    await vi.waitFor(() => expect(release).not.toBeNull())
    release!()
    await vi.advanceTimersByTimeAsync(700)
    await vi.waitFor(() => expect(announced(wrapper)).toBe('Places could not be searched just now.'))
  })

  // GH-5144
  it('does not tell the failure of the places of the text before with the count of the next', async () => {
    let calls = 0
    let release: (() => void) | null = null
    registerEndpoint('/_search/places', async () => {
      if (++calls === 1)
        throw createError({ statusCode: 502 })
      await new Promise<void>(resolve => release = resolve)
      return { state: 'ok', places: [] }
    })
    respond = () => ({ stations: [] })
    const { wrapper, picker } = await mountPicker({ places: true })
    await type(picker, 'Muen')
    await vi.advanceTimersByTimeAsync(2000)
    await vi.waitFor(() => expect(announced(wrapper)).toContain('Places could not be searched'))
    await type(picker, 'Hamburg')
    await vi.advanceTimersByTimeAsync(2000)
    await vi.waitFor(() => expect(release).not.toBeNull())
    expect(announced(wrapper)).not.toContain('Places could not be searched')
    release!()
    await vi.advanceTimersByTimeAsync(2000)
    await vi.waitFor(() => expect(announced(wrapper)).toBe(`${hamburgs.length} results`))
  })

  it('says no "0 results" for a first text while its places are still searched', async () => {
    let release: (() => void) | null = null
    registerEndpoint('/_search/places', async () => {
      await new Promise<void>(resolve => release = resolve)
      return { state: 'ok', places: [] }
    })
    respond = () => ({ stations: [] })
    const { wrapper, picker } = await mountPicker({ places: true })
    await type(picker, 'Xanten')
    await vi.advanceTimersByTimeAsync(2000)
    await vi.waitFor(() => expect(release).not.toBeNull())
    expect(announced(wrapper)).toBe('')
    release!()
    await vi.advanceTimersByTimeAsync(2000)
    await vi.waitFor(() => expect(announced(wrapper)).toBe('0 results'))
  })
})
