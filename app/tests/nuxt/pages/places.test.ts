import { mountSuspended } from '@nuxt/test-utils/runtime'
import { flushPromises } from '@vue/test-utils'
import { beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest'
import { defineComponent, h } from 'vue'
import { clearNuxtState } from '#app'
import PlacesTool from '~/components/PlacesTool.vue'
import { SAVED_PLACES_MAX, SAVED_PLACES_STORAGE_KEY } from '~/utils/saved-places'

// "My places" (GH-4793): the saved places on one page, to add, rename, reorder, make the default and remove, with the focus where a keyboard user left it. The
// map is Leaflet's and needs a browser with a layout (`tests/e2e/places.spec.ts`): here it is a stand-in that says which places it was given.

vi.mock('~/components/SavedPlacesMap.vue', () => ({
  __esModule: true,
  __isTeleport: false,
  __isKeepAlive: false,
  __isSuspense: false,
  default: defineComponent({
    props: { places: { type: Array, required: true } },
    emits: ['choose'],
    setup: (props, { emit }) => () => h('div', { 'data-testid': 'places-map' }, (props.places as Array<{ id: string, name: string }>).map(place =>
      h('button', { 'data-marker': place.id, 'onClick': () => emit('choose', place.id) }, place.name))),
  }),
}))

const hamburg = { kind: 'station' as const, name: 'Hamburg-Fuhlsbüttel', region: 'Hamburg', latitude: 53.63, longitude: 10, station: { provider: 'dwd', network: 'observation', id: '01975' } }
const potsdam = { ...hamburg, name: 'Potsdam', region: 'Brandenburg', latitude: 52.38, longitude: 13.06, station: { provider: 'dwd', network: 'observation', id: '03987' } }
const toelz = { kind: 'town' as const, name: 'Bad Tölz', region: 'Bayern, Germany', latitude: 47.761, longitude: 11.5596 }
const boston = { kind: 'town' as const, name: 'Boston', region: 'Massachusetts, United States', latitude: 42.36, longitude: -71.06 }

beforeEach(() => {
  localStorage.clear()
  clearNuxtState('saved-places')
  clearNuxtState('saved-places-kept')
  useToast().clear()
})

async function mountTool(saved: unknown[] = [hamburg, toelz, potsdam]) {
  const list = useSavedPlaces()
  for (const place of saved)
    list.save(place as never)
  const wrapper = await mountSuspended(PlacesTool, { attachTo: document.body })
  onTestFinished(() => wrapper.unmount())
  return { wrapper, list }
}
type Wrapper = Awaited<ReturnType<typeof mountTool>>['wrapper']

const names = (wrapper: Wrapper) => wrapper.findAll('article h3').map(heading => heading.text())
const status = (wrapper: Wrapper) => wrapper.find('[data-testid="places-status"]').text()
const menuButton = (wrapper: Wrapper, index: number) => wrapper.findAll('[data-place-menu]')[index]!
const items = () => [...document.body.querySelectorAll<HTMLElement>('[role="menuitem"]')]
const item = (text: string) => items().find(entry => entry.textContent?.trim() === text)!

/** Chooses an item of an entry's menu, opened by the keyboard */
async function choose(wrapper: Wrapper, index: number, label: string) {
  await menuButton(wrapper, index).trigger('keydown', { key: 'Enter' })
  await vi.waitFor(() => expect(items().length).toBeGreaterThan(0))
  item(label).click()
  await vi.waitFor(() => expect(items()).toHaveLength(0))
  await flushPromises()
}

describe('with nothing saved', () => {
  it('says so, offers the search, and loads no map', async () => {
    const { wrapper } = await mountTool([])
    expect(wrapper.find('[data-testid="places-empty"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="place-field"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="places-map"]').exists()).toBe(false)
  })
})

describe('the list', () => {
  it('shows each place with what it is, marks the default, and links to the tools', async () => {
    const { wrapper } = await mountTool()
    expect(names(wrapper)).toEqual(['Hamburg-Fuhlsbüttel', 'Bad Tölz', 'Potsdam'])
    const first = wrapper.findAll('article')[0]!
    expect(first.text()).toContain('default')
    expect(wrapper.findAll('article')[1]!.text()).not.toContain('default')
    expect(wrapper.findAll('article')[1]!.findAll('a').map(link => link.text())).toEqual(['Forecast', 'Map', 'Warnings'])
    expect(wrapper.findAll('article')[1]!.findAll('a')[0]!.attributes('href')).toContain('lat=47.761')
    expect(menuButton(wrapper, 0).attributes('aria-label')).toBe('Actions for Hamburg-Fuhlsbüttel')
  })

  it('links no warnings outside Germany, and never puts the reader\'s own name in an address', async () => {
    const { wrapper, list } = await mountTool([boston])
    list.rename(list.places.value[0]!.id, 'Aunt Jo')
    await flushPromises()
    const links = wrapper.findAll('article a')
    expect(links.map(link => link.text())).toEqual(['Forecast', 'Map'])
    for (const link of links)
      expect(decodeURIComponent(link.attributes('href')!)).not.toContain('Aunt')
  })

  it('moves an entry, says where it is now, and gives the focus to its menu', async () => {
    const { wrapper } = await mountTool()
    await choose(wrapper, 1, 'Move down')
    expect(names(wrapper)).toEqual(['Hamburg-Fuhlsbüttel', 'Potsdam', 'Bad Tölz'])
    expect(status(wrapper)).toBe('Bad Tölz is now number 3 of 3.')
    await vi.waitFor(() => expect(document.activeElement).toBe(menuButton(wrapper, 2).element))
  })

  it('cannot move the first up or the last down', async () => {
    const { wrapper } = await mountTool()
    await menuButton(wrapper, 0).trigger('keydown', { key: 'Enter' })
    await vi.waitFor(() => expect(items().length).toBeGreaterThan(0))
    expect(item('Move up').getAttribute('aria-disabled')).toBe('true')
    expect(item('Move down').getAttribute('aria-disabled')).toBeNull()
    expect(item('Make default').getAttribute('aria-disabled')).toBe('true')
  })

  it('makes an entry the default', async () => {
    const { wrapper, list } = await mountTool()
    await choose(wrapper, 2, 'Make default')
    expect(list.defaultPlace.value?.name).toBe('Potsdam')
    expect(status(wrapper)).toBe('Potsdam is now the default.')
    expect(wrapper.findAll('article')[2]!.text()).toContain('default')
  })

  it('renames an entry and keeps it, with the focus back on its menu', async () => {
    const { wrapper } = await mountTool()
    await choose(wrapper, 1, 'Rename')
    const field = wrapper.find('article input')
    expect(field.attributes('aria-label')).toBe('New name for Bad Tölz')
    await field.setValue('The mountains')
    await wrapper.find('article form').trigger('submit')
    await flushPromises()
    expect(names(wrapper)[1]).toBe('The mountains')
    expect(status(wrapper)).toBe('Renamed to The mountains.')
    expect(localStorage.getItem(SAVED_PLACES_STORAGE_KEY)).toContain('The mountains')
    await vi.waitFor(() => expect(document.activeElement).toBe(menuButton(wrapper, 1).element))
  })

  it('does not rename to nothing, and Escape leaves the name as it was', async () => {
    const { wrapper, list } = await mountTool()
    await choose(wrapper, 0, 'Rename')
    await wrapper.find('article input').setValue('  ')
    expect(wrapper.find('article button[type="submit"]').attributes('disabled')).toBeDefined()
    await wrapper.find('article form').trigger('keydown', { key: 'Escape' })
    await flushPromises()
    expect(wrapper.find('article input').exists()).toBe(false)
    expect(list.places.value[0]!.name).toBe('Hamburg-Fuhlsbüttel')
  })

  it('removes with a notice whose Undo puts the order and the default back', async () => {
    const { wrapper, list } = await mountTool()
    list.setDefault(list.places.value[1]!.id)
    const before = JSON.stringify(list.places.value)
    await choose(wrapper, 1, 'Remove')
    expect(names(wrapper)).toEqual(['Hamburg-Fuhlsbüttel', 'Potsdam'])
    expect(useToast().toasts.value[0]).toMatchObject({ title: 'Removed: Bad Tölz.' })
    await vi.waitFor(() => expect(document.activeElement).toBe(menuButton(wrapper, 1).element))
    ;(useToast().toasts.value[0]!.actions as Array<{ onClick: () => void }>)[0]!.onClick()
    await flushPromises()
    expect(JSON.stringify(list.places.value)).toBe(before)
    expect(list.defaultPlace.value?.name).toBe('Bad Tölz')
  })

  it('gives the focus to the search where the last place goes', async () => {
    const { wrapper } = await mountTool([hamburg])
    await choose(wrapper, 0, 'Remove')
    await vi.waitFor(() => expect(document.activeElement).toBe(wrapper.find('[data-testid="place-field"]').element))
    expect(wrapper.find('[data-testid="places-empty"]').exists()).toBe(true)
  })

  it('brings the entry of a chosen marker into view with the focus', async () => {
    const { wrapper, list } = await mountTool()
    await vi.waitFor(() => expect(wrapper.find('[data-marker]').exists()).toBe(true))
    await wrapper.find(`[data-marker="${list.places.value[2]!.id}"]`).trigger('click')
    expect(document.activeElement).toBe(wrapper.findAll('article')[2]!.element)
  })

  it('has no search where the list is full, and says why', async () => {
    const { wrapper } = await mountTool(Array.from({ length: SAVED_PLACES_MAX }, (_, index) => ({ kind: 'town', name: `Town ${index}`, region: null, latitude: 40 + index, longitude: 10 })))
    expect(wrapper.find('[data-testid="place-field"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="places-full"]').text()).toContain('10')
  })

  it('says where the browser keeps nothing', async () => {
    const refuse = () => {
      throw new Error('full')
    }
    const { wrapper, list } = await mountTool()
    expect(wrapper.find('[data-testid="places-not-kept"]').exists()).toBe(false)
    vi.stubGlobal('localStorage', { getItem: refuse, setItem: refuse, removeItem: refuse })
    onTestFinished(() => {
      vi.unstubAllGlobals()
    })
    await choose(wrapper, 0, 'Move down')
    expect(list.kept.value).toBe(false)
    expect(wrapper.find('[data-testid="places-not-kept"]').exists()).toBe(true)
    expect(names(wrapper)[0]).toBe('Bad Tölz')
  })

  it('follows what another tab does', async () => {
    const { wrapper } = await mountTool()
    const stored = JSON.parse(localStorage.getItem(SAVED_PLACES_STORAGE_KEY)!)
    localStorage.setItem(SAVED_PLACES_STORAGE_KEY, JSON.stringify({ ...stored, places: [stored.places[2]] }))
    window.dispatchEvent(new StorageEvent('storage', { key: SAVED_PLACES_STORAGE_KEY }))
    await flushPromises()
    expect(names(wrapper)).toEqual(['Potsdam'])
  })

  const pressUndo = async () => {
    ;(useToast().toasts.value[0]!.actions as Array<{ onClick: () => void }>)[0]!.onClick()
    await flushPromises()
  }

  it('keeps the focus in the list where an Undo finds no room', async () => {
    const towns = Array.from({ length: SAVED_PLACES_MAX }, (_, index) => ({ kind: 'town' as const, name: `Town ${index}`, region: null, latitude: 40 + index, longitude: 10 }))
    const { wrapper, list } = await mountTool(towns)
    await choose(wrapper, 3, 'Remove')
    list.save(toelz)
    await flushPromises()
    ;(document.activeElement as HTMLElement).blur()
    await pressUndo()
    await vi.waitFor(() => expect(document.activeElement).toBe(menuButton(wrapper, 0).element))
  })

  it('gives the focus to the name being changed where the removal leaves its entry next', async () => {
    const { wrapper } = await mountTool([hamburg, toelz])
    await choose(wrapper, 0, 'Rename')
    await choose(wrapper, 0, 'Remove')
    await vi.waitFor(() => expect(document.activeElement).toBe(wrapper.find('article input').element))
  })

  it('stops saying what another tab has undone', async () => {
    const { wrapper } = await mountTool()
    await choose(wrapper, 2, 'Make default')
    expect(status(wrapper)).toBe('Potsdam is now the default.')
    const stored = JSON.parse(localStorage.getItem(SAVED_PLACES_STORAGE_KEY)!)
    localStorage.setItem(SAVED_PLACES_STORAGE_KEY, JSON.stringify({ ...stored, default: stored.places[0].id }))
    window.dispatchEvent(new StorageEvent('storage', { key: SAVED_PLACES_STORAGE_KEY }))
    await flushPromises()
    expect(status(wrapper)).toBe('')
  })
})
