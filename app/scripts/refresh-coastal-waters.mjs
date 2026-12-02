// Refreshes DWD's coastal-water warn areas (GH-4589): fetches the outlines DWD publishes (the layer `Warngebiete_Kueste` of its geoserver,
// GeoJSON), builds `app/utils/coastal-waters-data.ts` from them and records the answer as `tests/fixtures/dwd-warngebiete-kueste.json`, which
// `tests/unit/coastal-waters.test.ts` holds the data file to without the network.
//
//   node scripts/refresh-coastal-waters.mjs           write both files (then run the unit tests and read the diff)
//   node scripts/refresh-coastal-waters.mjs --check   fetch, and exit 1 if the shipped data is not what DWD serves now; writes nothing
//
// DWD changes these outlines rarely (the layer says 2021): run it with a release of the app, or when a warning of the sea is told by a name that
// `COASTAL_WATERS` does not list. Needs the network and Node's type stripping (Node 22.18 or later: the builder is TypeScript).
import { readFileSync, writeFileSync } from 'node:fs'
import process from 'node:process'
import { COASTAL_WATERS_URL, coastalWatersModule, coastalWatersOf } from '../app/utils/coastal-waters-build.ts'

const DATA = new URL('../app/utils/coastal-waters-data.ts', import.meta.url)
const FIXTURE = new URL('../tests/fixtures/dwd-warngebiete-kueste.json', import.meta.url)

const response = await fetch(COASTAL_WATERS_URL, { signal: AbortSignal.timeout(60_000) })
if (!response.ok) {
  console.error(`DWD's geoserver answered ${response.status}`)
  process.exit(1)
}
const collection = await response.json()
const built = coastalWatersModule(coastalWatersOf(collection))

if (process.argv.includes('--check')) {
  if (readFileSync(DATA, 'utf8') === built) {
    console.log('coastal-waters-data.ts is what DWD serves now')
  }
  else {
    console.error('coastal-waters-data.ts is not what DWD serves now: run `node scripts/refresh-coastal-waters.mjs`')
    process.exit(1)
  }
}
else {
  writeFileSync(DATA, built)
  // the answer as DWD gave it, one feature to a line, so that the diff of a refresh is the areas that changed
  const lines = collection.features.map(feature => `  ${JSON.stringify(feature)}`).join(',\n')
  writeFileSync(FIXTURE, `{"type":"FeatureCollection","features":[\n${lines}\n]}\n`)
  console.log(`wrote ${collection.features.length} areas`)
}
