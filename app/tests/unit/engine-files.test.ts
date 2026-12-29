import { afterEach, describe, expect, it, vi } from 'vitest'
import { ENGINE_STALL_MS, readEngineFiles } from '../../app/utils/engine-files'

/** A server that sends a piece every `every` ms, `pieces` of them, and then ends, or (`ends: false`) sends nothing more */
function trickle({ every, pieces, ends }: { every: number, pieces: number, ends: boolean }) {
  return async (_url: string, { signal }: { signal: AbortSignal }) => new Response(new ReadableStream<Uint8Array>({
    start(controller) {
      signal.addEventListener('abort', () => controller.error(signal.reason))
      for (let piece = 1; piece <= pieces; piece++) {
        setTimeout(() => {
          controller.enqueue(new Uint8Array(1))
          if (piece === pieces && ends)
            controller.close()
        }, piece * every)
      }
    },
  }))
}

describe('readEngineFiles (GH-4869)', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    vi.useRealTimers()
  })

  it('reads each file to its end', async () => {
    const answers = [new Response('worker'), new Response('module')]
    const fetched = vi.fn(async (url: string) => answers[url === '/worker.js' ? 0 : 1]!)
    vi.stubGlobal('fetch', fetched)
    await readEngineFiles(['/worker.js', '/engine.wasm'])
    expect(fetched.mock.calls.map(call => call[0])).toEqual(['/worker.js', '/engine.wasm'])
    expect(answers.map(answer => answer.bodyUsed)).toEqual([true, true])
  })

  it('tells of a file that did not arrive, and of one that the server refuses', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => {
      throw new TypeError('Failed to fetch')
    }))
    await expect(readEngineFiles(['/engine.wasm'])).rejects.toThrow('Failed to fetch')
    vi.stubGlobal('fetch', vi.fn(async () => new Response('', { status: 404 })))
    await expect(readEngineFiles(['/engine.wasm'])).rejects.toThrow('/engine.wasm answered 404')
  })

  it('gives up a download that stops moving, and not a slow one that goes on (GH-5254)', async () => {
    vi.useFakeTimers()
    // a piece just inside the time allowed, five times over: far longer in all than that time
    vi.stubGlobal('fetch', trickle({ every: ENGINE_STALL_MS - 1000, pieces: 5, ends: true }))
    const slow = expect(readEngineFiles(['/engine.wasm'])).resolves.toBeUndefined()
    await vi.advanceTimersByTimeAsync(5 * ENGINE_STALL_MS)
    await slow

    vi.stubGlobal('fetch', trickle({ every: 1000, pieces: 2, ends: false }))
    const stalled = expect(readEngineFiles(['/engine.wasm'])).rejects.toThrow('/engine.wasm stopped arriving')
    await vi.advanceTimersByTimeAsync(2000 + ENGINE_STALL_MS)
    await stalled
  })

  it('gives up a request that is never answered', async () => {
    vi.useFakeTimers()
    vi.stubGlobal('fetch', (_url: string, { signal }: { signal: AbortSignal }) => new Promise((_, reject) => signal.addEventListener('abort', () => reject(signal.reason))))
    const unanswered = expect(readEngineFiles(['/engine.wasm'])).rejects.toThrow('/engine.wasm stopped arriving')
    await vi.advanceTimersByTimeAsync(ENGINE_STALL_MS)
    await unanswered
  })
})
