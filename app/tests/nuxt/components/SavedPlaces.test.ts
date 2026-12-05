import { mountSuspended } from '@nuxt/test-utils/runtime'
import { flushPromises } from '@vue/test-utils'
import { beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest'
import { clearNuxtState } from '#app'
import SavedPlaces from '~/components/SavedPlaces.vue'
import { SAVED_PLACES_MAX } from '~/utils/saved-places'

// The dropdown of the saved places and the panel that manages them (GH-4618): what the menu holds, that it opens and is
// used by keyboard, saving what is shown, a full list told in words, and rename, reorder, default and remove with the
// focus where a keyboard user left it. The menu is teleported to the body.

const hamburg = { kind: 'station' as const, name: 'Hamburg-Fuhlsbüttel', region: 'Hamburg', latitude: 53.63, longitude: 10, station: { provider: 'dwd', network: 'observation', id: '01975' } }
const potsdam = { ...hamburg, name: 'Potsdam', region: 'Brandenburg', latitude: 52.38, longitude: 13.06, station: { provider: 'dwd', network: 'observation', id: '03987' } }
const toelz = { kind: 'town' as const, name: 'Bad Tölz', region: 'Bayern, Germany', latitude: 47.761, longitude: 11.5596 }
const town = (index: number) => ({ kind: 'town' as const, name: `Town ${index}`, region: null, latitude: 40 + index, longitude: 10 })

beforeEach(() => {
  clearNuxtState('saved-places')
})

async function mountPlaces(candidates: unknown[] = [], saved: unknown[] = []) {
  const list = useSavedPlaces()
  for (const place of saved)
    list.save(place as never)
  const wrapper = await mountSuspended(SavedPlaces, { props: { candidates: candidates as never }, attachTo: document.body })
  onTestFinished(() => wrapper.unmount())
  return { wrapper, list }
}

const button = (wrapper: Awaited<ReturnType<typeof mountPlaces>>['wrapper']) => wrapper.find('[data-testid="saved-places-button"]')
const status = (wrapper: Awaited<ReturnType<typeof mountPlaces>>['wrapper']) => wrapper.find('[data-testid="saved-places-status"]').text()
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

  it('says so where nothing is saved, offers no management, and offers to save what is shown', async () => {
    const { wrapper } = await mountPlaces([toelz])
    expect(wrapper.find('[data-testid="saved-places-manage"]').exists()).toBe(false)
    await openMenu(wrapper)
    expect(labels().some(label => label?.includes('No places saved yet'))).toBe(true)
    expect(item('No places saved yet').getAttribute('aria-disabled')).toBe('true')
    expect(item('Save Bad Tölz')).toBeDefined()
    expect(item('Manage saved places').getAttribute('aria-disabled') ?? item('Manage saved places').getAttribute('data-disabled')).not.toBeNull()
  })

  it('hands the chosen entry over', async () => {
    const { wrapper } = await mountPlaces([], [hamburg, toelz])
    await openMenu(wrapper)
    item('Bad Tölz').click()
    await vi.waitFor(() => expect(wrapper.emitted('choose')).toHaveLength(1))
    expect(wrapper.emitted('choose')![0]![0]).toMatchObject({ name: 'Bad Tölz', kind: 'town' })
  })

  it('saves a place that is shown, tells it, and no longer offers it', async () => {
    const { wrapper, list } = await mountPlaces([toelz, hamburg], [hamburg])
    await openMenu(wrapper)
    // the station is saved already: only the town is offered
    expect(labels().some(label => label?.startsWith('Save Hamburg'))).toBe(false)
    item('Save Bad Tölz').click()
    await vi.waitFor(() => expect(status(wrapper)).toBe('Saved: Bad Tölz.'))
    expect(list.places.value.map(place => place.name)).toEqual(['Hamburg-Fuhlsbüttel', 'Bad Tölz'])
    expect(button(wrapper).text()).toBe('Saved places (2)')
  })

  it('tells the reader in words that the list is full, and drops nothing', async () => {
    const { wrapper, list } = await mountPlaces([toelz], Array.from({ length: SAVED_PLACES_MAX }, (_, index) => town(index)))
    const before = list.places.value.map(place => place.id)
    await openMenu(wrapper)
    item('Save Bad Tölz').click()
    await vi.waitFor(() => expect(status(wrapper)).toBe(`The list is full: ${SAVED_PLACES_MAX} places are saved. Remove one to save another.`))
    expect(list.places.value.map(place => place.id)).toEqual(before)
  })
})

