import { mountSuspended } from '@nuxt/test-utils/runtime'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { clearNuxtState } from '#app'
import ToolExamples from '~/components/ToolExamples.vue'
import { useExampleRun } from '~/composables/useExampleRun'
import { SAVED_PLACES_STORAGE_KEY } from '~/utils/saved-places'

// "Try an example" (GH-4789): the row of links, who it is not for, and the press it passes on to the tool

let row: Awaited<ReturnType<typeof mountSuspended>> | undefined

describe('the examples of a tool', () => {
  beforeEach(() => {
    localStorage.clear()
    clearNuxtState()
  })
  afterEach(() => row?.unmount())

  it('are links, and a plain click presses Show for the tool, once', async () => {
    row = await mountSuspended(ToolExamples, { props: { tool: 'stripes' } })
    const links = row.findAll('a')
    expect(links.map((link: { attributes: (name: string) => string | undefined }) => link.attributes('href'))).toEqual(['/stripes?station=02290', '/stripes?station=00403', '/stripes?station=01420'])

    await links[0]!.trigger('click', { button: 0 })
    const { take } = useExampleRun()
    expect(take('explorer')).toBe(false)
    expect(take('stripes')).toBe(true)
    expect(take('stripes')).toBe(false)
  })

  it('press nothing for a click that opens a new tab', async () => {
    row = await mountSuspended(ToolExamples, { props: { tool: 'stripes' } })
    await row.find('a').trigger('click', { button: 0, metaKey: true })
    expect(useExampleRun().take('stripes')).toBe(false)
  })

  it('are not shown to a reader with saved places', async () => {
    localStorage.setItem(SAVED_PLACES_STORAGE_KEY, JSON.stringify({ v: 1, default: 'a', places: [{ id: 'a', name: 'Home', origin: 'Home', kind: 'town', latitude: 50, longitude: 10 }] }))
    row = await mountSuspended(ToolExamples, { props: { tool: 'stripes' } })
    expect(row.find('[data-testid="tool-examples"]').exists()).toBe(false)
  })
})
