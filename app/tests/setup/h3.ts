import { realpathSync } from 'node:fs'
import { createRequire } from 'node:module'
import { dirname } from 'node:path'
import { fileURLToPath } from 'node:url'

// The tests write their handlers with `h3`, which is no dependency of the app: a bare `h3`, or one asked for from
// nuxt, resolves to whichever copy pnpm hoisted, and a 2.x one cannot read the events of these handlers
// (`TypeError: Invalid URL`, GH-5043). It is taken from beside `@nuxt/test-utils`, which names it as a peer. The
// lockfile gives it the same copy as `nitropack`, from where `registerEndpoint` takes its own. `vitest.config.ts` points
// `h3` imports here too
const testUtils = realpathSync(fileURLToPath(new URL('../../node_modules/@nuxt/test-utils/package.json', import.meta.url)))

export const h3Require = createRequire(testUtils)
export const h3 = h3Require('h3') as typeof import('h3')
/** The package's directory */
export const h3Directory = dirname(dirname(h3Require.resolve('h3')))
