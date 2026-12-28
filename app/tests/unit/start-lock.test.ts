import { execFile } from 'node:child_process'
import { appendFileSync, mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import process from 'node:process'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { promisify } from 'node:util'
import { afterAll, afterEach, describe, expect, it } from 'vitest'
import { oneStartAtATime } from '../setup/start-lock'

const helper = pathToFileURL(fileURLToPath(new URL('../setup/start-lock.ts', import.meta.url))).href

describe('oneStartAtATime (GH-5142)', () => {
  const folder = mkdtempSync(join(tmpdir(), 'start-lock-'))
  const lock = join(folder, '.data', 'start.lock')
  afterEach(() => rmSync(join(folder, 'log'), { force: true }))
  afterAll(() => rmSync(folder, { recursive: true, force: true }))

  it('lets the start of one process wait for that of another', async () => {
    const log = join(folder, 'log')
    const script = `
      import { appendFileSync } from 'node:fs'
      import { oneStartAtATime } from ${JSON.stringify(helper)}
      await oneStartAtATime(${JSON.stringify(lock)}, async () => {
        appendFileSync(${JSON.stringify(log)}, 'in\\n')
        await new Promise(resolve => setTimeout(resolve, 300))
        appendFileSync(${JSON.stringify(log)}, 'out\\n')
      })`
    const start = () => promisify(execFile)(process.execPath, ['--input-type=module', '--eval', script])
    await Promise.all([start(), start(), start()])
    expect(readFileSync(log, 'utf8')).toBe('in\nout\n'.repeat(3))
  })

  it('releases the lock when the start fails', async () => {
    await expect(oneStartAtATime(lock, () => Promise.reject(new Error('no')))).rejects.toThrow('no')
    await oneStartAtATime(lock, async () => appendFileSync(join(folder, 'log'), 'in\n'))
    expect(readFileSync(join(folder, 'log'), 'utf8')).toBe('in\n')
  })
})
