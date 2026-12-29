import { mountSuspended } from '@nuxt/test-utils/runtime'
import * as L from 'leaflet'
import { afterEach, describe, expect, it, vi } from 'vitest'
import LiveEstimateMap from '../../../app/components/LiveEstimateMap.vue'

// The map a point is chosen on (GH-5204): framed to the area of the station list, which arrives after the map and changes with the source.

const EUROPE: [[number, number], [number, number]] = [[45, 0], [55, 20]]
const AUSTRALIA: [[number, number], [number, number]] = [[-40, 110], [-10, 155]]
const words = { map: 'Map', point: 'Point', weight: '' }

async function picker(extent?: typeof EUROPE) {
  const wrapper = await mountSuspended(LiveEstimateMap, {
    props: { request: { mode: 'interpolation' as const }, stations: [], view: { rows: [], shares: [] }, reach: false, words, picker: true, extent },
  })
  const fit = vi.spyOn(L.Map.prototype, 'fitBounds')
  return { wrapper, fit }
}

afterEach(() => vi.restoreAllMocks())

describe('the map a point is chosen on', () => {
  it('stays where the reader moved it when the first station list arrives', async () => {
    const { wrapper, fit } = await picker()
    await wrapper.trigger('pointerdown')
    await wrapper.setProps({ extent: EUROPE })
    expect(fit).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('is framed to the area of another source\'s list, also after a click on it', async () => {
    const { wrapper, fit } = await picker(EUROPE)
    await wrapper.trigger('pointerdown')
    await wrapper.setProps({ extent: AUSTRALIA })
    expect(fit).toHaveBeenCalledWith(AUSTRALIA, expect.anything())
    wrapper.unmount()
  })
})
