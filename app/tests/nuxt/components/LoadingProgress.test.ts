import { mountSuspended } from '@nuxt/test-utils/runtime'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { nextTick } from 'vue'
import LoadingProgress from '~/components/LoadingProgress.vue'

async function mountProgress(active = true) {
  const wrapper = await mountSuspended(LoadingProgress, { props: { active: false, label: 'Loading values …' } })
  // the clock is faked only once the component is up: mounting waits on timers of its own
  vi.useFakeTimers()
  await wrapper.setProps({ active })
  return wrapper
}

const live = (wrapper: Awaited<ReturnType<typeof mountProgress>>) => wrapper.find('[data-testid="loading-live"]').text()
async function pass(seconds: number) {
  await vi.advanceTimersByTimeAsync(seconds * 1000)
  await nextTick()
}

afterEach(() => {
  vi.useRealTimers()
})

describe('loading progress', () => {
  it('shows nothing but its empty live region while nothing loads', async () => {
    const wrapper = await mountProgress(false)
    await pass(60)
    expect(wrapper.find('[data-testid="loading-progress"]').exists()).toBe(false)
    expect(live(wrapper)).toBe('')
    wrapper.unmount()
  })

  it('shows only the label of a quick load, and the time and Cancel of a slow one', async () => {
    const wrapper = await mountProgress()
    await pass(2)
    expect(wrapper.text()).toBe('Loading values …')
    expect(wrapper.find('button').exists()).toBe(false)
    const bar = wrapper.find('[role="progressbar"]')
    expect(wrapper.find(`[id="${bar.attributes('aria-labelledby')}"]`).text()).toBe('Loading values …')
    // no share of the whole is known, so none is claimed
    expect(bar.attributes('aria-valuenow')).toBeUndefined()

    await pass(1)
    expect(wrapper.find('[data-testid="loading-elapsed"]').text()).toBe('Still loading. Time so far: 3 seconds.')
    expect(bar.attributes('aria-valuetext')).toBe('Still loading. Time so far: 3 seconds.')
    expect(wrapper.find('button').text()).toBe('Cancel')
    await pass(62)
    expect(wrapper.find('[data-testid="loading-elapsed"]').text()).toBe('Still loading. Time so far: 1 minute 5 seconds.')
    wrapper.unmount()
  })

  it('announces a slow load once it is slow and then every half minute, not every second', async () => {
    const wrapper = await mountProgress()
    await pass(2)
    expect(live(wrapper)).toBe('')
    await pass(1)
    const first = 'Loading values … Still loading. Time so far: 3 seconds.'
    expect(live(wrapper)).toBe(first)
    await pass(26)
    expect(live(wrapper)).toBe(first)
    await pass(1)
    expect(live(wrapper)).toBe('Loading values … Still loading. Time so far: 30 seconds.')
    await wrapper.setProps({ active: false })
    expect(live(wrapper)).toBe('')
    wrapper.unmount()
  })

  it('times a load anew that takes another\'s place', async () => {
    const wrapper = await mountProgress()
    await wrapper.setProps({ run: 1 })
    await pass(10)
    await wrapper.setProps({ run: 2 })
    expect(wrapper.find('[data-testid="loading-elapsed"]').exists()).toBe(false)
    await pass(3)
    expect(wrapper.find('[data-testid="loading-elapsed"]').text()).toContain('3 seconds')
    wrapper.unmount()
  })

  it('says a load was cancelled, also after it is over', async () => {
    const wrapper = await mountProgress()
    await pass(4)
    await wrapper.find('button').trigger('click')
    expect(wrapper.emitted('cancel')).toHaveLength(1)
    await wrapper.setProps({ active: false })
    expect(live(wrapper)).toBe('Loading cancelled.')
    await pass(5)
    expect(live(wrapper)).toBe('')
    wrapper.unmount()
  })

  it.each([['ended by itself', { active: false }], ['gave way to another', { run: 2 }]])('tells its parent that the focus went with the button, when the load %s', async (_, props) => {
    const wrapper = await mountProgress(true)
    document.body.appendChild(wrapper.element)
    await pass(4)
    ;(wrapper.find('button').element as HTMLButtonElement).focus()
    await wrapper.setProps(props)
    await nextTick()
    expect(wrapper.emitted('focusLost')).toHaveLength(1)
    wrapper.unmount()
  })
})

describe('loading progress with a count of stations', () => {
  it('shows the bar with the time, not before it, and says the count', async () => {
    const wrapper = await mountProgress()
    await wrapper.setProps({ count: { done: 3, total: 12 } })
    await pass(2)
    expect(wrapper.find('[data-testid="loading-counted"]').exists()).toBe(false)
    await pass(1)
    expect(wrapper.find('[data-testid="loading-counted"]').text()).toBe('3 of 12 stations')
    const bars = wrapper.findAll('[role="progressbar"]')
    expect(bars).toHaveLength(1)
    expect(bars[0]!.attributes()).toMatchObject({ 'aria-valuemin': '0', 'aria-valuemax': '12', 'aria-valuenow': '3', 'aria-valuetext': '3 of 12 stations' })
    expect(live(wrapper)).toBe('Loading values … 3 of 12 stations Still loading. Time so far: 3 seconds.')
    await wrapper.setProps({ count: { done: 4, total: 12 } })
    expect(bars[0]!.attributes('aria-valuenow')).toBe('4')
    wrapper.unmount()
  })

  it('has no bar for one station, or where the load says nothing', async () => {
    const wrapper = await mountProgress()
    await wrapper.setProps({ count: { done: 0, total: 1 } })
    await pass(5)
    expect(wrapper.find('[data-testid="loading-counted"]').exists()).toBe(false)
    expect(wrapper.find('[role="progressbar"]').attributes('aria-valuenow')).toBeUndefined()
    wrapper.unmount()
  })
})
