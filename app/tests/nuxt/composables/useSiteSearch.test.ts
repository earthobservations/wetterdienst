import { mountSuspended, registerEndpoint } from '@nuxt/test-utils/runtime'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h } from 'vue'
import { useSiteSearch } from '~/composables/useSiteSearch'
import { CATALOGUE_TIMEOUT_MS, gaveUpWaiting, withinDeadline } from '~/utils/within-deadline'
import { glossaryAnswer } from '../fixtures/coverage'

let asked = 0
// the first answer never comes
registerEndpoint('/api/glossary', () => ++asked === 1 ? new Promise(() => {}) : glossaryAnswer([]))

const Host = defineComponent({
  setup() {
    const search = useSiteSearch()
    return () => h('p', String(search.loading.value))
  },
})

afterEach(() => vi.useRealTimers())

describe('the glossary of the header search (GH-5079)', () => {
  it('gives up on an answer that never comes, and the next opening asks again', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true, toFake: ['setTimeout', 'clearTimeout'] })
    const first = await mountSuspended(Host)
    await vi.waitFor(() => expect(asked).toBe(1))
    await vi.advanceTimersByTimeAsync(CATALOGUE_TIMEOUT_MS + 1000)
    await vi.waitFor(() => expect(first.text()).toBe('false'))
    first.unmount()

    const second = await mountSuspended(Host)
    await vi.waitFor(() => expect(asked).toBe(2))
    second.unmount()
  })
})

describe('a read that was given up', () => {
  it('is told as one, so that its English words are not shown', async () => {
    const error = await withinDeadline(() => new Promise(() => {}), 1).catch((failure: unknown) => failure)
    expect(gaveUpWaiting(error)).toBe(true)
  })
})
