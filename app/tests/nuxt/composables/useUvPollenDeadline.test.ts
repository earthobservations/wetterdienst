import { mockNuxtImport } from '@nuxt/test-utils/runtime'
import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest'
import { effectScope, shallowRef } from 'vue'
import { useUvPollen } from '~/composables/useUvPollen'
import { forgetPollenRegions } from '~/utils/pollen-regions'
import { CATALOGUE_TIMEOUT_MS } from '~/utils/within-deadline'

// The reads of the UV & pollen panel are given up after the catalogue's limit (GH-5199, GH-5230). Nothing shows for a part
// that failed, so what is held here is the request: given up, and for the regions, which are shared, asked for again.

interface Asked { network: string, signal?: AbortSignal }
const asked = vi.hoisted(() => ({ reads: [] as Asked[], answer: (_network: string): unknown => undefined }))
mockNuxtImport('$fetch', () => (_path: string, options: { query: { network: string }, signal?: AbortSignal }) => {
  asked.reads.push({ network: options.query.network, signal: options.signal })
  return asked.answer(options.query.network) ?? new Promise(() => {})
})

const dresden = { stationId: '10488', latitude: 51.13, longitude: 13.75 }
const leipzig = { stationId: '10469', latitude: 51.42, longitude: 12.24 }
const observed = { station_id: '01048', name: 'Dresden-Klotzsche', region: 'Sachsen', latitude: 51.13, longitude: 13.75 }

beforeEach(() => {
  asked.reads.length = 0
  asked.answer = () => undefined
  forgetPollenRegions()
  vi.useFakeTimers({ toFake: ['Date', 'setTimeout', 'clearTimeout'] })
})
afterEach(() => {
  vi.useRealTimers()
})

function run(point = shallowRef(dresden)) {
  const scope = effectScope()
  scope.run(() => useUvPollen(point))
  return { point, stop: () => scope.stop() }
}
const of = (network: string) => asked.reads.filter(read => read.network === network)

describe('the station reads of the UV and pollen panel', () => {
  it('gives up the UV place and the state that nothing answers', async () => {
    const { stop } = run()
    await vi.advanceTimersByTimeAsync(CATALOGUE_TIMEOUT_MS - 1000)
    expect(asked.reads.map(read => read.network).sort()).toEqual(['observation', 'uvi'])
    expect(asked.reads.map(read => read.signal?.aborted)).toEqual([false, false])
    await vi.advanceTimersByTimeAsync(2000)
    expect(asked.reads.map(read => read.signal?.aborted)).toEqual([true, true])
    stop()
  })

  it('still gives them up at once where the station is left', async () => {
    const { point, stop } = run()
    point.value = leipzig
    await vi.advanceTimersByTimeAsync(0)
    expect(asked.reads.slice(0, 2).map(read => read.signal?.aborted)).toEqual([true, true])
    expect(asked.reads.slice(2).map(read => read.signal?.aborted)).toEqual([false, false])
    stop()
  })

  it('gives up the pollen regions that nothing answers, and asks for them again for the next station', async () => {
    asked.answer = network => network === 'observation' ? Promise.resolve({ stations: [observed] }) : undefined
    const { point, stop } = run()
    await vi.advanceTimersByTimeAsync(CATALOGUE_TIMEOUT_MS + 1000)
    expect(of('pollen')).toHaveLength(1)
    expect(of('pollen')[0]!.signal?.aborted).toBe(true)
    point.value = leipzig
    await vi.advanceTimersByTimeAsync(0)
    expect(of('pollen')).toHaveLength(2)
    stop()
  })
})

describe('the values reads of the UV and pollen panel', () => {
  it('gives up the UV values that nothing answers (GH-5230)', async () => {
    asked.answer = network => network === 'uvi' ? Promise.resolve({ stations: [{ station_id: '4', name: 'Dresden', latitude: 51.05, longitude: 13.74 }] }) : undefined
    const signals: AbortSignal[] = []
    vi.stubGlobal('fetch', vi.fn((_input, init) => {
      signals.push(init.signal)
      return new Promise(() => {})
    }))
    onTestFinished(() => void vi.unstubAllGlobals())
    const { stop } = run()
    await vi.advanceTimersByTimeAsync(CATALOGUE_TIMEOUT_MS - 1000)
    expect(signals.map(signal => signal.aborted)).toEqual([false])
    await vi.advanceTimersByTimeAsync(2000)
    expect(signals[0]!.aborted).toBe(true)
    stop()
  })

  it('does not send the pollen values where the page was left while the regions were loading', async () => {
    let answer!: (value: unknown) => void
    const regions = new Promise((resolve) => {
      answer = resolve
    })
    asked.answer = network => network === 'observation' ? Promise.resolve({ stations: [observed] }) : network === 'pollen' ? regions : undefined
    const signals: AbortSignal[] = []
    vi.stubGlobal('fetch', vi.fn((_input, init) => {
      signals.push(init.signal)
      return new Promise(() => {})
    }))
    onTestFinished(() => void vi.unstubAllGlobals())
    const { stop } = run()
    await vi.advanceTimersByTimeAsync(0)
    stop()
    answer({ stations: [{ station_id: '81', name: 'Sachsen', region: 'Sachsen', state: 'Sachsen', latitude: 51, longitude: 13 }] })
    await vi.advanceTimersByTimeAsync(0)
    expect(signals.every(signal => signal.aborted)).toBe(true)
  })
})
