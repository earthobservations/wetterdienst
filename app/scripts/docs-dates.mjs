// Writes the day each file of the documentation was last committed, for an image that is built without git (GH-4667):
//
//   node app/scripts/docs-dates.mjs [output file, default .docs-dates.json at the root of the repository]
//
// It uses the code of the build itself (`modules/docs/dates.mjs`), so the two follow the same rules: the dates are those of the last commit of
// each file of `docs/` and of the README, LICENSE, CHANGELOG and the intros of `app/i18n/about/` its pages include, in UTC, and none where the checkout is shallow or a file has
// changes that are not committed. `docker-publish-app.yml` runs it on a checkout of the whole history and the image copies the file
// (`docker/app.Dockerfile`); `modules/docs/build.ts` reads it where there is no git. It fails (exit code 1) where there are no dates to write, so
// a workflow that checked out too little stops instead of building an image that silently has none.
import { writeFileSync } from 'node:fs'
import { dirname, join, relative, resolve } from 'node:path'
import process from 'node:process'
import { fileURLToPath } from 'node:url'
import { DATES_VERSION, fileDates } from '../modules/docs/dates.mjs'

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..')
const out = resolve(process.argv[2] ?? join(root, '.docs-dates.json'))

const dates = fileDates(root, [join(root, 'docs'), join(root, 'README.md'), join(root, 'LICENSE.md'), join(root, 'CHANGELOG.md'), join(root, 'app', 'i18n', 'about')])
if (!dates) {
  process.stderr.write('no git history to date the documentation from (not a checkout, or a shallow one: fetch-depth 0)\n')
  process.exit(1)
}
const files = {}
for (const [name, day] of Object.entries(dates.all()))
  files[relative(root, join(dates.top, name)).split('\\').join('/')] = day
if (Object.keys(files).length === 0) {
  process.stderr.write('git has no date for any file of the documentation\n')
  process.exit(1)
}
writeFileSync(out, `${JSON.stringify({ version: DATES_VERSION, dates: files }, null, 1)}\n`)
process.stdout.write(`wrote the dates of ${Object.keys(files).length} files to ${out}\n`)
