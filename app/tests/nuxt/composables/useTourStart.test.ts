import { mountSuspended } from '@nuxt/test-utils/runtime'
import { enableAutoUnmount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h } from 'vue'
import { useTourStart } from '~/composables/useTourStart'

// Starting and ending a tool's tour (GH-5035): nothing is shown before its code is in, and the button has the focus again

enableAutoUnmount(afterEach)

const Tour = defineComponent({ render: () => h('div', 'the tour') })

async function mount(load: () => Promise<{ default: typeof Tour }>) {
  let tour!: ReturnType<typeof useTourStart>
  await mountSuspended(defineComponent({
    setup() {
      tour = useTourStart(load)
      return () => h('button', { 'data-testid': 'tour-start', 'onClick': () => tour.start() }, 'Show me how')
    },
  }), { attachTo: document.body })
  return { tour, button: () => document.querySelector<HTMLElement>('[data-testid="tour-start"]')! }
}

describe('useTourStart', () => {
  it('loads the tour at the start alone, and gives the focus back to the button at the end', async () => {
    const load = vi.fn(async () => ({ default: Tour }))
    const { tour, button } = await mount(load)
    expect(load).not.toHaveBeenCalled()
    button().focus()
    await tour.start()
    expect(load).toHaveBeenCalledOnce()
    expect(tour.tour.value?.component).toBe(Tour)
    button().blur()
    await tour.end()
    expect(tour.tour.value).toBeNull()
    expect(document.activeElement).toBe(button())
  })

  it('focuses the button after a click that gave it no focus, as Safari\'s', async () => {
    const { tour, button } = await mount(async () => ({ default: Tour }))
    ;(document.activeElement as HTMLElement | null)?.blur()
    await tour.start()
    await tour.end()
    expect(document.activeElement).toBe(button())
  })

  it('leaves the page as it is where the code cannot be loaded', async () => {
    const { tour } = await mount(() => Promise.reject(new Error('gone')))
    await tour.start()
    expect(tour.tour.value).toBeNull()
  })
})
