import { mountSuspended } from '@nuxt/test-utils/runtime'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, nextTick, ref } from 'vue'
import { useFocusAfterRetry } from '~/composables/useFocusAfterRetry'

// Where a notice with a Retry goes and comes back (GH-4964): the focus goes to what the Retry was for when the Retry worked, and to the Retry of the notice that
// comes back when it failed too, but only while a Retry is under way: a failure that comes later, with the reader reading, does not take the focus.

const shown = ref(false)
const retrying = ref(false)
const mounted: Array<{ unmount: () => void }> = []

async function mountNotice(options?: { retrying?: () => boolean }) {
  shown.value = true
  const wrapper = await mountSuspended(defineComponent({
    setup() {
      const notice = useTemplateRef<HTMLElement>('notice')
      const target = useTemplateRef<HTMLElement>('target')
      useFocusAfterRetry(shown, notice, target, options)
      return () => h('div', [
        h('main', { 'ref': 'target', 'tabindex': -1, 'data-testid': 'target' }),
        shown.value ? h('div', { 'ref': 'notice', 'data-testid': 'notice' }, [h('button', { 'data-testid': 'retry' }, 'Retry')]) : null,
      ])
    },
  }), { attachTo: document.body })
  mounted.push(wrapper)
  return wrapper
}
const active = () => document.activeElement?.getAttribute('data-testid')
const focusRetry = () => (document.querySelector('[data-testid="retry"]') as HTMLElement).focus()

afterEach(() => {
  mounted.splice(0).forEach(wrapper => wrapper.unmount())
  shown.value = false
  retrying.value = false
})

describe('useFocusAfterRetry', () => {
  it('hands the focus to what the Retry was for when the notice goes with the focus in it', async () => {
    await mountNotice()
    focusRetry()
    shown.value = false
    await nextTick()
    await nextTick()
    expect(active()).toBe('target')
  })

  it('leaves the focus where the reader moved it', async () => {
    const wrapper = await mountNotice()
    const other = document.createElement('input')
    document.body.append(other)
    other.focus()
    shown.value = false
    await nextTick()
    await nextTick()
    expect(document.activeElement).toBe(other)
    other.remove()
    wrapper.unmount()
    mounted.pop()
  })

  it('gives the focus to the Retry of the notice that is back where a Retry is under way', async () => {
    retrying.value = true
    await mountNotice({ retrying: () => retrying.value })
    focusRetry()
    shown.value = false
    await nextTick()
    await nextTick()
    expect(active()).toBe('target')
    shown.value = true
    await vi.waitFor(() => expect(active()).toBe('retry'))
  })

  it('does not take the focus for a notice that comes with no Retry under way', async () => {
    retrying.value = true
    await mountNotice({ retrying: () => retrying.value })
    focusRetry()
    shown.value = false
    await nextTick()
    await nextTick()
    expect(active()).toBe('target')
    // the Retry has worked: the reader reads, and a failure that comes later is none of the Retry's
    retrying.value = false
    shown.value = true
    await nextTick()
    await nextTick()
    await nextTick()
    expect(active()).toBe('target')
  })
})