describe('the panel that manages the list', () => {
  const rows = () => [...document.body.querySelectorAll<HTMLElement>('[data-saved-row]')]
  const action = (row: number, name: string) => rows()[row]!.querySelector<HTMLButtonElement>(`[data-saved-action="${name}"]`)!
  const names = () => rows().map(row => row.querySelector('.font-medium')?.textContent?.trim() ?? row.querySelector('input')?.value)

  async function openPanel(candidates: unknown[] = [], saved: unknown[] = [hamburg, toelz, potsdam]) {
    const mounted = await mountPlaces(candidates, saved)
    await mounted.wrapper.find('[data-testid="saved-places-manage"]').trigger('click')
    await vi.waitFor(() => expect(rows()).toHaveLength(saved.length))
    return mounted
  }

  it('is a disclosure: the button says whether it is open and what it controls, and Escape closes it with the focus back on the button', async () => {
    const { wrapper } = await mountPlaces([], [hamburg])
    const manage = wrapper.find('[data-testid="saved-places-manage"]')
    expect(manage.attributes('aria-expanded')).toBe('false')
    await manage.trigger('click')
    expect(manage.attributes('aria-expanded')).toBe('true')
    const panel = wrapper.find('[data-testid="saved-places-panel"]')
    expect(manage.attributes('aria-controls')).toBe(panel.attributes('id'))
    await panel.trigger('keydown', { key: 'Escape' })
    expect(wrapper.find('[data-testid="saved-places-panel"]').exists()).toBe(false)
    expect(manage.attributes('aria-expanded')).toBe('false')
  })

  it('labels every control with the name of its entry', async () => {
    await openPanel()
    const labelsOf = [...rows()[0]!.querySelectorAll('button')].map(control => control.getAttribute('aria-label'))
    expect(labelsOf).toEqual([
      'Move Hamburg-Fuhlsbüttel up',
      'Move Hamburg-Fuhlsbüttel down',
      'Hamburg-Fuhlsbüttel is the default',
      'Rename Hamburg-Fuhlsbüttel',
      'Remove Hamburg-Fuhlsbüttel',
    ])
    expect(action(1, 'default').getAttribute('aria-label')).toBe('Make Bad Tölz the default')
    expect(action(0, 'default').getAttribute('aria-pressed')).toBe('true')
    expect(action(1, 'default').getAttribute('aria-pressed')).toBe('false')
  })

  it('moves an entry, tells where it is now, and keeps the focus on the control that was used', async () => {
    const { wrapper } = await openPanel()
    action(1, 'down').focus()
    action(1, 'down').click()
    await vi.waitFor(() => expect(names()).toEqual(['Hamburg-Fuhlsbüttel', 'Potsdam', 'Bad Tölz']))
    expect(status(wrapper)).toBe('Bad Tölz is now number 3 of 3.')
    // the entry is at the end now: its control is disabled, and the focus is on the other one, not lost
    expect(action(2, 'down').disabled).toBe(true)
    expect(document.activeElement).toBe(action(2, 'up'))
    expect(action(0, 'up').disabled).toBe(true)
  })

  it('makes an entry the default and tells it', async () => {
    const { wrapper, list } = await openPanel()
    action(2, 'default').click()
    await vi.waitFor(() => expect(status(wrapper)).toBe('Potsdam is now the default.'))
    expect(list.defaultPlace.value?.name).toBe('Potsdam')
    expect(action(2, 'default').getAttribute('aria-pressed')).toBe('true')
    expect(action(0, 'default').getAttribute('aria-pressed')).toBe('false')
  })

  it('renames an entry in a field that is labelled, with Enter, and returns the focus to the control', async () => {
    const { wrapper, list } = await openPanel()
    action(1, 'rename').click()
    await vi.waitFor(() => expect(document.body.querySelector('input[data-saved-rename]')).not.toBeNull())
    const field = document.body.querySelector<HTMLInputElement>('input[data-saved-rename]')!
    expect(field.getAttribute('aria-label')).toBe('New name for Bad Tölz')
    expect(field.value).toBe('Bad Tölz')
    field.value = 'The mountains'
    field.dispatchEvent(new Event('input', { bubbles: true }))
    field.closest('form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }))
    await vi.waitFor(() => expect(list.places.value[1]!.name).toBe('The mountains'))
    expect(status(wrapper)).toBe('Renamed to The mountains.')
    await vi.waitFor(() => expect(document.activeElement).toBe(action(1, 'rename')))
  })

  it('does not rename to nothing, and Escape leaves the name as it was', async () => {
    const { list } = await openPanel()
    action(0, 'rename').click()
    await vi.waitFor(() => expect(document.body.querySelector('input[data-saved-rename]')).not.toBeNull())
    const field = document.body.querySelector<HTMLInputElement>('input[data-saved-rename]')!
    field.value = '   '
    field.dispatchEvent(new Event('input', { bubbles: true }))
    const submit = document.body.querySelector<HTMLButtonElement>('form button[type="submit"]')!
    await vi.waitFor(() => expect(submit.disabled).toBe(true))
    field.closest('form')!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    await vi.waitFor(() => expect(document.body.querySelector('input[data-saved-rename]')).toBeNull())
    expect(list.places.value[0]!.name).toBe('Hamburg-Fuhlsbüttel')
  })

  it('removes an entry, tells it, and puts the focus on the entry that took its place', async () => {
    const { wrapper, list } = await openPanel()
    action(1, 'remove').focus()
    action(1, 'remove').click()
    await vi.waitFor(() => expect(names()).toEqual(['Hamburg-Fuhlsbüttel', 'Potsdam']))
    expect(status(wrapper)).toBe('Removed: Bad Tölz.')
    expect(list.places.value).toHaveLength(2)
    expect(document.activeElement).toBe(action(1, 'remove'))
    // the last one: the focus goes to the one before
    action(1, 'remove').click()
    await vi.waitFor(() => expect(names()).toEqual(['Hamburg-Fuhlsbüttel']))
    expect(document.activeElement).toBe(action(0, 'remove'))
  })

  it('closes where the last entry is removed, with the focus on the dropdown\'s button: the button of the panel is gone with the entry', async () => {
    const { wrapper } = await openPanel([], [hamburg])
    action(0, 'remove').focus()
    action(0, 'remove').click()
    await vi.waitFor(() => expect(wrapper.find('[data-testid="saved-places-panel"]').exists()).toBe(false))
    expect(status(wrapper)).toBe('Removed: Hamburg-Fuhlsbüttel.')
    expect(button(wrapper).text()).toBe('Saved places (0)')
    // the focus is somewhere that is still there, and it is the button that remains
    await vi.waitFor(() => expect(document.activeElement).toBe(button(wrapper).element))
    expect(wrapper.find('[data-testid="saved-places-manage"]').exists()).toBe(false)
  })

  it('announces nothing where the entry that is the default is made the default again, and nothing changes', async () => {
    const { wrapper, list } = await openPanel()
    action(0, 'default').click()
    await flushPromises()
    expect(status(wrapper)).toBe('')
    expect(list.defaultPlace.value?.name).toBe('Hamburg-Fuhlsbüttel')
    // another entry is announced, and is the default
    action(1, 'default').click()
    await vi.waitFor(() => expect(status(wrapper)).toBe('Bad Tölz is now the default.'))
    // and pressing it again says nothing more: the status is as it was, not told afresh
    action(1, 'default').click()
    await flushPromises()
    expect(status(wrapper)).toBe('Bad Tölz is now the default.')
    expect(list.defaultPlace.value?.name).toBe('Bad Tölz')
  })
})
