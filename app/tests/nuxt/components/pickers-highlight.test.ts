import { mountSuspended, registerEndpoint } from '@nuxt/test-utils/runtime'
import { getQuery } from 'h3'
import { afterEach, describe, expect, it, onTestFinished, vi } from 'vitest'
import { nextTick } from 'vue'
import { clearNuxtState } from '#app'
import PlaceField from '~/components/PlaceField.vue'
import StationPicker from '~/components/StationPicker.vue'

// The highlight of the two pickers that list places before stations while the answers arrive (GH-4815, GH-4821): the open menu is drawn in this document (Reka's
// listbox, its rows and the attribute `data-highlighted`), so what the reader's keys and pointer do to the highlight, and what Enter takes, is read from it.
// Where the places answer is decided by the test (`placesHeld`): the stations are the quick answer, the places the slow one.

const place = (id: string, name: string, kind: string, region: string | null, latitude: number, longitude: number) => ({ id, name, kind, region, latitude, longitude })
/** A gate the answer of the places is held at, and the texts they were asked for */
let placesHeld: Promise<void> = Promise.resolve()
const placeQueries: string[] = []
registerEndpoint('/_search/places', async (event) => {
  const q = getQuery(event).q as string
  placeQueries.push(q)
  await placesHeld
  // a text the places have no answer for
  if (q === 'seehau')
    return { query: q, state: 'ok', places: [], attribution: '© OpenStreetMap contributors' }
  return { query: q, state: 'ok', places: [place(`P-${q}`, `Ort ${q}`, 'city', 'Region', 50, 10), place(`Q-${q}`, `Kreis ${q}`, 'county', 'Region', 50.1, 10.1)], attribution: '© OpenStreetMap contributors' }
})
const row = (station_id: string, name: string) => ({ station_id, name, region: 'Hamburg', latitude: 53.6, longitude: 9.9, elevation: 40, start_timestamp: '1931-01-01T00:00:00+00:00', end_timestamp: null })
const stationQueries: string[] = []
/** The same for the stations */
let stationsHeld: Promise<void> = Promise.resolve()
registerEndpoint('/api/stations', async (event) => {
  stationQueries.push(getQuery(event).name as string)
  await stationsHeld
  return { stations: [row('01975', 'Hamburg-Fuhlsbüttel'), row('01971', 'Hamburg-Altona')] }
})

// this document has no layout, so Reka's virtualised list (the station picker's, until its places make it a short list with headings) draws no row: a test that
// needs it gives the list a size, as a window would
const SIZES = { clientHeight: 400, clientWidth: 300, offsetHeight: 32, offsetWidth: 300 }
/** A window for the test: the sizes are given back when it is over */
function withLayout() {
  for (const [name, size] of Object.entries(SIZES)) {
    const was = Object.getOwnPropertyDescriptor(HTMLElement.prototype, name)
    Object.defineProperty(HTMLElement.prototype, name, { configurable: true, get: () => size })
    onTestFinished(() => {
      if (was)
        Object.defineProperty(HTMLElement.prototype, name, was)
      else
        delete (HTMLElement.prototype as unknown as Record<string, unknown>)[name]
    })
  }
}

/**
 * The rows have a place in the list (50 px each, from its top) and the list can be scrolled, which this document does not lay out; `scrollIntoView` is counted. The place of a
 * row in the list does not depend on how far the list is scrolled, as in a window.
 */
function withRowPositions() {
  const rowsOf = () => [...document.body.querySelectorAll('[role="option"]')]
  const rect = Element.prototype.getBoundingClientRect
  const scrolled = vi.fn()
  const scrollIntoView = Object.getOwnPropertyDescriptor(Element.prototype, 'scrollIntoView')
  Element.prototype.getBoundingClientRect = function (this: Element) {
    const top = this.getAttribute('role') === 'option' ? rowsOf().indexOf(this) * 50 - (this.closest('[data-slot="viewport"]')?.scrollTop ?? 0) : 0
    return { ...rect.call(this), top, bottom: top + 50, height: 50, y: top } as DOMRect
  }
  Element.prototype.scrollIntoView = function (this: Element, ...args: unknown[]) {
    scrolled(this, ...args)
  }
  onTestFinished(() => {
    Element.prototype.getBoundingClientRect = rect
    if (scrollIntoView)
      Object.defineProperty(Element.prototype, 'scrollIntoView', scrollIntoView)
    else
      delete (Element.prototype as unknown as Record<string, unknown>).scrollIntoView
  })
  return scrolled
}

