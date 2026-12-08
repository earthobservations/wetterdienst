import { mountSuspended, registerEndpoint } from '@nuxt/test-utils/runtime'
import { getQuery } from 'h3'
import { afterEach, describe, expect, it, onTestFinished, vi } from 'vitest'
import { clearNuxtState } from '#app'
import PlaceField from '~/components/PlaceField.vue'

// The place field with DWD's precipitation stations as a second group (GH-4663), which the heavy rainfall asks for: the two searches are asked for apart, so that
// where Photon fails, times out or is switched off the stations still answer, with a note under the list. The menu of Nuxt UI is a popover that this document does
// not lay out: what the field hands it (its items, the empty text, the note) and what it emits is read; the open list is the end-to-end spec's.

const placeQueries: string[] = []
const stationQueries: Array<Record<string, string>> = []
let placesMode: 'answer' | 'off' | 'fail' | 'held' = 'answer'
let stationsMode: 'answer' | 'fail' | 'none' = 'answer'
/** A gate: an answer that is held until the test lets it go (a timer is no way to order two answers) */
let held: Promise<void> = Promise.resolve()
const place = (id: string, name: string, kind: string, region: string | null, latitude: number, longitude: number) => ({ id, name, kind, region, latitude, longitude })
registerEndpoint('/_search/places', async (event) => {
  const q = new URL(event.path, 'http://localhost').searchParams.get('q') ?? ''
  placeQueries.push(q)
  if (placesMode === 'held')
    await held
  if (placesMode === 'off')
    return { query: q, state: 'off', places: [], attribution: '© OpenStreetMap contributors' }
  if (placesMode === 'fail')
    throw createError({ statusCode: 504, statusMessage: 'Gateway Timeout' })
  return { query: q, state: 'ok', places: [place('R62782', 'Hamburg', 'city', 'Hamburg, Germany', 53.55, 10)], attribution: '© OpenStreetMap contributors' }
})

const ended = (years: number) => new Date(Date.now() - years * 365 * 86_400_000).toISOString().replace(/T.*$/, 'T00:00:00+00:00')
function row(station_id: string, name: string, region: string, latitude: number, longitude: number, end_timestamp: string | null) {
  return {
    station_id,
    name,
    region,
    latitude,
    longitude,
    elevation: 40,
    start_timestamp: '1931-01-01T00:00:00+00:00',
    end_timestamp,
  }
}
registerEndpoint('/api/stations', (event) => {
  stationQueries.push(getQuery(event) as Record<string, string>)
  if (stationsMode === 'fail')
    throw createError({ statusCode: 502, statusMessage: 'Bad Gateway' })
  return { stations: stationsMode === 'none' ? [] : [row('01975', 'Hamburg-Fuhlsbüttel', 'Hamburg', 53.6332, 9.9881, ended(0)), row('01971', 'Hamburg-Altona', 'Hamburg', 53.577, 9.903, '1999-12-31T00:00:00+00:00')] }
})

afterEach(() => {
  placeQueries.length = 0
  stationQueries.length = 0
  placesMode = 'answer'
  stationsMode = 'answer'
  held = Promise.resolve()
  clearNuxtState('places-search-off')
})

async function mountField(props: Record<string, unknown> = { stations: true }) {
  const wrapper = await mountSuspended(PlaceField, { props: { label: 'Search', ...props }, attachTo: document.body })
  onTestFinished(() => wrapper.unmount())
  return wrapper
}
const vm = (wrapper: Awaited<ReturnType<typeof mountField>>) => wrapper.vm as any
/** The groups of a headed list: each an array of its heading and the labels of its items */
const groups = (items: Array<Array<{ label: string }>>) => items.map(group => group.map(item => item.label))

