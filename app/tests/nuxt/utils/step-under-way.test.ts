import { describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'
import { stepUnderWay } from '~/utils/router-moves'

// A step in the history that is on its way, from which nothing writes the address (GH-5483)

/** A router on its third entry, whose moves are held until `pass` is called, which ends the oldest one held */
async function held() {
  const page = { render: () => null }
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/:any(.*)', component: page }] })
  expect(stepUnderWay(router)).toBe(false)
  await router.push('/one')
  await router.push('/two')
  await router.push('/three')
  const guards: Array<(value?: Error) => void> = []
  router.beforeResolve(() => new Promise<void>((resolve, reject) => {
    guards.push(error => error ? reject(error) : resolve())
  }))
  const pass = async (error?: Error) => {
    await vi.waitFor(() => expect(guards.length).toBeGreaterThan(0))
    guards.shift()!(error)
    await new Promise(resolve => setTimeout(resolve))
  }
  /** Until so many moves are held */
  const waiting = (count: number) => vi.waitFor(() => expect(guards.length).toBe(count))
  return { router, pass, waiting }
}

describe('a step in the history', () => {
  it('is under way until the router is there', async () => {
    const { router, pass } = await held()
    router.go(-1)
    expect(stepUnderWay(router)).toBe(true)
    await pass()
    expect(router.currentRoute.value.path).toBe('/two')
    expect(stepUnderWay(router)).toBe(false)
  })

  it('is still under way where a second step has overtaken the first, which ends then', async () => {
    const { router, pass, waiting } = await held()
    router.go(-1)
    await waiting(1)
    router.go(-1)
    await waiting(2)
    await pass()
    expect(stepUnderWay(router)).toBe(true)
    await pass()
    expect(router.currentRoute.value.path).toBe('/one')
    expect(stepUnderWay(router)).toBe(false)
  })

  it('is over where the move ends in an error', async () => {
    const { router, pass } = await held()
    router.onError(() => {})
    router.go(-1)
    await pass(new Error('no code for the page'))
    expect(stepUnderWay(router)).toBe(false)
  })
})
