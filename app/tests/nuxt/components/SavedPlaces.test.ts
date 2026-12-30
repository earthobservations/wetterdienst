import { mountSuspended } from '@nuxt/test-utils/runtime'
import { flushPromises } from '@vue/test-utils'
import { beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest'
import { defineComponent, h } from 'vue'
import { clearNuxtState } from '#app'
import SavedPlaces from '~/components/SavedPlaces.vue'

// The dropdown of the saved places and the panel that manages them (GH-4618): what the menu holds, that it opens and is
// used by keyboard, a full list that asks for the panel, and rename, reorder, default and remove with the
// focus where a keyboard user left it. The menu is teleported to the body.

import { SAVED_PLACES_STORAGE_KEY } from '~/utils/saved-places'

const hamburg = { kind: 'station' as const, name: 'Hamburg-Fuhlsbüttel', region: 'Hamburg', latitude: 53.63, longitude: 10, station: { provider: 'dwd', network: 'observation', id: '01975' } }
const potsdam = { ...hamburg, name: 'Potsdam', region: 'Brandenburg', latitude: 52.38, longitude: 13.06, station: { provider: 'dwd', network: 'observation', id: '03987' } }
const toelz = { kind: 'town' as const, name: 'Bad Tölz', region: 'Bayern, Germany', latitude: 47.761, longitude: 11.5596 }

beforeEach(() => {
  clearNuxtState('saved-places')
  clearNuxtState('saved-places-kept')
  clearNuxtState('saved-places-manage-requested')
  clearNuxtState('saved-places-hosts')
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

  it('is not there while nothing is saved: the Save control is where a place is kept, and a dropdown of none is no use', async () => {
    const { wrapper, list } = await mountPlaces([], [])
    expect(button(wrapper).exists()).toBe(false)
    expect(wrapper.find('[data-testid="saved-places-manage"]').exists()).toBe(false)
    list.save(toelz)
    await vi.waitFor(() => expect(button(wrapper).exists()).toBe(true))
    expect(button(wrapper).text()).toBe('Saved places (1)')
  })

  it('only chooses and manages: it holds the places and Manage, and never an item to save one', async () => {
    const { wrapper } = await mountPlaces([], [hamburg, toelz])
    await openMenu(wrapper)
    expect(labels().some(label => label?.startsWith('Save'))).toBe(false)
    expect(labels()).toHaveLength(3)
    expect(item('Manage saved places')).toBeDefined()
  })

  it('hands the chosen entry over', async () => {
    const { wrapper } = await mountPlaces([], [hamburg, toelz])
    await openMenu(wrapper)
    item('Bad Tölz').click()
    await vi.waitFor(() => expect(wrapper.emitted('choose')).toHaveLength(1))
    expect(wrapper.emitted('choose')![0]![0]).toMatchObject({ name: 'Bad Tölz', kind: 'town' })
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

  it('removes an entry with a notice that has Undo, and puts the focus on the entry that took its place', async () => {
    const { list } = await openPanel()
    action(1, 'remove').focus()
    action(1, 'remove').click()
    await vi.waitFor(() => expect(names()).toEqual(['Hamburg-Fuhlsbüttel', 'Potsdam']))
    // told by the notice, which a screen reader hears; the panel's own status does not say it again
    expect(useToast().toasts.value[0]).toMatchObject({ title: 'Removed: Bad Tölz.' })
    expect(list.places.value).toHaveLength(2)
    expect(document.activeElement).toBe(action(1, 'remove'))
    // the last one: the focus goes to the one before
    action(1, 'remove').click()
    await vi.waitFor(() => expect(names()).toEqual(['Hamburg-Fuhlsbüttel']))
    expect(document.activeElement).toBe(action(0, 'remove'))
  })

  it('puts a removed entry back with Undo, the order and the default as they were', async () => {
    const { list } = await openPanel()
    list.setDefault(list.places.value[1]!.id)
    const before = JSON.stringify(list.places.value)
    action(1, 'remove').click()
    await vi.waitFor(() => expect(names()).toEqual(['Hamburg-Fuhlsbüttel', 'Potsdam']))
    ;(useToast().toasts.value[0]!.actions as Array<{ onClick: () => void }>)[0]!.onClick()
    await vi.waitFor(() => expect(names()).toEqual(['Hamburg-Fuhlsbüttel', 'Bad Tölz', 'Potsdam']))
    expect(JSON.stringify(list.places.value)).toBe(before)
    expect(list.defaultPlace.value?.name).toBe('Bad Tölz')
  })

  it('puts the focus on the Save control of its own place where the page has two (the comparison\'s sides), never on the other one\'s', async () => {
    useSavedPlaces().save(hamburg as never)
    const Host = defineComponent({
      setup: () => () => h('main', [
        h('section', [h('div', { 'data-testid': 'station-picker' }, [h('button', { 'id': 'save-a', 'data-testid': 'save-place' }, 'a')])]),
        h('section', [h('div', { 'data-testid': 'station-picker' }, [h('button', { 'id': 'save-b', 'data-testid': 'save-place' }, 'b'), h(SavedPlaces)])]),
      ]),
    })
    const wrapper = await mountSuspended(Host, { attachTo: document.body })
    onTestFinished(() => wrapper.unmount())
    await wrapper.find('[data-testid="saved-places-manage"]').trigger('click')
    await vi.waitFor(() => expect(rows()).toHaveLength(1))
    action(0, 'remove').click()
    await vi.waitFor(() => expect(wrapper.find('[data-testid="saved-places-panel"]').exists()).toBe(false))
    await vi.waitFor(() => expect(document.activeElement).toBe(wrapper.find('#save-b').element))
  })

  it('gives the focus to the entry that is back where Undo was pressed from the keyboard: the button of the notice went with it', async () => {
    const { wrapper } = await openPanel()
    action(1, 'remove').click()
    await vi.waitFor(() => expect(names()).toEqual(['Hamburg-Fuhlsbüttel', 'Potsdam']))
    document.body.focus()
    ;(useToast().toasts.value[0]!.actions as Array<{ onClick: () => void }>)[0]!.onClick()
    await vi.waitFor(() => expect(names()).toEqual(['Hamburg-Fuhlsbüttel', 'Bad Tölz', 'Potsdam']))
    await vi.waitFor(() => expect(document.activeElement).toBe(action(1, 'remove')))
    expect(wrapper.exists()).toBe(true)
  })

  it('closes where the last entry is removed, and the focus goes where the place can be put back, not into the dropdown that went with the list', async () => {
    const { wrapper, list } = await openPanel([], [hamburg])
    const save = document.createElement('button')
    save.dataset.testid = 'save-place'
    document.body.append(save)
    onTestFinished(() => save.remove())
    action(0, 'remove').focus()
    action(0, 'remove').click()
    await vi.waitFor(() => expect(wrapper.find('[data-testid="saved-places-panel"]').exists()).toBe(false))
    expect(useToast().toasts.value[0]).toMatchObject({ title: 'Removed: Hamburg-Fuhlsbüttel.' })
    // the dropdown, its button and the manage button are gone with the list
    expect(button(wrapper).exists()).toBe(false)
    expect(wrapper.find('[data-testid="saved-places-manage"]').exists()).toBe(false)
    await vi.waitFor(() => expect(document.activeElement).toBe(save))
    expect(list.places.value).toEqual([])
  })

  it('puts the focus on the first control of the place that holds the list where the last entry goes and the page has no Save control: never on the body', async () => {
    clearNuxtState('saved-places')
    clearNuxtState('saved-places-hosts')
    useSavedPlaces().save(hamburg as never)
    const Host = defineComponent({ setup: () => () => h('div', [h('button', { 'id': 'before', 'data-testid': 'before' }, 'before'), h(SavedPlaces)]) })
    const wrapper = await mountSuspended(Host, { attachTo: document.body })
    onTestFinished(() => wrapper.unmount())
    const before = wrapper.find('#before').element
    await wrapper.find('[data-testid="saved-places-manage"]').trigger('click')
    await vi.waitFor(() => expect(rows()).toHaveLength(1))
    action(0, 'remove').focus()
    action(0, 'remove').click()
    await vi.waitFor(() => expect(wrapper.find('[data-testid="saved-places-panel"]').exists()).toBe(false))
    await vi.waitFor(() => expect(document.activeElement).toBe(before))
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

describe('an entry another tab took out, unheard until it is pressed (GH-5330)', () => {
  it.each(['default', 'down'])('says nothing of a press on "%s"', async (action) => {
    const { wrapper } = await mountPlaces([], [hamburg, potsdam])
    await wrapper.find('[data-testid="saved-places-manage"]').trigger('click')
    const stored = JSON.parse(localStorage.getItem(SAVED_PLACES_STORAGE_KEY)!)
    localStorage.setItem(SAVED_PLACES_STORAGE_KEY, JSON.stringify({ ...stored, places: [stored.places[0]] }))
    // the default is the first entry: the press is on a second, which is gone
    const second = wrapper.findAll(`[data-saved-action="${action === 'down' ? 'up' : action}"]`)[1]!
    await second.trigger('click')
    expect(status(wrapper)).toBe('')
    expect(wrapper.findAll('[data-saved-row]')).toHaveLength(1)
  })
})

describe('a Save control that found the list full (GH-4793)', () => {
  it('opens the panel and puts the focus in it', async () => {
    const { wrapper } = await mountPlaces([], [hamburg, toelz])
    expect(wrapper.find('[data-testid="saved-places-panel"]').exists()).toBe(false)
    useSavedPlacesManager().requested.value = true
    await vi.waitFor(() => expect(wrapper.find('[data-testid="saved-places-panel"]').exists()).toBe(true))
    expect(useSavedPlacesManager().requested.value).toBe(false)
    expect(document.activeElement).toBe(wrapper.find('[data-testid="saved-places-panel"]').element)
    expect(useSavedPlacesManager().hosts.value).toBe(1)
  })

  it('opens the panel of a list that starts after the request: the home page, which the request led to', async () => {
    useSavedPlacesManager().requested.value = true
    const { wrapper } = await mountPlaces([], [hamburg])
    await vi.waitFor(() => expect(wrapper.find('[data-testid="saved-places-panel"]').exists()).toBe(true))
    expect(useSavedPlacesManager().requested.value).toBe(false)
  })

  it('is no host once it is gone', async () => {
    const { wrapper } = await mountPlaces([], [hamburg])
    expect(useSavedPlacesManager().hosts.value).toBe(1)
    wrapper.unmount()
    expect(useSavedPlacesManager().hosts.value).toBe(0)
  })
})
