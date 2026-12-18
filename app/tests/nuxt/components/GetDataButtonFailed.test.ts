import { mockNuxtImport, mountSuspended } from '@nuxt/test-utils/runtime'
import { describe, expect, it, vi } from 'vitest'
import { GetDataButton } from '#components'

// "Get this data" where the code of its dialog cannot be loaded (GH-4801): a tab left open across a deploy, a network that dropped. The press says so and offers to
// reload the page: a browser remembers a failed import of a file for as long as the page lives, so another press would not ask for it again.

vi.mock('~/components/GetThisData.vue', () => {
  throw new Error('Failed to fetch dynamically imported module')
})
const { toastAdd, reload } = vi.hoisted(() => ({ toastAdd: vi.fn(), reload: vi.fn() }))
mockNuxtImport('useToast', () => () => ({ add: toastAdd, clear: vi.fn() }))
mockNuxtImport('reloadNuxtApp', () => reload)

describe('the button where the dialog cannot be loaded', () => {
  it('says so, offers the reload that mends it, and has no dialog', async () => {
    vi.spyOn(console, 'warn').mockImplementation(() => {})
    const request = { operation: 'values' as const, query: { provider: 'dwd', network: 'observation', parameters: 'daily/kl', stations: '00011' } }
    const wrapper = await mountSuspended(GetDataButton, { props: { request }, attachTo: document.body })
    await wrapper.get('[data-testid="get-data-button"]').trigger('click')
    await vi.waitFor(() => expect(toastAdd).toHaveBeenCalledTimes(1))
    const toast = toastAdd.mock.calls[0]![0]
    expect(toast.title).toBe('The dialog could not be loaded. Reload the page to try again.')
    expect(toast.color).toBe('error')
    expect(toast.actions).toHaveLength(1)
    expect(toast.actions[0].label).toBe('Reload page')
    toast.actions[0].onClick()
    expect(reload).toHaveBeenCalledWith({ force: true })
    expect(document.body.querySelector('[data-testid="get-data-dialog"]')).toBeNull()
    expect(wrapper.get('[data-testid="get-data-button"]').attributes('disabled')).toBeUndefined()
    wrapper.unmount()
  })
})
