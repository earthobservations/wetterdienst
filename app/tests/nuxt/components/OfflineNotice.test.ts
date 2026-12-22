import { mountSuspended } from '@nuxt/test-utils/runtime'
import { flushPromises } from '@vue/test-utils'
import { afterEach, describe, expect, it, onTestFinished, vi } from 'vitest'
import OfflineNotice from '~/components/OfflineNotice.vue'

// The one notice that the connection is gone (GH-4866), from the browser's `offline` and `online` events and, at the start, from `navigator.onLine`

const TEXT = 'You are offline. What could not be loaded is asked for again when the connection is back.'

async function mount() {
  const wrapper = await mountSuspended(OfflineNotice)
  onTestFinished(() => wrapper.unmount())
  return wrapper
}

describe('offlineNotice', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('says nothing while there is a connection, in a live region that is there from the start', async () => {
    const wrapper = await mount()
    expect(wrapper.find('[data-testid="offline-notice"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="offline-status"]').attributes('role')).toBe('status')
  })

  it('shows the notice on `offline` and takes it away on `online`', async () => {
    const wrapper = await mount()
    window.dispatchEvent(new Event('offline'))
    await flushPromises()
    expect(wrapper.find('[data-testid="offline-notice"]').text()).toBe(TEXT)
    window.dispatchEvent(new Event('online'))
    await flushPromises()
    expect(wrapper.find('[data-testid="offline-notice"]').exists()).toBe(false)
  })

  it('shows it for a page that is opened with no connection', async () => {
    vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(false)
    const wrapper = await mount()
    await flushPromises()
    expect(wrapper.find('[data-testid="offline-notice"]').text()).toBe(TEXT)
  })
})
