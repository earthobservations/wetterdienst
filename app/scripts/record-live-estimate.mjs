// Records the answers the live example of the documentation opens with (GH-5175), into `app/data/live-estimate-example.json`: the answers of a
// backend of your own, kept to the fields the example reads. Start one, then run this:
//
//   uv run wetterdienst restapi --listen 127.0.0.1:7890
//   cd app && node scripts/record-live-estimate.mjs http://127.0.0.1:7890
//
// `tests/unit/live-estimate-example.test.ts` holds the file to the types of the API, and the tables of the documentation's pages to it
// (`docs/usage/interpolation.md` and `interpolation/method.md`): where DWD's data has changed, update those tables with it.
import { writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import process from 'node:process'
import { fileURLToPath } from 'node:url'
import { estimateRequest, takenIds, valuesRequest } from '../app/utils/live-estimate.ts'

const APP = join(dirname(fileURLToPath(import.meta.url)), '..')
const BACKEND = (process.argv[2] ?? 'http://127.0.0.1:7890').replace(/\/$/, '')

/** The requests the two recorded examples are of: the code sample's point and days, and a month in which the nearest station has a gap */
export const RECORDED_REQUESTS = {
  interpolation: { mode: 'interpolation', parameter: 'temperature_air_mean_2m', latitude: 50, longitude: 8.9, elevation: null, start: '2022-01-01', end: '2022-01-31' },
  summary: { mode: 'summary', parameter: 'temperature_air_mean_2m', latitude: 50, longitude: 8.9, elevation: null, start: '2009-02-01', end: '2009-02-28' },
}

async function ask({ path, query }) {
  const response = await fetch(`${BACKEND}${path}?${new URLSearchParams(query)}`)
  if (!response.ok)
    throw new Error(`${path}: ${response.status} ${await response.text()}`)
  return response.json()
}

const pick = (object, keys) => Object.fromEntries(keys.filter(key => key in object).map(key => [key, object[key]]))
const station = row => pick(row, ['station_id', 'name', 'latitude', 'longitude', 'elevation', 'distance'])

const recorded = {}
for (const [mode, request] of Object.entries(RECORDED_REQUESTS)) {
  const estimate = await ask(estimateRequest(request))
  const values = await ask(valuesRequest(request, takenIds(estimate)))
  const { provider, processing_note, parameters, warnings } = estimate.metadata
  recorded[mode] = {
    request,
    estimate: {
      metadata: {
        provider: pick(provider, ['attribution', 'license']),
        processing_note,
        parameters: parameters.map(parameter => pick(parameter, ['unit_symbol'])),
        warnings,
      },
      stations: estimate.stations.map(station),
      values: estimate.values.map(row => pick(row, ['timestamp', 'value', 'taken_station_id', 'taken_station_ids'])),
    },
    values: {
      stations: values.stations.map(station),
      values: values.values.map(row => pick(row, ['station_id', 'timestamp', 'value'])),
    },
  }
}

// one row to a line, so that a change of the data reads as one
const text = JSON.stringify(recorded, null, 1).replace(/\{[^{}]*\}/g, object => object.replace(/\n\s*/g, ' '))
writeFileSync(join(APP, 'app', 'data', 'live-estimate-example.json'), `${text}\n`)