afterEach(() => {
  placesHeld = Promise.resolve()
  stationsHeld = Promise.resolve()
  placeQueries.length = 0
  stationQueries.length = 0
  clearNuxtState('places-search-off')
})

/** Holds the answers of the places until the test lets them go */
function holdPlaces() {
  let release!: () => void
  placesHeld = new Promise<void>((resolve) => {
    release = resolve
  })
  return release
}
function holdStations() {
  let release!: () => void
  stationsHeld = new Promise<void>((resolve) => {
    release = resolve
  })
  return release
}
const sleep = (ms: number) => new Promise(resolve => setTimeout(resolve, ms))
const options = () => [...document.body.querySelectorAll('[role="option"]')]
const said = (option: Element) => (option.textContent ?? '').replace(/\s+/g, ' ').trim()
const isChoice = (option: Element) => !option.hasAttribute('data-disabled')
/** What the menu has highlighted, by what the rows say */
const highlighted = () => options().filter(option => option.hasAttribute('data-highlighted')).map(said)
const choices = () => options().filter(isChoice).map(said)
const searchBox = () => document.body.querySelector<HTMLInputElement>('[data-slot="content"] input')!
function press(key: string) {
  // cancelable, as a key is: the menu's own handler and the composable's both look at it
  const event = new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true })
  searchBox().dispatchEvent(event)
  return event
}
/** The reader types: the search box has the text and says so, as a key does, which the menu answers by its own highlight */
function type(text: string) {
  const input = searchBox()
  input.value = text
  input.dispatchEvent(new Event('input', { bubbles: true }))
}
/** The rows are drawn and the menu has had its turn (its own highlight, and the one the picker sends) */
const settle = () => sleep(60)
/** The stations of the text are the choice (they answer after 300 ms; the rows of the text before are greyed until then) */
async function stationsOf(text: string) {
  await vi.waitFor(() => expect(stationQueries).toContain(text))
  await vi.waitFor(() => {
    const rows = options().filter(option => said(option).startsWith('Hamburg-'))
    expect(rows).toHaveLength(2)
    expect(rows.every(isChoice)).toBe(true)
  })
  await settle()
}
/** The reader opens the menu: a press on its button */
async function openMenu(wrapper: { find: (selector: string) => { trigger: (event: string) => Promise<unknown> } }) {
  await wrapper.find('button[aria-haspopup="listbox"]').trigger('click')
  await vi.waitFor(() => expect(searchBox()).toBeTruthy())
}

