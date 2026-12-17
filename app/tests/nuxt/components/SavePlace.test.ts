import { mountSuspended } from '@nuxt/test-utils/runtime'
import { flushPromises } from '@vue/test-utils'
import { beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest'
import { clearNuxtState } from '#app'
import SavePlace from '~/components/SavePlace.vue'
import { SAVED_PLACES_MAX } from '~/utils/saved-places'

// The Save control (GH-4793): a star with a word beside the name of what is shown. One press keeps the place, the next takes it out, each with a
// notice that has Undo, and Undo puts the list back as it was. Where what is shown stands for a place that is kept already it says "Saved".

const toelz = { kind: 'town' as const, name: 'Bad Tölz', origin: 'Bad Tölz', region: 'Bayern, Germany', latitude: 47.761, longitude: 11.5596 }
const hamburg = { kind: 'station' as const, name: 'Hamburg-Fuhlsbüttel', origin: 'Hamburg-Fuhlsbüttel', region: 'Hamburg', latitude: 53.6332, longitude: 9.9881, station: { provider: 'dwd', network: 'observation', id: '01975' } }
const town = (index: number) => ({ kind: 'town' as const, name: `Town ${index}`, region: null, latitude: 40 + index, longitude: 10 })

beforeEach(() => {
  clearNuxtState('saved-places')
  clearNuxtState('saved-places-kept')
  clearNuxtState('saved-places-manage-requested')
  useToast().clear()
})

async function mountControl(draft: unknown, saved: unknown[] = []) {
  const list = useSavedPlaces()
  for (const place of saved)
    list.save(place as never)
  const wrapper = await mountSuspended(SavePlace, { props: { draft: draft as never }, attachTo: document.body })
  onTestFinished(() => wrapper.unmount())
  return { wrapper, list }
}
const control = (wrapper: Awaited<ReturnType<typeof mountControl>>['wrapper']) => wrapper.find('[data-testid="save-place"]')
const toasts = () => useToast().toasts.value
/** The notice's Undo, which is pressed as its button is */
const undo = () => (toasts()[0]!.actions as Array<{ onClick: () => void }>)[0]!.onClick()

describe('what it shows', () => {
  it('is a button that says "Save place" with an outline star, and what a press does is its description', async () => {
    const { wrapper } = await mountControl(toelz)
    const button = control(wrapper)
    expect(button.element.tagName).toBe('BUTTON')
    expect(button.text()).toBe('Save place')
    expect(button.attributes('aria-label')).toBe('Save place: Bad Tölz')
    expect(button.attributes('data-saved')).toBe('false')
    expect(button.find('.i-ph\\:star').exists()).toBe(true)
    const description = wrapper.find(`#${button.attributes('aria-describedby')}`)
    expect(description.text()).toBe('Keeps it in this browser only.')
    // the word changes with the state, so the name says it: no `aria-pressed` that would tell the state twice
    expect(button.attributes('aria-pressed')).toBeUndefined()
  })

  it('says "Saved" where the place is in the list, and what a press does then', async () => {
    const { wrapper } = await mountControl(toelz, [toelz])
    const button = control(wrapper)
    expect(button.text()).toBe('Saved')
    expect(button.attributes('aria-label')).toBe('Saved: Bad Tölz')
    expect(button.attributes('data-saved')).toBe('true')
    expect(button.find('.i-ph\\:star-fill').exists()).toBe(true)
    expect(wrapper.find(`#${button.attributes('aria-describedby')}`).text()).toBe('Press to take it out of your saved places.')
  })

  it('is not drawn where there is nothing that could be a place', async () => {
    const { wrapper } = await mountControl(null)
    expect(control(wrapper).exists()).toBe(false)
  })

  it('is a target of 44 px, and is named by the entry\'s own name where a station stands for a renamed place', async () => {
    const { wrapper, list } = await mountControl({ ...hamburg, station: { provider: 'dwd', network: 'mosmix', id: '10147' }, latitude: 53.6335 }, [hamburg])
    list.rename(list.places.value[0]!.id, 'Home')
    await flushPromises()
    expect(control(wrapper).text()).toBe('Saved')
    expect(control(wrapper).attributes('aria-label')).toBe('Saved: Home')
    expect(control(wrapper).classes()).toContain('min-h-11')
    expect(control(wrapper).classes()).toContain('min-w-11')
  })
})

describe('the name the entry has', () => {
  it('is Saved for the town of a renamed entry: the town is told by its own name, and no second entry is offered', async () => {
    const { wrapper, list } = await mountControl(toelz, [toelz])
    list.rename(list.places.value[0]!.id, 'The mountains')
    await flushPromises()
    expect(control(wrapper).text()).toBe('Saved')
    expect(control(wrapper).attributes('aria-label')).toBe('Saved: The mountains')
  })

  it('keeps the own name of the place with the entry, so that a rename leaves what tells it from the others', async () => {
    const { wrapper, list } = await mountControl(toelz)
    await control(wrapper).trigger('click')
    list.rename(list.places.value[0]!.id, 'Work')
    expect(list.places.value[0]).toMatchObject({ name: 'Work', origin: 'Bad Tölz' })
  })
})

describe('a press', () => {
  it('keeps the place, says so in a notice with Undo, and the next press takes it out again, with its own', async () => {
    const { wrapper, list } = await mountControl(toelz)
    await control(wrapper).trigger('click')
    expect(list.places.value.map(place => place.name)).toEqual(['Bad Tölz'])
    expect(control(wrapper).text()).toBe('Saved')
    expect(toasts()).toHaveLength(1)
    expect(toasts()[0]).toMatchObject({ title: 'Saved: Bad Tölz.', description: 'Kept in this browser only.', type: 'background' })
    expect((toasts()[0]!.actions as Array<{ label: string }>).map(action => action.label)).toEqual(['Undo'])
    await control(wrapper).trigger('click')
    expect(list.places.value).toEqual([])
    expect(control(wrapper).text()).toBe('Save place')
    // one notice at a time: the latest replaces the one before
    expect(toasts()).toHaveLength(1)
    expect(toasts()[0]).toMatchObject({ title: 'Removed: Bad Tölz.' })
  })

  it('restarts the notice for every change: a second change within the first one\'s time does not keep its close timer', async () => {
    const { wrapper } = await mountControl(toelz)
    await control(wrapper).trigger('click')
    const first = toasts()[0]!.duration
    await control(wrapper).trigger('click')
    const second = toasts()[0]!.duration
    // the toaster restarts the timer of a toast only where its duration changes
    expect(second).not.toBe(first)
    expect(toasts()).toHaveLength(1)
    expect(Math.abs(second! - first!)).toBe(1)
  })

  it('has a toast of its own where the one before is closed and about to be dropped: a notice merged into it would go with it', async () => {
    const { wrapper } = await mountControl(toelz)
    await control(wrapper).trigger('click')
    const firstId = toasts()[0]!.id
    toasts()[0]!.open = false
    await control(wrapper).trigger('click')
    await flushPromises()
    const open = toasts().filter(one => one.open !== false)
    expect(open).toHaveLength(1)
    expect(open[0]!.id).not.toBe(firstId)
    expect(open[0]).toMatchObject({ title: 'Removed: Bad Tölz.' })
  })

  it('is undone: a save is taken out again, and the notice says so without a button', async () => {
    const { wrapper, list } = await mountControl(toelz, [hamburg])
    await control(wrapper).trigger('click')
    expect(list.places.value).toHaveLength(2)
    undo()
    await flushPromises()
    expect(list.places.value.map(place => place.name)).toEqual(['Hamburg-Fuhlsbüttel'])
    expect(control(wrapper).text()).toBe('Save place')
    expect(toasts()[0]).toMatchObject({ title: 'Removed: Bad Tölz.', actions: [] })
  })

  it('is undone: a removal is put back exactly, the order and the default as they were', async () => {
    const { wrapper, list } = await mountControl(toelz, [hamburg, toelz, town(1)])
    list.setDefault(list.places.value[1]!.id)
    const before = JSON.stringify(list.places.value)
    expect(control(wrapper).text()).toBe('Saved')
    await control(wrapper).trigger('click')
    expect(list.places.value.map(place => place.name)).toEqual(['Hamburg-Fuhlsbüttel', 'Town 1'])
    undo()
    await flushPromises()
    expect(JSON.stringify(list.places.value)).toBe(before)
    expect(list.defaultPlace.value?.name).toBe('Bad Tölz')
    expect(toasts()[0]).toMatchObject({ title: 'Put back: Bad Tölz.', actions: [] })
  })

  it('takes out the one entry that is the place, and not the town that was saved apart with it as its nearest station', async () => {
    const station = { kind: 'station' as const, name: 'Kiel-Holtenau', region: null, latitude: 54.3776, longitude: 10.1424, station: { provider: 'dwd', network: 'observation', id: '02564' } }
    const kiel = { kind: 'town' as const, name: 'Home', origin: 'Kiel', region: 'Schleswig-Holstein', latitude: 54.32, longitude: 10.14, nearest: { id: '02564', name: 'Kiel-Holtenau', latitude: 54.3776, longitude: 10.1424, distanceKm: 6 } }
    // the station first, then the town that has it as its nearest: saving allows it, since a town shown is not stood for by a station
    const { wrapper, list } = await mountControl({ ...station, origin: 'Kiel-Holtenau' }, [station, kiel])
    expect(list.places.value).toHaveLength(2)
    await control(wrapper).trigger('click')
    expect(list.places.value.map(place => place.name)).toEqual(['Home'])
    expect(toasts()[0]).toMatchObject({ title: 'Removed: Kiel-Holtenau.' })
    // what is left still keeps the place, and says so
    expect(control(wrapper).text()).toBe('Saved')
    undo()
    await flushPromises()
    expect(list.places.value.map(place => place.name)).toEqual(['Kiel-Holtenau', 'Home'])
  })

  it('gives the focus back to the control after an Undo, so that a keyboard user is not left on a button that went with the notice', async () => {
    const { wrapper } = await mountControl(toelz, [toelz])
    await control(wrapper).trigger('click')
    document.body.focus()
    undo()
    await flushPromises()
    expect(document.activeElement).toBe(control(wrapper).element)
  })

  it('says in words that the list is full, with a way to manage it, and keeps and drops nothing', async () => {
    const { wrapper, list } = await mountControl(toelz, Array.from({ length: SAVED_PLACES_MAX }, (_, index) => town(index)))
    const before = list.places.value.map(place => place.id)
    await control(wrapper).trigger('click')
    expect(list.places.value.map(place => place.id)).toEqual(before)
    expect(control(wrapper).text()).toBe('Save place')
    expect(toasts()[0]).toMatchObject({ title: `The list is full: ${SAVED_PLACES_MAX} places are saved. Remove one to save another.`, color: 'warning' })
    expect((toasts()[0]!.actions as Array<{ label: string }>).map(action => action.label)).toEqual(['Manage'])
  })

  it('asks for the panel of the list where Manage is pressed, and the list is in the page', async () => {
    const { wrapper } = await mountControl(toelz, Array.from({ length: SAVED_PLACES_MAX }, (_, index) => town(index)))
    const manager = useSavedPlacesManager()
    manager.hosts.value = 1
    await control(wrapper).trigger('click')
    ;(toasts()[0]!.actions as Array<{ onClick: () => void }>)[0]!.onClick()
    expect(manager.requested.value).toBe(true)
  })

  it('tells where the browser keeps nothing, and works all the same', async () => {
    const refuse = () => {
      throw new Error('blocked')
    }
    vi.stubGlobal('localStorage', { getItem: refuse, setItem: refuse, removeItem: refuse })
    onTestFinished(() => {
      vi.unstubAllGlobals()
    })
    const { wrapper, list } = await mountControl(toelz)
    await control(wrapper).trigger('click')
    expect(list.places.value).toHaveLength(1)
    expect(control(wrapper).text()).toBe('Saved')
    expect(toasts()[0]!.description).toBe('This browser does not let the page keep it, so it is gone when you leave the page.')
    undo()
    await flushPromises()
    expect(list.places.value).toEqual([])
  })

  it('does nothing for a draft that is none', async () => {
    const { wrapper } = await mountControl(toelz)
    await wrapper.setProps({ draft: null })
    expect(control(wrapper).exists()).toBe(false)
    expect(toasts()).toHaveLength(0)
  })
})
