import { mountSuspended } from '@nuxt/test-utils/runtime'
import { describe, expect, it, onTestFinished, vi } from 'vitest'
import { defineComponent, h, ref } from 'vue'
import StationPicker from '~/components/StationPicker.vue'

// A list of stations that could not be fetched is told as that, in the open search too (GH-4866): the menu said "No data" for it, as for a network with no stations, and the
// text that said otherwise was under the menu, out of sight while it was open. Where no answer came to the request the notice has a Retry, which asks the caller for the list again.

type Props = Record<string, any>

/** The picker as a page holds it: the failure, and the Retry that clears it, are the page's */
async function mountFailed(props: Props = {}) {
  const state = ref({ error: true, loading: false, retrying: false, retryable: true, ...props })
  const retried = vi.fn()
  const Host = defineComponent({
    setup: () => () => h(StationPicker as any, {
      tool: 'explorer',
      stations: [],
      selected: [],
      multiple: true,
      ...state.value,
      onRetry: retried,
    }),
  })
  const wrapper = await mountSuspended(Host, { attachTo: document.body })
  onTestFinished(() => wrapper.unmount())
  return { wrapper, state, retried }
}

const picker = (wrapper: Awaited<ReturnType<typeof mountFailed>>['wrapper']) => wrapper.findComponent(StationPicker).vm as any
const FAILED = 'The stations could not be loaded.'

describe('stationPicker, a list that could not be fetched', () => {
  it('tells it in the open search, and not as "No data"', async () => {
    const { wrapper } = await mountFailed()
    picker(wrapper).open = true
    await vi.waitFor(() => expect(document.body.querySelector('[role="listbox"]')).not.toBeNull())
    const content = document.body.querySelector('[role="listbox"]')!.parentElement!.textContent
    expect(content).toContain(FAILED)
    expect(content).not.toContain('No data')
  })

  it('has the menu\'s own words for an empty list that did not fail', async () => {
    const { wrapper } = await mountFailed({ error: false, retryable: false, empty: true })
    picker(wrapper).open = true
    await vi.waitFor(() => expect(document.body.querySelector('[role="listbox"]')).not.toBeNull())
    const content = document.body.querySelector('[role="listbox"]')!.parentElement!.textContent
    expect(content).toContain('No data')
    expect(content).not.toContain(FAILED)
  })

  it('has a notice with a Retry that asks the caller again, and no other text of the failure', async () => {
    const { wrapper, retried } = await mountFailed()
    const text = wrapper.find('[data-testid="station-list-failed-text"]')
    expect(text.text()).toBe(FAILED)
    expect(text.attributes('role')).toBe('alert')
    expect(wrapper.text()).not.toContain('Try reopening the picker')
    await wrapper.find('[data-testid="station-list-retry"]').trigger('click')
    expect(retried).toHaveBeenCalledOnce()
  })

  it('keeps the Retry, busy, and takes the words away while it is under way, then the notice when the list is in', async () => {
    const { wrapper, state } = await mountFailed()
    const button = wrapper.find('[data-testid="station-list-retry"]').element
    state.value = { ...state.value, loading: true, retrying: true }
    await vi.waitFor(() => expect(wrapper.find('[data-testid="station-list-failed-text"]').exists()).toBe(false))
    // the same button, which keeps the focus it holds
    expect(wrapper.find('[data-testid="station-list-retry"]').element).toBe(button)
    expect(wrapper.find('[data-testid="station-list-retry"]').attributes('aria-busy')).toBe('true')
    state.value = { ...state.value, error: false, loading: false, retrying: false }
    await vi.waitFor(() => expect(wrapper.find('[data-testid="station-list-failed"]').exists()).toBe(false))
  })

  it('says it again, in a new element, when a Retry fails too', async () => {
    const { wrapper, state } = await mountFailed()
    const first = wrapper.find('[data-testid="station-list-failed-text"]').element
    state.value = { ...state.value, loading: true, retrying: true }
    await vi.waitFor(() => expect(wrapper.find('[data-testid="station-list-failed-text"]').exists()).toBe(false))
    state.value = { ...state.value, loading: false, retrying: false }
    await vi.waitFor(() => expect(wrapper.find('[data-testid="station-list-failed-text"]').exists()).toBe(true))
    expect(wrapper.find('[data-testid="station-list-failed-text"]').element).not.toBe(first)
  })

  it('hands the focus to the search when a Retry that works takes the notice away', async () => {
    const { wrapper, state } = await mountFailed()
    ;(wrapper.find('[data-testid="station-list-retry"]').element as HTMLElement).focus()
    state.value = { ...state.value, loading: true, retrying: true }
    await vi.waitFor(() => expect(wrapper.find('[data-testid="station-list-failed-text"]').exists()).toBe(false))
    state.value = { ...state.value, error: false, loading: false, retrying: false }
    await vi.waitFor(() => expect(document.activeElement).toBe(picker(wrapper).menu.triggerRef))
  })

  it('keeps its old words, with no Retry, for a failure that asking again does not change', async () => {
    const { wrapper } = await mountFailed({ retryable: false })
    expect(wrapper.text()).toContain('Failed to load stations. Try reopening the picker.')
    expect(wrapper.find('[data-testid="station-list-retry"]').exists()).toBe(false)
  })
})