describe('the place field with the DWD stations, while the places arrive after the stations', () => {
  async function openField() {
    const wrapper = await mountSuspended(PlaceField, { props: { label: 'Search', stations: true }, attachTo: document.body })
    onTestFinished(() => wrapper.unmount())
    await openMenu(wrapper)
    return { wrapper }
  }

  it('highlights the first place once it is there, where the reader has not moved the highlight', async () => {
    const release = holdPlaces()
    await openField()
    type('hamburg')
    await vi.waitFor(() => expect(choices()).toHaveLength(2))
    await settle()
    expect(highlighted()).toHaveLength(1)
    expect(highlighted()[0]).toContain('Hamburg-Fuhlsbüttel')
    release()
    await vi.waitFor(() => expect(choices()[0]).toContain('Ort hamburg'))
    await settle()
    expect(highlighted()).toHaveLength(1)
    expect(highlighted()[0]).toContain('Ort hamburg')
  })

  it('keeps the station the reader arrowed to where the places arrive after it (GH-4815)', async () => {
    const release = holdPlaces()
    const { wrapper } = await openField()
    type('hamburg')
    await vi.waitFor(() => expect(choices()).toHaveLength(2))
    await settle()
    press('ArrowDown')
    await settle()
    expect(highlighted()[0]).toContain('Hamburg-Altona')
    release()
    await vi.waitFor(() => expect(choices()).toHaveLength(4))
    await settle()
    expect(highlighted()).toHaveLength(1)
    expect(highlighted()[0]).toContain('Hamburg-Altona')
    press('Enter')
    await vi.waitFor(() => expect(wrapper.emitted('pickStation')).toHaveLength(1))
    expect((wrapper.emitted('pickStation')![0]![0] as { station_id: string }).station_id).toBe('01971')
    expect(wrapper.emitted('pick')).toBeUndefined()
  })

  it('brings the station the reader arrowed to into sight where the places came in front of it', async () => {
    const scrolled = withRowPositions()
    const release = holdPlaces()
    await openField()
    type('hamburg')
    await vi.waitFor(() => expect(choices()).toHaveLength(2))
    await settle()
    press('ArrowDown')
    await settle()
    // (the menu scrolls to the row it highlights itself: what counts is what comes after)
    const before = scrolled.mock.calls.length
    release()
    await vi.waitFor(() => expect(choices()).toHaveLength(4))
    await settle()
    expect(highlighted()[0]).toContain('Hamburg-Altona')
    expect(scrolled.mock.calls.length).toBeGreaterThan(before)
    expect(said(scrolled.mock.calls.at(-1)![0] as Element)).toContain('Hamburg-Altona')
  })

  it('leaves the list where the reader scrolled it, where rows come behind the row the reader is on', async () => {
    const scrolled = withRowPositions()
    const release = holdStations()
    await openField()
    type('hamburg')
    await vi.waitFor(() => expect(choices()[0]).toContain('Ort hamburg'))
    await settle()
    press('ArrowDown')
    await settle()
    expect(highlighted()[0]).toContain('Kreis hamburg')
    // the reader scrolls the list
    const list = document.body.querySelector('[data-slot="viewport"]') as HTMLElement
    list.scrollTop = 40
    const before = scrolled.mock.calls.length
    release()
    await vi.waitFor(() => expect(choices()).toHaveLength(4))
    await settle()
    expect(highlighted()[0]).toContain('Kreis hamburg')
    expect(scrolled.mock.calls.length).toBe(before)
    expect(list.scrollTop).toBe(40)
  })

  it('leaves the list where the reader scrolled it where the highlight is off the reader\'s row and the row is where it was', async () => {
    const scrolled = withRowPositions()
    const release = holdStations()
    await openField()
    type('hamburg')
    await vi.waitFor(() => expect(choices()[0]).toContain('Ort hamburg'))
    await settle()
    press('ArrowDown')
    await settle()
    expect(highlighted()[0]).toContain('Kreis hamburg')
    // the pointer goes over the row that says the stations are looked for, and the reader scrolls
    const looking = options().find(option => !isChoice(option))!
    looking.dispatchEvent(new PointerEvent('pointermove', { bubbles: true, pointerType: 'mouse' }))
    const list = document.body.querySelector('[data-slot="viewport"]') as HTMLElement
    list.scrollTop = 40
    await settle()
    const before = scrolled.mock.calls.length
    release()
    await vi.waitFor(() => expect(choices()).toHaveLength(4))
    await settle()
    expect(scrolled.mock.calls.length).toBe(before)
  })

  it('keeps the highlight of a reader who arrowed away and came back to the first row, which no row text tells', async () => {
    const release = holdPlaces()
    await openField()
    type('hamburg')
    await vi.waitFor(() => expect(choices()).toHaveLength(2))
    await settle()
    press('ArrowDown')
    await settle()
    press('ArrowUp')
    await settle()
    expect(highlighted()[0]).toContain('Hamburg-Fuhlsbüttel')
    release()
    await vi.waitFor(() => expect(choices()).toHaveLength(4))
    await settle()
    expect(highlighted()[0]).toContain('Hamburg-Fuhlsbüttel')
  })

  it('keeps the station the pointer is on', async () => {
    const release = holdPlaces()
    await openField()
    type('hamburg')
    await vi.waitFor(() => expect(choices()).toHaveLength(2))
    await settle()
    const altona = options().find(option => said(option).includes('Hamburg-Altona'))!
    altona.dispatchEvent(new PointerEvent('pointermove', { bubbles: true, pointerType: 'mouse' }))
    await settle()
    expect(highlighted()[0]).toContain('Hamburg-Altona')
    release()
    await vi.waitFor(() => expect(choices()).toHaveLength(4))
    await settle()
    expect(highlighted()[0]).toContain('Hamburg-Altona')
  })

  it('starts over with the first place for a text typed after the reader moved the highlight', async () => {
    await openField()
    type('hamburg')
    await vi.waitFor(() => expect(choices()).toHaveLength(4))
    await settle()
    press('ArrowDown')
    press('ArrowDown')
    await settle()
    expect(highlighted()[0]).not.toContain('Ort hamburg')
    type('hamburger')
    await vi.waitFor(() => expect(choices()[0]).toContain('Ort hamburger'))
    await settle()
    expect(highlighted()[0]).toContain('Ort hamburger')
  })

  it('takes nothing by Enter while the places of the text before are listed greyed, and the first place once they are there (GH-4821)', async () => {
    const { wrapper } = await openField()
    type('hamburg')
    await vi.waitFor(() => expect(choices()).toHaveLength(4))
    // typed over: the places of `hamburg` stay listed, greyed, and the stations of `dresden` are there (the menu highlights the first of them) before the places are
    const release = holdPlaces()
    type('dresden')
    await stationsOf('dresden')
    expect(options().find(option => said(option).startsWith('Ort hamburg'))!.hasAttribute('data-disabled')).toBe(true)
    expect(highlighted()[0]).toContain('Hamburg-Fuhlsbüttel')
    const event = press('Enter')
    await settle()
    expect(event.defaultPrevented).toBe(true)
    expect(wrapper.emitted('pickStation')).toBeUndefined()
    expect(wrapper.emitted('pick')).toBeUndefined()
    release()
    await vi.waitFor(() => expect(choices()[0]).toContain('Ort dresden'))
    await settle()
    expect(highlighted()[0]).toContain('Ort dresden')
    press('Enter')
    await vi.waitFor(() => expect(wrapper.emitted('pick')).toHaveLength(1))
    expect((wrapper.emitted('pick')![0]![0] as { id: string }).id).toBe('P-dresden')
  })

  it('does not count PageDown as a move of the highlight, which the menu does not answer (GH-4821)', async () => {
    const { wrapper } = await openField()
    type('hamburg')
    await vi.waitFor(() => expect(choices()).toHaveLength(4))
    const release = holdPlaces()
    type('dresden')
    await stationsOf('dresden')
    press('PageDown')
    await settle()
    expect(highlighted()[0]).toContain('Hamburg-Fuhlsbüttel')
    press('Enter')
    await settle()
    expect(wrapper.emitted('pickStation')).toBeUndefined()
    release()
  })

  it('starts over where a space is typed, which the menu answers by its own highlight, and the first place is highlighted when the places come', async () => {
    const release = holdPlaces()
    await openField()
    type('hamburg')
    await vi.waitFor(() => expect(choices()).toHaveLength(2))
    await settle()
    press('ArrowDown')
    await settle()
    expect(highlighted()[0]).toContain('Hamburg-Altona')
    type('hamburg ')
    await settle()
    release()
    await vi.waitFor(() => expect(choices()[0]).toContain('Ort hamburg'))
    await settle()
    expect(highlighted()[0]).toContain('Ort hamburg')
  })

  it('keeps the row of an arrow key that the places answer right after, before the key has been read, and takes it by Enter', async () => {
    const release = holdPlaces()
    const { wrapper } = await openField()
    type('hamburg')
    await vi.waitFor(() => expect(choices()).toHaveLength(2))
    await settle()
    // the frame in which the key is read is held back until the places are listed
    const frames: FrameRequestCallback[] = []
    const spy = vi.spyOn(window, 'requestAnimationFrame').mockImplementation((callback) => {
      frames.push(callback)
      return frames.length
    })
    onTestFinished(() => spy.mockRestore())
    press('ArrowDown')
    release()
    await vi.waitFor(() => expect(choices()).toHaveLength(4))
    await settle()
    spy.mockRestore()
    frames.splice(0).forEach(callback => callback(performance.now()))
    await settle()
    expect(highlighted()[0]).toContain('Hamburg-Altona')
    press('Enter')
    await vi.waitFor(() => expect(wrapper.emitted('pickStation')).toHaveLength(1))
    expect((wrapper.emitted('pickStation')![0]![0] as { station_id: string }).station_id).toBe('01971')
  })

  it('takes the station the reader arrowed to by an Enter that follows the key at once, while the places of the text before are listed greyed', async () => {
    const { wrapper } = await openField()
    type('hamburg')
    await vi.waitFor(() => expect(choices()).toHaveLength(4))
    const release = holdPlaces()
    type('dresden')
    await stationsOf('dresden')
    press('ArrowDown')
    press('Enter')
    await vi.waitFor(() => expect(wrapper.emitted('pickStation')).toHaveLength(1))
    expect((wrapper.emitted('pickStation')![0]![0] as { station_id: string }).station_id).toBe('01971')
    release()
  })

  it('does not let a key that moved the highlight for the text before open Enter for the text after, before the key has been read', async () => {
    const { wrapper } = await openField()
    type('hamburg')
    await vi.waitFor(() => expect(choices()).toHaveLength(4))
    const release = holdPlaces()
    const frames: FrameRequestCallback[] = []
    const spy = vi.spyOn(window, 'requestAnimationFrame').mockImplementation((callback) => {
      frames.push(callback)
      return frames.length
    })
    onTestFinished(() => spy.mockRestore())
    press('End')
    type('hamburgs')
    await vi.waitFor(() => expect(options().some(option => said(option).startsWith('Hamburg-') && isChoice(option))).toBe(true))
    await stationsOf('hamburgs')
    expect(highlighted()[0]).toContain('Hamburg-Altona')
    press('Enter')
    await settle()
    expect(wrapper.emitted('pickStation')).toBeUndefined()
    spy.mockRestore()
    frames.splice(0).forEach(callback => callback(performance.now()))
    release()
  })

  it('takes the highlighted station by Enter within the pause where the reader moved to it', async () => {
    const { wrapper } = await openField()
    type('hamburg')
    await vi.waitFor(() => expect(choices()).toHaveLength(4))
    const release = holdPlaces()
    type('dresden')
    await stationsOf('dresden')
    press('ArrowDown')
    await settle()
    press('Enter')
    await vi.waitFor(() => expect(wrapper.emitted('pickStation')).toHaveLength(1))
    release()
  })
})

