import { describe, expect, it } from 'vitest'
import { createLimiter } from '../../app/utils/limiter'

// The limit on how many requests of the catalogue are under way at once (GH-4938)

function gate() {
  let release!: () => void
  const promise = new Promise<void>(resolve => (release = resolve))
  return { promise, release }
}
async function settle() {
  for (let turn = 0; turn < 10; turn++)
    await Promise.resolve()
}

describe('the limiter', () => {
  it('starts work at once while there is room, and the rest as places are given up, in order', async () => {
    const run = createLimiter(2)
    const gates = Array.from({ length: 5 }, gate)
    const started: number[] = []
    let under = 0
    let most = 0
    const results = gates.map((held, index) => run(async () => {
      started.push(index)
      most = Math.max(most, ++under)
      await held.promise
      under--
      return index
    }))
    // the first two are started synchronously, as an unlimited call would be
    expect(started).toEqual([0, 1])
    gates[1]!.release()
    await settle()
    expect(started).toEqual([0, 1, 2])
    gates[0]!.release()
    gates[2]!.release()
    await settle()
    expect(started).toEqual([0, 1, 2, 3, 4])
    gates[3]!.release()
    gates[4]!.release()
    expect(await Promise.all(results)).toEqual([0, 1, 2, 3, 4])
    expect(most).toBe(2)
  })

  it('gives a place back for work that fails, and passes the failure on', async () => {
    const run = createLimiter(1)
    await expect(run(async () => {
      throw new Error('refused')
    })).rejects.toThrow('refused')
    await expect(run(async () => 'next')).resolves.toBe('next')
    // work that throws before it returns a promise is a failure too
    await expect(run(() => {
      throw new Error('at once')
    })).rejects.toThrow('at once')
    await expect(run(async () => 'after')).resolves.toBe('after')
  })

  it('does not let a new call take the place of one that is waiting, in the turn the place is handed over', async () => {
    const run = createLimiter(1)
    const first = gate()
    const second = gate()
    const started: string[] = []
    let under = 0
    let most = 0
    const track = (name: string, held: Promise<void>) => run(async () => {
      started.push(name)
      most = Math.max(most, ++under)
      await held
      under--
    })
    let late!: Promise<void>
    const firstRun = track('first', first.promise)
    const waiter = track('waiter', second.promise)
    // the call comes as soon as the first one is done: after it gave its place up, before the waiter has had its turn
    void firstRun.then(() => {
      late = track('late', Promise.resolve())
    })
    first.release()
    await firstRun
    await settle()
    expect(started).toEqual(['first', 'waiter'])
    second.release()
    await Promise.all([waiter, late])
    expect(started).toEqual(['first', 'waiter', 'late'])
    expect(most).toBe(1)
  })

  it('takes a limit below 1 for 1', async () => {
    const run = createLimiter(0)
    let under = 0
    let most = 0
    await Promise.all([1, 2, 3].map(() => run(async () => {
      most = Math.max(most, ++under)
      await settle()
      under--
    })))
    expect(most).toBe(1)
  })
})
