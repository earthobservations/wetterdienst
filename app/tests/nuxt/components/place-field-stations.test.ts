import { mountSuspended, registerEndpoint } from '@nuxt/test-utils/runtime'
import { getQuery } from 'h3'
import { afterEach, describe, expect, it, onTestFinished, vi } from 'vitest'
import { nextTick } from 'vue'
import { clearNuxtState } from '#app'
import PlaceField from '~/components/PlaceField.vue'

// The place field with DWD's precipitation stations as a second group (GH-4663), which the heavy rainfall asks for: the two searches are asked for apart, so that
// where Photon fails, times out or is switched off the stations still answer, with a note under the list. The menu of Nuxt UI is a popover that this document does
// not lay out: what the field hands it (its items, the empty text, the note) and what it emits is read; the open list is the end-to-end spec's.

const placeQueries: string[] = []
const stationQueries: Array<Record<string, string>> = []
let placesMode: 'answer' | 'off' | 'fail' | 'held' = 'answer'
let stationsMode: 'answer' | 'fail' | 'none' | 'held' = 'answer'
let stationsHeld: Promise<void> = Promise.resolve()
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
registerEndpoint('/api/stations', async (event) => {
  stationQueries.push(getQuery(event) as Record<string, string>)
  if (stationsMode === 'held')
    await stationsHeld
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
  stationsHeld = Promise.resolve()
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
    await vi.waitFor(() => expect(groups(vm(wrapper).items)).toEqual([['Places', 'Hamburg'], ['DWD stations', 'Hamburg-Fuhlsbüttel', 'Hamburg-Altona']]))
    expect(Array.isArray(vm(wrapper).items[0])).toBe(true)
    expect(groups(vm(wrapper).items)).toEqual([['Places', 'Hamburg'], ['DWD stations', 'Hamburg-Fuhlsbüttel', 'Hamburg-Altona']])
    // a station has its own icon, its state and number, and a closed one says when it ended; a running one does not
    const [fuhlsbuettel, altona] = vm(wrapper).items[1].slice(1)
    expect(fuhlsbuettel).toMatchObject({ description: 'Hamburg · Station ID 01975', value: 'station:01975', icon: 'i-ph-drop' })
    expect(altona).toMatchObject({ description: 'Hamburg · Station ID 01971 · ended 1999', value: 'station:01971', icon: 'i-ph-drop' })
    expect(vm(wrapper).items[0][1]).toMatchObject({ icon: 'i-ph-map-pin', value: 'R62782' })
    expect(vm(wrapper).placesNote).toBe('')
  })

  it('takes no place and no station of the text before where a text is typed over and Enter comes within the pause (GH-4775)', async () => {
    const wrapper = await mountField()
    vm(wrapper).term = 'hamburg'
    await vi.waitFor(() => expect(groups(vm(wrapper).items)).toEqual([['Places', 'Hamburg'], ['DWD stations', 'Hamburg-Fuhlsbüttel', 'Hamburg-Altona']]))
    const [hamburg] = vm(wrapper).items[0].slice(1)
    const [fuhlsbuettel] = vm(wrapper).items[1].slice(1)
    // typed over before either pause is over: both groups stay (no flicker), and no row of them is a choice
    vm(wrapper).term = 'dresden'
    await nextTick()
    expect(groups(vm(wrapper).items)).toEqual([['Places', 'Hamburg'], ['DWD stations', 'Hamburg-Fuhlsbüttel', 'Hamburg-Altona']])
    expect(vm(wrapper).items.flat().filter((item: { type?: string }) => item.type !== 'label').every((item: { disabled: boolean }) => item.disabled)).toBe(true)
    vm(wrapper).model = hamburg
    vm(wrapper).model = fuhlsbuettel
    expect(wrapper.emitted('pick')).toBeUndefined()
    expect(wrapper.emitted('pickStation')).toBeUndefined()
    // the answers of the text are the choice
    await vi.waitFor(() => expect(placeQueries).toContain('dresden'))
    await vi.waitFor(() => expect(vm(wrapper).items.flat().filter((item: { type?: string }) => item.type !== 'label').every((item: { disabled: boolean }) => !item.disabled)).toBe(true))
    vm(wrapper).model = vm(wrapper).items[1][1]
    expect(wrapper.emitted('pickStation')).toHaveLength(1)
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

  it('lists the stations, and says in the row of the places that they are unavailable, where Photon fails or times out', async () => {
    placesMode = 'fail'
    const wrapper = await mountField()
    vm(wrapper).term = 'hamburg'
    await vi.waitFor(() => expect(vm(wrapper).placesNote).toBe('Places are unavailable just now.'))
    // the Retry is the last row, after the stations (GH-4829)
    expect(groups(vm(wrapper).items)).toEqual([['Places', 'Places are unavailable just now.'], ['DWD stations', 'Hamburg-Fuhlsbüttel', 'Hamburg-Altona'], ['Retry']])
    // a row that says it, and no choice
    expect(vm(wrapper).items[0][1]).toMatchObject({ disabled: true, value: '' })
    // the failure text of the places is not the list's text
    expect(vm(wrapper).emptyText).not.toBe('Places could not be searched just now. Keep typing to try again.')
  })

  it('keeps the place of the places while Photon has not answered, with a row that says it is looking, and the places take it when they come', async () => {
    let release!: () => void
    held = new Promise<void>((resolve) => {
      release = resolve
    })
    placesMode = 'held'
    const wrapper = await mountField()
    vm(wrapper).term = 'hamburg'
    // at once, before the pause that the search waits: the group is there from the text on, and the stations are in their place when they arrive
    expect(groups(vm(wrapper).items)).toEqual([['Places', 'Looking for places …'], ['DWD stations', 'Looking for stations …']])
    await vi.waitFor(() => expect(groups(vm(wrapper).items)).toEqual([['Places', 'Looking for places …'], ['DWD stations', 'Hamburg-Fuhlsbüttel', 'Hamburg-Altona']]))
    // not a failure while it is asked: no note
    expect(vm(wrapper).placesNote).toBe('')
    release()
    await vi.waitFor(() => expect(groups(vm(wrapper).items)).toEqual([['Places', 'Hamburg'], ['DWD stations', 'Hamburg-Fuhlsbüttel', 'Hamburg-Altona']]))
  })

  it('does not move the stations: the same rows are above them while Photon is asked, once it answers and where it fails', async () => {
    /** The number of rows (headings and rows of the places) before the first station */
    const above = (wrapper: Awaited<ReturnType<typeof mountField>>) => vm(wrapper).items.flat().findIndex((item: { label: string }) => item.label === 'Hamburg-Fuhlsbüttel')
    let release!: () => void
    held = new Promise<void>((resolve) => {
      release = resolve
    })
    placesMode = 'held'
    const asked = await mountField()
    vm(asked).term = 'hamburg'
    await vi.waitFor(() => expect(above(asked)).toBeGreaterThan(0))
    const whileAsked = above(asked)
    release()
    await vi.waitFor(() => expect(groups(vm(asked).items)[0]).toEqual(['Places', 'Hamburg']))
    expect(above(asked)).toBe(whileAsked)
    // and where Photon fails
    placesMode = 'fail'
    const failed = await mountField()
    vm(failed).term = 'hamburg'
    await vi.waitFor(() => expect(groups(vm(failed).items)[0]).toEqual(['Places', 'Places are unavailable just now.']))
    expect(above(failed)).toBe(whileAsked)
  })

  it('says it in the row of the places too where the operator has switched the places off', async () => {
    placesMode = 'off'
    const wrapper = await mountField()
    vm(wrapper).term = 'hamburg'
    await vi.waitFor(() => expect(vm(wrapper).placesNote).toBe('The search of places is switched off on this server.'))
    expect(groups(vm(wrapper).items)).toEqual([['Places', 'The search of places is switched off on this server.'], ['DWD stations', 'Hamburg-Fuhlsbüttel', 'Hamburg-Altona']])
  })

  it('does not tell "nothing found" for a group whose search could not be made, and does where it could and there is none', async () => {
    placesMode = 'fail'
    stationsMode = 'fail'
    const wrapper = await mountField()
    vm(wrapper).term = 'hamburg'
    await vi.waitFor(() => expect(groups(vm(wrapper).items)).toEqual([['Places', 'Places are unavailable just now.'], ['DWD stations', 'Stations could not be searched just now. Keep typing to try again.'], ['Retry']]))
    placesMode = 'answer'
    stationsMode = 'none'
    vm(wrapper).term = 'hamburg x'
    await vi.waitFor(() => expect(groups(vm(wrapper).items)).toEqual([['Places', 'Hamburg'], ['DWD stations', 'Nothing found']]))
  })

  it('has no list before the text can be a name, and the hint is the text of the list', async () => {
    const wrapper = await mountField()
    vm(wrapper).term = 'ha'
    expect(vm(wrapper).items).toEqual([])
    expect(vm(wrapper).emptyText).toBe('Type at least three letters of a name.')
  })

  it('has room for about eight rows where the stations are, and the default where they are not', async () => {
    const withStations = await mountField()
    expect(withStations.findComponent({ name: 'USelectMenu' }).props('ui')).toEqual({ content: expect.stringContaining('max-h-[min(36rem,var(--reka-combobox-content-available-height') })
    const places = await mountField({})
    expect(places.findComponent({ name: 'USelectMenu' }).props('ui')).toBeUndefined()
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
    await vi.waitFor(() => expect(status.text()).toBe('2 results. Places are unavailable just now.'), { timeout: 4000 })
  })

  it('hands over the station chosen, whole, and keeps no choice of its own', async () => {
    const wrapper = await mountField()
    vm(wrapper).term = 'hamburg'
    await vi.waitFor(() => expect(groups(vm(wrapper).items)).toEqual([['Places', 'Hamburg'], ['DWD stations', 'Hamburg-Fuhlsbüttel', 'Hamburg-Altona']]))
    vm(wrapper).model = vm(wrapper).items[1][2]
    expect(wrapper.emitted('pickStation')![0]![0]).toMatchObject({ station_id: '01971', name: 'Hamburg-Altona', latitude: 53.577, longitude: 9.903 })
    expect(wrapper.emitted('pick')).toBeUndefined()
    expect(vm(wrapper).model).toBeUndefined()
  })

  it('puts "switched off" before "looking": a search that is not made never looks', async () => {
    placesMode = 'off'
    const wrapper = await mountField()
    vm(wrapper).term = 'hamburg'
    await vi.waitFor(() => expect(vm(wrapper).placesNote).toBe('The search of places is switched off on this server.'))
    placeQueries.length = 0
    // the next text: the operator's switch is known, so the places are not asked and the row never says it is looking
    vm(wrapper).term = 'berlin'
    expect(groups(vm(wrapper).items)[0]).toEqual(['Places', 'The search of places is switched off on this server.'])
    await new Promise(resolve => setTimeout(resolve, 600))
    expect(groups(vm(wrapper).items)[0]).toEqual(['Places', 'The search of places is switched off on this server.'])
    expect(placeQueries).toEqual([])
  })

  it('does not ask again, give up what is in flight or show "nothing found" for a change that is only a space', async () => {
    let release!: () => void
    held = new Promise<void>((resolve) => {
      release = resolve
    })
    placesMode = 'held'
    const wrapper = await mountField()
    vm(wrapper).term = 'hamburg'
    await vi.waitFor(() => expect(placeQueries).toEqual(['hamburg']))
    vm(wrapper).term = 'hamburg '
    await new Promise(resolve => setTimeout(resolve, 700))
    vm(wrapper).term = ' hamburg  '
    await new Promise(resolve => setTimeout(resolve, 700))
    // asked once, still looking (the request was not given up, and no "Nothing found" came between), and the places come
    expect(placeQueries).toEqual(['hamburg'])
    expect(stationQueries).toHaveLength(1)
    expect(groups(vm(wrapper).items)[0]).toEqual(['Places', 'Looking for places …'])
    release()
    await vi.waitFor(() => expect(groups(vm(wrapper).items)[0]).toEqual(['Places', 'Hamburg']))
    expect(placeQueries).toEqual(['hamburg'])
  })

  it('asks the stations for 4 seconds at most, and says they could not be searched where the time is out', async () => {
    // a held answer is not given: the request is ended by its own time (the endpoint ignores the signal and the rejection comes as it returns)
    let release!: () => void
    stationsHeld = new Promise<void>((resolve) => {
      release = resolve
    })
    stationsMode = 'held'
    const wrapper = await mountField()
    vm(wrapper).term = 'hamburg'
    await vi.waitFor(() => expect(stationQueries).toHaveLength(1))
    expect(groups(vm(wrapper).items)[1]).toEqual(['DWD stations', 'Looking for stations …'])
    await new Promise(resolve => setTimeout(resolve, 4300))
    release()
    await vi.waitFor(() => expect(groups(vm(wrapper).items)[1]).toEqual(['DWD stations', 'Stations could not be searched just now. Keep typing to try again.']))
  }, 15_000)

  it('says that the stations could not be searched in the polite status, with the places, and never as "0 results"', async () => {
    stationsMode = 'fail'
    const wrapper = await mountField()
    const status = wrapper.find('[data-testid="place-field-results"]')
    vm(wrapper).term = 'hamburg'
    // a place found, the stations not searched: the count is of what there is
    await vi.waitFor(() => expect(status.text()).toBe('1 result. Stations could not be searched just now. Keep typing to try again.'), { timeout: 4000 })
    // neither searched: no count at all, both are told
    placesMode = 'fail'
    vm(wrapper).term = 'hamburg x'
    await vi.waitFor(() => expect(status.text()).toBe('Places are unavailable just now. Stations could not be searched just now. Keep typing to try again.'), { timeout: 4000 })
    expect(status.text()).not.toContain('0 results')
  })

  it('says the count of the places while the stations are still asked, and the whole count when they have come', async () => {
    let release!: () => void
    stationsHeld = new Promise<void>((resolve) => {
      release = resolve
    })
    stationsMode = 'held'
    const wrapper = await mountField()
    const status = wrapper.find('[data-testid="place-field-results"]')
    vm(wrapper).term = 'hamburg'
    await vi.waitFor(() => expect(status.text()).toBe('1 result'), { timeout: 4000 })
    release()
    await vi.waitFor(() => expect(status.text()).toBe('3 results'), { timeout: 4000 })
  })

  it('has its own placeholder and help, which say that a DWD station can be named and that choosing one sets the point; the field of the places alone keeps its own', async () => {
    const withStations = await mountField()
    expect(withStations.findComponent({ name: 'UFormField' }).props('help')).toBe('Type the name of a town, region, mountain, airport or DWD station; choosing one sets the point.')
    expect(withStations.findComponent({ name: 'USelectMenu' }).props('placeholder')).toBe('The name of a place or a DWD station …')
    const places = await mountField({})
    expect(places.findComponent({ name: 'UFormField' }).props('help')).toBe('Type the name of a town, region, mountain or airport; its position fills in the coordinates.')
    expect(places.findComponent({ name: 'USelectMenu' }).props('placeholder')).toBe('The name of a place …')
  })

  it('still hands over the place chosen as a place', async () => {
    const wrapper = await mountField()
    vm(wrapper).term = 'hamburg'
    await vi.waitFor(() => expect(groups(vm(wrapper).items)).toEqual([['Places', 'Hamburg'], ['DWD stations', 'Hamburg-Fuhlsbüttel', 'Hamburg-Altona']]))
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
    expect(vm(wrapper).placesNote).toBe('')
  })

  it('has the failure of the places as the text of the list, and no note', async () => {
    placesMode = 'fail'
    const wrapper = await mountField({})
    vm(wrapper).term = 'hamburg'
    // the failure is a row with its Retry (GH-4829), not the list's empty text
    await vi.waitFor(() => expect(vm(wrapper).items.map((item: { label: string }) => item.label)).toEqual(['Places are unavailable just now.', 'Retry']))
    expect(vm(wrapper).placesNote).toBe('')
    expect(stationQueries).toEqual([])
  })
})
