import { afterEach, describe, expect, it, vi } from 'vitest'
import { readEngineFiles } from '../../app/utils/engine-files'

describe('readEngineFiles (GH-4869)', () => {
  afterEach(() => vi.unstubAllGlobals())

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
})