describe('the field with the DWD stations group', () => {
  it('lists the places and the stations as two groups, each with its heading, the stations with their number and, where it has closed, the year', async () => {
    const wrapper = await mountField()
    vm(wrapper).term = 'hamburg'
    await vi.waitFor(() => expect(vm(wrapper).items).toHaveLength(2))
    expect(Array.isArray(vm(wrapper).items[0])).toBe(true)
    expect(groups(vm(wrapper).items)).toEqual([['Places', 'Hamburg'], ['DWD stations', 'Hamburg-Fuhlsbüttel', 'Hamburg-Altona']])
    // a station has its own icon, its state and number, and a closed one says when it ended; a running one does not
    const [fuhlsbuettel, altona] = vm(wrapper).items[1].slice(1)
    expect(fuhlsbuettel).toMatchObject({ description: 'Hamburg · Station ID 01975', value: 'station:01975', icon: 'i-ph-drop' })
    expect(altona).toMatchObject({ description: 'Hamburg · Station ID 01971 · ended 1999', value: 'station:01971', icon: 'i-ph-drop' })
    expect(vm(wrapper).items[0][1]).toMatchObject({ icon: 'i-ph-map-pin', value: 'R62782' })
    expect(vm(wrapper).note).toBe('')
  })

  it('asks the backend for the precipitation stations by the name, closed ones included (no window), and no more than the places are asked: from three letters', async () => {
    const wrapper = await mountField()
    vm(wrapper).term = 'ha'
    await new Promise(resolve => setTimeout(resolve, 600))
    expect(stationQueries).toEqual([])
    vm(wrapper).term = 'hamburg'
    await vi.waitFor(() => expect(stationQueries).toHaveLength(1))
    // `daily/more_precip` of DWD's observations by `name`; no `timestamp`, so no window and no station left out for having closed
    expect(stationQueries[0]).toEqual({ provider: 'dwd', network: 'observation', parameters: 'daily/more_precip', name: 'hamburg' })
  })

  it('has the stations alone, and says in a note that the places are unavailable, where Photon fails or times out', async () => {
    placesMode = 'fail'
    const wrapper = await mountField()
    vm(wrapper).term = 'hamburg'
    await vi.waitFor(() => expect(vm(wrapper).note).toBe('Places are unavailable just now. DWD stations are still searched.'))
    expect(groups(vm(wrapper).items)).toEqual([['DWD stations', 'Hamburg-Fuhlsbüttel', 'Hamburg-Altona']])
    // the failure text of the places is not the list's text
    expect(vm(wrapper).emptyText).not.toBe('Places could not be searched just now. Keep typing to try again.')
  })

  it('shows the stations while Photon has not answered, and the places when it does', async () => {
    let release!: () => void
    held = new Promise<void>((resolve) => {
      release = resolve
    })
    placesMode = 'held'
    const wrapper = await mountField()
    vm(wrapper).term = 'hamburg'
    await vi.waitFor(() => expect(groups(vm(wrapper).items)).toEqual([['DWD stations', 'Hamburg-Fuhlsbüttel', 'Hamburg-Altona']]))
    // not a failure while it is asked: no note
    expect(vm(wrapper).note).toBe('')
    release()
    await vi.waitFor(() => expect(groups(vm(wrapper).items)).toEqual([['Places', 'Hamburg'], ['DWD stations', 'Hamburg-Fuhlsbüttel', 'Hamburg-Altona']]))
  })

  it('says the same note where the operator has switched the places off', async () => {
    placesMode = 'off'
    const wrapper = await mountField()
    vm(wrapper).term = 'hamburg'
    await vi.waitFor(() => expect(vm(wrapper).note).toBe('The search of places is switched off on this server.'))
    expect(groups(vm(wrapper).items)).toEqual([['DWD stations', 'Hamburg-Fuhlsbüttel', 'Hamburg-Altona']])
  })

  it('does not tell "nothing found" where neither could be searched, and does where both could and there is none', async () => {
    placesMode = 'fail'
    stationsMode = 'fail'
    const wrapper = await mountField()
    vm(wrapper).term = 'hamburg'
    await vi.waitFor(() => expect(vm(wrapper).emptyText).toBe('Nothing could be searched just now. Keep typing to try again.'))
    expect(vm(wrapper).items).toEqual([])
    placesMode = 'answer'
    stationsMode = 'none'
    // a place found, no station: the places are the list
    vm(wrapper).term = 'hamburg x'
    await vi.waitFor(() => expect(groups(vm(wrapper).items)).toEqual([['Places', 'Hamburg']]))
  })

  it('says how many results there are, places and stations together, and the note, in the polite status', async () => {
    const wrapper = await mountField()
    const status = wrapper.find('[data-testid="place-field-results"]')
    expect(status.attributes('role')).toBe('status')
    expect(status.attributes('aria-live')).toBe('polite')
    vm(wrapper).term = 'hamburg'
    await vi.waitFor(() => expect(status.text()).toBe('3 results'), { timeout: 4000 })
    placesMode = 'fail'
    vm(wrapper).term = 'hamburg alt'
    await vi.waitFor(() => expect(status.text()).toBe('2 results. Places are unavailable just now. DWD stations are still searched.'), { timeout: 4000 })
  })

  it('hands over the station chosen, whole, and keeps no choice of its own', async () => {
    const wrapper = await mountField()
    vm(wrapper).term = 'hamburg'
    await vi.waitFor(() => expect(vm(wrapper).items).toHaveLength(2))
    vm(wrapper).model = vm(wrapper).items[1][2]
    expect(wrapper.emitted('pickStation')![0]![0]).toMatchObject({ station_id: '01971', name: 'Hamburg-Altona', latitude: 53.577, longitude: 9.903 })
    expect(wrapper.emitted('pick')).toBeUndefined()
    expect(vm(wrapper).model).toBeUndefined()
  })

  it('still hands over the place chosen as a place', async () => {
    const wrapper = await mountField()
    vm(wrapper).term = 'hamburg'
    await vi.waitFor(() => expect(vm(wrapper).items).toHaveLength(2))
    vm(wrapper).model = vm(wrapper).items[0][1]
    expect(wrapper.emitted('pick')![0]![0]).toMatchObject({ id: 'R62782', name: 'Hamburg' })
    expect(wrapper.emitted('pickStation')).toBeUndefined()
  })
})

describe('the field without the group (the Explorer\'s), as before', () => {
  it('asks the backend for no station and lists the places alone, flat', async () => {
    const wrapper = await mountField({})
    vm(wrapper).term = 'hamburg'
    await vi.waitFor(() => expect(vm(wrapper).items).toHaveLength(1))
    expect(vm(wrapper).items[0]).toMatchObject({ label: 'Hamburg', value: 'R62782' })
    await new Promise(resolve => setTimeout(resolve, 500))
    expect(stationQueries).toEqual([])
    expect(vm(wrapper).note).toBe('')
  })

  it('has the failure of the places as the text of the list, and no note', async () => {
    placesMode = 'fail'
    const wrapper = await mountField({})
    vm(wrapper).term = 'hamburg'
    await vi.waitFor(() => expect(vm(wrapper).emptyText).toBe('Places could not be searched just now. Keep typing to try again.'))
    expect(vm(wrapper).items).toEqual([])
    expect(vm(wrapper).note).toBe('')
    expect(stationQueries).toEqual([])
  })
})
