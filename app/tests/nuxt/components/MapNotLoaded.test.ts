import type { Component } from 'vue'
import { mountSuspended, registerEndpoint } from '@nuxt/test-utils/runtime'
import { describe, expect, it, onTestFinished, vi } from 'vitest'
import KostraTool from '~/components/KostraTool.vue'
import RadarTool from '~/components/RadarTool.vue'

// A map whose code could not be loaded, on a page with no stations on it (the radar's, the design rainfall's), is told as the map, not as "The stations could not be shown on the map" (GH-4866)
vi.mock('~/components/StationMap.vue', () => {
  throw new TypeError('Failed to fetch dynamically imported module')
})

const NOT_LOADED = 'The map could not be loaded. Reload the page to try again.'

describe.each<[string, Component]>([
  ['the radar', RadarTool],
  ['the design rainfall', KostraTool],
])('%s without its map', (_name, component) => {
  it('says the map could not be loaded, and offers to reload', async () => {
    onTestFinished(registerEndpoint('/api/radar/frames', () => ({ frames: [] })))
    onTestFinished(registerEndpoint('/api/storm-cells', () => ({ cells: [] })))
    const wrapper = await mountSuspended(component, { attachTo: document.body })
    onTestFinished(() => wrapper.unmount())
    await vi.waitFor(() => expect(wrapper.text()).toContain(NOT_LOADED), { timeout: 5000 })
    expect(wrapper.text()).not.toContain('The stations could not be shown on the map')
    expect(wrapper.findAll('button').some(button => button.text() === 'Reload page')).toBe(true)
  })
})
