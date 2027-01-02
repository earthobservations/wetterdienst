import { mountSuspended } from '@nuxt/test-utils/runtime'
import { beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest'
import { clearNuxtState } from '#app'
import SavedPlaces from '~/components/SavedPlaces.vue'

// The dropdown of the saved places (GH-4618): what the menu holds, that it opens and is used by keyboard, and that it links to "My places" (GH-4793), where the
// list is managed (`tests/nuxt/pages/places.test.ts`). The menu is teleported to the body.

const hamburg = { kind: 'station' as const, name: 'Hamburg-Fuhlsbüttel', region: 'Hamburg', latitude: 53.63, longitude: 10, station: { provider: 'dwd', network: 'observation', id: '01975' } }
const toelz = { kind: 'town' as const, name: 'Bad Tölz', region: 'Bayern, Germany', latitude: 47.761, longitude: 11.5596 }

beforeEach(() => {
  clearNuxtState('saved-places')
  clearNuxtState('saved-places-kept')
  useToast().clear()
})

async function mountPlaces(_unused: unknown[] = [], saved: unknown[] = []) {
  const list = useSavedPlaces()
  for (const place of saved)
    list.save(place as never)
  const wrapper = await mountSuspended(SavedPlaces, { attachTo: document.body })
  onTestFinished(() => wrapper.unmount())
  return { wrapper, list }
}

const button = (wrapper: Awaited<ReturnType<typeof mountPlaces>>['wrapper']) => wrapper.find('[data-testid="saved-places-button"]')
const items = () => [...document.body.querySelectorAll<HTMLElement>('[role="menuitem"]')]
const labels = () => items().map(item => item.textContent?.replace(/\s+/g, ' ').trim())

/** Opens the menu by the keyboard, as a keyboard user does */
async function openMenu(wrapper: Awaited<ReturnType<typeof mountPlaces>>['wrapper']) {
  await button(wrapper).trigger('keydown', { key: 'Enter' })
  await vi.waitFor(() => expect(items().length).toBeGreaterThan(0))
}
const item = (text: string) => items().find(entry => entry.textContent?.includes(text))!

describe('the dropdown', () => {
  it('is a labelled button that says how many places are saved, and opens a menu by the keyboard', async () => {
    const { wrapper } = await mountPlaces([], [hamburg, toelz])
    expect(button(wrapper).text()).toBe('Saved places (2)')
    expect(button(wrapper).attributes('aria-haspopup')).toBe('menu')
    await openMenu(wrapper)
    expect(document.body.querySelector('[role="menu"]')).not.toBeNull()
  })

  it('lists the places in the reader\'s order, each with what it is, and marks the default', async () => {
    const { wrapper } = await mountPlaces([], [hamburg, toelz])
    await openMenu(wrapper)
    const entries = labels()
    expect(entries[0]).toContain('Hamburg-Fuhlsbüttel')
    expect(entries[0]).toContain('Station of dwd/observation')
    expect(entries[0]).toContain('default')
    expect(entries[1]).toContain('Bad Tölz')
    expect(entries[1]).toContain('Place')
    expect(entries[1]).not.toContain('default')
  })

  it('is not there while nothing is saved: the Save control is where a place is kept, and a dropdown of none is no use', async () => {
    const { wrapper, list } = await mountPlaces([], [])
    expect(button(wrapper).exists()).toBe(false)
    list.save(toelz)
    await vi.waitFor(() => expect(button(wrapper).exists()).toBe(true))
    expect(button(wrapper).text()).toBe('Saved places (1)')
  })

  it('only chooses: it holds the places and the link to "My places", and never an item to save or manage one', async () => {
    const { wrapper } = await mountPlaces([], [hamburg, toelz])
    await openMenu(wrapper)
    expect(labels().some(label => label?.startsWith('Save'))).toBe(false)
    expect(labels()).toHaveLength(3)
    expect(item('My places').getAttribute('href')).toBe('/places')
  })

  it('hands the chosen entry over', async () => {
    const { wrapper } = await mountPlaces([], [hamburg, toelz])
    await openMenu(wrapper)
    item('Bad Tölz').click()
    await vi.waitFor(() => expect(wrapper.emitted('choose')).toHaveLength(1))
    expect(wrapper.emitted('choose')![0]![0]).toMatchObject({ name: 'Bad Tölz', kind: 'town' })
  })
})