describe('the station picker that also finds places', () => {
  const station = (station_id: string, name: string) => ({ station_id, name, region: null, latitude: 47.7, longitude: 11.5, elevation: 600 })
  const STATIONS = [station('M0818', 'TEGERNSEE'), station('M0814', 'BAD TOELZ'), station('S1', 'SEEHAUSEN A'), station('S2', 'SEEHAUSEN B')]

  async function openPicker() {
    const wrapper = await mountSuspended(StationPicker as any, { props: { tool: 'forecast', stations: STATIONS, selected: [], places: true }, attachTo: document.body })
    onTestFinished(() => wrapper.unmount())
    await openMenu(wrapper)
    return { wrapper }
  }

  it('heads the stations as forecast stations, or as the caller says (GH-4850)', async () => {
    await openPicker()
    type('bad t')
    await vi.waitFor(() => expect(choices()[0]).toContain('Ort bad t'))
    expect(document.body.textContent).toContain('Forecast stations')
  })

  it('heads the stations with the caller\'s words (GH-4850)', async () => {
    const wrapper = await mountSuspended(StationPicker as any, { props: { tool: 'compare', stations: STATIONS, selected: [], places: true, stationsLabel: 'DWD stations' }, attachTo: document.body })
    onTestFinished(() => wrapper.unmount())
    await openMenu(wrapper)
    type('bad t')
    await vi.waitFor(() => expect(choices()[0]).toContain('Ort bad t'))
    expect(document.body.textContent).toContain('DWD stations')
    expect(document.body.textContent).not.toContain('Forecast stations')
  })

  it('highlights the first place once it is there, for a text that had no places before it as for one that was typed over (GH-4821)', async () => {
    await openPicker()
    // no places before: typed on the empty search
    type('bad t')
    await vi.waitFor(() => expect(choices()[0]).toContain('Ort bad t'))
    await settle()
    expect(highlighted()).toHaveLength(1)
    expect(highlighted()[0]).toContain('Ort bad t')
    // typed over: the places of `bad t` were listed, greyed, and those of `bad to` replace them
    type('bad to')
    await vi.waitFor(() => expect(choices()[0]).toContain('Ort bad to'))
    await settle()
    expect(highlighted()).toHaveLength(1)
    expect(highlighted()[0]).toContain('Ort bad to')
  })

  it('takes the second place by ArrowDown then Enter, however fast the text was typed (GH-4821)', async () => {
    const { wrapper } = await openPicker()
    type('bad t')
    await vi.waitFor(() => expect(choices()[0]).toContain('Ort bad t'))
    await settle()
    press('ArrowDown')
    await settle()
    expect(highlighted()[0]).toContain('Kreis bad t')
    press('Enter')
    await vi.waitFor(() => expect(wrapper.emitted('update:place')).toHaveLength(1))
    expect((wrapper.emitted('update:place')![0]![0] as { id: string }).id).toBe('Q-bad t')
  })

  it('keeps the station of a reader who arrowed away and came back to the first, where the places arrive (GH-4821)', async () => {
    const { wrapper } = await openPicker()
    type('seeh')
    await vi.waitFor(() => expect(choices()).toHaveLength(4))
    // typed over: the places of `seeh` are greyed and the stations are the ones the menu highlights, until the places of `seeha` come
    const release = holdPlaces()
    type('seeha')
    await vi.waitFor(() => expect(placeQueries).toContain('seeha'))
    await settle()
    expect(options().filter(option => !isChoice(option))).toHaveLength(2)
    press('ArrowDown')
    await settle()
    press('ArrowUp')
    await settle()
    expect(highlighted()).toHaveLength(1)
    expect(highlighted()[0]).toContain('SEEHAUSEN A')
    release()
    await vi.waitFor(() => expect(choices()[0]).toContain('Ort seeha'))
    await settle()
    expect(highlighted()).toHaveLength(1)
    expect(highlighted()[0]).toContain('SEEHAUSEN A')
    press('Enter')
    await vi.waitFor(() => expect(wrapper.emitted('update:selected')).toHaveLength(1))
    expect((wrapper.emitted('update:selected')![0]![0] as Array<{ station_id: string }>)[0]!.station_id).toBe('S1')
  })

  it('takes nothing by Enter while the places of the text before are listed greyed, though a station of the text is highlighted (GH-4821)', async () => {
    const { wrapper } = await openPicker()
    type('bad t')
    await vi.waitFor(() => expect(choices()[0]).toContain('Ort bad t'))
    const release = holdPlaces()
    // typed over, and a station still matches: the places of `bad t` are greyed, the menu has put its highlight on the station
    type('bad to')
    await nextTick()
    await settle()
    expect(options().find(option => said(option).startsWith('Ort bad t'))!.hasAttribute('data-disabled')).toBe(true)
    expect(highlighted()[0]).toContain('BAD TOELZ')
    const event = press('Enter')
    await settle()
    expect(event.defaultPrevented).toBe(true)
    expect(wrapper.emitted('update:selected')).toBeUndefined()
    expect(wrapper.emitted('update:place')).toBeUndefined()
    release()
    await vi.waitFor(() => expect(choices()[0]).toContain('Ort bad to'))
    await settle()
    press('Enter')
    await vi.waitFor(() => expect(wrapper.emitted('update:place')).toHaveLength(1))
    expect((wrapper.emitted('update:place')![0]![0] as { id: string }).id).toBe('P-bad to')
  })

  it('keeps the station the reader arrowed to where the places arrive and the list is drawn again with headings (GH-4821)', async () => {
    withLayout()
    const scrolled = withRowPositions()
    const release = holdPlaces()
    const { wrapper } = await openPicker()
    // a text that had no places: a short list of stations only, drawn as a window would
    type('seeh')
    await vi.waitFor(() => expect(choices()).toHaveLength(2))
    await settle()
    press('ArrowDown')
    press('ArrowDown')
    await settle()
    const mine = highlighted()
    expect(mine).toHaveLength(1)
    expect(mine[0]).toContain('SEEHAUSEN B')
    const before = scrolled.mock.calls.length
    release()
    // the places come: the headings make it another list, and the reader's row is the highlight of it, in sight (the list was drawn again under it)
    await vi.waitFor(() => expect(choices()[0]).toContain('Ort seeh'))
    await settle()
    expect(highlighted()).toEqual(mine)
    expect(scrolled.mock.calls.length).toBeGreaterThan(before)
    expect(said(scrolled.mock.calls.at(-1)![0] as Element)).toContain('SEEHAUSEN B')
    press('Enter')
    await vi.waitFor(() => expect(wrapper.emitted('update:selected')).toHaveLength(1))
    expect((wrapper.emitted('update:selected')![0]![0] as Array<{ station_id: string }>)[0]!.station_id).toBe('S2')
  })

  it('highlights the first station where the places of the text before are gone with nothing in their place, so that Enter takes it the second time (GH-4821)', async () => {
    // the list is the virtualised one of the stations again, which a window draws
    withLayout()
    const { wrapper } = await openPicker()
    type('seeh')
    await vi.waitFor(() => expect(choices()[0]).toContain('Ort seeh'))
    const release = holdPlaces()
    // `seehau` has no places: the greyed ones of `seeh` are listed until it is known, and Enter takes nothing
    type('seehau')
    await vi.waitFor(() => expect(placeQueries).toContain('seehau'))
    await settle()
    press('Enter')
    await settle()
    expect(wrapper.emitted('update:selected')).toBeUndefined()
    release()
    await vi.waitFor(() => expect(options().some(option => said(option).startsWith('Ort'))).toBe(false))
    await settle()
    expect(highlighted()).toHaveLength(1)
    expect(highlighted()[0]).toContain('SEEHAUSEN A')
    press('Enter')
    await vi.waitFor(() => expect(wrapper.emitted('update:selected')).toHaveLength(1))
  })

  it('does not count PageDown as a move of the highlight, which the menu does not answer (GH-4821)', async () => {
    const { wrapper } = await openPicker()
    type('seeh')
    await vi.waitFor(() => expect(choices()[0]).toContain('Ort seeh'))
    const release = holdPlaces()
    // a station still matches, the places of `seeh` are greyed and awaited
    type('seeha')
    await vi.waitFor(() => expect(placeQueries).toContain('seeha'))
    await settle()
    press('PageDown')
    await settle()
    expect(highlighted()[0]).toContain('SEEHAUSEN A')
    press('Enter')
    await settle()
    expect(wrapper.emitted('update:selected')).toBeUndefined()
    release()
  })

  it('leaves Enter to the menu where no place is awaited, as before', async () => {
    const { wrapper } = await openPicker()
    type('tegern')
    await vi.waitFor(() => expect(choices()[0]).toContain('Ort tegern'))
    await settle()
    // the reader goes down to the station: not awaited, and a choice
    press('ArrowDown')
    press('ArrowDown')
    await settle()
    expect(highlighted()[0]).toContain('TEGERNSEE')
    press('Enter')
    await vi.waitFor(() => expect(wrapper.emitted('update:selected')).toHaveLength(1))
  })
})
