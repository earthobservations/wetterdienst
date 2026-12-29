import type { VueWrapper } from '@vue/test-utils'
import { mountSuspended, registerEndpoint } from '@nuxt/test-utils/runtime'
import { getQuery } from 'h3'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { clearNuxtState } from '#app'
import { useRouter } from '#imports'
import MeteogramPage from '~/components/MeteogramTool.vue'
import UseMyLocation from '~/components/UseMyLocation.vue'

const STATIONS: Record<string, { station_id: string, name: string, latitude: number, longitude: number, elevation: number }> = {
  M0814: { station_id: 'M0814', name: 'BAD TOELZ', latitude: 47.77, longitude: 11.55, elevation: 668 },
  M0818: { station_id: 'M0818', name: 'TEGERNSEE', latitude: 47.71, longitude: 11.76, elevation: 735 },
  M0816: { station_id: 'M0816', name: 'KOCHEL AM SEE', latitude: 47.65, longitude: 11.37, elevation: 614 },
}
// A station that the address comes to name while the page is shown is chosen outside the picker too (GH-5229)
describe('the forecast page, a station of the address while the picker\'s lookup is out', () => {
  let wrapper: VueWrapper | undefined
  const endpoints: Array<() => void> = []
  const lookups: Array<Record<string, unknown>> = []
  let hold: Promise<void> | null = null

  beforeEach(() => {
    lookups.length = 0
    hold = null
    globalThis.fetch = vi.fn(async () => new Response(JSON.stringify({ values: [] }), { status: 200 }))
    endpoints.push(registerEndpoint('/api/stations', async (event) => {
      const query = getQuery(event)
      if (query.network === 'mosmix' && query.rank === '1') {
        lookups.push(query)
        await hold
        return { stations: [STATIONS.M0814] }
      }
      const station = STATIONS[String(query.stations)]
      return { stations: station ? [station] : [] }
    }))
    endpoints.push(registerEndpoint('/api/issues', () => ({ issues: [] })))
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = undefined
    endpoints.splice(0).forEach(dispose => dispose())
    clearNuxtState(['wd-location-position', 'wd-location-busy'])
  })

  it('keeps the station of a header search where the answer of the position lookup arrives later', async () => {
    wrapper = await mountSuspended(MeteogramPage, { route: '/meteogram?station=M0818' })
    const vm = wrapper.vm as any
    await vi.waitFor(() => expect(vm.selectedStation?.station_id).toBe('M0818'))
    let release!: () => void
    hold = new Promise<void>((resolve) => {
      release = resolve
    })
    const button = wrapper.findComponent(UseMyLocation).vm
    button.$emit('press')
    button.$emit('position', { latitude: 47.77, longitude: 11.55 })
    await vi.waitFor(() => expect(lookups).toHaveLength(1))
    await useRouter().push('/meteogram?station=M0816')
    await vi.waitFor(() => expect(vm.selectedStation?.station_id).toBe('M0816'))
    release()
    await new Promise(resolve => setTimeout(resolve, 100))
    expect(vm.selectedStation?.station_id).toBe('M0816')
  })
})
