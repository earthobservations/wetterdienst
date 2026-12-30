#!/usr/bin/env node
import { spawnSync } from 'node:child_process'
import process from 'node:process'

// `pnpm docs:pictures`: playwright takes no options of its own for a config, so this reads them and hands the rest on

const HELP = `pnpm docs:pictures [--real-map] [playwright options]

Makes the pictures of the documentation's tool pages anew, into public/shots/, from recorded answers.

Maps: without --real-map every map tile is a stand-in made on this machine, nothing is asked of
OpenStreetMap, and the pictures with a map are written to test-results/ instead of public/shots/.
Use this while you work on a page or its pictures.

--real-map downloads OpenStreetMap's tiles. Its servers are run by volunteers
(https://operations.osmfoundation.org/policies/tiles/): use it once, for the final run, with all
tools in that one run (never once for each tool), so that light and dark, wide and narrow share one
download. The end of the output says how many tiles were asked for.
`

const args = process.argv.slice(2)
if (args.includes('--help') || args.includes('-h')) {
  process.stdout.write(HELP)
  process.exit(0)
}
const realMap = args.includes('--real-map')
// `pnpm` puts `node_modules/.bin` on the path
const { status, error } = spawnSync('playwright', ['test', '-c', 'playwright.pictures.config.ts', ...args.filter(arg => arg !== '--real-map' && arg !== '--')], {
  stdio: 'inherit',
  env: { ...process.env, CI: process.env.CI ?? '1', PICTURES_REAL_MAP: realMap ? '1' : '' },
})
if (error)
  process.stderr.write(`${error.message}: run it as \`pnpm docs:pictures\`\n`)
process.exit(status ?? 1)
