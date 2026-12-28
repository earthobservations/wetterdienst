import { mkdirSync } from 'node:fs'
import { dirname } from 'node:path'
import { DatabaseSync } from 'node:sqlite'

// Loading the app for a test run (`vitest.config.ts`) starts Nuxt in the app's folder, which two runs of one checkout share:
// the docs module empties and rewrites `.docs-build/`, and Nuxt Content writes `.data/content/contents.sqlite`. Two starts
// at once failed with `ENOTEMPTY` or `database is locked` (GH-5142), so one start waits for the other.

/** How long a start waits for the one before it; a start takes some seconds, a minute or two on a loaded machine */
const WAIT_MS = 10 * 60_000

/**
 * Runs `start` while no other process runs one under the same lock. The lock is SQLite's own on the file, which the system
 * releases with the process, so a run that is killed leaves nothing to clean up.
 */
export async function oneStartAtATime<T>(lockFile: string, start: () => Promise<T>): Promise<T> {
  mkdirSync(dirname(lockFile), { recursive: true })
  const lock = new DatabaseSync(lockFile, { timeout: WAIT_MS })
  try {
    lock.exec('BEGIN EXCLUSIVE')
    return await start()
  }
  finally {
    lock.close()
  }
}
