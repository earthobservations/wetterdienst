import { mountSuspended } from '@nuxt/test-utils/runtime'
import { describe, expect, it, vi } from 'vitest'
import { defineComponent, h } from 'vue'
import RetryButton from '~/components/RetryButton.vue'
import { useRetry } from '~/composables/useRetry'

// The Retry of a failure's notice (GH-4964): what it repeats is asked for once, whatever the presses made while it is under way, and the button stays where it is
// (aria-disabled, never disabled) so that the focus it holds is not taken from a keyboard or screen reader user.

describe('useRetry', () => {
  it('runs the action once for presses made while it is under way, and again once it has settled', async () => {
    let finish!: () => void
    const action = vi.fn(() => new Promise<void>((resolve) => {
      finish = resolve
    }))
    const { busy, retry } = useRetry(action)
    const first = retry()
    void retry()
    void retry()
    expect(busy.value).toBe(true)
    expect(action).toHaveBeenCalledTimes(1)
    finish()
    await first
    expect(busy.value).toBe(false)
    const second = retry()
    expect(action).toHaveBeenCalledTimes(2)
    finish()
    await second
  })

  it('lets a press through while the Retry under way has been overtaken, and the old one settling does not end the new one', async () => {
    let current = true
    const finishes: Array<() => void> = []
    const action = vi.fn(() => new Promise<void>((resolve) => {
      finishes.push(resolve)
    }))
    const { busy, retry } = useRetry(action, () => current)
    const first = retry()
    current = false
    const second = retry()
    expect(action).toHaveBeenCalledTimes(2)
    current = true
    finishes[0]!()
    await first
    expect(busy.value).toBe(true)
    finishes[1]!()
    await second
    expect(busy.value).toBe(false)
  })

  it('is not busy any more where the action failed, so the next press asks again', async () => {
    const action = vi.fn(async () => {
      throw new Error('failed')
    })
    const { busy, retry } = useRetry(action)
    await expect(retry()).rejects.toThrow('failed')
    expect(busy.value).toBe(false)
    await expect(retry()).rejects.toThrow('failed')
    expect(action).toHaveBeenCalledTimes(2)
  })
})

describe('retryButton', () => {
  it('is the app\'s Retry: its label, the arrow, and a press that says so', async () => {
    const wrapper = await mountSuspended(RetryButton)
    expect(wrapper.text()).toBe('Retry')
    expect(wrapper.find('.i-ph\\:arrow-clockwise').exists()).toBe(true)
    await wrapper.find('button').trigger('click')
    expect(wrapper.emitted('retry')).toHaveLength(1)
  })

  it('says it is busy while what it repeats is under way, stays enabled so that it keeps the focus, and says nothing for a press', async () => {
    const wrapper = await mountSuspended(defineComponent({ setup: () => () => h(RetryButton, { busy: true }) }))
    const button = wrapper.find('button')
    expect(button.attributes('aria-busy')).toBe('true')
    expect(button.attributes('aria-disabled')).toBe('true')
    expect(button.attributes('disabled')).toBeUndefined()
    expect(wrapper.find('.i-ph\\:circle-notch').exists()).toBe(true)
    await button.trigger('click')
    expect(wrapper.findComponent(RetryButton).emitted('retry')).toBeUndefined()
  })
})
