import type { TourStep } from '~/composables/useGuidedTour'
import { mountSuspended } from '@nuxt/test-utils/runtime'
import { enableAutoUnmount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { nextTick, ref } from 'vue'
import GuidedTour from '~/components/GuidedTour.vue'
import { TOUR_SLOW_MS } from '~/composables/useGuidedTour'

// The hint of a guided tour (GH-5035): its steps, how it ends, where the focus is and what it says of a source that fails or is slow

enableAutoUnmount(afterEach)
afterEach(() => vi.useRealTimers())

const ready = ref(true)
const failure = ref<string | null>(null)

function steps(): TourStep[] {
  ready.value = true
  failure.value = null
  return [
    { target: '#first', title: () => 'First', text: () => 'The first one' },
    { target: '#second', title: () => 'Second', text: () => 'The second one', nextLabel: () => 'Show' },
    { target: '#third', title: () => 'Third', text: () => 'The third one', ready: () => ready.value, failure: () => failure.value },
  ]
}

const $ = (id: string) => document.body.querySelector<HTMLElement>(`[data-testid="${id}"]`)!
async function press(id: string) {
  $(id).click()
  await nextTick()
  await nextTick()
}
const mount = () => mountSuspended(GuidedTour, { props: { steps: steps() }, attachTo: document.body })

describe('guidedTour', () => {
  it('goes on and back, names the last button "Done" and ends with it', async () => {
    const wrapper = await mount()
    expect($('tour-hint').textContent).toContain('Step 1 of 3')
    expect($('tour-back')).toBeNull()
    await press('tour-next')
    expect($('tour-hint').textContent).toContain('Second')
    expect($('tour-next').textContent).toContain('Show')
    await press('tour-back')
    expect($('tour-hint').textContent).toContain('First')
    await press('tour-next')
    await press('tour-next')
    expect($('tour-next').textContent).toContain('Done')
    await press('tour-next')
    expect(wrapper.emitted('end')).toHaveLength(1)
  })

  it('is a dialog that is not modal, named by its title and described by its text, and takes the focus at each step', async () => {
    await mount()
    const hint = $('tour-hint')
    expect(hint.getAttribute('role')).toBe('dialog')
    expect(hint.hasAttribute('aria-modal')).toBe(false)
    expect(document.getElementById(hint.getAttribute('aria-labelledby')!)!.textContent).toContain('First')
    expect(document.getElementById(hint.getAttribute('aria-describedby')!)!.textContent).toContain('The first one')
    await vi.waitFor(() => expect(document.activeElement).toBe(hint))
    $('tour-next').focus()
    await press('tour-next')
    await vi.waitFor(() => expect(document.activeElement).toBe(hint))
  })

  it('ends with Escape and with the X, but not with an Escape that something else answered', async () => {
    const wrapper = await mount()
    const escape = (prevented = false) => {
      const event = new KeyboardEvent('keydown', { key: 'Escape', cancelable: true, bubbles: true })
      if (prevented)
        event.preventDefault()
      document.dispatchEvent(event)
    }
    escape(true)
    expect(wrapper.emitted('end')).toBeUndefined()
    escape()
    await press('tour-end')
    expect(wrapper.emitted('end')).toHaveLength(2)
  })

  it('stands aside while a dialog is open, and Escape is the dialog\'s then', async () => {
    const wrapper = await mount()
    const layer = document.querySelector<HTMLElement>('.guided-tour')!
    const dialog = document.createElement('div')
    dialog.setAttribute('role', 'dialog')
    dialog.dataset.state = 'open'
    document.body.append(dialog)
    await vi.waitFor(() => expect(layer.style.display).toBe('none'))
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', cancelable: true, bubbles: true }))
    expect(wrapper.emitted('end')).toBeUndefined()
    dialog.remove()
    await vi.waitFor(() => expect(layer.style.display).toBe(''))
  })

  it('leaves Escape to what closes on it by itself', async () => {
    const wrapper = await mount()
    const readout = document.createElement('div')
    readout.dataset.closesOnEscape = ''
    document.body.append(readout)
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', cancelable: true, bubbles: true }))
    expect(wrapper.emitted('end')).toBeUndefined()
    readout.remove()
  })

  it('says what failed, with a Retry, and does not go on', async () => {
    const wrapper = await mount()
    await press('tour-next')
    await press('tour-next')
    failure.value = 'The source did not answer'
    ready.value = false
    await nextTick()
    expect($('tour-failure').textContent).toContain('The source did not answer')
    expect($('tour-next').getAttribute('aria-disabled')).toBe('true')
    await press('tour-next')
    expect(wrapper.emitted('end')).toBeUndefined()
    await press('tour-retry')
    expect(wrapper.emitted('retry')).toEqual([[2]])
    await press('tour-end')
    expect(wrapper.emitted('end')).toHaveLength(1)
  })

  it('says after a while that it takes longer than usual, and offers a Retry', async () => {
    await mount()
    await press('tour-next')
    vi.useFakeTimers()
    await press('tour-next')
    ready.value = false
    await nextTick()
    expect($('tour-hint').textContent).toContain('Loading')
    expect($('tour-retry')).toBeNull()
    await vi.advanceTimersByTimeAsync(TOUR_SLOW_MS)
    expect($('tour-hint').textContent).toContain('This is taking longer than usual.')
    expect($('tour-retry')).not.toBeNull()
  })

  it('leaves no dimming behind when it is unmounted', async () => {
    const wrapper = await mount()
    expect(document.querySelector('.tour-shade')).not.toBeNull()
    wrapper.unmount()
    expect(document.querySelector('.tour-shade')).toBeNull()
  })
})
